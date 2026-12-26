"""Phase 4 compounder research on the book of record.

The statement-based metrics (ROIC, margins, FCF, reverse DCF) need a
fundamentals source. This pipeline reports that source as unavailable until one
is wired (DATABANK SEC statements or IBKR fundamental data), and computes what
the book itself can honestly provide:

- per-holding cost basis, unrealised return, weight and P&L contribution,
- sector / asset-class exposure and concentration,
- dividends received by symbol and yield on cost,
- explicit coverage diagnostics for every missing input.

Nothing here fabricates a quality score from thin air.
"""

from __future__ import annotations

import sqlite3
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


def fundamentals_sources(settings: Settings) -> dict[str, Any]:
    """Where statement data could come from, and whether it does today.

    Degradation is explicit, never silent: silver fundamentals parquet is
    the only wired-ready source. Bronze SEC facts may exist in the lake
    without a ticker mapping, in which case the reason says so instead of
    pretending the metrics were computed.
    """
    lake_files = _count_parquet(settings.databank_dir / "silver" / "fundamentals")
    bronze_files = _count_parquet(
        settings.databank_dir / "bronze" / "fundamentals" / "sec" / "sec_facts"
    )
    if lake_files:
        databank_reason = None
    elif bronze_files:
        databank_reason = (
            f"Bronze SEC facts present ({bronze_files} parquet file(s)) but no "
            "silver fundamentals parquet and no ticker-to-CIK mapping is wired."
        )
    else:
        databank_reason = "No fundamentals parquet in the lake yet."
    return {
        "databank_fundamentals": {
            "available": lake_files > 0,
            "path": str(settings.databank_dir / "silver" / "fundamentals"),
            "parquet_files": lake_files,
            "bronze_sec_facts_files": bronze_files,
            "reason": databank_reason,
        },
        "ibkr_fundamentals": {
            "available": False,
            "reason": "IBKR fundamental-data endpoints are not wired in ibkr.py.",
        },
        "statement_metrics": {
            "available": False,
            "disabled_fields": list(DISABLED_STATEMENT_FIELDS),
            "reason": "ROIC / margins / FCF / reverse-DCF need one of the sources above; "
            "these fields stay disabled (no score is invented) until one is wired.",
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

    holdings = []
    for p in positions:
        value = p["market_value"] or 0.0
        cost_basis = (
            abs(p["quantity"] * p["avg_cost"] * (p.get("multiplier") or 1.0))
            if p.get("quantity") is not None and p.get("avg_cost")
            else None
        )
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
    sources = fundamentals_sources(settings)
    if not sources["databank_fundamentals"]["available"]:
        warnings.append(
            "No fundamentals source: quality, valuation and reverse-DCF sections are "
            "empty until DATABANK SEC data or IBKR fundamentals are wired."
        )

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
            "per_holding": "disabled",
        },
        "coverage": {
            "sector_known": sector_known,
            "meta_known": sum(1 for row in holdings if row.get("name")),
            "positions": len(holdings),
            "warnings": warnings,
        },
    }
