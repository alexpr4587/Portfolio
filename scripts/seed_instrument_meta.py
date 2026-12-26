#!/usr/bin/env python3
"""Idempotent seed for ``instrument_meta`` (names, class, sector, subsector).

Covers the current live book plus the default benchmark. Re-running the
script upserts the same rows, so it is safe to run on every deploy and
after a fresh ``init_db``. Asset classes use the lowercase codes the rest
of the app stores in ``positions.asset_class`` (``stock`` / ``etf``); the
UI renders them capitalised.

Sector taxonomy is GICS-style for single names. Broad-market ETFs use
``Broad Market`` so a sector-exposure view does not silently pretend a
total-market fund is a single industry; thematic/style ETFs name the
theme (Semiconductors, Nasdaq-100, Momentum, Large-Cap Growth).

Usage:
    python3 scripts/seed_instrument_meta.py [--dry-run]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

from app.db import connect, init_db, utcnow_iso  # noqa: E402
from app.config import SETTINGS  # noqa: E402

# symbol -> (name, asset_class, sector, subsector, currency)
INSTRUMENT_META: dict[str, tuple[str, str, str, str, str]] = {
    "ADBE": ("Adobe Inc.", "stock", "Technology", "Application Software", "USD"),
    "SOXX": ("iShares Semiconductor ETF", "etf", "Technology", "Semiconductors", "USD"),
    "AMZN": (
        "Amazon.com, Inc.",
        "stock",
        "Consumer Discretionary",
        "Internet & Direct Marketing Retail",
        "USD",
    ),
    "SPMO": ("SPDR Portfolio Momentum ETF", "etf", "Broad Market", "Momentum", "USD"),
    "META": (
        "Meta Platforms, Inc.",
        "stock",
        "Communication Services",
        "Interactive Media & Services",
        "USD",
    ),
    "GOOGL": (
        "Alphabet Inc. Class A",
        "stock",
        "Communication Services",
        "Interactive Media & Services",
        "USD",
    ),
    "QQQ": ("Invesco QQQ Trust", "etf", "Technology", "Nasdaq-100", "USD"),
    "VUG": ("Vanguard Growth ETF", "etf", "Broad Market", "Large-Cap Growth", "USD"),
    "V": (
        "Visa Inc. Class A",
        "stock",
        "Financials",
        "Transaction & Payment Processing Services",
        "USD",
    ),
    "SPGI": (
        "S&P Global Inc.",
        "stock",
        "Financials",
        "Financial Exchanges & Data",
        "USD",
    ),
    "ISRG": (
        "Intuitive Surgical, Inc.",
        "stock",
        "Health Care",
        "Health Care Equipment",
        "USD",
    ),
    "PGY": (
        "Pagaya Technologies Ltd.",
        "stock",
        "Financials",
        "Consumer Finance",
        "USD",
    ),
    # Default benchmark, seeded so benchmark-relative views also classify.
    "SPY": (
        "SPDR S&P 500 ETF Trust",
        "etf",
        "Broad Market",
        "Large-Cap Blend",
        "USD",
    ),
}

# The twelve positions of the live book as of the last sync.
LIVE_BOOK_SYMBOLS = [
    "ADBE",
    "SOXX",
    "AMZN",
    "SPMO",
    "META",
    "GOOGL",
    "QQQ",
    "VUG",
    "V",
    "SPGI",
    "ISRG",
    "PGY",
]


def seed(conn, now: str) -> int:
    """Upsert every seeded symbol; returns the number of rows written."""
    written = 0
    for symbol, (name, asset_class, sector, subsector, currency) in INSTRUMENT_META.items():
        conn.execute(
            """
            INSERT INTO instrument_meta(symbol, name, asset_class, sector, subsector, currency, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(symbol) DO UPDATE SET
                name = excluded.name,
                asset_class = excluded.asset_class,
                sector = excluded.sector,
                subsector = excluded.subsector,
                currency = excluded.currency,
                updated_at = excluded.updated_at
            """,
            (symbol, name, asset_class, sector, subsector, currency, now),
        )
        written += 1
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Print the seed rows without writing.")
    args = parser.parse_args(argv)

    if args.dry_run:
        for symbol in LIVE_BOOK_SYMBOLS + ["SPY"]:
            print(symbol, INSTRUMENT_META[symbol])
        print(f"{len(INSTRUMENT_META)} rows would be upserted (dry run).")
        return 0

    init_db(SETTINGS.db_path)
    now = utcnow_iso()
    with connect(SETTINGS.db_path) as conn:
        written = seed(conn, now)
        rows = conn.execute(
            "SELECT symbol, name, asset_class, sector, subsector, currency "
            "FROM instrument_meta ORDER BY symbol"
        ).fetchall()
    for symbol in LIVE_BOOK_SYMBOLS:
        present = any(row["symbol"] == symbol for row in rows)
        print(f"{symbol}: {'ok' if present else 'MISSING'}")
    missing = [s for s in LIVE_BOOK_SYMBOLS if not any(r["symbol"] == s for r in rows)]
    print(f"Upserted {written} rows into {SETTINGS.db_path} (total meta rows: {len(rows)}).")
    if missing:
        print(f"ERROR: missing seeded symbols: {', '.join(missing)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
