import sqlite3

import pytest

from backend.app.db import SCHEMA
from backend.app.queries import reconcile_snapshot


def _book(netliq, cash, accrued, positions):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    conn.execute("INSERT INTO accounts(account_id, currency, created_at) VALUES ('U1','USD','2026-01-01')")
    conn.execute(
        """INSERT INTO account_snapshots(account_id, as_of, net_liquidation, cash, accrued_cash,
               currency, source, ingested_at)
           VALUES ('U1','2026-01-02',?,?,?,'USD','manual','x')""",
        (netliq, cash, accrued),
    )
    for i, (symbol, asset_class, value, pnl) in enumerate(positions):
        conn.execute(
            """INSERT INTO positions(account_id, as_of, symbol, sec_type, currency, con_id,
                   position, market_value, unrealized_pnl, asset_class, source, ingested_at)
               VALUES ('U1','2026-01-02',?,'STK','USD',?,1,?,?,?,'manual','x')""",
            (symbol, i, value, pnl, asset_class),
        )
    return conn


def test_equity_book_reconciles_with_accrued_cash():
    conn = _book(1040.0, 400.0, 40.0, [("AAA", "stock", 600.0, 0.0)])
    result = reconcile_snapshot(conn, "U1")
    assert result["status"] == "ok"
    assert result["residual"] == pytest.approx(0.0)
    conn.close()


def test_futures_pnl_already_in_cash_is_detected():
    # Paper-account pattern: netliq = cash + equity + accrued, futures P&L is
    # not added on top.
    conn = _book(500.0, 500.0, 0.0, [("MES", "future", 50000.0, -120.0)])
    result = reconcile_snapshot(conn, "U1")
    assert result["assumption"] == "futures_pnl_in_cash"
    assert result["residual"] == pytest.approx(0.0)
    assert result["status"] == "ok"
    conn.close()


def test_futures_pnl_separate_variant_is_selected_when_needed():
    conn = _book(380.0, 500.0, 0.0, [("MES", "future", 50000.0, -120.0)])
    result = reconcile_snapshot(conn, "U1")
    assert result["assumption"] == "futures_pnl_separate"
    assert result["residual"] == pytest.approx(0.0)
    conn.close()


def test_residual_above_tolerance_is_a_warning():
    conn = _book(1200.0, 500.0, 0.0, [("AAA", "stock", 600.0, 0.0)])
    result = reconcile_snapshot(conn, "U1")
    assert result["status"] == "warn"
    assert result["residual"] == pytest.approx(100.0)
    conn.close()


def test_missing_snapshot_is_explicit():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    result = reconcile_snapshot(conn, "U1")
    assert result["available"] is False
    conn.close()
