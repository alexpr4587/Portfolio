import sqlite3
from types import SimpleNamespace

import numpy as np

from backend.app import optimizer
from backend.app.db import SCHEMA


def _conn(positions):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    conn.execute("INSERT INTO accounts(account_id, currency, created_at) VALUES ('U1','USD','2026-01-01')")
    conn.execute(
        "INSERT INTO account_snapshots(account_id, as_of, net_liquidation, source, ingested_at)"
        " VALUES ('U1','2026-12-19',1000,'manual','x')"
    )
    for i, (symbol, value) in enumerate(positions):
        conn.execute(
            """INSERT INTO positions(account_id, as_of, symbol, sec_type, currency, con_id,
                   position, market_price, market_value, asset_class, source, ingested_at)
               VALUES ('U1','2026-12-19',?,'STK','USD',?,1,?,?,'stock','manual','x')""",
            (symbol, i + 1, value, value),
        )
    return conn


def _fake_matrix(universe):
    def fake(conn, databank_dir, account_id, symbols, start, end, min_obs=20):
        available = [s for s in symbols if s in universe]
        excluded = [s for s in symbols if s not in available]
        if len(available) < 2:
            return {
                "symbols": available,
                "excluded": excluded,
                "dates": [],
                "matrix": np.empty((0, 0)),
                "reason": "Need at least 2 symbols with 20+ returns.",
            }
        rng = np.random.default_rng(0)
        matrix = rng.normal(0.0005, 0.01, size=(120, len(available)))
        return {
            "symbols": available,
            "excluded": excluded,
            "dates": [f"d{i:03d}" for i in range(120)],
            "matrix": matrix,
            "reason": None,
        }

    return fake


def test_book_weights_accumulate_and_cap_warning(monkeypatch, tmp_path):
    monkeypatch.setattr(optimizer, "live_return_matrix", _fake_matrix(["AAA", "BBB"]))
    conn = _conn([("AAA", 60.0), ("AAA", 30.0), ("BBB", 10.0)])
    result = optimizer.build_construction(
        conn, SimpleNamespace(databank_dir=tmp_path), max_weight=0.1
    )
    assert result["current"]["weights"]["AAA"] == 0.9
    assert result["current"]["weights"]["BBB"] == 0.1
    assert result["book_coverage"]["included_share"] == 1.0
    assert result["max_weight"] == {"requested": 0.1, "effective": 1.0}
    assert any("infeasible" in note for note in result["notes"])
    conn.close()


def test_coverage_reports_excluded_value(monkeypatch, tmp_path):
    monkeypatch.setattr(optimizer, "live_return_matrix", _fake_matrix(["AAA", "BBB"]))
    conn = _conn([("AAA", 60.0), ("BBB", 10.0), ("DDD", 30.0)])
    result = optimizer.build_construction(conn, SimpleNamespace(databank_dir=tmp_path))
    coverage = result["book_coverage"]
    assert coverage["excluded_symbols"] == ["DDD"]
    assert coverage["included_value"] == 70.0
    assert coverage["total_value"] == 100.0
    assert coverage["included_share"] == 0.7
    assert coverage["holdings_included"] == 2
    assert coverage["holdings_total"] == 3
    assert coverage["backfilled_symbols"] == []
    assert set(coverage["still_missing_symbols"]) == {"AAA", "BBB", "DDD"}
    conn.close()


def test_book_coverage_reports_backfilled_and_still_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(optimizer, "live_return_matrix", _fake_matrix(["AAA", "BBB"]))
    seen = {}

    def fake_sync(*args, **kwargs):
        seen.update(kwargs)
        return {
            "requested": ["AAA", "BBB", "DDD"],
            "backfilled": ["DDD"],
            "still_missing": ["AAA", "BBB"],
            "errors": {},
            "network_used": True,
        }

    monkeypatch.setattr(optimizer, "sync_missing_prices", fake_sync)
    conn = _conn([("AAA", 60.0), ("BBB", 10.0), ("DDD", 30.0)])
    result = optimizer.build_construction(
        conn, SimpleNamespace(databank_dir=tmp_path), allow_price_sync=True
    )
    coverage = result["book_coverage"]
    assert coverage["backfilled_symbols"] == ["DDD"]
    assert coverage["still_missing_symbols"] == ["AAA", "BBB"]
    assert coverage["price_sync"]["network_used"] is True
    assert seen["allow_network"] is True
    conn.close()
