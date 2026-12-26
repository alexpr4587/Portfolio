"""Phase 2 analytics: true exposures and concentration for the live book.

Graduated from ``research/notebooks/Phases/02_analytics_lab.ipynb``. Only the
deterministic, testable core is here: exposure aggregation, concentration and a
return-correlation matrix. Factor scoring needs the research snapshot and stays
in the notebook (its exported metrics are served read-only by ``research.py``).

Inputs come from the book of record (SQLite) plus the read-only price sources
the dashboard already uses (benchmark cache, DATABANK).
"""

from __future__ import annotations

import math
import sqlite3
from collections import defaultdict
from datetime import date
from typing import Any

from .config import Settings
from .queries import get_account, latest_positions, latest_snapshot

INVESTED_CLASSES = {"stock", "etf", "option"}
MIN_OBS = 20  # paired observations needed for a correlation / beta
MAX_SYMBOLS = 60  # keep DATABANK queries bounded
TRADING_DAYS = 252

CLASS_LABELS = {
    "stock": "Individual stocks",
    "etf": "ETFs",
    "option": "Options",
    "future": "Futures (notional)",
}


def _f(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _corr(xs: list[float], ys: list[float]) -> float | None:
    n = len(xs)
    if n < 3:
        return None
    mx, my = _mean(xs), _mean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx <= 1e-24 or syy <= 1e-24:  # constant series (with float noise)
        return None
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    return sxy / math.sqrt(sxx * syy)


# --------------------------------------------------------------------------- #
# Exposure and concentration (pure functions, unit tested)
# --------------------------------------------------------------------------- #
def aggregate_exposure(entries: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    """Aggregate absolute market value by ``key`` into sorted label rows."""
    buckets: dict[str, float] = defaultdict(float)
    for entry in entries:
        label = entry.get(key) or "Unclassified"
        buckets[str(label)] += abs(_f(entry.get("market_value")) or 0.0)
    total = sum(buckets.values())
    if total <= 0:
        return []
    rows = [
        {"label": label, "value": round(value, 2), "weight": value / total}
        for label, value in buckets.items()
        if value > 0
    ]
    return sorted(rows, key=lambda row: row["value"], reverse=True)


def concentration(weights: dict[str, float]) -> dict[str, Any] | None:
    """HHI, effective N and top-N shares for a weight map."""
    positive = {k: abs(v) for k, v in weights.items() if v}
    total = sum(positive.values())
    if total <= 0:
        return None
    ordered = sorted((v / total for v in positive.values()), reverse=True)
    hhi = sum(w * w for w in ordered)

    def top(n: int) -> float:
        return sum(ordered[:n])

    return {
        "hhi": hhi,
        "effective_n": (1.0 / hhi) if hhi > 0 else None,
        "top1": top(1),
        "top3": top(3),
        "top5": top(5),
        "top10": top(10),
        "names": len(ordered),
    }


# --------------------------------------------------------------------------- #
# Price histories → returns → correlation
# --------------------------------------------------------------------------- #
def _position_prices(conn: sqlite3.Connection, account_id: str) -> dict[str, dict[str, float]]:
    rows = conn.execute(
        """SELECT as_of, symbol, market_price FROM positions
           WHERE account_id=? AND market_price IS NOT NULL AND market_price > 0
           ORDER BY as_of""",
        (account_id,),
    ).fetchall()
    history: dict[str, dict[str, float]] = defaultdict(dict)
    for row in rows:
        history[row["symbol"]][str(row["as_of"])[:10]] = float(row["market_price"])
    return dict(history)


def _cached_prices(
    conn: sqlite3.Connection, symbols: list[str], start: str, end: str
) -> dict[str, dict[str, float]]:
    if not symbols:
        return {}
    placeholders = ",".join("?" for _ in symbols)
    rows = conn.execute(
        f"""SELECT symbol, date, close FROM benchmark_prices
            WHERE symbol IN ({placeholders}) AND date BETWEEN ? AND ?
            ORDER BY date""",
        [*symbols, start, end],
    ).fetchall()
    history: dict[str, dict[str, float]] = defaultdict(dict)
    for row in rows:
        if row["close"] is not None:
            history[row["symbol"]][str(row["date"])[:10]] = float(row["close"])
    return dict(history)


def _databank_prices(
    databank_dir, symbols: list[str], start: str, end: str
) -> dict[str, dict[str, float]]:
    pattern = databank_dir / "silver" / "market" / "yahoo" / "daily_bars" / "*.parquet"
    if not symbols or not pattern.parent.exists():
        return {}
    try:
        import duckdb

        placeholders = ",".join("?" for _ in symbols)
        con = duckdb.connect()
        try:
            rows = con.execute(
                f"""
                SELECT upper(instrument_id) AS sym,
                       CAST(timestamp AS DATE) AS d,
                       arg_max(adjusted_close, timestamp) AS close
                FROM read_parquet(?)
                WHERE upper(instrument_id) IN ({placeholders})
                  AND CAST(timestamp AS DATE) BETWEEN ? AND ?
                GROUP BY 1, 2
                ORDER BY 2
                """,
                [str(pattern), *[s.upper() for s in symbols], start, end],
            ).fetchall()
        finally:
            con.close()
    except Exception:  # noqa: BLE001 - price enrichment is best effort
        return {}
    history: dict[str, dict[str, float]] = defaultdict(dict)
    for symbol, day, close in rows:
        if symbol and day is not None and close is not None:
            history[symbol][str(day)[:10]] = float(close)
    return dict(history)


def price_histories(
    conn: sqlite3.Connection,
    databank_dir,
    account_id: str,
    symbols: list[str],
    start: str,
    end: str,
    allow_network: bool = False,
) -> dict[str, dict[str, float]]:
    """Merge price sources per symbol without mixing adjustment conventions.

    Lake and cache prices are split/dividend adjusted; position marks are raw
    traded prices. A series uses the adjusted sources when they have at least
    two points, and falls back to position marks only when they do not -
    otherwise a single raw mark spliced into an adjusted series creates an
    artificial jump.

    With ``allow_network`` symbols whose local coverage is insufficient for
    the window are first backfilled from yfinance into the SQLite cache
    (see ``sync_missing_prices``); the default stays fully offline.
    """
    symbols = [s for s in symbols if s][:MAX_SYMBOLS]
    if allow_network and symbols:
        sync_missing_prices(
            conn, databank_dir, account_id, symbols, start, end, allow_network=True
        )
    lake = _databank_prices(databank_dir, symbols, start, end)
    cache = _cached_prices(conn, symbols, start, end)
    book = _position_prices(conn, account_id)

    merged: dict[str, dict[str, float]] = {}
    for symbol in symbols:
        external = dict(lake.get(symbol, {}))
        external.update(cache.get(symbol, {}))
        if len(external) >= 2:
            history = external
        else:
            history = dict(external)
            history.update(book.get(symbol, {}))
        history = {day: price for day, price in history.items() if price and price > 0}
        if len(history) >= 2:
            merged[symbol] = history
    return merged


def benchmark_returns(
    conn: sqlite3.Connection,
    databank_dir,
    account_id: str,
    symbol: str,
    start: str,
    end: str,
    allow_network: bool = False,
) -> dict[str, float]:
    """Daily returns for one benchmark from whatever local history exists."""
    histories = price_histories(
        conn, databank_dir, account_id, [symbol], start, end, allow_network=allow_network
    )
    returns = return_histories(histories)
    return returns.get(symbol, {})


# Tickers the book has held without local history. The sync helper works on
# any requested symbols; this list is a convenience for maintenance scripts.
DEFAULT_PRICE_SYNC_SYMBOLS = ("PGY", "QQQ", "SOXX", "SPGI", "SPMO", "V", "VUG")


def _needed_points(start: str, end: str) -> int:
    """Local points considered sufficient coverage for a window.

    Roughly half the expected business days in the window, floored at
    ``MIN_OBS + 1`` so even short windows need a usable return sample. A
    symbol present with only a handful of points (a short cache stub) is
    *insufficient*, not covered: it cannot support a 20+ common-date matrix.
    """
    try:
        span_days = max(0, (date.fromisoformat(end) - date.fromisoformat(start)).days)
    except ValueError:
        return MIN_OBS + 1
    expected_business_days = max(2.0, span_days * 5.0 / 7.0)
    return max(MIN_OBS + 1, int(0.5 * expected_business_days))


def _insufficient_symbols(
    histories: dict[str, dict[str, float]],
    symbols: list[str],
    start: str,
    end: str,
) -> list[str]:
    needed = _needed_points(start, end)
    return [s for s in symbols if len(histories.get(s, {})) < needed]


def sync_missing_prices(
    conn: sqlite3.Connection,
    databank_dir,
    account_id: str,
    symbols: list[str],
    start: str,
    end: str,
    allow_network: bool = False,
) -> dict[str, Any]:
    """Backfill missing or too-thin price history via the benchmark pipeline.

    Symbols absent from the local lake/cache/book marks — or present with
    too few points for the window (see ``_needed_points``) — are fetched
    through ``get_benchmark_series`` (DATABANK first, yfinance last) only
    when ``allow_network`` is true. Tests and offline deployments keep the
    default false, so nothing here touches the network; the fetcher stays
    monkeypatchable. Fetched series land in the SQLite
    ``benchmark_prices`` cache, which ``price_histories`` already reads, so
    the network cost is paid once per symbol/window.
    """
    requested = [s for s in dict.fromkeys(symbols) if s][:MAX_SYMBOLS]
    if not requested:
        return {
            "requested": [],
            "backfilled": [],
            "still_missing": [],
            "errors": {},
            "network_used": False,
        }
    before = price_histories(conn, databank_dir, account_id, requested, start, end)
    missing = _insufficient_symbols(before, requested, start, end)
    errors: dict[str, str] = {}
    if allow_network and missing:
        from .benchmarks import get_benchmark_series

        for symbol in missing:
            try:
                result = get_benchmark_series(
                    conn, databank_dir, symbol, start, end, allow_network=True
                )
            except Exception as exc:  # noqa: BLE001 - one ticker must not break the view
                errors[symbol] = str(exc)
                continue
            if not result.get("series"):
                errors[symbol] = result.get("warning") or "no prices"
    after = price_histories(conn, databank_dir, account_id, requested, start, end)
    still_missing = [s for s in requested if s not in after]
    return {
        "requested": requested,
        "backfilled": [s for s in missing if s in after],
        "still_missing": still_missing,
        "errors": errors,
        "network_used": bool(allow_network and missing),
    }


def return_histories(histories: dict[str, dict[str, float]]) -> dict[str, dict[str, float]]:
    """Simple returns between consecutive available prices per symbol.

    Note: each symbol's returns may span different horizons when symbols have
    different calendars. Align prices first (``aligned_returns``) before
    comparing or correlating them.
    """
    out: dict[str, dict[str, float]] = {}
    for symbol, prices in histories.items():
        dates = sorted(prices)
        returns: dict[str, float] = {}
        for prev, cur in zip(dates, dates[1:]):
            base = prices[prev]
            if base:
                returns[cur] = prices[cur] / base - 1.0
        if returns:
            out[symbol] = returns
    return out


def aligned_returns(
    histories: dict[str, dict[str, float]], symbols: list[str]
) -> dict[str, Any]:
    """Return matrix over dates shared by every symbol, computed from prices.

    Aligning *prices* before differencing guarantees every column is the same
    simple return over the same interval. Computing returns per symbol and only
    then intersecting dates pairs returns of different horizons.
    """
    import numpy as np

    usable = [s for s in symbols if histories.get(s)]
    if len(usable) < 2:
        return {"symbols": usable, "dates": [], "matrix": np.empty((0, 0)), "reason": "Need at least 2 symbols with prices."}
    common = sorted(set.intersection(*(set(histories[s]) for s in usable)))
    if len(common) < 2:
        return {"symbols": usable, "dates": [], "matrix": np.empty((0, 0)), "reason": "No common price dates."}
    prices = np.array([[histories[s][day] for s in usable] for day in common], dtype=float)
    matrix = prices[1:] / prices[:-1] - 1.0
    return {
        "symbols": usable,
        "dates": common[1:],
        "price_dates": common,
        "matrix": matrix,
        "reason": None,
    }


def live_return_matrix(
    conn: sqlite3.Connection,
    databank_dir,
    account_id: str,
    symbols: list[str],
    start: str,
    end: str,
    min_obs: int = MIN_OBS,
) -> dict[str, Any]:
    """Aligned simple-return matrix over the dates shared by every usable symbol."""
    import numpy as np

    histories = price_histories(conn, databank_dir, account_id, symbols, start, end)
    available = [s for s in symbols if s in histories and len(histories[s]) >= min_obs + 1]
    excluded = [symbol for symbol in symbols if symbol not in available]
    # Per-symbol local coverage (cache/DATABANK/book marks) so an empty state
    # can say exactly which names lack history and since when the rest exist.
    history_coverage = {
        symbol: {
            "points": len(histories.get(symbol, {})),
            "first": min(histories[symbol]) if histories.get(symbol) else None,
            "last": max(histories[symbol]) if histories.get(symbol) else None,
        }
        for symbol in symbols
    }
    if len(available) < 2:
        return {
            "symbols": available,
            "excluded": excluded,
            "dates": [],
            "matrix": np.empty((0, 0)),
            "reason": f"Need at least 2 symbols with {min_obs}+ returns.",
            "history_coverage": history_coverage,
        }
    aligned = aligned_returns(histories, available)
    matrix = aligned["matrix"]
    if aligned["reason"] or len(matrix) < min_obs:
        return {
            "symbols": available,
            "excluded": excluded,
            "dates": aligned["dates"],
            "matrix": matrix,
            "reason": f"Need {min_obs}+ common return dates, have {len(matrix)}.",
            "history_coverage": history_coverage,
        }
    return {
        "symbols": available,
        "excluded": excluded,
        "dates": aligned["dates"],
        "price_dates": aligned["price_dates"],
        "matrix": matrix,
        "reason": None,
        "history_coverage": history_coverage,
    }


def last_price_on_or_before(prices: dict[str, float], day: str) -> float | None:
    """Most recent price at or before ``day`` (prices keyed by ISO date)."""
    import bisect

    ordered = sorted(prices)
    index = bisect.bisect_right(ordered, day) - 1
    return prices[ordered[index]] if index >= 0 else None


def _observation_on_or_before(
    prices: dict[str, float],
    ordered: list[str],
    day: str,
    max_lookback_days: int | None,
) -> tuple[str, float] | None:
    """Price observation usable for ``day``, honouring the lookback bound."""
    import bisect

    index = bisect.bisect_right(ordered, day) - 1
    if index < 0:
        return None
    matched = ordered[index]
    if max_lookback_days is None:
        if matched != day:
            return None
    else:
        try:
            if (date.fromisoformat(day) - date.fromisoformat(matched)).days > max_lookback_days:
                return None
        except ValueError:
            return None
    price = prices.get(matched)
    if price is None:
        return None
    return matched, float(price)


def benchmark_return_on_dates(
    prices: dict[str, float],
    dates: list[str],
    max_lookback_days: int | None = None,
) -> dict[str, float]:
    """Benchmark return over exactly the intervals between ``dates``.

    Pairing a portfolio return that spans a gap with a one-day benchmark
    return biases beta and correlation, so both legs must cover the same
    interval. By default the benchmark needs an observation on both interval
    boundaries; an explicit ``max_lookback_days`` allows a bounded lookback for
    weekends/holidays. Missing or unclosed dates are skipped - a stale price is
    never carried forward as a fabricated ``0.0`` return.
    """
    out: dict[str, float] = {}
    if not prices:
        return out
    ordered = sorted(prices)
    for previous, current in zip(dates, dates[1:]):
        start = _observation_on_or_before(prices, ordered, previous, max_lookback_days)
        end = _observation_on_or_before(prices, ordered, current, max_lookback_days)
        if start is None or end is None:
            continue
        start_date, start_price = start
        end_date, end_price = end
        if start_price <= 0 or end_date <= start_date:
            continue
        out[current] = end_price / start_price - 1.0
    return out


def correlation_from_prices(
    histories: dict[str, dict[str, float]],
) -> tuple[list[str], list[list[float | None]], dict[str, int | None]]:
    """Pairwise correlation on common *price* dates, then differenced."""
    symbols = sorted(histories)
    matrix: list[list[float | None]] = []
    observations: dict[str, int | None] = {}
    for a in symbols:
        row: list[float | None] = []
        for b in symbols:
            if a == b:
                row.append(1.0)
                continue
            common = sorted(set(histories[a]) & set(histories[b]))
            if len(common) < MIN_OBS + 1:
                row.append(None)
                continue
            prices_a = [histories[a][d] for d in common]
            prices_b = [histories[b][d] for d in common]
            returns_a = [cur / prev - 1.0 for prev, cur in zip(prices_a, prices_a[1:]) if prev]
            returns_b = [cur / prev - 1.0 for prev, cur in zip(prices_b, prices_b[1:]) if prev]
            corr = _corr(returns_a, returns_b)
            row.append(corr)
            observations[f"{a}/{b}"] = len(returns_a)
        matrix.append(row)
    return symbols, matrix, observations


def correlation_from_returns(
    returns: dict[str, dict[str, float]],
) -> tuple[list[str], list[list[float | None]], dict[str, int | None]]:
    """Pairwise correlation matrix using common dates (None below MIN_OBS)."""
    symbols = sorted(returns)
    matrix: list[list[float | None]] = []
    observations: dict[str, int | None] = {}
    for a in symbols:
        row: list[float | None] = []
        for b in symbols:
            if a == b:
                row.append(1.0)
                continue
            common = sorted(set(returns[a]) & set(returns[b]))
            if len(common) < MIN_OBS:
                row.append(None)
                continue
            corr = _corr([returns[a][d] for d in common], [returns[b][d] for d in common])
            row.append(corr)
            observations[f"{a}/{b}"] = len(common)
        matrix.append(row)
    return symbols, matrix, observations


# --------------------------------------------------------------------------- #
# Public entry point
# --------------------------------------------------------------------------- #
def build_analytics(
    conn: sqlite3.Connection,
    settings: Settings,
    benchmark: str | None = None,
    window_days: int = 365,
    allow_network: bool = False,
) -> dict[str, Any]:
    account = get_account(conn)
    if account is None:
        return {
            "has_data": False,
            "message": "No data yet. Press Sync to connect to IB Gateway.",
        }

    account_id = account["account_id"]
    positions = latest_positions(conn, account_id)
    snap = latest_snapshot(conn, account_id)
    as_of = str(snap["as_of"])[:10] if snap else None
    currency = snap["currency"] if snap else account["currency"]
    netliq = _f(snap["net_liquidation"]) if snap else None

    symbols = [p["symbol"] for p in positions if p.get("symbol")]
    meta: dict[str, dict[str, Any]] = {}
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

    invested = [p for p in positions if p["asset_class"] in INVESTED_CLASSES]
    futures = [p for p in positions if p["asset_class"] == "future"]
    invested_total = sum(abs(p["market_value"] or 0.0) for p in invested)
    futures_notional = sum(abs(p["market_value"] or 0.0) for p in futures)

    weights: dict[str, float] = {}
    holdings: list[dict[str, Any]] = []
    for p in invested:
        value = p["market_value"] or 0.0
        weight = (abs(value) / invested_total) if invested_total else None
        if weight is not None:
            weights[p["symbol"]] = weights.get(p["symbol"], 0.0) + abs(value) / invested_total
        holdings.append(
            {
                "symbol": p["symbol"],
                "name": p["name"] or meta.get(p["symbol"], {}).get("name"),
                "sector": meta.get(p["symbol"], {}).get("sector"),
                "subsector": meta.get(p["symbol"], {}).get("subsector"),
                "asset_class": p["asset_class"],
                "currency": p["currency"],
                "market_value": value,
                "weight": weight,
                "unrealized_pnl": p["unrealized_pnl"],
            }
        )
    holdings.sort(key=lambda row: abs(row["market_value"] or 0.0), reverse=True)

    classified = [{**p, "sector": meta.get(p["symbol"], {}).get("sector")} for p in invested]
    sector_rows = aggregate_exposure(classified, "sector")
    sector_known = sum(1 for p in classified if p.get("sector"))

    exposures = {
        "asset_class": aggregate_exposure(
            [{**p, "label": CLASS_LABELS.get(p["asset_class"], "Other")} for p in invested],
            "label",
        ),
        "sector": sector_rows,
        "currency": aggregate_exposure(invested, "currency"),
        "exchange": aggregate_exposure(invested, "exchange"),
    }

    sector_weights: dict[str, float] = {}
    for row in sector_rows:
        sector_weights[row["label"]] = row["weight"]

    warnings: list[str] = []
    foreign = sorted(
        {p["currency"] for p in positions if p["currency"] and p["currency"] != account["currency"]}
    )
    if foreign:
        warnings.append(
            f"Positions in {', '.join(foreign)} are summed with {account['currency']} "
            "without FX conversion."
        )
    if positions and not sector_known:
        warnings.append(
            "No sector metadata in instrument_meta: sector exposure is Unclassified "
            "until symbols are enriched."
        )
    elif classified and sector_known < len(classified):
        warnings.append(
            f"{len(classified) - sector_known} of {len(classified)} positions have no sector metadata."
        )

    # Correlation from available price history.
    start = as_of or "1970-01-01"
    try:
        from datetime import date, timedelta

        start = (date.fromisoformat(start) - timedelta(days=window_days)).isoformat()
    except ValueError:
        pass
    end = as_of or "2100-01-01"
    histories = price_histories(
        conn,
        settings.databank_dir,
        account_id,
        [p["symbol"] for p in invested],
        start,
        end,
        allow_network=allow_network,
    )
    symbols_out, matrix, observations = correlation_from_prices(histories)
    pairs = [v for v in observations.values() if v]
    correlation: dict[str, Any] = {
        "available": bool(matrix)
        and any(value is not None for row in matrix for value in row if value != 1.0),
        "symbols": symbols_out,
        "matrix": matrix,
        "window": {"start": start, "end": end},
        "median_observations": sorted(pairs)[len(pairs) // 2] if pairs else None,
        "min_observations": MIN_OBS,
        "reason": None,
    }
    if not correlation["available"]:
        correlation["reason"] = (
            "Not enough overlapping return history across holdings yet "
            f"(need {MIN_OBS} paired observations)."
        )

    # Benchmark-relative statistics on a weighted holdings-return proxy.
    benchmark = (benchmark or settings.default_benchmark).upper()
    relative: dict[str, Any] = {
        "available": False,
        "benchmark": benchmark,
        "reason": "No benchmark series in the window.",
    }
    if as_of and histories:
        bench_prices = price_histories(
            conn,
            settings.databank_dir,
            account_id,
            [benchmark],
            start,
            end,
            allow_network=allow_network,
        ).get(benchmark, {})
        matrix_info = live_return_matrix(
            conn, settings.databank_dir, account_id, list(weights), start, end
        )
        proxy: dict[str, float] = {}
        if matrix_info["reason"] is None:
            held = matrix_info["symbols"]
            raw = [weights.get(symbol, 0.0) for symbol in held]
            total_weight = sum(raw)
            if total_weight > 0:
                proxy = {
                    day: float(sum(w * r for w, r in zip(raw, row)) / total_weight)
                    for day, row in zip(matrix_info["dates"], matrix_info["matrix"])
                }
        bench_returns = benchmark_return_on_dates(
            bench_prices, matrix_info.get("price_dates", [])
        )
        common = sorted(set(proxy) & set(bench_returns))
        if len(common) >= MIN_OBS:
            xs = [proxy[d] for d in common]
            ys = [bench_returns[d] for d in common]
            corr = _corr(xs, ys)
            var_b = sum((y - _mean(ys)) ** 2 for y in ys) / (len(ys) - 1)
            if corr is not None and var_b > 0:
                beta = corr * (
                    math.sqrt(sum((x - _mean(xs)) ** 2 for x in xs) / (len(xs) - 1))
                    / math.sqrt(var_b)
                )
                relative = {
                    "available": True,
                    "benchmark": benchmark,
                    "source": "cache/databank/yfinance"
                    if allow_network
                    else "cache/databank",
                    "symbols": held,
                    "weight_covered": total_weight,
                    "beta": beta,
                    "correlation": corr,
                    "r2": corr * corr,
                    "n_obs": len(common),
                    "reason": None,
                }
        else:
            relative["reason"] = (
                f"Only {len(common)} overlapping days with {benchmark} " f"(need {MIN_OBS})."
            )

    return {
        "has_data": True,
        "account_id": account_id,
        "as_of": as_of,
        "currency": currency,
        "net_liquidation": netliq,
        "invested_value": invested_total,
        "futures_notional": futures_notional,
        "positions_count": len(positions),
        "holdings": holdings,
        "weights": weights,
        "exposures": exposures,
        "concentration": {
            "company": concentration(weights),
            "sector": concentration(sector_weights),
        },
        "correlation": correlation,
        "benchmark_relative": relative,
        "coverage": {
            "position_dates": conn.execute(
                "SELECT COUNT(DISTINCT as_of) FROM positions WHERE account_id=?",
                (account_id,),
            ).fetchone()[0],
            "symbols_with_history": len(histories),
            "symbols_requested": len(invested),
            "warnings": warnings,
        },
    }
