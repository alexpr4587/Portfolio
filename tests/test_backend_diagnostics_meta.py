"""Diagnostics contracts: empty states must carry exact counts/dates."""

import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from backend.app import optimizer  # noqa: E402
from backend.app.db import SCHEMA  # noqa: E402
from backend.app.queries import positions_view, snapshot_diagnostics  # noqa: E402
from backend.app.risk import build_risk  # noqa: E402
from seed_instrument_meta import INSTRUMENT_META, LIVE_BOOK_SYMBOLS, seed  # noqa: E402


def _conn():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    conn.execute(
        "INSERT INTO accounts(account_id, currency, created_at) VALUES ('U1','USD','2026-01-01')"
    )
    for day, nav in (("2026-12-19", 1000.0), ("2026-12-24", 1010.0)):
        conn.execute(
            "INSERT INTO account_snapshots(account_id, as_of, net_liquidation, cash,"
            " gross_position_value, accrued_cash, currency, source, ingested_at)"
            " VALUES ('U1',?, ?, 25.0, 985.0, 0.0, 'USD', 'manual', 'x')",
            (day, nav),
        )
    conn.execute(
        """INSERT INTO positions(account_id, as_of, symbol, sec_type, currency, con_id,
               position, market_price, market_value, asset_class, source, ingested_at)
           VALUES ('U1','2026-12-24','AAA','STK','USD',1,1,985,985,'stock','manual','x')"""
    )
    return conn


def test_snapshot_diagnostics_exact_counts():
    conn = _conn()
    diag = snapshot_diagnostics(conn, "U1")
    assert diag["snapshots"] == 2
    assert diag["snapshot_dates"] == ["2026-12-19", "2026-12-24"]
    assert snapshot_diagnostics(conn, None)["snapshots"] == 0
    conn.close()


def test_construction_insufficient_history_diagnostics(tmp_path, monkeypatch):
    def fake_matrix(conn, databank_dir, account_id, symbols, start, end, min_obs=20):
        return {
            "symbols": ["AAA"],
            "excluded": [],
            "dates": [f"d{i}" for i in range(5)],
            "matrix": np.zeros((5, 1)),
            "reason": None,
            "history_coverage": {"AAA": {"points": 6, "first": "2026-12-01", "last": "2026-12-24"}},
        }

    monkeypatch.setattr(optimizer, "live_return_matrix", fake_matrix)
    monkeypatch.setattr(
        optimizer,
        "sync_missing_prices",
        lambda *a, **k: {"backfilled": [], "still_missing": [], "network_used": False, "errors": {}},
    )
    conn = _conn()
    result = optimizer.build_construction(conn, SimpleNamespace(databank_dir=tmp_path))
    assert result["schemes"] == []
    assert result["diagnostics"]["snapshots"] == 2
    assert result["diagnostics"]["required_common_return_dates"] == 60
    assert result["diagnostics"]["common_return_dates"] == 5
    assert result["current"]["weights"] == {"AAA": 1.0}
    conn.close()


def test_risk_no_account_diagnostics(tmp_path):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    result = build_risk(conn, SimpleNamespace(databank_dir=tmp_path, default_benchmark="SPY"))
    assert result["has_data"] is False
    assert result["diagnostics"]["snapshots"] == 0
    assert result["diagnostics"]["min_returns"] == 30
    conn.close()


def test_seed_covers_live_book_and_is_idempotent():
    assert set(LIVE_BOOK_SYMBOLS) <= set(INSTRUMENT_META)
    for symbol in LIVE_BOOK_SYMBOLS:
        name, asset_class, sector, subsector, currency = INSTRUMENT_META[symbol]
        assert all([name, asset_class, sector, subsector, currency]), symbol
        assert asset_class in {"stock", "etf"}
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    seed(conn, "2026-12-26T00:00:00+00:00")
    seed(conn, "2026-12-26T00:00:00+00:00")
    assert conn.execute("SELECT COUNT(*) FROM instrument_meta").fetchone()[0] == len(INSTRUMENT_META)
    conn.close()


def test_positions_summary_reconciles_gross_cash_residual():
    conn = _conn()
    view = positions_view(conn)
    summary = view["summary"]
    assert summary["invested_value"] == 985.0
    assert summary["cash"] == 25.0
    assert summary["residual"] == 0.0  # 1010 - 985 - 25 - 0
    conn.close()
