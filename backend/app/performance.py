"""Phase 1 performance: TWR, MWR (XIRR), periodic returns, benchmark.

Kept intentionally small and transparent. This is the *tracking* layer, not the
risk/optimisation engine. Read the formulas in PLAN.md and rebuild/extend them
yourself in ``research/`` as a learning exercise.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from .benchmarks import get_benchmark_series
from .config import Settings
from .queries import get_account


# --------------------------------------------------------------------------- #
# Small date / series helpers
# --------------------------------------------------------------------------- #
def _subtract_months(d: date, months: int) -> date:
    month_index = d.month - 1 - months
    year = d.year + month_index // 12
    month = month_index % 12 + 1
    day = min(d.day, 28)
    return date(year, month, day)


def _period_cutoff(period: str, last_date: str) -> str | None:
    period = (period or "ALL").upper()
    if period in {"ALL", "MAX", ""}:
        return None
    try:
        d = date.fromisoformat(last_date)
    except ValueError:
        return None
    if period == "YTD":
        return date(d.year, 1, 1).isoformat()
    if period.endswith("M"):
        return _subtract_months(d, int(period[:-1])).isoformat()
    if period.endswith("Y"):
        return _subtract_months(d, int(period[:-1]) * 12).isoformat()
    return None


def _snapshot_series(conn: sqlite3.Connection, account_id: str, cutoff: str | None):
    rows = conn.execute(
        """SELECT as_of, net_liquidation FROM account_snapshots
           WHERE account_id=? AND net_liquidation IS NOT NULL
           ORDER BY as_of""",
        (account_id,),
    ).fetchall()
    series = [
        (r["as_of"], float(r["net_liquidation"]))
        for r in rows
        if r["net_liquidation"] is not None
    ]
    if cutoff:
        series = [p for p in series if p[0] >= cutoff]
    return series


def _flows(conn: sqlite3.Connection, account_id: str):
    rows = conn.execute(
        """SELECT flow_date, kind, amount FROM cash_flows
           WHERE account_id=? AND kind IN ('deposit','withdrawal')
           ORDER BY flow_date""",
        (account_id,),
    ).fetchall()
    return [
        {"date": r["flow_date"], "kind": r["kind"], "amount": float(r["amount"] or 0.0)}
        for r in rows
    ]


def _net_flow_between(flows, start_exclusive: str, end_inclusive: str) -> float:
    total = 0.0
    for f in flows:
        if start_exclusive < f["date"] <= end_inclusive:
            total += f["amount"] if f["kind"] == "deposit" else -f["amount"]
    return total


def _twr_index(series, flows):
    """Return [(date, index)] with index starting at 1.0."""
    if not series:
        return []
    index = [(series[0][0], 1.0)]
    running = 1.0
    for i in range(1, len(series)):
        prev_date, prev_value = series[i - 1]
        cur_date, cur_value = series[i]
        if prev_value and prev_value > 0:
            net_flow = _net_flow_between(flows, prev_date, cur_date)
            daily_return = (cur_value - net_flow) / prev_value - 1.0
            running *= 1.0 + daily_return
        index.append((cur_date, running))
    return index


def _periodic(index, key_len: int):
    if not index:
        return []
    buckets: dict[str, float] = {}
    for d, value in index:
        buckets[d[:key_len]] = value
    periods = sorted(buckets)
    out = []
    previous = 1.0
    for p in periods:
        value = buckets[p]
        out.append({"period": p, "return": value / previous - 1.0 if previous else None})
        previous = value
    return out


def _xirr(cashflows: list[tuple[date, float]]) -> float | None:
    """Money-weighted return via bisection on NPV=0. Returns None if unsolvable."""
    if len(cashflows) < 2:
        return None
    if not any(amount < 0 for _, amount in cashflows) or not any(
        amount > 0 for _, amount in cashflows
    ):
        return None
    t0 = min(d for d, _ in cashflows)

    def npv(rate: float) -> float:
        base = 1.0 + rate
        total = 0.0
        for d, amount in cashflows:
            years = (d - t0).days / 365.0
            total += amount / (base**years)
        return total

    lo, hi = -0.9999, 1.0
    f_lo, f_hi = npv(lo), npv(hi)
    guard = 0
    while f_lo * f_hi > 0 and guard < 30:
        hi *= 2.0
        f_hi = npv(hi)
        guard += 1
    if f_lo * f_hi > 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2.0
        f_mid = npv(mid)
        if abs(f_mid) < 1e-10 or (hi - lo) < 1e-10:
            return mid
        if f_lo * f_mid <= 0:
            hi, f_hi = mid, f_mid
        else:
            lo, f_lo = mid, f_mid
    return (lo + hi) / 2.0


def _mwr(series, flows) -> float | None:
    if len(series) < 2:
        return None
    start_date, start_value = series[0]
    end_date, end_value = series[-1]
    cashflows = [(date.fromisoformat(start_date), -start_value)]
    for f in flows:
        if start_date < f["date"] <= end_date:
            signed = -f["amount"] if f["kind"] == "deposit" else f["amount"]
            cashflows.append((date.fromisoformat(f["date"]), signed))
    cashflows.append((date.fromisoformat(end_date), end_value))
    return _xirr(cashflows)


# --------------------------------------------------------------------------- #
# Public entry point
# --------------------------------------------------------------------------- #
def build_performance(
    conn: sqlite3.Connection,
    settings: Settings,
    benchmark: str,
    period: str = "ALL",
) -> dict[str, Any]:
    account = get_account(conn)
    if account is None:
        return {
            "has_data": False,
            "period": period,
            "benchmark": benchmark,
            "series": [],
            "benchmark_series": [],
            "metrics": {},
            "monthly_returns": [],
            "annual_returns": [],
            "flows": [],
            "notes": ["No data yet. Press Sync to connect to IB Gateway."],
        }

    account_id = account["account_id"]
    notes: list[str] = []
    warning: str | None = None

    all_series = _snapshot_series(conn, account_id, None)
    if not all_series:
        return {
            "has_data": False,
            "period": period,
            "benchmark": benchmark,
            "series": [],
            "benchmark_series": [],
            "metrics": {},
            "monthly_returns": [],
            "annual_returns": [],
            "flows": [],
            "notes": ["No snapshots yet. Press Sync to create the first one."],
        }

    last_date = all_series[-1][0]
    cutoff = _period_cutoff(period, last_date)
    series = [p for p in all_series if (not cutoff or p[0] >= cutoff)]
    flows = _flows(conn, account_id)

    index = _twr_index(series, flows)
    twr = (index[-1][1] - 1.0) if len(index) >= 2 else None
    mwr = _mwr(series, flows)

    start_date, start_value = series[0]
    end_date, end_value = series[-1]
    simple_return = (end_value / start_value - 1.0) if start_value else None

    total_contributed = None
    if flows:
        total_contributed = sum(
            f["amount"] if f["kind"] == "deposit" else -f["amount"] for f in flows
        )
    else:
        notes.append(
            "No deposits/withdrawals imported: TWR collapses to simple change and "
            "MWR is unavailable. Import an IBKR Activity Statement for accurate flows."
        )

    if len(series) < 2:
        notes.append(
            "Only one snapshot so far. Returns build as you sync daily or import "
            "a statement that includes NAV history."
        )

    # Benchmark over the same window.
    bench = get_benchmark_series(conn, settings.databank_dir, benchmark, start_date, end_date)
    warning = bench.get("warning")
    bench_series_out: list[dict[str, Any]] = []
    benchmark_return = None
    if len(bench["series"]) >= 2:
        base = bench["series"][0]["close"]
        for point in bench["series"]:
            bench_series_out.append(
                {
                    "date": point["date"],
                    "value": point["close"],
                    "index": (point["close"] / base * 100.0) if base else None,
                }
            )
        benchmark_return = bench["series"][-1]["close"] / base - 1.0

    portfolio_series = [
        {
            "date": d,
            "value": value,
            "index": idx * 100.0,
        }
        for (d, value), (_, idx) in zip(series, index)
    ]

    metrics = {
        "twr": twr,
        "mwr": mwr,
        "simple_return": simple_return,
        "start_value": start_value,
        "end_value": end_value,
        "benchmark_return": benchmark_return,
        "excess_return": (twr - benchmark_return)
        if (twr is not None and benchmark_return is not None)
        else None,
        "capital_contributed": total_contributed,
        "snapshots": len(series),
        "benchmark_source": bench.get("source"),
    }

    flows_out = [f for f in flows if start_date < f["date"] <= end_date]

    return {
        "has_data": True,
        "account_id": account_id,
        "currency": account["currency"],
        "period": (period or "ALL").upper(),
        "benchmark": bench["symbol"],
        "start": start_date,
        "end": end_date,
        "series": portfolio_series,
        "benchmark_series": bench_series_out,
        "metrics": metrics,
        "monthly_returns": _periodic(index, 7),
        "annual_returns": _periodic(index, 4),
        "flows": flows_out,
        "notes": notes,
        "warning": warning,
    }
