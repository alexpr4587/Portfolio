"""Read-side queries that shape data for the dashboard.

These are deliberately simple aggregations. All quantitative modelling lives in
``research/`` — the dashboard only reports what the book of record contains.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from .db import latest_account

INVESTED_CLASSES = {"stock", "etf", "option"}


def _f(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def get_account(conn: sqlite3.Connection) -> dict[str, Any] | None:
    row = latest_account(conn)
    if row is None:
        return None
    return {
        "account_id": row["account_id"],
        "label": row["label"],
        "currency": row["currency"],
        "is_paper": bool(row["is_paper"]),
        "broker": row["broker"],
        "created_at": row["created_at"],
    }


def latest_snapshot(conn: sqlite3.Connection, account_id: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM account_snapshots WHERE account_id=? ORDER BY as_of DESC LIMIT 1",
        (account_id,),
    ).fetchone()


def snapshot_diagnostics(conn: sqlite3.Connection, account_id: str | None) -> dict[str, Any]:
    """Exact snapshot coverage for empty-state diagnostics.

    The UI must never show a bare ``NO SNAPSHOT`` / ``NO HISTORY``: every
    empty state carries how many snapshots exist and on which dates, so the
    user can tell "sync more days" apart from "nothing was ever synced".
    """
    if not account_id:
        return {
            "snapshots": 0,
            "snapshot_dates": [],
            "first_snapshot": None,
            "last_snapshot": None,
        }
    dates = [
        str(row[0])[:10]
        for row in conn.execute(
            "SELECT as_of FROM account_snapshots WHERE account_id=? ORDER BY as_of",
            (account_id,),
        ).fetchall()
    ]
    return {
        "snapshots": len(dates),
        "snapshot_dates": dates,
        "first_snapshot": dates[0] if dates else None,
        "last_snapshot": dates[-1] if dates else None,
    }


def latest_positions(conn: sqlite3.Connection, account_id: str) -> list[dict[str, Any]]:
    as_of_row = conn.execute(
        "SELECT as_of FROM positions WHERE account_id=? ORDER BY as_of DESC LIMIT 1",
        (account_id,),
    ).fetchone()
    if as_of_row is None:
        return []
    as_of = as_of_row["as_of"]
    rows = conn.execute(
        """SELECT p.*, m.name AS instrument_name, m.sector AS instrument_sector,
                  m.subsector AS instrument_subsector,
                  m.asset_class AS meta_asset_class, m.currency AS meta_currency
           FROM positions p
           LEFT JOIN instrument_meta m ON m.symbol = p.symbol
           WHERE p.account_id=? AND p.as_of=?
           ORDER BY ABS(COALESCE(p.market_value, 0)) DESC""",
        (account_id, as_of),
    ).fetchall()

    netliq = None
    snap = latest_snapshot(conn, account_id)
    if snap is not None:
        netliq = _f(snap["net_liquidation"])

    out: list[dict[str, Any]] = []
    for row in rows:
        market_value = _f(row["market_value"]) or 0.0
        weight = (market_value / netliq) if netliq else None
        out.append(
            {
                "symbol": row["symbol"],
                "name": row["instrument_name"],
                "sector": row["instrument_sector"],
                "subsector": row["instrument_subsector"],
                "sec_type": row["sec_type"],
                "asset_class": row["asset_class"],
                "currency": row["currency"],
                "exchange": row["exchange"],
                "con_id": row["con_id"],
                "quantity": _f(row["position"]),
                "avg_cost": _f(row["avg_cost"]),
                "market_price": _f(row["market_price"]),
                "market_value": market_value,
                "unrealized_pnl": _f(row["unrealized_pnl"]),
                "realized_pnl": _f(row["realized_pnl"]),
                "multiplier": _f(row["multiplier"]),
                "weight_of_nav": weight,
                "as_of": row["as_of"],
            }
        )
    return out


def reconcile_snapshot(conn: sqlite3.Connection, account_id: str) -> dict[str, Any]:
    """Deterministic NAV identity check for the latest snapshot.

    NAV should equal cash + market value of long/short cash instruments +
    accrued cash. Futures are not assets: their margin sits in cash and their
    P&L may or may not already be reflected there, so both variants are
    reported rather than assuming one.
    """
    snap = latest_snapshot(conn, account_id)
    if snap is None:
        return {"available": False, "reason": "No snapshot for this account."}
    positions = latest_positions(conn, account_id)
    netliq = _f(snap["net_liquidation"])
    cash = _f(snap["cash"])
    accrued = _f(snap["accrued_cash"]) or 0.0
    if netliq is None or cash is None:
        return {
            "available": False,
            "reason": "Snapshot is missing net liquidation or cash.",
            "as_of": snap["as_of"],
        }
    equity_value = sum(
        p["market_value"] or 0.0 for p in positions if p["asset_class"] in INVESTED_CLASSES
    )
    futures_pnl = sum(
        p["unrealized_pnl"] or 0.0 for p in positions if p["asset_class"] == "future"
    )
    other_value = sum(
        p["market_value"] or 0.0
        for p in positions
        if p["asset_class"] not in INVESTED_CLASSES and p["asset_class"] != "future"
    )
    base = cash + equity_value + other_value + accrued
    variants = {
        "futures_pnl_in_cash": base,
        "futures_pnl_separate": base + futures_pnl,
    }
    residuals = {key: netliq - value for key, value in variants.items()}
    best = min(residuals, key=lambda key: abs(residuals[key]))
    tolerance = max(1.0, abs(netliq) * 1e-4)
    currencies = sorted(
        {p["currency"] for p in positions if p["currency"]} | {snap["currency"] or "USD"}
    )
    return {
        "available": True,
        "as_of": snap["as_of"],
        "currency": snap["currency"],
        "net_liquidation": netliq,
        "cash": cash,
        "accrued_cash": accrued,
        "invested_market_value": equity_value,
        "other_market_value": other_value,
        "futures_unrealized_pnl": futures_pnl,
        "expected_nav": variants[best],
        "assumption": best,
        "residual": residuals[best],
        "residual_pct": residuals[best] / netliq if netliq else None,
        "tolerance": tolerance,
        "status": "ok" if abs(residuals[best]) <= tolerance else "warn",
        "all_variants": {k: {"expected_nav": v, "residual": residuals[k]} for k, v in variants.items()},
        "multi_currency": len(currencies) > 1,
        "currencies": currencies,
        "note": (
            "Equity/ETF/option market values plus cash and accrued cash; futures "
            "contribute margin in cash, not notional. A residual above tolerance "
            "means the snapshot is not internally consistent (streaming values "
            "captured at different instants or missing components)."
        ),
    }


def cashflow_totals(conn: sqlite3.Connection, account_id: str) -> dict[str, float]:
    """Signed cash-impact totals per kind (deposit > 0, withdrawal/fee/tax < 0)."""
    rows = conn.execute(
        """SELECT kind, COALESCE(SUM(amount), 0) AS total
           FROM cash_flows WHERE account_id=? GROUP BY kind""",
        (account_id,),
    ).fetchall()
    totals = {row["kind"]: float(row["total"] or 0.0) for row in rows}
    return totals


def last_sync(conn: sqlite3.Connection) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT * FROM sync_runs ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if row is None:
        return None
    return dict(row)


def last_successful_sync(conn: sqlite3.Connection) -> dict[str, Any] | None:
    row = conn.execute(
        """SELECT * FROM sync_runs WHERE status IN ('ok','success')
           ORDER BY id DESC LIMIT 1"""
    ).fetchone()
    if row is None:
        return None
    return dict(row)


def sync_history(conn: sqlite3.Connection, limit: int = 10) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM sync_runs ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()
    return [dict(r) for r in rows]


def overview(conn: sqlite3.Connection) -> dict[str, Any]:
    account = get_account(conn)
    if account is None:
        return {
            "synced": False,
            "account": None,
            "message": "No data yet. Press Sync to connect to IB Gateway.",
        }

    account_id = account["account_id"]
    snap = latest_snapshot(conn, account_id)
    positions = latest_positions(conn, account_id)
    flows = cashflow_totals(conn, account_id)

    invested = [p for p in positions if p["asset_class"] in INVESTED_CLASSES]
    invested_value = sum(abs(p["market_value"] or 0.0) for p in invested)
    futures_notional = sum(
        abs(p["market_value"] or 0.0) for p in positions if p["asset_class"] == "future"
    )

    by_class: dict[str, float] = {}
    for p in invested:
        label = {
            "stock": "Individual stocks",
            "etf": "ETFs",
            "option": "Options",
        }.get(p["asset_class"], "Other")
        by_class[label] = by_class.get(label, 0.0) + abs(p["market_value"] or 0.0)

    deposits = flows.get("deposit", 0.0)
    withdrawals = flows.get("withdrawal", 0.0)  # signed: negative in the canonical convention
    dividends = flows.get("dividend", 0.0)
    has_flows = bool(flows)

    base_currency = account["currency"]
    foreign = sorted(
        {p["currency"] for p in positions if p["currency"] and p["currency"] != base_currency}
    )
    currency_warnings = []
    if foreign:
        currency_warnings.append(
            f"Positions in {', '.join(foreign)} are summed with {base_currency} "
            "without FX conversion: values and weights are approximate."
        )

    net_contributed = (deposits + withdrawals) if has_flows else None
    netliq = _f(snap["net_liquidation"]) if snap else None

    unrealized = _f(snap["unrealized_pnl"]) if snap else None
    realized = _f(snap["realized_pnl"]) if snap else None
    if unrealized is None and positions:
        unrealized = round(sum(p["unrealized_pnl"] or 0.0 for p in positions), 2)
    if realized is None and positions:
        realized = round(sum(p["realized_pnl"] or 0.0 for p in positions), 2)
    gross = _f(snap["gross_position_value"]) if snap else None
    if gross is None:
        gross = invested_value

    allocation = [
        {"label": label, "value": value}
        for label, value in sorted(by_class.items(), key=lambda kv: kv[1], reverse=True)
        if value > 0
    ]

    first_snap = conn.execute(
        "SELECT MIN(as_of) AS d, COUNT(*) AS n FROM account_snapshots WHERE account_id=?",
        (account_id,),
    ).fetchone()

    return {
        "synced": True,
        "account": account,
        "as_of": snap["as_of"] if snap else None,
        "currency": snap["currency"] if snap else account["currency"],
        "net_liquidation": netliq,
        "cash": _f(snap["cash"]) if snap else None,
        "gross_position_value": gross,
        "invested_value": invested_value,
        "futures_notional": futures_notional,
        "unrealized_pnl": unrealized,
        "realized_pnl": realized,
        "accrued_cash": _f(snap["accrued_cash"]) if snap else None,
        "dividends_received": dividends,
        "interest_received": flows.get("interest", 0.0),
        "fees_paid": abs(flows.get("fee", 0.0)),
        "capital_deposited": deposits if has_flows else None,
        "capital_withdrawn": abs(withdrawals) if has_flows else None,
        "capital_contributed": net_contributed,
        "has_cashflows": has_flows,
        "currency_warnings": currency_warnings,
        "reconciliation": reconcile_snapshot(conn, account_id),
        "allocation": allocation,
        "positions_count": len(positions),
        "futures_contracts": sum(
            abs(p["quantity"] or 0.0) for p in positions if p["asset_class"] == "future"
        ),
        "first_snapshot": first_snap["d"] if first_snap else None,
        "snapshot_count": first_snap["n"] if first_snap else 0,
        "last_sync": last_sync(conn),
    }


def positions_view(conn: sqlite3.Connection) -> dict[str, Any]:
    account = get_account(conn)
    if account is None:
        return {"synced": False, "positions": [], "as_of": None}
    account_id = account["account_id"]
    positions = latest_positions(conn, account_id)
    snap = latest_snapshot(conn, account_id)
    reconciliation = reconcile_snapshot(conn, account_id)
    # Gross reconciliation for the Holdings footer: invested + cash +
    # accrued vs NAV, with the residual made explicit (per-position
    # rounding to cents in the snapshot plus streaming capture timing).
    summary: dict[str, Any] = {}
    if snap is not None:
        invested_value = sum(
            abs(p["market_value"] or 0.0)
            for p in positions
            if p["asset_class"] in INVESTED_CLASSES
        )
        netliq = _f(snap["net_liquidation"])
        cash = _f(snap["cash"])
        accrued = _f(snap["accrued_cash"]) or 0.0
        gross = _f(snap["gross_position_value"])
        residual = (
            round(netliq - invested_value - (cash or 0.0) - accrued, 2)
            if netliq is not None
            else None
        )
        summary = {
            "net_liquidation": netliq,
            "cash": cash,
            "accrued_cash": accrued,
            "gross_position_value": gross,
            "invested_value": round(invested_value, 2),
            "residual": residual,
            "residual_pct": (residual / netliq) if (residual is not None and netliq) else None,
            "cash_pct": (cash / netliq) if (cash is not None and netliq) else None,
            "invested_pct": (invested_value / netliq) if netliq else None,
            "gross_vs_invested_diff": (
                round(abs(gross) - invested_value, 2) if gross is not None else None
            ),
        }
    return {
        "synced": True,
        "account_id": account_id,
        "as_of": snap["as_of"] if snap else None,
        "positions": positions,
        "summary": summary,
        "reconciliation": reconciliation,
    }


def transactions_view(conn: sqlite3.Connection, limit: int = 200) -> dict[str, Any]:
    account = get_account(conn)
    if account is None:
        return {"transactions": [], "count": 0}
    rows = conn.execute(
        """SELECT * FROM transactions WHERE account_id=?
           ORDER BY COALESCE(trade_time, '') DESC, id DESC LIMIT ?""",
        (account["account_id"], limit),
    ).fetchall()
    total = conn.execute(
        "SELECT COUNT(*) FROM transactions WHERE account_id=?",
        (account["account_id"],),
    ).fetchone()[0]
    return {
        "transactions": [dict(r) for r in rows],
        "count": total,
    }


def cashflows_view(conn: sqlite3.Connection, limit: int = 200) -> dict[str, Any]:
    account = get_account(conn)
    if account is None:
        return {"cashflows": [], "count": 0, "totals": {}}
    account_id = account["account_id"]
    rows = conn.execute(
        """SELECT * FROM cash_flows WHERE account_id=?
           ORDER BY flow_date DESC, id DESC LIMIT ?""",
        (account_id, limit),
    ).fetchall()
    total = conn.execute(
        "SELECT COUNT(*) FROM cash_flows WHERE account_id=?",
        (account_id,),
    ).fetchone()[0]
    return {
        "cashflows": [dict(r) for r in rows],
        "count": total,
        "totals": cashflow_totals(conn, account_id),
    }
