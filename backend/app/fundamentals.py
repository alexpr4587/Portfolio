"""Phase 4 compounder research on the book of record.

Statement-based metrics (ROIC, margins, FCF, reverse DCF) are computed from
the DATABANK SEC bronze facts (``bronze/fundamentals/sec/sec_facts``) through
an explicit ticker-to-CIK mapping for the held names. Concepts are pooled
across the synonyms filers actually use, the latest annual (FY) filing wins,
and every input keeps its fiscal period so mismatched periods stay ``N/A``
instead of producing a fabricated ratio. Tickers absent from bronze (and
ETFs, which have no issuer statements) are reported as ``N/A`` explicitly.
When the bronze file is missing the pipeline degrades to book-only metrics:

- per-holding cost basis, unrealised return, weight and P&L contribution,
- sector / asset-class exposure and concentration,
- dividends received by symbol and yield on cost,
- explicit coverage diagnostics for every missing input.

Nothing here fabricates a quality score from thin air.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path
from typing import Any

from .analytics import INVESTED_CLASSES, aggregate_exposure, concentration
from .config import Settings
from .queries import get_account, latest_positions, latest_snapshot


def _dividends_by_symbol(conn: sqlite3.Connection, account_id: str) -> dict[str, float]:
    rows = conn.execute(
        """SELECT symbol, SUM(amount) AS total FROM cash_flows
           WHERE account_id=? AND kind='dividend'
           GROUP BY symbol""",
        (account_id,),
    ).fetchall()
    return {
        (row["symbol"] or "UNALLOCATED"): float(row["total"] or 0.0)
        for row in rows
    }


def _count_parquet(path: Path, limit: int = 5000) -> int:
    if not path.exists():
        return 0
    count = 0
    try:
        for item in path.rglob("*.parquet"):
            count += 1
            if count >= limit:
                break
    except OSError:
        return count
    return count


DISABLED_STATEMENT_FIELDS = [
    "ROIC",
    "Operating margin",
    "Net margin",
    "Free cash flow",
    "Reverse DCF",
]
STATEMENT_FIELDS = list(DISABLED_STATEMENT_FIELDS)

# Ticker -> SEC CIK for the current book. Bronzewise the SEC facts parquet is
# keyed by CIK only (instrument_id is "unavailable"), so this mapping is the
# join. SPGI/ADBE/AMZN/META/GOOGL/V also appear in the lake's symbol-universe
# CSVs; ISRG/PGY were verified against SEC EDGAR company search.
TICKER_TO_CIK: dict[str, str] = {
    "ADBE": "0000796343",
    "AMZN": "0001018724",
    "GOOGL": "0001652044",
    "ISRG": "0001035267",
    "META": "0001326801",
    "PGY": "0001883085",
    "SPGI": "0000064040",
    "V": "0001403161",
}

# ETFs have no issuer statements: always "ETF — N/A", never a mapped CIK.
ETF_TICKERS = {"QQQ", "SOXX", "SPMO", "VUG"}

REVERSE_DCF_WACC = 0.09
REVERSE_DCF_TERMINAL_GROWTH = 0.03
REVERSE_DCF_YEARS = 10
_MAX_EFFECTIVE_TAX_RATE = 0.35

_REVENUE_CONCEPTS = [
    "Revenues",
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "SalesRevenueNet",
]
_CAPEX_CONCEPTS = [
    "PaymentsToAcquirePropertyPlantAndEquipment",
    "PaymentsToAcquireProductiveAssets",
]
_PRETAX_CONCEPTS = [
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
]
_SHARES_CONCEPT = "WeightedAverageNumberOfDilutedSharesOutstanding"
_NEEDED_CONCEPTS = list(
    dict.fromkeys(
        _REVENUE_CONCEPTS
        + _CAPEX_CONCEPTS
        + _PRETAX_CONCEPTS
        + [
            "OperatingIncomeLoss",
            "NetIncomeLoss",
            "IncomeTaxExpenseBenefit",
            "NetCashProvidedByUsedInOperatingActivities",
            "Assets",
            "LiabilitiesCurrent",
            _SHARES_CONCEPT,
        ]
    )
)
_ANNUAL_FORMS = {"10-K", "10-K/A", "20-F", "20-F/A", "40-F", "40-F/A"}
_SEC_COLUMNS = [
    "cik",
    "taxonomy",
    "concept",
    "unit",
    "start",
    "end",
    "val",
    "fy",
    "fp",
    "form",
    "filed",
    "version",
]

# (file key) -> (facts_by_cik, error, parquet_files). Keyed by file stat so a
# replaced bronze file is re-read; the 841 MB compacted file is scanned once
# per process, not per request (~2 s with CIK/concept predicate pushdown).
_SEC_CACHE: dict[tuple, tuple[dict[str, Any], str | None, int]] = {}


def _sec_facts_dir(databank_dir: Path) -> Path:
    return databank_dir / "bronze" / "fundamentals" / "sec" / "sec_facts"


def _sec_bronze_files(databank_dir: Path) -> list[Path]:
    directory = _sec_facts_dir(databank_dir)
    if not directory.exists():
        return []
    try:
        return sorted(directory.glob("*.parquet"))
    except OSError:
        return []


def load_sec_facts(
    databank_dir: Path, tickers: list[str]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Read the SEC bronze facts for the mapped tickers among ``tickers``.

    Returns ``({cik: {"rows": [...], "present": bool}}, info)`` where info is
    ``{"parquet_files": int, "error": str | None}``. Never raises: a missing
    file or a broken parquet degrades to ``present=False`` for every CIK.
    """
    databank_dir = Path(databank_dir)
    ciks = sorted({TICKER_TO_CIK[t] for t in tickers if t in TICKER_TO_CIK})
    files = _sec_bronze_files(databank_dir)
    info: dict[str, Any] = {"parquet_files": len(files), "error": None}
    if not ciks or not files:
        return {}, info
    try:
        key = (
            tuple((str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in files),
            tuple(ciks),
        )
    except OSError as exc:  # pragma: no cover - stat race on a static lake
        info["error"] = f"SEC bronze stat failed: {exc}"
        return {}, info
    if key in _SEC_CACHE:
        facts, error, _ = _SEC_CACHE[key]
        info["error"] = error
        return facts, info
    try:
        import pyarrow.parquet as pq
    except Exception as exc:  # noqa: BLE001
        info["error"] = f"pyarrow unavailable: {exc}"
        return {}, info

    rows_by_cik: dict[str, list[dict[str, Any]]] = {cik: [] for cik in ciks}
    error: str | None = None
    try:
        for path in files:
            try:
                table = pq.read_table(
                    path,
                    columns=_SEC_COLUMNS,
                    filters=[("cik", "in", ciks), ("concept", "in", _NEEDED_CONCEPTS)],
                )
            except Exception:  # noqa: BLE001 - tolerate schema drift in old files
                table = pq.read_table(
                    path,
                    filters=[("cik", "in", ciks), ("concept", "in", _NEEDED_CONCEPTS)],
                )
            for row in table.to_pylist():
                cik = str(row.get("cik") or "")
                if cik in rows_by_cik:
                    rows_by_cik[cik].append(row)
    except Exception as exc:  # noqa: BLE001
        error = f"SEC bronze read failed ({files[0].name}): {exc}"[:300]
    facts = {
        cik: {"rows": rows, "present": bool(rows)} for cik, rows in rows_by_cik.items()
    }
    if len(_SEC_CACHE) > 8:
        _SEC_CACHE.clear()
    _SEC_CACHE[key] = (facts, error, len(files))
    info["error"] = error
    return facts, info


def _parse_date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def _pick_fact(
    rows: list[dict[str, Any]],
    concepts: list[str],
    *,
    unit: str,
    kind: str,
    target_end: str | None = None,
) -> dict[str, Any] | None:
    """Latest usable fact pooling ``concepts`` (priority breaks exact ties).

    Duration facts must be annual (fp=FY, 300-420 days); instant facts are
    balance-sheet points. Latest period end wins, then latest filing, then
    highest version — so a stale synonym (e.g. META's old ``Revenues``) never
    beats the current concept, and amendments supersede originals.
    """
    priority = {concept: idx for idx, concept in enumerate(concepts)}
    candidates: list[dict[str, Any]] = []
    for row in rows:
        if row.get("taxonomy") != "us-gaap" or row.get("unit") != unit:
            continue
        if row.get("concept") not in priority or row.get("val") is None:
            continue
        end = _parse_date(row.get("end"))
        if end is None:
            continue
        if kind == "duration":
            start = _parse_date(row.get("start"))
            if start is None or row.get("fp") != "FY":
                continue
            if not 300 <= (end - start).days <= 420:
                continue
        if target_end is not None and str(row.get("end"))[:10] != target_end:
            continue
        candidates.append(row)
    if not candidates:
        return None

    def sort_key(row: dict[str, Any]) -> tuple:
        return (
            str(row.get("end") or "")[:10],
            str(row.get("filed") or "")[:10],
            int(row.get("version") or 0),
            -priority[str(row.get("concept"))],
            1 if str(row.get("form") or "") in _ANNUAL_FORMS else 0,
        )

    candidates.sort(key=sort_key, reverse=True)
    return candidates[0]


def _fact_value(row: dict[str, Any] | None) -> float | None:
    if row is None or row.get("val") is None:
        return None
    try:
        return float(row["val"])
    except (TypeError, ValueError):
        return None


def _fact_input(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {
        "concept": row.get("concept"),
        "value": _fact_value(row),
        "period_end": str(row.get("end") or "")[:10] or None,
        "form": row.get("form"),
        "filed": str(row.get("filed") or "")[:10] or None,
    }


def reverse_dcf_implied_growth(
    free_cash_flow: float | None,
    shares_diluted: float | None,
    price: float | None,
) -> dict[str, Any]:
    """10-year FCF growth implied by the market cap (bisection, monotonic PV).

    FCF grows at ``g`` for ``REVERSE_DCF_YEARS`` years, then Gordon terminal
    growth applies; discounted at ``REVERSE_DCF_WACC``. Assumptions are
    returned with the result so the number is never quoted bare.
    """
    result: dict[str, Any] = {
        "available": False,
        "implied_growth_10y": None,
        "wacc": REVERSE_DCF_WACC,
        "terminal_growth": REVERSE_DCF_TERMINAL_GROWTH,
        "years": REVERSE_DCF_YEARS,
        "market_cap": None,
        "reason": None,
    }
    if free_cash_flow is None or free_cash_flow <= 0:
        result["reason"] = "free cash flow is not positive"
        return result
    if not shares_diluted or shares_diluted <= 0:
        result["reason"] = "diluted shares outstanding unavailable in SEC bronze"
        return result
    if not price or price <= 0:
        result["reason"] = "market price unavailable"
        return result
    market_cap = float(price) * float(shares_diluted)
    result["market_cap"] = market_cap
    wacc = REVERSE_DCF_WACC
    terminal = REVERSE_DCF_TERMINAL_GROWTH
    years = REVERSE_DCF_YEARS

    def present_value(growth: float) -> float:
        pv = 0.0
        for year in range(1, years + 1):
            pv += free_cash_flow * (1.0 + growth) ** year / (1.0 + wacc) ** year
        terminal_value = (
            free_cash_flow
            * (1.0 + growth) ** years
            * (1.0 + terminal)
            / (wacc - terminal)
        )
        return pv + terminal_value / (1.0 + wacc) ** years

    lo, hi = -0.90, 2.00
    if present_value(lo) > market_cap:
        result["reason"] = "implied 10y growth below -90% floor"
        return result
    if present_value(hi) < market_cap:
        result["reason"] = "implied 10y growth above +200% ceiling"
        return result
    for _ in range(200):
        mid = (lo + hi) / 2.0
        if present_value(mid) < market_cap:
            lo = mid
        else:
            hi = mid
    result["available"] = True
    result["implied_growth_10y"] = (lo + hi) / 2.0
    return result


def statement_for(
    symbol: str,
    asset_class: str | None,
    facts_by_cik: dict[str, Any],
    market_price: float | None,
) -> dict[str, Any]:
    """Deterministic statement metrics for one holding (or an explicit N/A)."""
    empty: dict[str, Any] = {
        "symbol": symbol,
        "cik": TICKER_TO_CIK.get(symbol),
        "status": "not_in_bronze",
        "reason": "N/A (not in SEC bronze)",
        "fiscal_end": None,
        "form": None,
        "revenue": None,
        "operating_income": None,
        "net_income": None,
        "operating_cash_flow": None,
        "capex": None,
        "operating_margin": None,
        "net_margin": None,
        "free_cash_flow": None,
        "tax_rate": None,
        "invested_capital": None,
        "roic": None,
        "shares_diluted": None,
        "reverse_dcf": reverse_dcf_implied_growth(None, None, market_price),
        "missing": [],
        "inputs": {},
    }
    if (asset_class or "").lower() == "etf" or symbol in ETF_TICKERS:
        empty.update(
            status="etf_na",
            reason="ETF — N/A",
            cik=None,
            reverse_dcf={**empty["reverse_dcf"], "reason": "ETF — N/A"},
        )
        return empty
    cik = TICKER_TO_CIK.get(symbol)
    if not cik:
        empty.update(
            status="no_cik_mapping",
            reason=f"No ticker-to-CIK mapping for {symbol}",
            reverse_dcf={
                **empty["reverse_dcf"],
                "reason": f"No ticker-to-CIK mapping for {symbol}",
            },
        )
        return empty
    facts = facts_by_cik.get(cik)
    if not facts or not facts.get("present"):
        return empty
    rows: list[dict[str, Any]] = facts["rows"]

    revenue = _pick_fact(rows, _REVENUE_CONCEPTS, unit="USD", kind="duration")
    operating = _pick_fact(rows, ["OperatingIncomeLoss"], unit="USD", kind="duration")
    net_income = _pick_fact(rows, ["NetIncomeLoss"], unit="USD", kind="duration")
    ocf = _pick_fact(
        rows, ["NetCashProvidedByUsedInOperatingActivities"], unit="USD", kind="duration"
    )
    capex = _pick_fact(rows, _CAPEX_CONCEPTS, unit="USD", kind="duration")
    tax = _pick_fact(rows, ["IncomeTaxExpenseBenefit"], unit="USD", kind="duration")
    pretax = _pick_fact(rows, _PRETAX_CONCEPTS, unit="USD", kind="duration")
    shares = _pick_fact(rows, [_SHARES_CONCEPT], unit="shares", kind="instant")

    missing: list[str] = []
    anchor = revenue or operating or net_income
    fiscal_end = str(anchor.get("end"))[:10] if anchor else None

    def aligned(row: dict[str, Any] | None, label: str) -> dict[str, Any] | None:
        if row is None:
            missing.append(label)
            return None
        if fiscal_end and str(row.get("end"))[:10] != fiscal_end:
            missing.append(f"{label} (period mismatch)")
            return None
        return row

    revenue = aligned(revenue, "revenue")
    operating = aligned(operating, "operating income")
    net_income = aligned(net_income, "net income")
    ocf = aligned(ocf, "operating cash flow")
    capex = aligned(capex, "capex")
    tax = aligned(tax, "income tax")
    pretax = aligned(pretax, "pretax income")

    revenue_v = _fact_value(revenue)
    operating_v = _fact_value(operating)
    net_v = _fact_value(net_income)
    ocf_v = _fact_value(ocf)
    capex_v = _fact_value(capex)
    shares_v = _fact_value(shares)

    assets = _pick_fact(
        rows, ["Assets"], unit="USD", kind="instant", target_end=fiscal_end
    )
    liabilities = _pick_fact(
        rows, ["LiabilitiesCurrent"], unit="USD", kind="instant", target_end=fiscal_end
    )
    invested_capital = None
    if assets is not None and liabilities is not None:
        invested_capital = _fact_value(assets) - _fact_value(liabilities)
    else:
        missing.append("invested capital (Assets − current liabilities)")

    tax_rate = None
    pretax_v = _fact_value(pretax)
    tax_v = _fact_value(tax)
    if tax_v is not None and pretax_v is not None and pretax_v > 0:
        tax_rate = max(0.0, min(_MAX_EFFECTIVE_TAX_RATE, tax_v / pretax_v))

    operating_margin = None
    if revenue_v and revenue_v != 0 and operating_v is not None:
        operating_margin = operating_v / revenue_v
    net_margin = None
    if revenue_v and revenue_v != 0 and net_v is not None:
        net_margin = net_v / revenue_v
    free_cash_flow = None
    if ocf_v is not None and capex_v is not None:
        free_cash_flow = ocf_v - capex_v

    roic = None
    if (
        operating_v is not None
        and tax_rate is not None
        and invested_capital is not None
        and invested_capital > 0
    ):
        roic = operating_v * (1.0 - tax_rate) / invested_capital
    elif "roic" not in " ".join(missing):
        if tax_rate is None:
            missing.append("effective tax rate (for ROIC)")
        elif invested_capital is None or invested_capital <= 0:
            missing.append("positive invested capital (for ROIC)")

    empty.update(
        status="ok" if revenue is not None else "missing_concepts",
        reason=None if revenue is not None else "SEC bronze rows present but no usable annual revenue",
        form=(anchor or {}).get("form"),
        fiscal_end=fiscal_end,
        revenue=revenue_v,
        operating_income=operating_v,
        net_income=net_v,
        operating_cash_flow=ocf_v,
        capex=capex_v,
        operating_margin=operating_margin,
        net_margin=net_margin,
        free_cash_flow=free_cash_flow,
        tax_rate=tax_rate,
        invested_capital=invested_capital,
        roic=roic,
        shares_diluted=shares_v,
        reverse_dcf=reverse_dcf_implied_growth(
            free_cash_flow, shares_v, market_price
        ),
        missing=missing,
        inputs={
            "revenue": _fact_input(revenue),
            "operating_income": _fact_input(operating),
            "net_income": _fact_input(net_income),
            "operating_cash_flow": _fact_input(ocf),
            "capex": _fact_input(capex),
            "assets": _fact_input(assets),
            "liabilities_current": _fact_input(liabilities),
            "shares_diluted": _fact_input(shares),
        },
    )
    return empty


def fundamentals_sources(
    settings: Settings, statements: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Where statement data comes from, and whether it does today.

    Degradation is explicit, never silent: the SEC bronze is wired through
    the ticker-to-CIK mapping in this module; tickers with no bronze rows
    are named in ``sec_bronze.not_in_bronze_tickers`` instead of pretending
    the metrics were computed.
    """
    databank_dir = Path(settings.databank_dir)
    statements = statements or {}
    lake_files = _count_parquet(databank_dir / "silver" / "fundamentals")
    bronze_files = _count_parquet(_sec_facts_dir(databank_dir))
    covered = sorted(
        symbol for symbol, st in statements.items() if st.get("status") == "ok"
    )
    not_in_bronze = sorted(
        symbol
        for symbol, st in statements.items()
        if st.get("status") in {"not_in_bronze", "missing_concepts"}
    )
    etf_na = sorted(
        symbol for symbol, st in statements.items() if st.get("status") == "etf_na"
    )
    if lake_files or covered:
        databank_reason = None
    elif bronze_files:
        databank_reason = (
            f"Bronze SEC facts present ({bronze_files} parquet file(s)) but none "
            "of the held tickers has usable annual facts in SEC bronze."
        )
    else:
        databank_reason = "No fundamentals parquet in the lake yet."
    sec_reason = None
    sec_detail = None
    if covered:
        sec_detail = (
            f"{len(covered)} held ticker(s) covered via ticker-to-CIK: "
            + ", ".join(covered)
        )
    else:
        sec_reason = databank_reason or "No SEC bronze coverage for held tickers."
        sec_detail = sec_reason
    return {
        "databank_fundamentals": {
            "available": lake_files > 0 or bool(covered),
            "path": str(databank_dir / "silver" / "fundamentals"),
            "parquet_files": lake_files,
            "bronze_sec_facts_files": bronze_files,
            "detail": sec_detail if covered else None,
            "reason": databank_reason,
        },
        "sec_bronze": {
            "available": bool(covered),
            "path": str(_sec_facts_dir(databank_dir)),
            "parquet_files": bronze_files,
            "covered_tickers": covered,
            "not_in_bronze_tickers": not_in_bronze,
            "etf_na_tickers": etf_na,
            "detail": sec_detail,
            "reason": sec_reason,
        },
        "ibkr_fundamentals": {
            "available": False,
            "reason": "IBKR fundamental-data endpoints are not wired in ibkr.py.",
        },
        "statement_metrics": {
            "available": bool(covered),
            "fields": list(STATEMENT_FIELDS),
            "disabled_fields": [] if covered else list(DISABLED_STATEMENT_FIELDS),
            "assumptions": {
                "period": "latest annual (FY) filing in SEC bronze; duration "
                "facts must share the revenue fiscal period",
                "roic": "NOPAT = operating income x (1 - effective tax rate); "
                "effective tax = income tax / pretax income clamped to "
                "0-35%; invested capital = Assets - Liabilities (current) "
                "at the same fiscal year-end",
                "free_cash_flow": "operating cash flow - capex "
                "(PaymentsToAcquirePropertyPlantAndEquipment, falling back "
                "to PaymentsToAcquireProductiveAssets)",
                "reverse_dcf": "10-year implied FCF growth solving market "
                "cap (price x diluted shares); WACC 9%, terminal growth 3%",
            },
            "reason": None
            if covered
            else "ROIC / margins / FCF / reverse-DCF need SEC bronze facts for a "
            "held ticker; these fields stay disabled (no score is invented) "
            "until one is covered.",
        },
    }


def _unrealized_return(position: dict[str, Any]) -> float | None:
    cost = position.get("avg_cost")
    price = position.get("market_price")
    if not cost or not price:
        return None
    if (position.get("quantity") or 0.0) < 0:
        # Return on committed capital for a short: (cost - price) / cost.
        return (cost - price) / cost
    return price / cost - 1.0


def build_fundamentals(conn: sqlite3.Connection, settings: Settings) -> dict[str, Any]:
    account = get_account(conn)
    if account is None:
        return {"has_data": False, "message": "No data yet. Press Sync to connect to IB Gateway."}

    account_id = account["account_id"]
    snapshot = latest_snapshot(conn, account_id)
    positions = [
        p for p in latest_positions(conn, account_id) if p["asset_class"] in INVESTED_CLASSES
    ]
    futures = [
        p for p in latest_positions(conn, account_id) if p["asset_class"] == "future"
    ]
    currency = (snapshot["currency"] if snapshot else account["currency"]) or "USD"
    invested = sum(abs(p["market_value"] or 0.0) for p in positions)
    netliq = float(snapshot["net_liquidation"]) if snapshot and snapshot["net_liquidation"] else None

    meta: dict[str, dict[str, Any]] = {}
    symbols = [p["symbol"] for p in positions if p["symbol"]]
    if symbols:
        placeholders = ",".join("?" for _ in symbols)
        for row in conn.execute(
            f"SELECT symbol, name, sector, subsector FROM instrument_meta WHERE symbol IN ({placeholders})",
            symbols,
        ):
            meta[row["symbol"]] = {
                "name": row["name"],
                "sector": row["sector"],
                "subsector": row["subsector"],
            }

    dividends = _dividends_by_symbol(conn, account_id)

    facts_by_cik, _bronze_info = load_sec_facts(Path(settings.databank_dir), symbols)
    statements: dict[str, Any] = {}

    holdings = []
    for p in positions:
        value = p["market_value"] or 0.0
        cost_basis = (
            abs(p["quantity"] * p["avg_cost"] * (p.get("multiplier") or 1.0))
            if p.get("quantity") is not None and p.get("avg_cost")
            else None
        )
        statement = statement_for(
            p["symbol"], p["asset_class"], facts_by_cik, p["market_price"]
        )
        statements[p["symbol"]] = statement
        holdings.append(
            {
                "symbol": p["symbol"],
                "name": p["name"] or meta.get(p["symbol"], {}).get("name"),
                "sector": meta.get(p["symbol"], {}).get("sector"),
                "subsector": meta.get(p["symbol"], {}).get("subsector"),
                "asset_class": p["asset_class"],
                "currency": p["currency"] or currency,
                "quantity": p["quantity"],
                "avg_cost": p["avg_cost"],
                "market_price": p["market_price"],
                "market_value": value,
                "cost_basis": cost_basis,
                "unrealized_pnl": p["unrealized_pnl"],
                "realized_pnl": p["realized_pnl"],
                "unrealized_return": _unrealized_return(p),
                "weight": (abs(value) / invested) if invested else None,
                "dividends_received": dividends.get(p["symbol"], 0.0),
                "cik": statement["cik"],
                "statement_status": statement["status"],
                "statement_reason": statement["reason"],
                "roic": statement["roic"],
                "operating_margin": statement["operating_margin"],
                "net_margin": statement["net_margin"],
                "free_cash_flow": statement["free_cash_flow"],
                "reverse_dcf_implied_growth": statement["reverse_dcf"].get(
                    "implied_growth_10y"
                ),
                "statement": statement,
            }
        )
    holdings.sort(key=lambda row: abs(row["market_value"] or 0.0), reverse=True)
    for row in holdings:
        row["pnl_contribution"] = (
            (row["unrealized_pnl"] or 0.0) / netliq
            if netliq and row["unrealized_pnl"] is not None
            else None
        )

    weights = {row["symbol"]: row["weight"] for row in holdings if row["weight"] is not None}
    total_cost = sum(row["cost_basis"] or 0.0 for row in holdings)
    total_unrealized = sum(row["unrealized_pnl"] or 0.0 for row in holdings)
    total_dividends = sum(dividends.values())
    winners = [row for row in holdings if (row["unrealized_pnl"] or 0.0) > 0]
    losers = [row for row in holdings if (row["unrealized_pnl"] or 0.0) < 0]
    payers = [row["symbol"] for row in holdings if row["dividends_received"]]

    classified = [
        {**row, "sector": row["sector"]} for row in holdings
    ]
    sector_rows = aggregate_exposure(classified, "sector")
    sector_known = sum(1 for row in holdings if row["sector"])

    warnings = []
    if holdings and not sector_known:
        warnings.append(
            "No sector metadata in instrument_meta: sector views stay Unclassified."
        )
    sources = fundamentals_sources(settings, statements)
    if not sources["sec_bronze"]["available"]:
        warnings.append(
            "No fundamentals source: quality, valuation and reverse-DCF sections are "
            "empty until DATABANK SEC bronze covers a held ticker."
        )
    elif _bronze_info.get("error"):
        warnings.append(f"SEC bronze read warning: {_bronze_info['error']}")

    return {
        "has_data": True,
        "account_id": account_id,
        "as_of": str(snapshot["as_of"])[:10] if snapshot else None,
        "currency": currency,
        "net_liquidation": netliq,
        "invested_value": invested,
        "futures_notional": sum(abs(p["market_value"] or 0.0) for p in futures),
        "holdings": holdings,
        "summary": {
            "positions": len(holdings),
            "cost_basis": total_cost or None,
            "unrealized_pnl": total_unrealized,
            "unrealized_return_on_cost": (total_unrealized / total_cost)
            if total_cost
            else None,
            "winners": len(winners),
            "losers": len(losers),
            "dividends_received": total_dividends,
            "yield_on_cost": (total_dividends / total_cost) if total_cost else None,
            "dividend_payers": payers,
        },
        "exposures": {"sector": sector_rows},
        "concentration": concentration(weights),
        "sources": sources,
        "statement_metrics": {
            **sources["statement_metrics"],
            "per_holding": (
                "computed" if sources["sec_bronze"]["available"] else "disabled"
            ),
        },
        "coverage": {
            "sector_known": sector_known,
            "meta_known": sum(1 for row in holdings if row.get("name")),
            "positions": len(holdings),
            "fundamentals_covered": sources["sec_bronze"]["covered_tickers"],
            "fundamentals_not_in_bronze": sources["sec_bronze"][
                "not_in_bronze_tickers"
            ],
            "etf_na": sources["sec_bronze"]["etf_na_tickers"],
            "warnings": warnings,
        },
    }
