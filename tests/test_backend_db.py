import sqlite3

from backend.app.db import SCHEMA_VERSION, init_db, normalize_cash_flow_signs

OLD_POSITIONS = """
CREATE TABLE positions (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id     TEXT NOT NULL,
    as_of          TEXT NOT NULL,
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
    asset_class    TEXT,
    source         TEXT,
    ingested_at    TEXT,
    UNIQUE(account_id, as_of, symbol, sec_type, currency)
);
"""


def test_positions_migration_preserves_rows_and_allows_distinct_contracts(tmp_path):
    path = tmp_path / "legacy.db"
    conn = sqlite3.connect(path)
    conn.executescript(OLD_POSITIONS)
    conn.execute(
        """INSERT INTO positions(account_id, as_of, symbol, sec_type, currency,
               con_id, position, market_value, source)
           VALUES ('A1', '2026-01-02', 'AAPL', 'STK', 'USD', 111, 10, 1500, 'ibkr_sync')"""
    )
    conn.commit()
    conn.close()

    init_db(path)

    conn = sqlite3.connect(path)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    rows = conn.execute("SELECT symbol, con_id, market_value FROM positions").fetchall()
    assert rows == [("AAPL", 111, 1500)]

    # Two option contracts on the same underlying must now coexist.
    for con_id, strike in ((201, 5.0), (202, 7.0)):
        conn.execute(
            """INSERT INTO positions(account_id, as_of, symbol, sec_type, currency,
                   con_id, position, market_value, multiplier, asset_class)
               VALUES ('A1', '2026-01-02', 'AAPL', 'OPT', 'USD', ?, 1, ?, 100, 'option')""",
            (con_id, strike * 100),
        )
    conn.commit()
    stored = conn.execute(
        "SELECT con_id FROM positions WHERE sec_type='OPT' ORDER BY con_id"
    ).fetchall()
    assert stored == [(201,), (202,)]
    conn.close()


def test_positions_migration_deduplicates_conflicting_legacy_rows(tmp_path):
    path = tmp_path / "dups.db"
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE positions (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            account_id     TEXT NOT NULL,
            as_of          TEXT NOT NULL,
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
            asset_class    TEXT,
            source         TEXT,
            ingested_at    TEXT
        );
        INSERT INTO positions(account_id, as_of, symbol, sec_type, currency,
                              con_id, position, market_value)
        VALUES ('A1', '2026-01-02', 'AAPL', 'STK', 'USD', 111, 10, 1500),
               ('A1', '2026-01-02', 'AAPL', 'STK', 'USD', 111, 12, 1800),
               ('A1', '2026-01-02', 'MSFT', 'STK', 'USD', NULL, 5, 900),
               ('A1', '2026-01-02', 'MSFT', 'STK', 'USD', 0, 6, 1000);
        """
    )
    conn.commit()
    conn.close()

    init_db(path)

    conn = sqlite3.connect(path)
    rows = conn.execute(
        "SELECT symbol, con_id, position, market_value FROM positions ORDER BY symbol"
    ).fetchall()
    # The latest row wins for each identity; con_id NULL becomes 0.
    assert rows == [("AAPL", 111, 12, 1800), ("MSFT", 0, 6, 1000)]
    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    conn.close()


def test_init_db_is_idempotent(tmp_path):
    path = tmp_path / "twice.db"
    init_db(path)
    init_db(path)
    conn = sqlite3.connect(path)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"positions", "journal_entries", "account_snapshots"} <= tables
    conn.close()


def test_cash_flow_sign_normalization_is_idempotent(tmp_path):
    path = tmp_path / "flows.db"
    init_db(path)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executemany(
        """INSERT INTO cash_flows(account_id, flow_date, kind, amount, external_id)
           VALUES ('A1', '2026-01-02', ?, ?, ?)""",
        [
            ("withdrawal", 500.0, "w1"),
            ("withdrawal", -250.0, "w2"),
            ("deposit", 1000.0, "d1"),
            ("dividend", -3.0, "v1"),
        ],
    )
    first = normalize_cash_flow_signs(conn)
    second = normalize_cash_flow_signs(conn)
    assert first == 1
    assert second == 0
    amounts = {
        row["external_id"]: row["amount"]
        for row in conn.execute("SELECT external_id, amount FROM cash_flows")
    }
    assert amounts == {"w1": -500.0, "w2": -250.0, "d1": 1000.0, "v1": -3.0}
    conn.close()


def test_init_db_migrates_legacy_cash_flow_signs(tmp_path):
    path = tmp_path / "legacy_flows.db"
    init_db(path)
    conn = sqlite3.connect(path)
    conn.executemany(
        """INSERT INTO cash_flows(account_id, flow_date, kind, amount, external_id)
           VALUES ('A1', '2026-01-02', ?, ?, ?)""",
        [
            ("withdrawal", 500, "w1"),
            ("fee", 4.5, "f1"),
            ("tax", 2.0, "t1"),
            ("dividend", -3.0, "v1"),
        ],
    )
    conn.execute("PRAGMA user_version=1")
    conn.commit()
    conn.close()

    init_db(path)

    conn = sqlite3.connect(path)
    amounts = dict(conn.execute("SELECT external_id, amount FROM cash_flows").fetchall())
    assert amounts == {
        "w1": -500.0,
        "f1": -4.5,
        "t1": -2.0,
        "v1": -3.0,  # dividends keep their stored sign: the old sign is unrecoverable
    }
    assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    conn.close()


def test_positions_migration_adds_con_id_when_the_old_schema_lacks_it(tmp_path):
    path = tmp_path / "pre_conid.db"
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE positions (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            account_id     TEXT NOT NULL,
            as_of          TEXT NOT NULL,
            symbol         TEXT NOT NULL,
            sec_type       TEXT,
            currency       TEXT,
            exchange       TEXT,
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
            UNIQUE(account_id, as_of, symbol, sec_type, currency)
        );
        INSERT INTO positions(account_id, as_of, symbol, sec_type, currency,
                              position, market_value, source)
        VALUES ('A1', '2026-01-02', 'AAPL', 'STK', 'USD', 10, 1500, 'ibkr_sync');
        """
    )
    conn.commit()
    conn.close()

    init_db(path)

    conn = sqlite3.connect(path)
    assert conn.execute("SELECT symbol, con_id, market_value FROM positions").fetchall() == [
        ("AAPL", 0, 1500)
    ]
    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    conn.close()
