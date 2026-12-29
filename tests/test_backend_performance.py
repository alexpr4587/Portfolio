import sqlite3
from types import SimpleNamespace

import pytest

from backend.app import performance
from backend.app.db import SCHEMA
from backend.app.performance import _periodic, build_performance


def _conn():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    conn.execute(
        "INSERT INTO accounts(account_id, label, currency, is_paper, created_at) "
        "VALUES ('U1', 'IBKR live', 'USD', 0, '2020-01-01')"
    )
    for day, nav in (("2020-01-01", 1000.0), ("2020-02-01", 1100.0), ("2020-03-01", 1200.0)):
        conn.execute(
            "INSERT INTO account_snapshots(account_id, as_of, net_liquidation, currency, source, ingested_at)"
            " VALUES ('U1', ?, ?, 'USD', 'manual', '2020-03-01')",
            (day, nav),
        )
    for day, amount in (("2020-01-15", 100.0), ("2020-02-15", 50.0)):
        conn.execute(
            """INSERT INTO cash_flows(account_id, flow_date, kind, amount, currency, external_id)
               VALUES ('U1', ?, 'deposit', ?, 'USD', ?)""",
            (day, amount, f"d-{day}"),
        )
    return conn


def _bench(points):
    return {
        "symbol": "SPY",
        "source": "test",
        "series": [{"date": d, "close": c} for d, c in points],
        "warning": None,
    }


def test_capital_contributed_respects_the_selected_period(monkeypatch):
    monkeypatch.setattr(
        performance,
        "get_benchmark_series",
        lambda *a, **k: _bench([("2020-01-01", 100.0), ("2020-03-01", 110.0)]),
    )
    conn = _conn()
    result = build_performance(conn, SimpleNamespace(databank_dir=None), "SPY", period="1M")
    assert result["start"] == "2020-02-01"
    assert result["metrics"]["capital_contributed"] == pytest.approx(50.0)
    conn.close()


def test_benchmark_window_mismatch_suppresses_excess(monkeypatch):
    monkeypatch.setattr(
        performance,
        "get_benchmark_series",
        lambda *a, **k: _bench([("2020-02-15", 100.0), ("2020-03-01", 105.0)]),
    )
    conn = _conn()
    result = build_performance(conn, SimpleNamespace(databank_dir=None), "SPY")
    metrics = result["metrics"]
    assert metrics["benchmark_return"] == pytest.approx(0.05)
    assert metrics["benchmark_aligned"] is False
    assert metrics["excess_return"] is None
    assert any("not shown" in note for note in result["notes"])
    conn.close()


def test_aligned_benchmark_produces_excess(monkeypatch):
    monkeypatch.setattr(
        performance,
        "get_benchmark_series",
        lambda *a, **k: _bench([("2020-01-01", 100.0), ("2020-03-01", 110.0)]),
    )
    conn = _conn()
    result = build_performance(conn, SimpleNamespace(databank_dir=None), "SPY")
    metrics = result["metrics"]
    assert metrics["benchmark_aligned"] is True
    assert metrics["excess_return"] == pytest.approx(metrics["twr"] - 0.10)
    conn.close()


def test_withdrawal_is_an_outflow_in_twr_and_mwr(monkeypatch):
    monkeypatch.setattr(performance, "get_benchmark_series", lambda *a, **k: _bench([]))
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    conn.execute(
        "INSERT INTO accounts(account_id, currency, created_at) VALUES ('U1','USD','2020-01-01')"
    )
    for day, nav in (("2020-01-01", 1000.0), ("2021-02-01", 900.0)):
        conn.execute(
            "INSERT INTO account_snapshots(account_id, as_of, net_liquidation, source, ingested_at)"
            " VALUES ('U1', ?, ?, 'manual', 'x')",
            (day, nav),
        )
    conn.execute(
        """INSERT INTO cash_flows(account_id, flow_date, kind, amount, external_id)
           VALUES ('U1', '2020-01-15', 'withdrawal', -100.0, 'w1')"""
    )
    result = build_performance(conn, SimpleNamespace(databank_dir=None), "SPY")
    # No market move: the 100 withdrawal must be neutral, not a -10% loss.
    assert result["metrics"]["twr"] == pytest.approx(0.0)
    assert result["metrics"]["mwr"] == pytest.approx(0.0, abs=1e-6)
    assert result["metrics"]["mwr_basis"] == "annualized"
    assert result["metrics"]["mwr_window_days"] >= 365
    assert result["metrics"]["capital_contributed"] == pytest.approx(-100.0)
    conn.close()


def test_short_window_reports_period_mwr_not_annualized_xirr(monkeypatch):
    monkeypatch.setattr(performance, "get_benchmark_series", lambda *a, **k: _bench([]))
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    conn.execute("INSERT INTO accounts(account_id, currency, created_at) VALUES ('U1','USD','2020-01-01')")
    for day, nav in (("2020-01-01", 1000.0), ("2020-02-01", 900.0)):
        conn.execute(
            "INSERT INTO account_snapshots(account_id, as_of, net_liquidation, source, ingested_at)"
            " VALUES ('U1', ?, ?, 'manual', 'x')",
            (day, nav),
        )
    conn.execute(
        """INSERT INTO cash_flows(account_id, flow_date, kind, amount, external_id)
           VALUES ('U1', '2020-01-15', 'withdrawal', -100.0, 'w1')"""
    )
    result = build_performance(conn, SimpleNamespace(databank_dir=None), "SPY")
    metrics = result["metrics"]
    assert metrics["mwr"] is None
    assert metrics["mwr_period"] == pytest.approx(0.0, abs=1e-9)
    assert metrics["mwr_basis"] == "period"
    assert metrics["mwr_window_days"] == 31
    assert any("Annualised MWR" in note for note in result["notes"])
    conn.close()


def test_no_flows_hides_mwr(monkeypatch):
    monkeypatch.setattr(performance, "get_benchmark_series", lambda *a, **k: _bench([]))
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    conn.execute("INSERT INTO accounts(account_id, currency, created_at) VALUES ('U1','USD','2020-01-01')")
    for day, nav in (("2020-01-01", 1000.0), ("2021-02-01", 1100.0)):
        conn.execute(
            "INSERT INTO account_snapshots(account_id, as_of, net_liquidation, source, ingested_at)"
            " VALUES ('U1', ?, ?, 'manual', 'x')",
            (day, nav),
        )
    result = build_performance(conn, SimpleNamespace(databank_dir=None), "SPY")
    assert result["metrics"]["mwr"] is None
    assert result["metrics"]["mwr_period"] is None
    assert result["metrics"]["mwr_basis"] is None
    assert any("requires external cash flows" in note for note in result["notes"])
    conn.close()


def test_single_snapshot_has_no_simple_return(monkeypatch):
    monkeypatch.setattr(
        performance, "get_benchmark_series", lambda *a, **k: _bench([])
    )
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    conn.execute("INSERT INTO accounts(account_id, currency, created_at) VALUES ('U1','USD','2020-01-01')")
    conn.execute(
        "INSERT INTO account_snapshots(account_id, as_of, net_liquidation, source, ingested_at)"
        " VALUES ('U1','2020-01-01',1000,'manual','x')"
    )
    result = build_performance(conn, SimpleNamespace(databank_dir=None), "SPY")
    assert result["metrics"]["simple_return"] is None
    assert result["monthly_returns"] == []
    assert result["annual_returns"] == []
    conn.close()


def test_periodic_returns_skip_the_first_bucket_and_flag_partial():
    index = [
        ("2020-01-15", 1.0),
        ("2020-02-28", 1.10),
        ("2020-03-10", 1.21),
    ]
    monthly = _periodic(index, 7)
    assert [row["period"] for row in monthly] == ["2020-02", "2020-03"]
    assert monthly[0]["return"] == pytest.approx(0.10)
    assert monthly[0]["partial"] is False
    assert monthly[1]["return"] == pytest.approx(0.10)
    assert monthly[1]["partial"] is True  # series ends mid-March
    assert _periodic([("2020-01-15", 1.0)], 7) == []
