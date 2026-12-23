"""Benchmark price access.

Order of preference:
  1. SQLite cache (``benchmark_prices``) — fast, offline, reproducible.
  2. DATABANK Silver parquet via DuckDB — your local research lake.
  3. yfinance — free public fallback (also what DATABANK uses under the hood).

Nothing here is a model: it only gives you adjusted closes.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from .db import utcnow_iso


def _dense_enough(dates: list[str]) -> bool:
    """Reject caches that cover a range only nominally (few points / big holes)."""
    try:
        parsed = [date.fromisoformat(d) for d in dates]
    except ValueError:
        return False
    if len(parsed) < 2:
        return False
    if any((b - a).days > 10 for a, b in zip(parsed, parsed[1:])):
        return False
    span = (parsed[-1] - parsed[0]).days
    expected_business_days = max(2.0, span * 5.0 / 7.0)
    return len(parsed) >= 0.5 * expected_business_days


def _cache_covers(
    conn: sqlite3.Connection, symbol: str, start: str, end: str
) -> list[dict[str, Any]] | None:
    row = conn.execute(
        "SELECT MIN(date) AS lo, MAX(date) AS hi, COUNT(*) AS n FROM benchmark_prices WHERE symbol=?",
        (symbol,),
    ).fetchone()
    if not row or int(row["n"] or 0) < 2:
        return None
    lo, hi = row["lo"], row["hi"]
    # Allow a small margin for weekends/holidays.
    if lo <= _add_days(start, 7) and hi >= _add_days(end, -10):
        rows = conn.execute(
            "SELECT date, close FROM benchmark_prices WHERE symbol=? AND date BETWEEN ? AND ? ORDER BY date",
            (symbol, start, end),
        ).fetchall()
        if len(rows) >= 2 and _dense_enough([r["date"] for r in rows]):
            return [{"date": r["date"], "close": float(r["close"])} for r in rows]
    return None


def _add_days(iso: str, days: int) -> str:
    try:
        return (date.fromisoformat(iso) + timedelta(days=days)).isoformat()
    except ValueError:
        return iso


def _from_databank(databank_dir: Path, symbol: str, start: str, end: str) -> list[dict[str, Any]]:
    pattern = databank_dir / "silver" / "market" / "yahoo" / "daily_bars" / "*.parquet"
    if not pattern.parent.exists():
        return []
    try:
        import duckdb

        con = duckdb.connect()
        try:
            rows = con.execute(
                """
                SELECT CAST(timestamp AS DATE) AS d,
                       arg_max(adjusted_close, timestamp) AS close
                FROM read_parquet(?)
                WHERE upper(instrument_id) = ?
                  AND CAST(timestamp AS DATE) BETWEEN ? AND ?
                GROUP BY 1
                ORDER BY 1
                """,
                [str(pattern), symbol.upper(), start, end],
            ).fetchall()
        finally:
            con.close()
    except Exception:  # noqa: BLE001
        return []
    return [
        {"date": str(d), "close": float(c)}
        for d, c in rows
        if d is not None and c is not None
    ]


def _from_yfinance(symbol: str, start: str, end: str) -> list[dict[str, Any]]:
    try:
        import yfinance as yf

        end_inclusive = _add_days(end, 1)
        frame = yf.download(
            symbol,
            start=start,
            end=end_inclusive,
            auto_adjust=True,
            progress=False,
            threads=False,
        )
    except Exception:  # noqa: BLE001
        return []
    if frame is None or len(frame) == 0:
        return []
    if getattr(frame.columns, "nlevels", 1) > 1:
        close = frame["Close"]
        if hasattr(close, "columns"):
            close = close.iloc[:, 0]
    else:
        close = frame["Close"]
    out: list[dict[str, Any]] = []
    for idx, value in close.items():
        try:
            day = idx.date().isoformat() if hasattr(idx, "date") else str(idx)[:10]
            price = float(value)
        except (TypeError, ValueError):
            continue
        if price != price or price <= 0:
            continue
        out.append({"date": day, "close": price})
    return out


def _store(
    conn: sqlite3.Connection,
    symbol: str,
    series: list[dict[str, Any]],
    source: str,
) -> None:
    now = utcnow_iso()
    conn.executemany(
        """
        INSERT INTO benchmark_prices(symbol, date, close, source, fetched_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(symbol, date) DO UPDATE SET
            close = excluded.close,
            source = excluded.source,
            fetched_at = excluded.fetched_at
        """,
        [(symbol, p["date"], p["close"], source, now) for p in series],
    )


def get_benchmark_series(
    conn: sqlite3.Connection,
    databank_dir: Path,
    symbol: str,
    start: str,
    end: str,
    allow_network: bool = True,
) -> dict[str, Any]:
    symbol = (symbol or "SPY").upper()
    warning: str | None = None

    cached = _cache_covers(conn, symbol, start, end)
    if cached:
        return {"symbol": symbol, "source": "cache", "series": cached, "warning": None}

    series = _from_databank(databank_dir, symbol, start, end)
    source = "databank"
    if len(series) < 2 and allow_network:
        series = _from_yfinance(symbol, start, end)
        source = "yfinance"
    if len(series) < 2:
        return {
            "symbol": symbol,
            "source": "unavailable",
            "series": [],
            "warning": f"No benchmark prices for {symbol} between {start} and {end}.",
        }

    _store(conn, symbol, series, source)
    return {"symbol": symbol, "source": source, "series": series, "warning": warning}
