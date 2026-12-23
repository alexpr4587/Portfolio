"""Import an Interactive Brokers Activity Statement (CSV).

Why CSV? The TWS/API socket only exposes today's executions. Durable history —
dividends, deposits, withdrawals, NAV history and older trades — lives in the
Activity Statement / Flex report. This parser is deliberately tolerant: IBKR
changes column names and section layouts over time.

It also accepts a tiny canonical cash-flow CSV:

    date,kind,symbol,amount,currency,description
    2026-01-02,deposit,,10000,USD,Initial funding

Sign convention for cash_flows (signed cash impact on the account):

- ``deposit``: positive; ``withdrawal``: negative.
- ``dividend`` / ``interest`` / ``other``: signed (positive = cash in).
- ``fee`` / ``tax``: negative (cash out).

Legacy rows that still store withdrawals or fees as positive magnitudes are
fixed by ``backend.app.db.normalize_cash_flow_signs`` (run by the schema
migration). External ids hash magnitudes for these kinds, so re-importing an old
statement does not duplicate rows.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
import sqlite3
from collections import defaultdict
from datetime import date
from typing import Any

from .classify import classify_asset_class
from .config import Settings
from .db import utcnow_iso

# --------------------------------------------------------------------------- #
# Generic helpers
# --------------------------------------------------------------------------- #
def _norm(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (value or "").lower()).strip()


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    text = str(value).strip().replace(",", "")
    if not text:
        return None
    # Accounting notation: "(1,234.56)" means -1234.56.
    negative = text.startswith("(") and text.endswith(")")
    match = re.search(r"-?\d+(?:\.\d+)?", text)
    if not match:
        return None
    try:
        number = float(match.group())
    except ValueError:
        return None
    return -abs(number) if negative else number


_DATE_RE = re.compile(
    r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?:[ ,T]+(\d{1,2}):(\d{2})(?::(\d{2}))?)?"
)
_US_DATE_RE = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})(?:[ ,]+(\d{1,2}):(\d{2})(?::(\d{2}))?)?")


def _parse_datetime(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    match = _DATE_RE.search(text)
    if match:
        year, month, day, hour, minute, second = match.groups()
    else:
        match = _US_DATE_RE.search(text)
        if not match:
            return None
        month, day, year, hour, minute, second = match.groups()
    base = f"{int(year):04d}-{int(month):02d}-{int(day):02d}"
    if hour is not None:
        return f"{base} {int(hour):02d}:{int(minute):02d}:{int(second or 0):02d}"
    return base


def _date_only(value: Any) -> str | None:
    parsed = _parse_datetime(value)
    return parsed[:10] if parsed else None


def _synthetic_id(*parts: Any) -> str:
    raw = "|".join("" if p is None else str(p) for p in parts)
    return "stmt:" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:24]


class Record(dict):
    """A Data row keyed by normalised header names."""

    def pick(self, *names: str, default: Any = None) -> Any:
        for name in names:
            key = _norm(name)
            if key in self and self[key] not in (None, ""):
                return self[key]
        return default


def _read_rows(payload: bytes) -> list[list[str]]:
    text = payload.decode("utf-8-sig", errors="replace")
    return [row for row in csv.reader(io.StringIO(text)) if row]


def _is_activity_statement(rows: list[list[str]]) -> bool:
    known = {
        "statement",
        "account information",
        "trades",
        "transactions",
        "cash report",
        "net asset value",
        "change in nav",
        "open positions",
        "deposits withdrawals",
        "dividends",
        "interest",
        "fees",
        "taxes",
        "cash transactions",
    }
    for row in rows[:200]:
        if len(row) >= 2 and _norm(row[0]) in known and _norm(row[1]) in {"header", "data"}:
            return True
    return False


# --------------------------------------------------------------------------- #
# Activity Statement parsing
# --------------------------------------------------------------------------- #
def _parse_sections(rows: list[list[str]]) -> dict[str, list[Record]]:
    headers: dict[str, list[str]] = {}
    records: dict[str, list[Record]] = defaultdict(list)
    for row in rows:
        if len(row) < 2:
            continue
        section = _norm(row[0])
        kind = _norm(row[1])
        if kind == "header":
            headers[section] = [c.strip() for c in row[2:]]
        elif kind == "data":
            header = headers.get(section, [])
            values = row[2:]
            record = Record()
            normalized_header = [_norm(h) for h in header]
            key_value = (
                not normalized_header
                or normalized_header[:2] == ["field name", "field value"]
                or normalized_header[:2] == ["field", "value"]
            )
            if key_value and len(values) >= 2:
                # Sections like "Statement" / "Account Information" are
                # Field Name / Field Value pairs rather than tabular rows.
                record[_norm(values[0])] = values[1]
            else:
                for idx, name in enumerate(header):
                    if name:
                        record[_norm(name)] = values[idx] if idx < len(values) else ""
            if record:
                records[section].append(record)
    return records


def _extract_account(records: dict[str, list[Record]]) -> str | None:
    candidates = ("account", "account number", "account number ibkr", "account id")
    for section_records in records.values():
        for record in section_records:
            value = record.pick(*candidates)
            if value and re.match(r"^[A-Z]{1,3}\d{4,}$", str(value).strip()):
                return str(value).strip().upper()
    return None


def _sec_type_from_category(category: str | None) -> str:
    cat = _norm(category or "")
    if cat.startswith("stock"):
        return "STK"
    if cat.startswith("option"):
        return "OPT"
    if cat.startswith("future"):
        return "FUT"
    if cat.startswith(("forex", "fx")):
        return "CASH"
    if cat.startswith(("bond", "fixed")):
        return "BOND"
    if cat.startswith(("fund", "etf")):
        return "FUND"
    if cat.startswith("cash"):
        return "CASH"
    return "STK"


def _trade_records(records: dict[str, list[Record]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for section in ("trades", "transactions"):
        for record in records.get(section, []):
            if _norm(str(record.pick("datadiscriminator", default=""))).startswith("subtotal"):
                continue
            symbol = record.pick("symbol", "underlying symbol")
            if not symbol:
                continue
            qty = _to_float(record.pick("quantity", "qty"))
            price = _to_float(record.pick("t price", "trade price", "price"))
            if qty is None or qty == 0:
                continue
            side_raw = _norm(str(record.pick("buy sell", "action", "side", default="")))
            if "buy" in side_raw or "bot" in side_raw:
                side = "BUY"
            elif "sell" in side_raw or "sld" in side_raw:
                side = "SELL"
            else:
                side = "BUY" if qty > 0 else "SELL"
            quantity = abs(qty)
            category = record.pick("asset category", "asset class", "assetclass")
            sec_type = _sec_type_from_category(category)
            multiplier = _to_float(record.pick("multiplier", "mult")) or 1.0
            commission = _to_float(record.pick("comm fee", "commission", "ib commission"))
            currency = (record.pick("currency", default="USD") or "USD").upper()
            trade_time = _parse_datetime(
                record.pick("date time", "datetime", "trade date", "date")
            )
            net = _to_float(record.pick("net amount"))
            if net is None:
                gross = quantity * (price or 0.0) * multiplier
                net = -gross if side == "BUY" else gross
            out.append(
                {
                    "exec_id": _synthetic_id(
                        "trade", symbol, trade_time, quantity, price, side, currency
                    ),
                    "symbol": str(symbol).upper(),
                    "sec_type": sec_type,
                    "currency": currency,
                    "side": side,
                    "quantity": quantity,
                    "price": price,
                    "commission": commission,
                    "net_amount": net,
                    "trade_time": trade_time,
                    "exchange": record.pick("exchange", default=""),
                    "multiplier": multiplier,
                    "order_id": str(record.pick("order id", "orderid", default="")),
                }
            )
    return out


_CASH_SECTIONS = {
    "deposits withdrawals": "deposit",
    "deposits": "deposit",
    "withdrawals": "withdrawal",
    "dividends": "dividend",
    "interest": "interest",
    "fees": "fee",
    "taxes": "tax",
    "cash transactions": None,
}


def _infer_kind(text: str) -> str:
    t = _norm(text)
    if "dividend" in t:
        return "dividend"
    if "interest" in t:
        return "interest"
    if any(k in t for k in ("tax", "withholding")):
        return "tax"
    if any(k in t for k in ("fee", "commission", "advisory")):
        return "fee"
    if "withdraw" in t:
        return "withdrawal"
    if "deposit" in t or "transfer in" in t:
        return "deposit"
    return "other"


def _signed_amount(kind: str, amount: float) -> float:
    """Cash-impact sign: deposit > 0, withdrawal/fee/tax < 0, others signed."""
    if kind == "deposit":
        return abs(amount)
    if kind in {"withdrawal", "fee", "tax"}:
        return -abs(amount)
    return amount


def _flow_external_id_amount(kind: str, amount: float) -> float:
    """Sign-stable id input so re-imports survive a convention change.

    The legacy importer hashed positive magnitudes for every kind except
    ``other`` (withdrawals, fees, debit interest and negative dividends all lost
    their sign). Hashing the same magnitude keeps the external id unchanged, so
    re-importing an old statement neither duplicates the row nor inserts it again
    with the new sign. ``other`` was always signed and keeps its sign.
    """
    return amount if kind == "other" else abs(amount)


def _cash_records(records: dict[str, list[Record]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for section, default_kind in _CASH_SECTIONS.items():
        for record in records.get(section, []):
            amount = _to_float(record.pick("amount", "net amount"))
            if amount is None or amount == 0:
                continue
            description = str(
                record.pick("description", "type", "transaction type", default="")
            )
            kind = default_kind or _infer_kind(description)
            flow_date = _date_only(
                record.pick("date time", "date", "report date", "settle date")
            )
            if not flow_date:
                continue
            symbol = record.pick("symbol", default="")
            currency = (record.pick("currency", default="USD") or "USD").upper()
            type_text = _norm(str(record.pick("type", "transaction type", default="")))
            signed_description = f"{description} {record.pick('type', default='')}".strip()
            if kind in {"deposit", "withdrawal"}:
                # Explicit "withdrawal" text wins; otherwise a negative amount
                # is an outflow even inside a "Deposits" section (reversals,
                # fees booked there); the section text is the last resort.
                text = f"{type_text} {_norm(description)}"
                if "withdraw" in text:
                    kind = "withdrawal"
                elif amount < 0:
                    kind = "withdrawal"
                elif "deposit" in text:
                    kind = "deposit"
            # Store the signed cash impact for every kind, not a magnitude.
            stored_amount = _signed_amount(kind, amount)
            out.append(
                {
                    "flow_date": flow_date,
                    "kind": kind,
                    "symbol": str(symbol).upper() if symbol else None,
                    "amount": stored_amount,
                    "currency": currency,
                    "description": signed_description or kind,
                    "external_id": _synthetic_id(
                        "cash",
                        section,
                        flow_date,
                        kind,
                        _flow_external_id_amount(kind, stored_amount),
                        symbol,
                        description,
                    ),
                }
            )
    return out


def _snapshot_records(records: dict[str, list[Record]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for section in ("change in nav", "nav", "net asset value history"):
        for record in records.get(section, []):
            as_of = _date_only(record.pick("date", "date time", "report date", "as of"))
            netliq = _to_float(
                record.pick(
                    "net liquidation value",
                    "net liquidation",
                    "net liq",
                    "ending value",
                    "total",
                )
            )
            if not as_of or netliq is None:
                continue
            out.append(
                {
                    "as_of": as_of,
                    "net_liquidation": netliq,
                    "cash": _to_float(
                        record.pick(
                            "ending cash",
                            "cash",
                            "cash balance",
                            "total cash value",
                            "cash value",
                        )
                    ),
                    "gross_position_value": _to_float(
                        record.pick(
                            "securities gross position value",
                            "gross position value",
                            "gross position",
                        )
                    ),
                    "unrealized_pnl": _to_float(
                        record.pick("unrealized p l", "unrealized pnl", "unrealized")
                    ),
                    "realized_pnl": _to_float(
                        record.pick("realized p l", "realized pnl", "realized")
                    ),
                    "accrued_cash": _to_float(record.pick("accrued cash")),
                    "currency": (record.pick("currency", default="USD") or "USD").upper(),
                }
            )
    return out


def _position_records(
    records: dict[str, list[Record]], fallback_date: str
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for section in ("open positions", "positions"):
        for record in records.get(section, []):
            symbol = record.pick("symbol", "underlying symbol")
            qty = _to_float(record.pick("quantity", "position", "qty"))
            if not symbol or qty is None:
                continue
            category = record.pick("asset category", "asset class")
            sec_type = _sec_type_from_category(category)
            currency = (record.pick("currency", default="USD") or "USD").upper()
            multiplier = _to_float(record.pick("multiplier", "mult")) or 1.0
            mark = _to_float(record.pick("mark price", "close price", "price"))
            value = _to_float(record.pick("value", "position value"))
            if value is None and mark is not None:
                value = qty * mark * multiplier
            out.append(
                {
                    "as_of": fallback_date,
                    "symbol": str(symbol).upper(),
                    "sec_type": sec_type,
                    "currency": currency,
                    "exchange": record.pick("exchange", default=""),
                    "con_id": None,
                    "position": qty,
                    "avg_cost": _to_float(record.pick("cost price", "average cost", "cost basis")),
                    "market_price": mark,
                    "market_value": value,
                    "unrealized_pnl": _to_float(
                        record.pick("unrealized p l", "unrealized pnl")
                    ),
                    "realized_pnl": _to_float(record.pick("realized p l", "realized pnl")),
                    "multiplier": multiplier,
                    "asset_class": classify_asset_class(str(symbol), sec_type),
                }
            )
    return out


def _parse_simple_cashflows(rows: list[list[str]]) -> tuple[list[dict[str, Any]], list[str]]:
    header = [_norm(c) for c in rows[0]]
    warnings: list[str] = []
    try:
        date_idx = header.index("date")
        amount_idx = header.index("amount")
    except ValueError:
        return [], ["CSV is neither an IBKR Activity Statement nor a cash-flow CSV."]
    kind_idx = header.index("kind") if "kind" in header else None
    symbol_idx = header.index("symbol") if "symbol" in header else None
    currency_idx = header.index("currency") if "currency" in header else None
    desc_idx = header.index("description") if "description" in header else None

    out: list[dict[str, Any]] = []
    for row in rows[1:]:
        if len(row) <= max(date_idx, amount_idx):
            continue
        flow_date = _date_only(row[date_idx])
        amount = _to_float(row[amount_idx])
        if not flow_date or amount is None:
            continue
        kind = _norm(row[kind_idx]) if kind_idx is not None and kind_idx < len(row) else "other"
        kind = kind or "other"
        if kind not in {"deposit", "withdrawal", "dividend", "interest", "fee", "tax", "other"}:
            kind = _infer_kind(kind)
        if kind == "deposit" and amount < 0:
            kind = "withdrawal"
        symbol = row[symbol_idx] if symbol_idx is not None and symbol_idx < len(row) else ""
        currency = (
            row[currency_idx]
            if currency_idx is not None and currency_idx < len(row)
            else "USD"
        ) or "USD"
        description = (
            row[desc_idx] if desc_idx is not None and desc_idx < len(row) else kind
        )
        stored = _signed_amount(kind, amount)
        out.append(
            {
                "flow_date": flow_date,
                "kind": kind,
                "symbol": (symbol or "").upper() or None,
                "amount": stored,
                "currency": currency.upper(),
                "description": description,
                "external_id": _synthetic_id(
                    "simple",
                    flow_date,
                    kind,
                    _flow_external_id_amount(kind, stored),
                    symbol,
                    description,
                ),
            }
        )
    return out, warnings


def parse_statement(payload: bytes) -> dict[str, Any]:
    rows = _read_rows(payload)
    if not rows:
        return {
            "format": "empty",
            "account_id": None,
            "transactions": [],
            "cash_flows": [],
            "snapshots": [],
            "positions": [],
            "warnings": ["The uploaded file is empty."],
            "sections": [],
        }

    if not _is_activity_statement(rows):
        cash, warnings = _parse_simple_cashflows(rows)
        return {
            "format": "simple_cashflows",
            "account_id": None,
            "transactions": [],
            "cash_flows": cash,
            "snapshots": [],
            "positions": [],
            "warnings": warnings,
            "sections": [],
        }

    records = _parse_sections(rows)
    snapshots = _snapshot_records(records)
    fallback_date = (
        max((s["as_of"] for s in snapshots), default=date.today().isoformat())
    )
    transactions = _trade_records(records)
    cash_flows = _cash_records(records)
    positions = _position_records(records, fallback_date)

    warnings: list[str] = []
    if not snapshots:
        warnings.append(
            "No dated NAV rows found. Include the 'Change in NAV' section for "
            "historical performance."
        )
    if not cash_flows:
        warnings.append(
            "No cash transactions found (deposits/dividends/interest/fees)."
        )

    return {
        "format": "activity_statement",
        "account_id": _extract_account(records),
        "transactions": transactions,
        "cash_flows": cash_flows,
        "snapshots": snapshots,
        "positions": positions,
        "warnings": warnings,
        "sections": sorted(records.keys()),
    }


# --------------------------------------------------------------------------- #
# Persistence
# --------------------------------------------------------------------------- #
def _ensure_account(conn: sqlite3.Connection, account_id: str, settings: Settings) -> None:
    is_paper = account_id.startswith("DU")
    if settings.require_paper and not is_paper:
        raise ValueError(
            f"Refusing to import non-paper account {account_id!r} (REQUIRE_PAPER=true)."
        )
    conn.execute(
        """
        INSERT INTO accounts(account_id, label, currency, is_paper, broker, created_at)
        VALUES (?, ?, 'USD', ?, 'IBKR', ?)
        ON CONFLICT(account_id) DO UPDATE SET is_paper=excluded.is_paper
        """,
        (account_id, f"IBKR {'paper' if is_paper else 'live'}", 1 if is_paper else 0, utcnow_iso()),
    )


def apply_import(
    conn: sqlite3.Connection,
    settings: Settings,
    parsed: dict[str, Any],
    requested_account: str | None = None,
) -> dict[str, Any]:
    account_id = requested_account or parsed.get("account_id")
    if not account_id:
        known = conn.execute("SELECT account_id FROM accounts ORDER BY created_at").fetchall()
        if len(known) > 1:
            raise ValueError(
                "The statement does not identify an account and several exist in the "
                "database ("
                + ", ".join(row[0] for row in known)
                + "). Pass account_id explicitly to avoid writing into the wrong book."
            )
        account_id = known[0][0] if known else None
    if not account_id:
        raise ValueError(
            "No account id found in the statement and none exists in the database. "
            "Sync once from IBKR first, or pass account_id explicitly."
        )
    account_id = str(account_id).upper()
    _ensure_account(conn, account_id, settings)

    now = utcnow_iso()
    inserted = {"snapshots": 0, "positions": 0, "transactions": 0, "cash_flows": 0}

    for snap in parsed.get("snapshots", []):
        conn.execute(
            """
            INSERT INTO account_snapshots(
                account_id, as_of, net_liquidation, cash, gross_position_value,
                unrealized_pnl, realized_pnl, accrued_cash, currency, source, ingested_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'statement_import', ?)
            ON CONFLICT(account_id, as_of) DO UPDATE SET
                net_liquidation = COALESCE(excluded.net_liquidation, account_snapshots.net_liquidation),
                cash = COALESCE(excluded.cash, account_snapshots.cash),
                gross_position_value = COALESCE(excluded.gross_position_value, account_snapshots.gross_position_value),
                unrealized_pnl = COALESCE(excluded.unrealized_pnl, account_snapshots.unrealized_pnl),
                realized_pnl = COALESCE(excluded.realized_pnl, account_snapshots.realized_pnl),
                accrued_cash = COALESCE(excluded.accrued_cash, account_snapshots.accrued_cash),
                currency = COALESCE(excluded.currency, account_snapshots.currency)
            """,
            (
                account_id,
                snap["as_of"],
                snap.get("net_liquidation"),
                snap.get("cash"),
                snap.get("gross_position_value"),
                snap.get("unrealized_pnl"),
                snap.get("realized_pnl"),
                snap.get("accrued_cash"),
                snap.get("currency"),
                now,
            ),
        )
        inserted["snapshots"] += 1

    for pos in parsed.get("positions", []):
        conn.execute(
            """
            INSERT INTO positions(
                account_id, as_of, symbol, sec_type, currency, exchange, con_id,
                position, avg_cost, market_price, market_value, unrealized_pnl,
                realized_pnl, multiplier, asset_class, source, ingested_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'statement_import', ?)
            ON CONFLICT(account_id, as_of, symbol, sec_type, currency, con_id) DO UPDATE SET
                position = excluded.position,
                avg_cost = excluded.avg_cost,
                market_price = excluded.market_price,
                market_value = excluded.market_value,
                unrealized_pnl = excluded.unrealized_pnl,
                realized_pnl = excluded.realized_pnl,
                multiplier = excluded.multiplier,
                asset_class = excluded.asset_class
            """,
            (
                account_id,
                pos["as_of"],
                pos["symbol"],
                pos["sec_type"],
                pos["currency"],
                pos.get("exchange"),
                pos.get("con_id") or 0,
                pos.get("position"),
                pos.get("avg_cost"),
                pos.get("market_price"),
                pos.get("market_value"),
                pos.get("unrealized_pnl"),
                pos.get("realized_pnl"),
                pos.get("multiplier"),
                pos.get("asset_class"),
                now,
            ),
        )
        inserted["positions"] += 1

    for tx in parsed.get("transactions", []):
        cursor = conn.execute(
            """
            INSERT OR IGNORE INTO transactions(
                account_id, exec_id, symbol, sec_type, currency, side, quantity,
                price, commission, net_amount, trade_time, exchange, multiplier,
                order_id, source, ingested_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'statement_import', ?)
            """,
            (
                account_id,
                tx["exec_id"],
                tx.get("symbol"),
                tx.get("sec_type"),
                tx.get("currency"),
                tx.get("side"),
                tx.get("quantity"),
                tx.get("price"),
                tx.get("commission"),
                tx.get("net_amount"),
                tx.get("trade_time"),
                tx.get("exchange"),
                tx.get("multiplier"),
                tx.get("order_id"),
                now,
            ),
        )
        inserted["transactions"] += max(cursor.rowcount or 0, 0)

    for flow in parsed.get("cash_flows", []):
        cursor = conn.execute(
            """
            INSERT OR IGNORE INTO cash_flows(
                account_id, flow_date, kind, symbol, amount, currency,
                description, external_id, source, ingested_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'statement_import', ?)
            """,
            (
                account_id,
                flow["flow_date"],
                flow["kind"],
                flow.get("symbol"),
                flow["amount"],
                flow.get("currency"),
                flow.get("description"),
                flow["external_id"],
                now,
            ),
        )
        inserted["cash_flows"] += max(cursor.rowcount or 0, 0)

    return {
        "account_id": account_id,
        "format": parsed.get("format"),
        "inserted": inserted,
        "parsed": {
            "snapshots": len(parsed.get("snapshots", [])),
            "positions": len(parsed.get("positions", [])),
            "transactions": len(parsed.get("transactions", [])),
            "cash_flows": len(parsed.get("cash_flows", [])),
        },
        "sections": parsed.get("sections", []),
        "warnings": parsed.get("warnings", []),
    }
