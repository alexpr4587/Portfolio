"""Phase 3 risk: tails, drawdowns, beta and risk contribution on the book.

Graduated from ``research/notebooks/Phases/03_risk_lab.ipynb``. The heavy
estimation machinery (GARCH-t FHS, POT/EVT, copulas) stays in the notebook; its
exported metrics are served read-only by ``research.py``. What lives here is the
transparent core: return moments, EWMA vol, drawdown episodes, historical and
normal VaR/ES, a Cornish-Fisher check, benchmark beta and component risk.

Every measure is computed only when its data requirement is met; otherwise the
payload carries an explicit reason instead of a guessed number.
"""

from __future__ import annotations

import math
import sqlite3
import statistics
from datetime import date, timedelta
from typing import Any

from .analytics import (
    INVESTED_CLASSES,
    MIN_OBS,
    benchmark_return_on_dates,
    live_return_matrix,
    price_histories,
    sync_missing_prices,
)
from .benchmarks import get_benchmark_series
from .config import Settings
from .performance import book_index
from .queries import get_account, latest_positions, snapshot_diagnostics

TRADING_DAYS = 252
EWMA_LAMBDA = 0.94
MIN_RETURNS = 30
CONFIDENCES = (0.95, 0.99)

STRESS_WINDOWS = (
    ("Global financial crisis", "2008-09-15", "2009-03-09"),
    ("COVID crash", "2020-02-19", "2020-03-23"),
    ("2022 rate/equity shock", "2022-01-03", "2022-10-14"),
    ("Taper tantrum", "2013-05-22", "2013-06-24"),
    ("EM/China devaluation", "2015-08-10", "2015-08-26"),
)

NORMAL = statistics.NormalDist()


# --------------------------------------------------------------------------- #
# Pure statistics helpers (unit tested)
# --------------------------------------------------------------------------- #
def mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def observation_frequency(n_returns: int, elapsed_years: float | None) -> float | None:
    """Observation frequency implied by the actual snapshot spacing."""
    if not elapsed_years or elapsed_years <= 0 or n_returns <= 0:
        return None
    return n_returns / elapsed_years


def annualize_return(growth: float, elapsed_years: float | None) -> float | None:
    """Geometric annualisation over elapsed calendar time."""
    if not elapsed_years or elapsed_years <= 0 or growth <= 0:
        return None
    return growth ** (1.0 / elapsed_years) - 1.0


def annualize_volatility(
    stdev_period: float | None, frequency: float | None
) -> float | None:
    if stdev_period is None or not frequency:
        return None
    return stdev_period * math.sqrt(frequency)


def stdev(values: list[float]) -> float | None:
    return statistics.stdev(values) if len(values) >= 2 else None


def skewness(values: list[float]) -> float | None:
    n = len(values)
    if n < 3:
        return None
    m = sum(values) / n
    sd = math.sqrt(sum((v - m) ** 2 for v in values) / n)
    if sd == 0:
        return None
    return sum((v - m) ** 3 for v in values) / (n * sd**3)


def excess_kurtosis(values: list[float]) -> float | None:
    n = len(values)
    if n < 4:
        return None
    m = sum(values) / n
    sd = math.sqrt(sum((v - m) ** 2 for v in values) / n)
    if sd == 0:
        return None
    return sum((v - m) ** 4 for v in values) / (n * sd**4) - 3.0


def quantile(sorted_values: list[float], q: float) -> float | None:
    """Linear-interpolation quantile of an already sorted list."""
    if not sorted_values:
        return None
    if len(sorted_values) == 1:
        return sorted_values[0]
    position = q * (len(sorted_values) - 1)
    lo = math.floor(position)
    hi = math.ceil(position)
    if lo == hi:
        return sorted_values[lo]
    frac = position - lo
    return sorted_values[lo] * (1 - frac) + sorted_values[hi] * frac


def historical_var_es(returns: list[float], confidence: float) -> tuple[float | None, float | None]:
    """Positive-loss VaR and ES from the empirical distribution."""
    if len(returns) < MIN_OBS:
        return None, None
    ordered = sorted(returns)
    cut = quantile(ordered, 1.0 - confidence)
    if cut is None:
        return None, None
    tail = [r for r in ordered if r <= cut]
    es = -sum(tail) / len(tail) if tail else None
    return -cut, es


def normal_var_es(returns: list[float], confidence: float) -> tuple[float | None, float | None]:
    if len(returns) < MIN_OBS:
        return None, None
    m = sum(returns) / len(returns)
    sd = statistics.stdev(returns)
    z = NORMAL.inv_cdf(1.0 - confidence)
    var = -(m + z * sd)
    es = -(m - sd * NORMAL.pdf(z) / (1.0 - confidence))
    return var, es


def cornish_fisher_z(skew: float, ex_kurt: float, confidence: float) -> float:
    """Cornish-Fisher expansion of the normal quantile."""
    z = NORMAL.inv_cdf(1.0 - confidence)
    return (
        z
        + (z**2 - 1) * skew / 6.0
        + (z**3 - 3 * z) * ex_kurt / 24.0
        - (2 * z**3 - 5 * z) * skew**2 / 36.0
    )


def cornish_fisher_var(returns: list[float], confidence: float) -> dict[str, Any]:
    result: dict[str, Any] = {
        "var": None,
        "z": None,
        "z_cf": None,
        "skew": skewness(returns),
        "excess_kurtosis": excess_kurtosis(returns),
        "valid": False,
        "reason": None,
    }
    if len(returns) < MIN_RETURNS:
        result["reason"] = f"needs {MIN_RETURNS} returns"
        return result
    m = sum(returns) / len(returns)
    sd = statistics.stdev(returns)
    z = NORMAL.inv_cdf(1.0 - confidence)
    skew = result["skew"]
    ex_kurt = result["excess_kurtosis"]
    if sd <= 0 or skew is None or ex_kurt is None:
        # Degenerate (constant) or too-short series: never feed None into the
        # Cornish-Fisher expansion. Fall back to the normal quantile.
        result.update({"z": z, "z_cf": z, "var": -(m + z * sd)})
        result["valid"] = sd > 0
        result["reason"] = (
            "zero return variance"
            if sd <= 0
            else "skew/kurtosis unavailable; normal quantile used"
        )
        return result
    z_cf = cornish_fisher_z(skew, ex_kurt, confidence)
    result.update({"z": z, "z_cf": z_cf})
    if abs(z_cf) > 4.0:
        result["reason"] = f"|z_CF|={abs(z_cf):.3f} exceeds 4.0"
        return result
    result["var"] = -(m + z_cf * sd)
    result["valid"] = True
    return result


def ewma_volatility(returns: list[float], lam: float = EWMA_LAMBDA) -> float | None:
    """Latest EWMA daily volatility estimate."""
    if len(returns) < 2:
        return None
    variance = statistics.variance(returns[: min(20, len(returns))])
    for r in returns:
        variance = lam * variance + (1.0 - lam) * r * r
    return math.sqrt(max(variance, 0.0))


def drawdown_episodes(index: list[tuple[str, float]]) -> list[dict[str, Any]]:
    """Peak→trough→recovery episodes from an index series."""
    if len(index) < 2:
        return []
    episodes: list[dict[str, Any]] = []
    peak_date, peak_value = index[0]
    trough_date, trough_value = peak_date, peak_value
    in_drawdown = False
    for day, value in index[1:]:
        if value >= peak_value:
            if in_drawdown:
                episodes.append(_episode(peak_date, peak_value, trough_date, trough_value, day))
            peak_date, peak_value = day, value
            trough_date, trough_value = day, value
            in_drawdown = False
        else:
            in_drawdown = True
            if value < trough_value:
                trough_date, trough_value = day, value
    if in_drawdown:
        episodes.append(_episode(peak_date, peak_value, trough_date, trough_value, None))
    return episodes


def _episode(peak_date, peak_value, trough_date, trough_value, recovery_date):
    from datetime import date

    def days(a: str, b: str | None) -> int | None:
        if not b:
            return None
        try:
            return (date.fromisoformat(b) - date.fromisoformat(a)).days
        except ValueError:
            return None

    return {
        "peak": peak_date,
        "trough": trough_date,
        "recovery": recovery_date,
        "depth": trough_value / peak_value - 1.0 if peak_value else None,
        "peak_to_trough_days": days(peak_date, trough_date),
        "trough_to_recovery_days": days(trough_date, recovery_date),
    }


def beta_alpha(
    portfolio: dict[str, float],
    benchmark: dict[str, float],
    periods_per_year: float = TRADING_DAYS,
) -> dict[str, Any]:
    """Market beta, R² and annualised alpha on common dates."""
    common = sorted(set(portfolio) & set(benchmark))
    result: dict[str, Any] = {
        "available": False,
        "beta": None,
        "r2": None,
        "alpha_annual": None,
        "n_obs": len(common),
        "reason": None,
    }
    if len(common) < MIN_OBS:
        result["reason"] = f"needs {MIN_OBS} overlapping days, has {len(common)}"
        return result
    xs = [benchmark[d] for d in common]
    ys = [portfolio[d] for d in common]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    var_x = sum((x - mx) ** 2 for x in xs) / (len(xs) - 1)
    cov = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (len(xs) - 1)
    var_y = sum((y - my) ** 2 for y in ys) / (len(ys) - 1)
    if var_x <= 0:
        result["reason"] = "benchmark returns are constant"
        return result
    beta = cov / var_x
    corr = cov / math.sqrt(var_x * var_y) if var_y > 0 else None
    result.update(
        {
            "available": True,
            "beta": beta,
            "r2": corr * corr if corr is not None else None,
            "alpha_annual": (my - beta * mx) * periods_per_year,
        }
    )
    return result


def portfolio_shock(beta: float | None, benchmark_return: float) -> float | None:
    """First-order stress estimate: beta × benchmark move."""
    if beta is None:
        return None
    return beta * benchmark_return


# --------------------------------------------------------------------------- #
# Public entry point
# --------------------------------------------------------------------------- #
def build_risk(
    conn: sqlite3.Connection,
    settings: Settings,
    benchmark: str | None = None,
    period: str = "ALL",
    allow_network: bool = False,
) -> dict[str, Any]:
    account = get_account(conn)
    if account is None:
        return {
            "has_data": False,
            "message": "No data yet. Press Sync to connect to IB Gateway.",
            "diagnostics": {
                **snapshot_diagnostics(conn, None),
                "nav_returns": 0,
                "min_returns": MIN_RETURNS,
            },
        }

    account_id = account["account_id"]
    benchmark = (benchmark or settings.default_benchmark).upper()
    book = book_index(conn, account_id, period)
    series, flows, index = book["series"], book["flows"], book["index"]

    warnings: list[str] = []
    if not series:
        warnings.append("No NAV snapshots for this account yet.")
    elif len(series) == 1:
        warnings.append(
            "Only one NAV snapshot: returns, VaR and beta need at least two "
            "(and ideally 30+). Sync daily or import an Activity Statement."
        )
    if series and not flows:
        warnings.append("No deposits/withdrawals imported: the TWR index collapses to NAV change.")

    index_dates = [day for day, _ in index]
    returns_by_date: dict[str, float] = {}
    for (_, prev), (day, cur) in zip(index, index[1:]):
        if prev:
            returns_by_date[day] = cur / prev - 1.0
    returns = list(returns_by_date.values())
    nav_returns = len(returns)

    # Holdings-proxy basis: with fewer than MIN_RETURNS NAV returns the book
    # itself cannot support vol/VaR/beta yet. Fall back to modelling the
    # *current* holdings from daily prices (lake/cache, yfinance backfill
    # when allowed): current weights held constant, rebalanced daily, over
    # the trailing year. Explicitly labelled — this is not the historical
    # book, and NAV-based risk takes over once 30+ snapshots exist.
    basis = "nav"
    proxy_info: dict[str, Any] | None = None
    if len(returns) < MIN_RETURNS and series:
        nav_end = series[-1][0]
        proxy_positions = [
            p
            for p in latest_positions(conn, account_id)
            if p["asset_class"] in INVESTED_CLASSES
        ]
        proxy_total = sum(abs(p["market_value"] or 0.0) for p in proxy_positions)
        proxy_weights: dict[str, float] = {}
        if proxy_total:
            for p in proxy_positions:
                value = abs(p["market_value"] or 0.0)
                proxy_weights[p["symbol"]] = (
                    proxy_weights.get(p["symbol"], 0.0) + value / proxy_total
                )
        if proxy_weights:
            try:
                proxy_start = (
                    date.fromisoformat(nav_end) - timedelta(days=365)
                ).isoformat()
            except ValueError:
                proxy_start = None
            if proxy_start and allow_network:
                sync_missing_prices(
                    conn,
                    settings.databank_dir,
                    account_id,
                    [*proxy_weights, benchmark],
                    proxy_start,
                    nav_end,
                    allow_network=True,
                )
            if proxy_start:
                proxy_matrix = live_return_matrix(
                    conn,
                    settings.databank_dir,
                    account_id,
                    list(proxy_weights),
                    proxy_start,
                    nav_end,
                )
                proxy_dates = proxy_matrix.get("dates") or []
                proxy_price_dates = proxy_matrix.get("price_dates") or []
                try:
                    date.fromisoformat(proxy_dates[0])
                    date.fromisoformat(proxy_price_dates[0])
                    iso_dates = True
                except (ValueError, IndexError):
                    iso_dates = False
                if (
                    iso_dates
                    and not proxy_matrix["reason"]
                    and len(proxy_matrix["matrix"]) >= MIN_RETURNS
                ):
                    import numpy as np

                    held = proxy_matrix["symbols"]
                    raw = np.array(
                        [proxy_weights[s] for s in held], dtype=float
                    )
                    covered = float(raw.sum())
                    if covered > 0:
                        proxy_returns = proxy_matrix["matrix"] @ (raw / covered)
                        level = 1.0
                        proxy_index: list[tuple[str, float]] = [
                            (proxy_price_dates[0], 1.0)
                        ]
                        for day, ret in zip(proxy_dates, proxy_returns):
                            level *= 1.0 + float(ret)
                            proxy_index.append((day, level))
                        index = proxy_index
                        index_dates = [day for day, _ in index]
                        returns_by_date = {
                            day: float(ret)
                            for day, ret in zip(proxy_dates, proxy_returns)
                        }
                        returns = list(returns_by_date.values())
                        basis = "holdings_proxy"
                        proxy_info = {
                            "symbols": held,
                            "weight_covered": covered,
                            "window": {
                                "start": proxy_price_dates[0],
                                "end": proxy_price_dates[-1],
                            },
                            "observations": len(returns),
                        }
                        warnings.append(
                            f"Only {len(series) - 1} NAV return(s) so far: headline "
                            "risk uses a holdings proxy (current weights held "
                            "constant over trailing-year daily prices), not the "
                            "historical book."
                        )

    levels = [value for _, value in index]
    peak = max(levels) if levels else None
    # One observation cannot measure a drawdown; do not fabricate 0.0.
    current_drawdown = (levels[-1] / peak - 1.0) if len(levels) >= 2 and peak else None
    episodes = drawdown_episodes(index)
    max_drawdown = min((e["depth"] for e in episodes if e["depth"] is not None), default=None)

    # Snapshots are not guaranteed to be daily. Annualise with elapsed calendar
    # time and an observation frequency estimated from the actual spacing.
    elapsed_years: float | None = None
    if len(index_dates) >= 2:
        elapsed_days = (
            date.fromisoformat(index_dates[-1]) - date.fromisoformat(index_dates[0])
        ).days
        if elapsed_days > 0:
            elapsed_years = elapsed_days / 365.25
    frequency = observation_frequency(len(returns), elapsed_years)
    if basis == "holdings_proxy":
        # Daily market prices by construction, whatever the NAV spacing was.
        frequency = TRADING_DAYS
    gaps = [
        (date.fromisoformat(b) - date.fromisoformat(a)).days
        for a, b in zip(index_dates, index_dates[1:])
    ]
    horizon_days = max(1, round(statistics.median(gaps))) if gaps else 1

    ann_return = None
    ann_vol = None
    sharpe = None
    if len(returns) >= 2 and elapsed_years:
        growth = levels[-1] / levels[0] if levels[0] else None
        if growth and growth > 0:
            ann_return = annualize_return(growth, elapsed_years)
        ann_vol = annualize_volatility(stdev(returns), frequency)
        if ann_vol:
            # Standard Sharpe with rf = 0: arithmetic mean excess / vol.
            # Both legs use the same period returns.
            sharpe = (mean(returns) * frequency) / ann_vol
    ewma = ewma_volatility(returns)
    skew = skewness(returns)
    ex_kurt = excess_kurtosis(returns)

    start = series[0][0] if series else None
    end = series[-1][0] if series else None

    # Benchmark-relative block, aligned to the return series intervals
    # (snapshot intervals on the NAV basis, daily intervals on the proxy).
    bench_returns: dict[str, float] = {}
    bench_window = (
        (proxy_info["window"]["start"], proxy_info["window"]["end"])
        if proxy_info
        else (start, end)
    )
    bench_prices: dict[str, float] = {}
    if bench_window[0] and bench_window[1] and index_dates:
        bench_prices = price_histories(
            conn,
            settings.databank_dir,
            account_id,
            [benchmark],
            bench_window[0],
            bench_window[1],
            allow_network=allow_network,
        ).get(benchmark, {})
        bench_returns = benchmark_return_on_dates(bench_prices, index_dates)
    if bench_returns:
        beta_block = beta_alpha(returns_by_date, bench_returns, frequency or TRADING_DAYS)
        beta_block["benchmark"] = benchmark
        beta_block["benchmark_source"] = (
            "cache/databank/yfinance" if allow_network else "cache/databank"
        )
    else:
        beta_block = beta_alpha(returns_by_date, {})
        beta_block["benchmark"] = benchmark
        beta_block["benchmark_source"] = "unavailable"
        beta_block["reason"] = "No benchmark history in the window."

    # VaR / ES table.
    var_rows: list[dict[str, Any]] = []
    for confidence in CONFIDENCES:
        h_var, h_es = historical_var_es(returns, confidence)
        n_var, n_es = normal_var_es(returns, confidence)
        cf = cornish_fisher_var(returns, confidence)
        for method, var, es, detail in (
            ("Historical", h_var, h_es, "empirical"),
            ("Parametric normal", n_var, n_es, "Gaussian"),
            ("Cornish-Fisher", cf["var"], None, cf.get("reason") or "skew/kurt adjusted"),
        ):
            var_rows.append(
                {
                    "confidence": confidence,
                    "method": method,
                    "var": var,
                    "es": es,
                    "horizon_days": horizon_days,
                    "status": "ok" if var is not None else "insufficient",
                    "detail": detail,
                }
            )

    # Component risk on the latest positions.
    positions = [
        p for p in latest_positions(conn, account_id) if p["asset_class"] in INVESTED_CLASSES
    ]
    total = sum(abs(p["market_value"] or 0.0) for p in positions)
    weights: dict[str, float] = {}
    if total:
        # Several contracts/currencies can share a symbol (positions are keyed
        # by con_id): aggregate them instead of keeping only the last row.
        for p in positions:
            value = abs(p["market_value"] or 0.0)
            weights[p["symbol"]] = weights.get(p["symbol"], 0.0) + value / total
    component: dict[str, Any] = {
        "available": False,
        "reason": None,
        "rows": [],
        "portfolio_vol_annual": None,
        "closure_error": None,
        "excluded": [],
        "included_weight": None,
    }
    if not positions:
        component["reason"] = "No invested positions."
    elif start and end:
        import numpy as np

        # Component risk models the *current* holdings, so it runs on a
        # trailing year of daily prices ending at the last snapshot — not on
        # the NAV window, which for a young book may span only days.
        comp_end = end
        try:
            comp_start = (
                date.fromisoformat(comp_end) - timedelta(days=365)
            ).isoformat()
        except ValueError:
            comp_start = start
        if allow_network:
            sync_missing_prices(
                conn,
                settings.databank_dir,
                account_id,
                list(weights),
                comp_start,
                comp_end,
                allow_network=True,
            )
        matrix_info = live_return_matrix(
            conn, settings.databank_dir, account_id, list(weights), comp_start, comp_end
        )
        symbols = matrix_info["symbols"]
        excluded = matrix_info["excluded"]
        component["excluded"] = excluded
        if matrix_info["reason"] or len(symbols) < 2:
            component["reason"] = matrix_info["reason"] or "Not enough return history."
        else:
            included = np.array([weights[s] for s in symbols], dtype=float)
            component["included_weight"] = float(included.sum())
            subset = included / included.sum()
            matrix = matrix_info["matrix"]
            cov = np.cov(matrix, rowvar=False, ddof=1)
            cov = np.atleast_2d(cov)
            sigma_w = cov @ subset
            variance = float(subset @ sigma_w)
            if variance > 0:
                vol = math.sqrt(variance)
                z = NORMAL.inv_cdf(0.95)
                # ``cov`` comes from live_return_matrix, which is built from
                # daily market returns: annualise with trading days, never with
                # the snapshot spacing that only applies to the book's TWR.
                ppy = TRADING_DAYS
                rows = []
                for i, symbol in enumerate(symbols):
                    rows.append(
                        {
                            "symbol": symbol,
                            "weight": float(subset[i]),
                            "weight_of_book": float(included[i]),
                            "marginal_vol": float(sigma_w[i] / vol),
                            "component_share": float(subset[i] * sigma_w[i] / variance),
                            "component_var_95": float(z * subset[i] * sigma_w[i] / vol),
                            "annual_vol": math.sqrt(float(cov[i, i]) * ppy),
                        }
                    )
                rows.sort(key=lambda row: row["component_share"], reverse=True)
                component.update(
                    {
                        "available": True,
                        "rows": rows,
                        "horizon_days": horizon_days,
                        "portfolio_vol_annual": vol * math.sqrt(ppy),
                        "closure_error": (
                            sum(r["component_var_95"] for r in rows) - z * vol
                        )
                        * math.sqrt(ppy),
                    }
                )
            else:
                component["reason"] = "Estimated covariance is singular or empty."

    # Historical stress replay, first order through beta.
    stress_rows: list[dict[str, Any]] = []
    beta_value = beta_block.get("beta") if beta_block.get("available") else None
    for label, window_start, window_end in STRESS_WINDOWS:
        bench = get_benchmark_series(
            conn,
            settings.databank_dir,
            benchmark,
            window_start,
            window_end,
            allow_network=allow_network,
        )
        points = bench.get("series") or []
        if len(points) >= 2 and points[0]["close"]:
            bench_return = points[-1]["close"] / points[0]["close"] - 1.0
            stress_rows.append(
                {
                    "scenario": label,
                    "window": f"{window_start} → {window_end}",
                    "benchmark_return": bench_return,
                    "estimated_shock": portfolio_shock(beta_value, bench_return),
                    "status": "ok" if beta_value is not None else "no_beta",
                    "source": bench.get("source"),
                }
            )
        else:
            stress_rows.append(
                {
                    "scenario": label,
                    "window": f"{window_start} → {window_end}",
                    "benchmark_return": None,
                    "estimated_shock": None,
                    "status": "no_local_data",
                    "source": None,
                }
            )

    if len(returns) < MIN_RETURNS:
        warnings.append(
            f"{len(returns)} returns so far: VaR/ES become statistically meaningful "
            f"from {MIN_RETURNS}."
        )

    return {
        "has_data": True,
        "account_id": account_id,
        "currency": account["currency"],
        "period": (period or "ALL").upper(),
        "benchmark": benchmark,
        "start": start,
        "end": end,
        "coverage": {
            "snapshots": len(series),
            "returns": len(returns),
            "first": start,
            "last": end,
            "min_returns": MIN_RETURNS,
            "elapsed_years": elapsed_years,
            "periods_per_year": frequency,
            "return_interval_days": horizon_days,
            "warnings": warnings,
            "basis": basis,
            "proxy": proxy_info,
        },
        "diagnostics": {
            **snapshot_diagnostics(conn, account_id),
            "nav_returns": nav_returns,
            "proxy_returns": len(returns) if basis == "holdings_proxy" else 0,
            "min_returns": MIN_RETURNS,
            "basis": basis,
            "proxy": proxy_info,
            "benchmark": {
                "symbol": benchmark,
                "source": beta_block.get("benchmark_source"),
                "price_points": len(bench_prices),
                "first": min(bench_prices) if bench_prices else None,
                "last": max(bench_prices) if bench_prices else None,
                "return_points": len(bench_returns),
            },
        },
        "summary": {
            "annualized_return": ann_return,
            "annualized_vol": ann_vol,
            "ewma_vol_annual": (
                ewma * math.sqrt(frequency)
                if ewma and frequency
                else None
            ),
            "sharpe_rf0": sharpe,
            "skew": skew,
            "excess_kurtosis": ex_kurt,
            "max_drawdown": max_drawdown,
            "current_drawdown": current_drawdown,
        },
        "index": [{"date": d, "value": v} for d, v in index],
        "drawdowns": {
            "max_drawdown": max_drawdown,
            "episodes": sorted(
                (e for e in episodes if e["depth"] is not None),
                key=lambda e: e["depth"],
            )[:5],
            "total_episodes": len(episodes),
        },
        "var": var_rows,
        "beta": beta_block,
        "risk_contribution": component,
        "stress": stress_rows,
        "notes": [
            "Headline risk uses a holdings proxy: current weights held "
            "constant (rebalanced daily) over trailing-year daily prices "
            "from cache/DATABANK with yfinance backfill. It describes the "
            "current book going forward, not its historical path; NAV-based "
            "risk replaces it once 30+ snapshots exist."
            if basis == "holdings_proxy"
            else "Returns are snapshot-to-snapshot TWR changes; gaps over "
            "non-trading days are included in the next return.",
            "Annualisation uses elapsed calendar time and the observed "
            "snapshot frequency, not an assumption of daily returns."
            if basis == "nav"
            else "Proxy returns are daily market returns; annualisation "
            "uses 252 trading days and VaR/ES horizon is one trading day.",
            "VaR/ES horizon is one snapshot interval (see coverage.return_interval_days)."
            if basis == "nav"
            else "VaR/ES horizon is one trading day on the proxy basis.",
            "Flows are assumed to occur at the end of their date; sparse snapshots "
            "make this an approximation of true time-weighted return.",
            "Sharpe uses a zero risk-free rate because the book has no risk-free series.",
            "Stress shocks are first-order (beta × benchmark move), not a full revaluation.",
        ],
    }
