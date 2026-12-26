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
    con_id         INTEGER NOT NULL DEFAULT 0,   -- IBKR contract id; 0 = unknown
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
    flow_date   TEXT NOT NULL,                   -- YYYY-MM-DD
    kind        TEXT NOT NULL,                   -- deposit|withdrawal|dividend|interest|fee|tax|other
    symbol      TEXT,
    amount      REAL NOT NULL,                   -- signed cash impact: deposit>0, withdrawal/fee/tax<0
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
    entry_date  TEXT NOT NULL,                    -- YYYY-MM-DD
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


POSITIONS_COLUMNS = """
    id, account_id, as_of, symbol, sec_type, currency, exchange, con_id,
    position, avg_cost, market_price, market_value, unrealized_pnl,
    realized_pnl, multiplier, asset_class, source, ingested_at
"""

SCHEMA_VERSION = 3


def _positions_unique_columns(conn: sqlite3.Connection) -> list[str] | None:
    """Columns of the unique index on positions, or None if the table is absent."""
    indexes = conn.execute("PRAGMA index_list(positions)").fetchall()
    if not indexes:
        return None
    for index in indexes:
        if not index["unique"]:
            continue
        columns = [row["name"] for row in conn.execute(f'PRAGMA index_info("{index["name"]}")')]
        return columns
    return None


def normalize_cash_flow_signs(conn: sqlite3.Connection) -> int:
    """Bring legacy ``cash_flows`` rows onto the signed cash-impact convention.

    Older imports stored every kind except ``other`` as a positive magnitude
    with the direction only in ``kind``. The canonical convention is
    deposit > 0, withdrawal/fee/tax < 0, dividend/interest/other signed.
    Deposit, withdrawal, fee and tax are normalised here; dividend/interest
    keep their stored value because the old importer discarded their sign and
    it cannot be recovered from the row. Idempotent: rows already in canonical
    form are untouched. Returns the number of rows changed.
    """
    changed = 0
    changed += max(
        conn.execute(
            "UPDATE cash_flows SET amount = -ABS(amount) WHERE kind='withdrawal' AND amount > 0"
        ).rowcount,
        0,
    )
    changed += max(
        conn.execute(
            "UPDATE cash_flows SET amount = ABS(amount) WHERE kind='deposit' AND amount < 0"
        ).rowcount,
        0,
    )
    changed += max(
        conn.execute(
            "UPDATE cash_flows SET amount = -ABS(amount) "
            "WHERE kind IN ('fee', 'tax') AND amount > 0"
        ).rowcount,
        0,
    )
    return changed


def _migrate(conn: sqlite3.Connection) -> None:
    """Apply schema migrations for databases created by older versions."""
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version >= SCHEMA_VERSION:
        return

    # v1: positions identity must include con_id, otherwise two contracts on the
    # same underlying (options/futures) collapse into one row.
    has_positions = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='positions'"
    ).fetchone()
    if has_positions:
        # Databases predating con_id exist in the wild; the rebuild below reads
        # it, so add it (0 = unknown) before touching the unique index.
        existing = {row["name"] for row in conn.execute("PRAGMA table_info(positions)")}
        if "con_id" not in existing:
            conn.execute(
                "ALTER TABLE positions ADD COLUMN con_id INTEGER NOT NULL DEFAULT 0"
            )
    columns = _positions_unique_columns(conn)
    if has_positions and (columns is None or "con_id" not in columns):
        conn.execute("ALTER TABLE positions RENAME TO positions_legacy")
        conn.execute(
            """
            CREATE TABLE positions (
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
            )
            """
        )
        conn.execute(
            f"""
            INSERT OR REPLACE INTO positions ({POSITIONS_COLUMNS})
            SELECT id, account_id, as_of, symbol, sec_type, currency, exchange,
                   COALESCE(con_id, 0), position, avg_cost, market_price,
                   market_value, unrealized_pnl, realized_pnl, multiplier,
                   asset_class, source, ingested_at
            FROM positions_legacy
            ORDER BY id
            """
        )
        conn.execute("DROP TABLE positions_legacy")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_positions_account_date ON positions(account_id, as_of)"
        )

    # v2: cash_flows.amount is the signed cash impact for every kind.
    normalize_cash_flow_signs(conn)

    # v3: instrument_meta.subsector (sector-level views were too coarse to
    # distinguish e.g. Application Software from Semiconductors).
    has_meta = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='instrument_meta'"
    ).fetchone()
    if has_meta:
        meta_columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(instrument_meta)")
        }
        if "subsector" not in meta_columns:
            conn.execute("ALTER TABLE instrument_meta ADD COLUMN subsector TEXT")

    conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")


def init_db(db_path: Path | None = None) -> None:
    Path(db_path or SETTINGS.db_path).parent.mkdir(parents=True, exist_ok=True)
    with connect(db_path) as conn:
        conn.executescript(SCHEMA)
        _migrate(conn)


def latest_account(conn: sqlite3.Connection) -> sqlite3.Row | None:
    """Account with the most recent snapshot, tie-broken by creation time.

    Choosing by ``created_at`` alone shows the wrong book as soon as a second
    account exists (paper + live) or an older account syncs more recently.
    """
    return conn.execute(
        """
        SELECT a.*
        FROM accounts a
        LEFT JOIN (
            SELECT account_id, MAX(as_of) AS last_as_of
            FROM account_snapshots GROUP BY account_id
        ) s ON s.account_id = a.account_id
        ORDER BY COALESCE(s.last_as_of, '') DESC, a.created_at DESC
        LIMIT 1
        """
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
