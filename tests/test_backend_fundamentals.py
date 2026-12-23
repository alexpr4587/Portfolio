import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.db import SCHEMA  # noqa: E402
from backend.app.fundamentals import build_fundamentals  # noqa: E402


@pytest.fixture()
def book(tmp_path):
    conn = sqlite3.connect(tmp_path / "book.db")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    conn.execute(
        "INSERT INTO accounts(account_id, currency, created_at) VALUES ('A1', 'USD', '2026-01-01')"
    )
    conn.execute(
        """INSERT INTO account_snapshots(account_id, as_of, net_liquidation, cash, currency, source, ingested_at)
           VALUES ('A1', '2026-01-02', 1000.0, 400.0, 'USD', 'manual', '2026-01-02')"""
    )
    rows = [
        ("AAA", "stock", 10.0, 50.0, 600.0, 100.0),
        ("BBB", "etf", 4.0, 100.0, 400.0, -50.0),
    ]
    for symbol, asset_class, qty, cost, value, pnl in rows:
        conn.execute(
            """INSERT INTO positions(account_id, as_of, symbol, sec_type, currency, position,
                   avg_cost, market_price, market_value, unrealized_pnl, asset_class, source, ingested_at)
               VALUES ('A1', '2026-01-02', ?, 'STK', 'USD', ?, ?, ?, ?, ?, ?, 'manual', '2026-01-02')""",
            (symbol, qty, cost, value / qty, value, pnl, asset_class),
        )
    conn.execute(
        "INSERT INTO instrument_meta(symbol, sector) VALUES ('AAA', 'Technology')"
    )
    conn.execute(
        """INSERT INTO cash_flows(account_id, flow_date, kind, symbol, amount, external_id)
           VALUES ('A1', '2026-01-02', 'dividend', 'BBB', 12.0, 'd1')"""
    )
    yield conn
    conn.close()


def test_book_derived_holding_metrics(book, tmp_path):
    settings = SimpleNamespace(databank_dir=tmp_path / "lake")
    result = build_fundamentals(book, settings)
    assert result["has_data"] is True
    holdings = {row["symbol"]: row for row in result["holdings"]}
    assert holdings["AAA"]["weight"] == pytest.approx(0.6)
    assert holdings["AAA"]["unrealized_return"] == pytest.approx(600 / 500 - 1)
    assert holdings["BBB"]["dividends_received"] == pytest.approx(12.0)
    assert result["summary"]["cost_basis"] == pytest.approx(900.0)
    assert result["summary"]["unrealized_pnl"] == pytest.approx(50.0)
    assert result["summary"]["dividend_payers"] == ["BBB"]
    assert result["summary"]["yield_on_cost"] == pytest.approx(12.0 / 900.0)
    assert result["concentration"]["hhi"] == pytest.approx(0.36 + 0.16)


def test_missing_fundamentals_source_is_explicit(book, tmp_path):
    settings = SimpleNamespace(databank_dir=tmp_path / "lake")
    result = build_fundamentals(book, settings)
    assert result["sources"]["databank_fundamentals"]["available"] is False
    assert result["sources"]["ibkr_fundamentals"]["available"] is False
    assert result["sources"]["statement_metrics"]["available"] is False
    assert any("fundamentals source" in warning for warning in result["coverage"]["warnings"])


def test_no_book_returns_empty_state(tmp_path):
    conn = sqlite3.connect(tmp_path / "empty.db")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    settings = SimpleNamespace(databank_dir=tmp_path / "lake")
    result = build_fundamentals(conn, settings)
    assert result["has_data"] is False
    conn.close()
