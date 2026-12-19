"""SQLite storage for the Phase 1 portfolio tracker.

SQLite is the transactional "book of record" (positions, transactions, cash
flows, daily snapshots). Research notebooks export it to Parquet and query it
with DuckDB, mirroring DATABANK's medallion workflow. Nothing here computes
risk models — that is intentionally left to the user in ``research/``.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from .config import SETTINGS

SCHEMA = """
PRAGMA journal_mode=WAL;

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
    as_of                TEXT NOT NULL,          -- YYYY-MM-DD (market date)
    net_liquidation      REAL,
    cash                 REAL,
    gross_position_value REAL,
    unrealized_pnl       REAL,
    realized_pnl         REAL,
    accrued_cash         REAL,
    currency             TEXT,
    source               TEXT NOT NULL,          -- ibkr_sync | statement_import | manual
    ingested_at          TEXT NOT NULL,
    UNIQUE(account_id, as_of)
);

CREATE TABLE IF NOT EXISTS positions (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id     TEXT NOT NULL,
    as_of          TEXT NOT NULL,                -- YYYY-MM-DD
    symbol         TEXT NOT NULL,
    sec_type       TEXT,
    currency       TEXT,
    exchange       TEXT,
    con_id         INTEGER,
    position       REAL,
    avg_cost       REAL,
    market_price   REAL,
    market_value   REAL,
    unrealized_pnl REAL,
    realized_pnl   REAL,
    multiplier     REAL,
    asset_class    TEXT,                          -- stock|etf|future|option|cash|other
    source         TEXT,
    ingested_at    TEXT,
    UNIQUE(account_id, as_of, symbol, sec_type, currency)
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
    flow_date   TEXT NOT NULL,                   -- YYYY-MM-DD
    kind        TEXT NOT NULL,                   -- deposit|withdrawal|dividend|interest|fee|tax|other
    symbol      TEXT,
    amount      REAL NOT NULL,                   -- signed, in account currency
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

CREATE INDEX IF NOT EXISTS idx_snapshots_account_date
    ON account_snapshots(account_id, as_of);
CREATE INDEX IF NOT EXISTS idx_positions_account_date
    ON positions(account_id, as_of);
CREATE INDEX IF NOT EXISTS idx_cashflows_account_date
    ON cash_flows(account_id, flow_date);
CREATE INDEX IF NOT EXISTS idx_transactions_account_time
    ON transactions(account_id, trade_time);
"""


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@contextmanager
def connect(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    path = str(db_path or SETTINGS.db_path)
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path | None = None) -> None:
    Path(db_path or SETTINGS.db_path).parent.mkdir(parents=True, exist_ok=True)
    with connect(db_path) as conn:
        conn.executescript(SCHEMA)


def latest_account(conn: sqlite3.Connection) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM accounts ORDER BY created_at DESC LIMIT 1"
    ).fetchone()


def table_counts(conn: sqlite3.Connection) -> dict[str, int]:
    counts: dict[str, int] = {}
    for table in (
        "accounts",
        "account_snapshots",
        "positions",
        "transactions",
        "cash_flows",
        "sync_runs",
        "benchmark_prices",
    ):
        try:
            counts[table] = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        except sqlite3.Error:
            counts[table] = 0
    return counts
