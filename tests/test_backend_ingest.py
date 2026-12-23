import sqlite3

from backend.app.db import SCHEMA, latest_account
from backend.app.ingest import _insert_transactions, _upsert_positions

NOW = "2026-01-02T00:00:00+00:00"


def _position(symbol, value, con_id=0, sec_type="STK"):
    return {
        "symbol": symbol,
        "sec_type": sec_type,
        "currency": "USD",
        "exchange": "SMART",
        "con_id": con_id,
        "position": 1.0,
        "avg_cost": value,
        "market_price": value,
        "market_value": value,
        "unrealized_pnl": 0.0,
        "realized_pnl": 0.0,
        "multiplier": None,
        "asset_class": "stock",
    }


def _conn():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def test_same_day_resync_removes_closed_positions():
    conn = _conn()
    _upsert_positions(conn, "A1", "2026-01-02", [_position("AAA", 100), _position("BBB", 200)], NOW)
    _upsert_positions(conn, "A1", "2026-01-02", [_position("AAA", 100)], NOW)
    symbols = [row["symbol"] for row in conn.execute("SELECT symbol FROM positions")]
    assert symbols == ["AAA"]
    conn.close()


def test_distinct_contracts_on_same_underlying_are_kept():
    conn = _conn()
    _upsert_positions(
        conn,
        "A1",
        "2026-01-02",
        [_position("AAPL", 500, con_id=111, sec_type="OPT"), _position("AAPL", 700, con_id=222, sec_type="OPT")],
        NOW,
    )
    rows = conn.execute("SELECT con_id FROM positions ORDER BY con_id").fetchall()
    assert [row["con_id"] for row in rows] == [111, 222]
    conn.close()


def test_imported_positions_are_not_deleted_by_sync():
    conn = _conn()
    conn.execute(
        """INSERT INTO positions(account_id, as_of, symbol, sec_type, currency, con_id,
               position, market_value, source, ingested_at)
           VALUES ('A1', '2026-01-02', 'OLD', 'STK', 'USD', 0, 1, 50, 'statement_import', ?)""",
        (NOW,),
    )
    _upsert_positions(conn, "A1", "2026-01-02", [_position("AAA", 100)], NOW)
    symbols = sorted(row["symbol"] for row in conn.execute("SELECT symbol FROM positions"))
    assert symbols == ["AAA", "OLD"]
    conn.close()


def test_transaction_net_amount_includes_commission():
    conn = _conn()
    _insert_transactions(
        conn,
        "A1",
        [
            {
                "exec_id": "e1",
                "side": "BUY",
                "quantity": 10,
                "price": 100,
                "multiplier": 1,
                "commission": -1.5,
            },
            {
                "exec_id": "e2",
                "side": "SELL",
                "quantity": 10,
                "price": 110,
                "multiplier": 1,
                "commission": -1.5,
            },
        ],
        NOW,
    )
    rows = conn.execute("SELECT exec_id, net_amount FROM transactions ORDER BY exec_id").fetchall()
    assert rows[0]["net_amount"] == -1001.5
    assert rows[1]["net_amount"] == 1098.5
    conn.close()


def test_latest_account_prefers_newest_snapshot():
    conn = _conn()
    conn.execute("INSERT INTO accounts(account_id, currency, created_at) VALUES ('DU1','USD','2026-01-01')")
    conn.execute("INSERT INTO accounts(account_id, currency, created_at) VALUES ('U1','USD','2026-01-05')")
    conn.execute(
        "INSERT INTO account_snapshots(account_id, as_of, net_liquidation, source, ingested_at) VALUES ('DU1','2026-02-01',500,'sync','x')"
    )
    conn.execute(
        "INSERT INTO account_snapshots(account_id, as_of, net_liquidation, source, ingested_at) VALUES ('U1','2026-01-06',100,'sync','x')"
    )
    assert latest_account(conn)["account_id"] == "DU1"
    conn.close()
