#!/usr/bin/env python3
"""Build a deterministic synthetic SQLite portfolio database for demos."""

from __future__ import annotations

import argparse
import json
import math
import sqlite3
import tempfile
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import numpy as np

ACCOUNT_ID = "DEMO"
SEED = 20261224
HISTORY_START = date(2007, 1, 2)
SNAPSHOT_START = date(2023, 12, 4)
END_DATE = date(2026, 12, 24)
REPO_ROOT = Path(__file__).resolve().parent.parent
REAL_DB = REPO_ROOT / "data" / "portfolio.db"
SCHEMA_VERSION = 3

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    account_id      TEXT PRIMARY KEY,
    label           TEXT,
    currency        TEXT,
    is_paper        INTEGER,
    broker          TEXT DEFAULT 'IBKR',
    created_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS account_snapshots (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id           TEXT NOT NULL,
    as_of                TEXT NOT NULL,
    net_liquidation      REAL,
    cash                 REAL,
    gross_position_value REAL,
    unrealized_pnl       REAL,
    realized_pnl         REAL,
    accrued_cash         REAL,
    currency             TEXT,
    source               TEXT NOT NULL,
    ingested_at          TEXT NOT NULL,
    UNIQUE(account_id, as_of)
);

CREATE TABLE IF NOT EXISTS positions (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id     TEXT NOT NULL,
    as_of          TEXT NOT NULL,
    symbol         TEXT NOT NULL,
    sec_type       TEXT,
    currency       TEXT,
    exchange       TEXT,
    con_id         INTEGER NOT NULL DEFAULT 0,
    position       REAL,
    avg_cost       REAL,
    market_price   REAL,
    market_value   REAL,
    unrealized_pnl REAL,
    realized_pnl   REAL,
    multiplier     REAL,
    asset_class    TEXT,
    source         TEXT,
    ingested_at    TEXT,
    UNIQUE(account_id, as_of, symbol, sec_type, currency, con_id)
);

CREATE TABLE IF NOT EXISTS transactions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id  TEXT NOT NULL,
    exec_id     TEXT NOT NULL,
    symbol      TEXT,
    sec_type    TEXT,
    currency    TEXT,
    side        TEXT,
    quantity    REAL,
    price       REAL,
    commission  REAL,
    net_amount  REAL,
    trade_time  TEXT,
    exchange    TEXT,
    multiplier  REAL,
    order_id    TEXT,
    source      TEXT,
    ingested_at TEXT,
    UNIQUE(account_id, exec_id)
);

CREATE TABLE IF NOT EXISTS cash_flows (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id  TEXT NOT NULL,
    flow_date   TEXT NOT NULL,
    kind        TEXT NOT NULL,
    symbol      TEXT,
    amount      REAL NOT NULL,
    currency    TEXT,
    description TEXT,
    external_id TEXT NOT NULL,
    source      TEXT,
    ingested_at TEXT,
    UNIQUE(account_id, external_id)
);

CREATE TABLE IF NOT EXISTS sync_runs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id      TEXT,
    started_at      TEXT,
    finished_at     TEXT,
    status          TEXT,
    message         TEXT,
    positions_count INTEGER DEFAULT 0,
    tx_count        INTEGER DEFAULT 0,
    snapshots_count INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS instrument_meta (
    symbol      TEXT PRIMARY KEY,
    name        TEXT,
    asset_class TEXT,
    sector      TEXT,
    subsector   TEXT,
    currency    TEXT,
    updated_at  TEXT
);

CREATE TABLE IF NOT EXISTS benchmark_prices (
    symbol     TEXT NOT NULL,
    date       TEXT NOT NULL,
    close      REAL,
    source     TEXT,
    fetched_at TEXT,
    PRIMARY KEY (symbol, date)
);

CREATE TABLE IF NOT EXISTS journal_entries (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_date  TEXT NOT NULL,
    title       TEXT NOT NULL,
    body        TEXT,
    tags        TEXT,
    symbols     TEXT,
    created_at  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_snapshots_account_date
    ON account_snapshots(account_id, as_of);
CREATE INDEX IF NOT EXISTS idx_positions_account_date
    ON positions(account_id, as_of);
CREATE INDEX IF NOT EXISTS idx_cashflows_account_date
    ON cash_flows(account_id, flow_date);
CREATE INDEX IF NOT EXISTS idx_transactions_account_time
    ON transactions(account_id, trade_time);
"""

HOLDINGS = [
    {"symbol": "NRVA", "name": "Nerva Systems", "sector": "Technology", "subsector": "Software", "beta": 1.20, "alpha": 0.040, "idio": 0.0085, "target_price": 148.0, "dividend": 0.0, "weight": 0.14},
    {"symbol": "HLXA", "name": "Helixa Therapeutics", "sector": "Health Care", "subsector": "Biotechnology", "beta": 0.85, "alpha": 0.020, "idio": 0.0090, "target_price": 96.0, "dividend": 0.0, "weight": 0.11},
    {"symbol": "GRDX", "name": "Gridline Utilities", "sector": "Utilities", "subsector": "Electric Utilities", "beta": 0.65, "alpha": 0.025, "idio": 0.0065, "target_price": 72.0, "dividend": 1.40, "weight": 0.09},
    {"symbol": "FNPX", "name": "Finpeak Bancorp", "sector": "Financials", "subsector": "Regional Banks", "beta": 1.15, "alpha": 0.030, "idio": 0.0075, "target_price": 54.0, "dividend": 1.20, "weight": 0.11},
    {"symbol": "CNSX", "name": "Cindus Logistics", "sector": "Industrials", "subsector": "Freight & Logistics", "beta": 1.05, "alpha": 0.020, "idio": 0.0080, "target_price": 118.0, "dividend": 1.50, "weight": 0.10},
    {"symbol": "LUXA", "name": "Luxara Consumer", "sector": "Consumer Discretionary", "subsector": "Specialty Retail", "beta": 1.10, "alpha": 0.015, "idio": 0.0090, "target_price": 205.0, "dividend": 2.00, "weight": 0.09},
    {"symbol": "AERX", "name": "Aeronex Robotics", "sector": "Industrials", "subsector": "Industrial Automation", "beta": 0.95, "alpha": 0.025, "idio": 0.0095, "target_price": 88.0, "dividend": 0.0, "weight": 0.10},
    {"symbol": "MDIX", "name": "Medix Diagnostics", "sector": "Health Care", "subsector": "Diagnostics", "beta": 0.80, "alpha": 0.020, "idio": 0.0070, "target_price": 132.0, "dividend": 0.80, "weight": 0.08},
    {"symbol": "TRRX", "name": "Terranox Materials", "sector": "Materials", "subsector": "Specialty Chemicals", "beta": 1.00, "alpha": 0.010, "idio": 0.0085, "target_price": 61.0, "dividend": 1.30, "weight": 0.08},
    {"symbol": "OMNX", "name": "Omnia Cloud", "sector": "Technology", "subsector": "Cloud Infrastructure", "beta": 1.25, "alpha": 0.035, "idio": 0.0100, "target_price": 174.0, "dividend": 0.0, "weight": 0.10},
]
HOLDING_BY_SYMBOL = {row["symbol"]: row for row in HOLDINGS}

FUNDING = {
    date(2023, 12, 1): [("deposit", 250000.0, "Synthetic demo initial funding")],
    date(2024, 6, 3): [("deposit", 30000.0, "Synthetic demo contribution")],
    date(2025, 1, 2): [("deposit", 20000.0, "Synthetic demo contribution")],
    date(2025, 10, 1): [("withdrawal", -15000.0, "Synthetic demo withdrawal")],
    date(2026, 3, 2): [("deposit", 25000.0, "Synthetic demo contribution")],
}

TRADES = {
    date(2023, 12, 4): [
        ("buy", "NRVA", 30800.0),
        ("buy", "HLXA", 24200.0),
        ("buy", "GRDX", 19800.0),
        ("buy", "FNPX", 24200.0),
        ("buy", "CNSX", 22000.0),
        ("buy", "LUXA", 19800.0),
        ("buy", "AERX", 22000.0),
        ("buy", "MDIX", 17600.0),
        ("buy", "TRRX", 17600.0),
        ("buy", "OMNX", 22000.0),
    ],
    date(2024, 6, 3): [
        ("buy", "NRVA", 12000.0),
        ("buy", "OMNX", 8000.0),
        ("buy", "FNPX", 8000.0),
    ],
    date(2024, 11, 15): [
        ("sell_frac", "LUXA", 0.30),
        ("buy", "AERX", 6000.0),
        ("buy", "MDIX", 4000.0),
    ],
    date(2025, 1, 2): [
        ("buy", "MDIX", 9000.0),
        ("buy", "HLXA", 9000.0),
    ],
    date(2025, 6, 2): [
        ("sell_frac", "NRVA", 0.15),
        ("sell_frac", "OMNX", 0.10),
        ("buy", "FNPX", 9000.0),
        ("buy", "TRRX", 5000.0),
    ],
    date(2026, 3, 2): [
        ("buy", "AERX", 10000.0),
        ("buy", "FNPX", 7000.0),
        ("buy", "NRVA", 6000.0),
    ],
    date(2026, 9, 1): [
        ("sell_frac", "CNSX", 0.12),
        ("buy", "TRRX", 5000.0),
        ("buy", "AERX", 4000.0),
    ],
}

DIVIDEND_DATES = [
    date(2024, 3, 15),
    date(2024, 6, 14),
    date(2024, 9, 13),
    date(2024, 12, 13),
    date(2025, 3, 14),
    date(2025, 6, 13),
    date(2025, 9, 12),
    date(2025, 12, 12),
    date(2026, 3, 13),
    date(2026, 6, 12),
    date(2026, 9, 11),
    date(2026, 12, 11),
]

STRESS_WINDOWS = [
    (date(2008, 9, 15), date(2009, 3, 9), -0.38),
    (date(2020, 2, 19), date(2020, 3, 23), -0.32),
    (date(2022, 1, 3), date(2022, 10, 14), -0.22),
    (date(2013, 5, 22), date(2013, 6, 24), -0.05),
    (date(2015, 8, 10), date(2015, 8, 26), -0.09),
]


def business_days(start: date, end: date) -> list[date]:
    days: list[date] = []
    current = start
    while current <= end:
        if current.weekday() < 5:
            days.append(current)
        current += timedelta(days=1)
    return days


def iso_ts(day: date, hour: int = 21) -> str:
    return f"{day.isoformat()}T{hour:02d}:00:00+00:00"


def add_stress(returns: np.ndarray, dates: list[date]) -> None:
    for start, end, total_log_return in STRESS_WINDOWS:
        indexes = [i for i, day in enumerate(dates) if start <= day <= end]
        if not indexes:
            continue
        segment = returns[indexes]
        returns[indexes] = (
            total_log_return / len(indexes) + 0.35 * (segment - segment.mean())
        )


def generate_prices(dates: list[date]) -> tuple[dict[str, np.ndarray], int]:
    rng = np.random.default_rng(SEED)
    count = len(dates)
    snapshot_idx = dates.index(SNAPSHOT_START)

    market_returns = rng.normal(0.09 / 252, 0.16 / math.sqrt(252), count)
    market_returns[0] = 0.0
    add_stress(market_returns, dates)
    recent = market_returns[snapshot_idx + 1 :]
    market_returns[snapshot_idx + 1 :] = (
        0.28 / len(recent) + 0.75 * (recent - recent.mean())
    )
    market_returns = np.clip(market_returns, -0.12, 0.12)
    market_returns[0] = 0.0

    def from_returns(base: float, returns: np.ndarray) -> np.ndarray:
        local = returns.copy()
        local[0] = 0.0
        return base * np.exp(np.cumsum(local))

    prices: dict[str, np.ndarray] = {}
    prices["SPY"] = np.round(from_returns(141.0, market_returns), 4)
    prices["QQQ"] = np.round(
        from_returns(
            46.0,
            1.15 * market_returns + rng.normal(0.015 / 252, 0.006, count),
        ),
        4,
    )
    prices["IWM"] = np.round(
        from_returns(
            78.0,
            1.05 * market_returns + rng.normal(0.010 / 252, 0.0065, count),
        ),
        4,
    )

    sectors = sorted({row["sector"] for row in HOLDINGS})
    sector_shocks = {
        sector: rng.normal(0.0, 0.0035, count)
        for sector in sectors
    }
    for row in HOLDINGS:
        returns = (
            row["beta"] * market_returns
            + 0.55 * sector_shocks[row["sector"]]
            + rng.normal(row["alpha"] / 252, row["idio"], count)
        )
        returns = np.clip(returns, -0.18, 0.18)
        path = from_returns(100.0, returns)
        scale = row["target_price"] / path[snapshot_idx]
        prices[row["symbol"]] = np.round(path * scale, 2)

    tnx_anchors = [
        (date(2007, 1, 2), 4.70),
        (date(2008, 12, 31), 2.25),
        (date(2012, 7, 25), 1.45),
        (date(2016, 7, 8), 1.40),
        (date(2018, 11, 8), 3.20),
        (date(2020, 3, 9), 0.60),
        (date(2021, 12, 31), 1.50),
        (date(2023, 10, 19), 4.90),
        (date(2024, 12, 31), 4.40),
        (date(2025, 12, 31), 4.20),
        (date(2026, 12, 24), 4.10),
    ]
    anchor_x = np.array([day.toordinal() for day, _ in tnx_anchors], dtype=float)
    anchor_y = np.array([value for _, value in tnx_anchors], dtype=float)
    x = np.array([day.toordinal() for day in dates], dtype=float)
    tnx_level = np.interp(x, anchor_x, anchor_y)
    noise = np.zeros(count)
    for i in range(1, count):
        noise[i] = 0.90 * noise[i - 1] + rng.normal(0.0, 0.015)
    tnx = np.clip(tnx_level + noise, 0.25, 7.0)
    prices["^TNX"] = np.round(tnx, 4)
    prices["^IRX"] = np.round(np.clip(tnx - 0.55 + noise * 0.35, 0.05, 7.0), 4)
    return prices, snapshot_idx


def build(out_dir: Path, force: bool) -> dict:
    out_dir = out_dir.resolve()
    db_path = out_dir / "portfolio.db"
    if db_path == REAL_DB.resolve():
        raise SystemExit(f"Refusing to overwrite the real portfolio database: {db_path}")
    if db_path.exists() and not force:
        raise SystemExit(f"{db_path} already exists; pass --force to overwrite")
    out_dir.mkdir(parents=True, exist_ok=True)
    for suffix in ("", "-wal", "-shm"):
        candidate = Path(f"{db_path}{suffix}")
        if candidate.exists():
            candidate.unlink()

    dates = business_days(HISTORY_START, END_DATE)
    date_index = {day: index for index, day in enumerate(dates)}
    for day in set(FUNDING) | set(TRADES) | set(DIVIDEND_DATES):
        if day not in date_index:
            raise RuntimeError(f"Demo event falls on a non-business day: {day}")

    prices, _ = generate_prices(dates)
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(SCHEMA)
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

        conn.execute(
            "INSERT INTO accounts (account_id, label, currency, is_paper, broker, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (ACCOUNT_ID, "Synthetic Demo Portfolio", "USD", 1, "DEMO", iso_ts(date(2023, 12, 1), 14)),
        )

        meta_rows = [
            (
                row["symbol"],
                row["name"],
                "stock",
                row["sector"],
                row["subsector"],
                "USD",
                iso_ts(END_DATE),
            )
            for row in HOLDINGS
        ]
        meta_rows.extend(
            [
                ("SPY", "Synthetic Broad Market ETF", "etf", "Broad Market", "Large Blend", "USD", iso_ts(END_DATE)),
                ("QQQ", "Synthetic Growth Index ETF", "etf", "Technology", "Large Growth", "USD", iso_ts(END_DATE)),
                ("IWM", "Synthetic Small Cap ETF", "etf", "Broad Market", "Small Blend", "USD", iso_ts(END_DATE)),
                ("^TNX", "Synthetic 10-Year Treasury Yield", "rate", "Rates", "Government", "USD", iso_ts(END_DATE)),
                ("^IRX", "Synthetic 13-Week Treasury Yield", "rate", "Rates", "Government", "USD", iso_ts(END_DATE)),
            ]
        )
        conn.executemany(
            "INSERT INTO instrument_meta (symbol, name, asset_class, sector, subsector, currency, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            meta_rows,
        )

        benchmark_rows = [
            (symbol, day.isoformat(), float(values[index]), "synthetic_demo", iso_ts(day))
            for symbol, values in prices.items()
            for index, day in enumerate(dates)
        ]
        conn.executemany(
            "INSERT INTO benchmark_prices (symbol, date, close, source, fetched_at) VALUES (?, ?, ?, ?, ?)",
            benchmark_rows,
        )

        shares: dict[str, float] = defaultdict(float)
        avg_cost: dict[str, float] = defaultdict(float)
        realized: dict[str, float] = defaultdict(float)
        total_realized = 0.0
        cash = 0.0
        snapshots: list[tuple] = []
        positions_rows: list[tuple] = []
        transaction_rows: list[tuple] = []
        cash_flow_rows: list[tuple] = []
        tx_counter = 0

        def cash_flow(day: date, kind: str, amount: float, description: str, external_id: str, symbol: str | None = None) -> None:
            nonlocal cash
            amount = round(float(amount), 2)
            cash = round(cash + amount, 2)
            cash_flow_rows.append(
                (
                    ACCOUNT_ID,
                    day.isoformat(),
                    kind,
                    symbol,
                    amount,
                    "USD",
                    description,
                    external_id,
                    "manual",
                    iso_ts(day, 13),
                )
            )

        def execute_trade(day: date, symbol: str, side: str, quantity: int) -> None:
            nonlocal cash, total_realized, tx_counter
            if quantity <= 0:
                return
            price = float(prices[symbol][date_index[day]])
            gross = round(quantity * price, 2)
            fee = round(max(1.0, gross * 0.0005), 2)
            if side == "BUY":
                if gross + fee > cash:
                    raise RuntimeError(f"Insufficient cash for {symbol} buy on {day}: {gross + fee} > {cash}")
                cash = round(cash - gross - fee, 2)
                new_shares = shares[symbol] + quantity
                avg_cost[symbol] = round((shares[symbol] * avg_cost[symbol] + gross + fee) / new_shares, 4)
                shares[symbol] = new_shares
                net_amount = round(-(gross + fee), 2)
            else:
                if quantity > shares[symbol]:
                    raise RuntimeError(f"Cannot sell {quantity} {symbol}; only {shares[symbol]} held")
                proceeds = round(gross - fee, 2)
                cash = round(cash + proceeds, 2)
                gain = round((price - avg_cost[symbol]) * quantity - fee, 2)
                realized[symbol] = round(realized[symbol] + gain, 2)
                total_realized = round(total_realized + gain, 2)
                shares[symbol] -= quantity
                net_amount = proceeds

            tx_counter += 1
            transaction_rows.append(
                (
                    ACCOUNT_ID,
                    f"DEMO-TX-{tx_counter:04d}",
                    symbol,
                    "STK",
                    "USD",
                    side,
                    float(quantity),
                    round(price, 2),
                    round(-fee, 2),
                    net_amount,
                    iso_ts(day, 15),
                    "DEMO",
                    1.0,
                    f"DEMO-ORD-{tx_counter:04d}",
                    "manual",
                    iso_ts(day, 15),
                )
            )

        for day in dates:
            if day < date(2023, 12, 1):
                continue

            for kind, amount, description in FUNDING.get(day, []):
                external_id = f"demo-{kind}-{day:%Y%m%d}"
                cash_flow(day, kind, amount, description, external_id)

            if day in DIVIDEND_DATES:
                for row in HOLDINGS:
                    symbol = row["symbol"]
                    if row["dividend"] > 0 and shares[symbol] > 0:
                        amount = round(shares[symbol] * row["dividend"] / 4.0, 2)
                        cash_flow(
                            day,
                            "dividend",
                            amount,
                            "Synthetic quarterly dividend",
                            f"demo-dividend-{day:%Y%m%d}-{symbol}",
                            symbol,
                        )

            day_actions = TRADES.get(day, [])
            for action, symbol, value in day_actions:
                if action == "sell_frac":
                    quantity = int(math.floor(shares[symbol] * value))
                    execute_trade(day, symbol, "SELL", quantity)
            for action, symbol, value in day_actions:
                if action == "buy":
                    price = float(prices[symbol][date_index[day]])
                    quantity = int(value // price)
                    while quantity > 0:
                        gross = round(quantity * price, 2)
                        fee = round(max(1.0, gross * 0.0005), 2)
                        if gross + fee <= cash:
                            break
                        quantity -= 1
                    execute_trade(day, symbol, "BUY", quantity)

            if day < SNAPSHOT_START:
                continue

            gross_position_value = 0.0
            unrealized_pnl = 0.0
            position_snapshot: list[tuple] = []
            for row in HOLDINGS:
                symbol = row["symbol"]
                quantity = shares[symbol]
                if quantity <= 0:
                    continue
                price = float(prices[symbol][date_index[day]])
                market_value = round(quantity * price, 2)
                unrealized = round((price - avg_cost[symbol]) * quantity, 2)
                gross_position_value = round(gross_position_value + market_value, 2)
                unrealized_pnl = round(unrealized_pnl + unrealized, 2)
                position_snapshot.append(
                    (
                        ACCOUNT_ID,
                        day.isoformat(),
                        symbol,
                        "STK",
                        "USD",
                        "DEMO",
                        0,
                        float(quantity),
                        round(avg_cost[symbol], 4),
                        round(price, 2),
                        market_value,
                        unrealized,
                        round(realized[symbol], 2),
                        1.0,
                        "stock",
                        "manual",
                        iso_ts(day),
                    )
                )
            positions_rows.extend(position_snapshot)
            net_liquidation = round(cash + gross_position_value, 2)
            snapshots.append(
                (
                    ACCOUNT_ID,
                    day.isoformat(),
                    net_liquidation,
                    round(cash, 2),
                    gross_position_value,
                    unrealized_pnl,
                    round(total_realized, 2),
                    0.0,
                    "USD",
                    "manual",
                    iso_ts(day),
                )
            )

        conn.executemany(
            "INSERT INTO account_snapshots (account_id, as_of, net_liquidation, cash, gross_position_value, unrealized_pnl, realized_pnl, accrued_cash, currency, source, ingested_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            snapshots,
        )
        conn.executemany(
            "INSERT INTO positions (account_id, as_of, symbol, sec_type, currency, exchange, con_id, position, avg_cost, market_price, market_value, unrealized_pnl, realized_pnl, multiplier, asset_class, source, ingested_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            positions_rows,
        )
        conn.executemany(
            "INSERT INTO transactions (account_id, exec_id, symbol, sec_type, currency, side, quantity, price, commission, net_amount, trade_time, exchange, multiplier, order_id, source, ingested_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            transaction_rows,
        )
        conn.executemany(
            "INSERT INTO cash_flows (account_id, flow_date, kind, symbol, amount, currency, description, external_id, source, ingested_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            cash_flow_rows,
        )
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise RuntimeError(f"SQLite integrity check failed: {integrity}")
        conn.commit()

        latest = conn.execute(
            "SELECT as_of, net_liquidation, cash FROM account_snapshots WHERE account_id=? ORDER BY as_of DESC LIMIT 1",
            (ACCOUNT_ID,),
        ).fetchone()
        latest_weights = {
            symbol: round(market_value / latest[1] * 100, 2)
            for symbol, market_value in conn.execute(
                "SELECT symbol, market_value FROM positions WHERE account_id=? AND as_of=? ORDER BY market_value DESC",
                (ACCOUNT_ID, latest[0]),
            )
        }
        counts = {
            "snapshots": len(snapshots),
            "positions": len(positions_rows),
            "transactions": len(transaction_rows),
            "cash_flows": len(cash_flow_rows),
            "benchmark_prices": len(benchmark_rows),
        }
    finally:
        conn.close()

    return {
        "db_path": str(db_path),
        "as_of": latest[0],
        "final_nav": latest[1],
        "final_cash": latest[2],
        "latest_weights_pct": latest_weights,
        "counts": counts,
        "account_id": ACCOUNT_ID,
        "tickers": [row["symbol"] for row in HOLDINGS],
        "benchmarks": sorted(prices),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, help="Directory for the temporary demo database")
    parser.add_argument("--force", action="store_true", help="Overwrite an existing demo database in --data-dir")
    args = parser.parse_args()
    out_dir = args.data_dir or Path(tempfile.mkdtemp(prefix="portfolio-demo-"))
    summary = build(out_dir, args.force)
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
