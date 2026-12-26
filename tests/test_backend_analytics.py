import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.analytics import (  # noqa: E402
    aggregate_exposure,
    concentration,
    correlation_from_returns,
    return_histories,
)
from backend.app.classify import classify_asset_class  # noqa: E402


def test_aggregate_exposure_sums_absolute_value_and_weights():
    rows = aggregate_exposure(
        [
            {"sector": "Tech", "market_value": 60.0},
            {"sector": "Tech", "market_value": -20.0},
            {"sector": "Energy", "market_value": 20.0},
        ],
        "sector",
    )
    assert [r["label"] for r in rows] == ["Tech", "Energy"]
    assert rows[0]["value"] == pytest.approx(80.0)
    assert rows[0]["weight"] == pytest.approx(0.8)
    assert rows[1]["weight"] == pytest.approx(0.2)


def test_aggregate_exposure_labels_missing_keys():
    rows = aggregate_exposure([{"market_value": 10.0}], "sector")
    assert rows == [{"label": "Unclassified", "value": 10.0, "weight": 1.0}]


def test_concentration_matches_hand_calculation():
    result = concentration({"A": 0.5, "B": 0.3, "C": 0.2})
    assert result["hhi"] == pytest.approx(0.25 + 0.09 + 0.04)
    assert result["effective_n"] == pytest.approx(1 / 0.38)
    assert result["top1"] == pytest.approx(0.5)
    assert result["top3"] == pytest.approx(1.0)
    assert result["names"] == 3


def test_concentration_empty_is_none():
    assert concentration({}) is None


def test_return_histories_uses_consecutive_prices():
    returns = return_histories({"A": {"2024-01-01": 100.0, "2024-01-02": 110.0}})
    assert returns["A"]["2024-01-02"] == pytest.approx(0.10)


def test_correlation_from_returns_exact_and_insufficient():
    returns = {
        "A": {f"d{i:03d}": (i % 7) / 10 for i in range(40)},
        "B": {f"d{i:03d}": (i % 7) / 5 for i in range(40)},
        "C": {f"d{i:03d}": 0.001 for i in range(40)},
        "D": {f"e{i:03d}": (i % 5) / 10 for i in range(5)},
    }
    symbols, matrix, observations = correlation_from_returns(returns)
    assert symbols == ["A", "B", "C", "D"]
    idx = {sym: i for i, sym in enumerate(symbols)}
    assert matrix[idx["A"]][idx["B"]] == pytest.approx(1.0)
    assert matrix[idx["A"]][idx["C"]] is None  # constant series
    assert matrix[idx["A"]][idx["D"]] is None  # too few common observations
    assert observations["A/B"] == 40


def test_spmo_is_classified_as_an_etf():
    assert classify_asset_class("SPMO", "STK") == "etf"
    assert classify_asset_class("SPMO", "FUND") == "etf"


def _price_conn():
    import sqlite3

    from backend.app.db import SCHEMA

    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def test_sync_missing_prices_backfills_through_the_sqlite_cache(monkeypatch, tmp_path):
    from backend.app import analytics, benchmarks

    conn = _price_conn()
    calls = []

    def fake_yfinance(symbol, start, end):
        calls.append(symbol)
        return [
            {"date": "2020-01-02", "close": 100.0},
            {"date": "2020-01-03", "close": 101.0},
        ]

    monkeypatch.setattr(benchmarks, "_from_yfinance", fake_yfinance)
    result = analytics.sync_missing_prices(
        conn,
        tmp_path / "lake",
        "A1",
        ["QQQ", "V"],
        "2020-01-01",
        "2020-01-10",
        allow_network=True,
    )
    assert calls == ["QQQ", "V"]
    assert result["backfilled"] == ["QQQ", "V"]
    assert result["still_missing"] == []
    assert conn.execute("SELECT COUNT(*) FROM benchmark_prices").fetchone()[0] == 4
    conn.close()


def _seed_cache(conn, symbol, dates):
    for i, day in enumerate(dates):
        conn.execute(
            "INSERT INTO benchmark_prices(symbol, date, close, source, fetched_at)"
            " VALUES (?, ?, ?, 'test', 'x')",
            (symbol, day, 100.0 + i),
        )


def _business_days(start, count):
    from datetime import date, timedelta

    out = []
    day = date.fromisoformat(start)
    while len(out) < count:
        if day.weekday() < 5:
            out.append(day.isoformat())
        day += timedelta(days=1)
    return out


def test_sync_missing_prices_backfills_sparse_but_present_symbol(monkeypatch, tmp_path):
    """A symbol with a 3-point cache stub is insufficient, not covered."""
    from backend.app import analytics, benchmarks

    conn = _price_conn()
    window = ("2026-01-01", "2026-03-31")
    _seed_cache(conn, "SPARSE", ["2026-03-27", "2026-03-30", "2026-03-31"])
    _seed_cache(conn, "DENSE", _business_days("2026-01-01", 60))

    calls = []

    def fake_yfinance(symbol, start, end):
        calls.append(symbol)
        return [{"date": d, "close": 100.0} for d in _business_days(start, 60)]

    monkeypatch.setattr(benchmarks, "_from_yfinance", fake_yfinance)
    result = analytics.sync_missing_prices(
        conn,
        tmp_path / "lake",
        "A1",
        ["SPARSE", "DENSE"],
        window[0],
        window[1],
        allow_network=True,
    )
    assert calls == ["SPARSE"]
    assert result["backfilled"] == ["SPARSE"]
    assert result["still_missing"] == []
    conn.close()


def test_price_histories_offline_by_default_never_fetches(monkeypatch, tmp_path):
    from backend.app import analytics, benchmarks

    conn = _price_conn()

    def fail_if_called(*args, **kwargs):
        raise AssertionError("network fetch must not run when allow_network=False")

    monkeypatch.setattr(benchmarks, "_from_yfinance", fail_if_called)
    histories = analytics.price_histories(
        conn, tmp_path / "lake", "A1", ["QQQ"], "2026-01-01", "2026-03-31"
    )
    assert histories == {}
    conn.close()


def test_sync_missing_prices_is_offline_by_default(monkeypatch, tmp_path):
    from backend.app import analytics, benchmarks

    conn = _price_conn()

    def fail_if_called(*args, **kwargs):
        raise AssertionError("network fetch must not run when allow_network=False")

    monkeypatch.setattr(benchmarks, "_from_yfinance", fail_if_called)
    result = analytics.sync_missing_prices(
        conn, tmp_path / "lake", "A1", ["QQQ"], "2020-01-01", "2020-01-10"
    )
    assert result["backfilled"] == []
    assert result["still_missing"] == ["QQQ"]
    assert result["network_used"] is False
    conn.close()
