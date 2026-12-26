import math
import sqlite3
import statistics
from datetime import date, timedelta
from types import SimpleNamespace

import numpy as np
import pytest

from backend.app import risk as risk_module
from backend.app.db import SCHEMA
from backend.app.risk import build_risk


def _conn(snapshots):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    conn.execute("INSERT INTO accounts(account_id, currency, created_at) VALUES ('U1','USD','2020-01-01')")
    for day, nav in snapshots:
        conn.execute(
            "INSERT INTO account_snapshots(account_id, as_of, net_liquidation, source, ingested_at)"
            " VALUES ('U1', ?, ?, 'manual', 'x')",
            (day, nav),
        )
    return conn


def _book_conn(snapshots):
    conn = _conn(snapshots)
    for index, (symbol, value) in enumerate((("AAA", 60.0), ("BBB", 40.0))):
        conn.execute(
            """INSERT INTO positions(account_id, as_of, symbol, sec_type, currency, con_id,
                   position, market_price, market_value, asset_class, source, ingested_at)
               VALUES ('U1', ?, ?, 'STK', 'USD', ?, 1, ?, ?, 'stock', 'manual', 'x')""",
            (snapshots[-1][0], symbol, index + 1, value, value),
        )
    return conn


def _settings(tmp_path):
    return SimpleNamespace(databank_dir=tmp_path / "lake", default_benchmark="SPY")


def _days(start: str, count: int, step: int) -> list[str]:
    first = date.fromisoformat(start)
    out = [(first + timedelta(days=step * i)).isoformat() for i in range(count)]
    return out


def test_annualisation_uses_elapsed_calendar_time(tmp_path):
    conn = _conn(
        [
            ("2020-01-01", 100.0),
            ("2020-01-05", 102.0),
            ("2020-01-09", 103.5),
            ("2020-01-13", 105.0),
        ]
    )
    result = build_risk(conn, _settings(tmp_path))
    years = 12 / 365.25
    assert result["summary"]["annualized_return"] == pytest.approx(1.05 ** (1 / years) - 1)
    assert result["coverage"]["periods_per_year"] == pytest.approx(3 / years)
    assert result["coverage"]["return_interval_days"] == 4
    assert {row["horizon_days"] for row in result["var"]} == {4}
    # The old daily assumption would have annualised this to 1.05**84 - 1 (~59x).
    assert result["summary"]["annualized_return"] < 10
    conn.close()


def test_single_snapshot_has_no_drawdown(tmp_path):
    conn = _conn([("2020-01-01", 100.0)])
    result = build_risk(conn, _settings(tmp_path))
    assert result["summary"]["current_drawdown"] is None
    assert result["summary"]["max_drawdown"] is None
    conn.close()


def _seed_price_cache(conn, symbols=("AAA", "BBB", "SPY"), points=200, seed=3):
    """Dense daily closes ending 2026-12-24, as the yfinance backfill leaves them."""
    rng = np.random.default_rng(seed)
    days = []
    day = date(2026, 12, 24)
    while len(days) < points:
        if day.weekday() < 5:
            days.append(day.isoformat())
        day -= timedelta(days=1)
    days.reverse()
    for symbol in symbols:
        price = 100.0
        for day_iso in days:
            price *= float(1.0 + rng.normal(0.0004, 0.01))
            conn.execute(
                "INSERT INTO benchmark_prices(symbol, date, close, source, fetched_at)"
                " VALUES (?, ?, ?, 'yfinance', 'x')",
                (symbol, day_iso, price),
            )
    return days


def test_risk_uses_holdings_proxy_when_nav_history_is_short(tmp_path):
    conn = _book_conn([("2026-12-19", 1000.0), ("2026-12-24", 1010.0)])
    _seed_price_cache(conn)

    result = build_risk(conn, _settings(tmp_path))

    assert result["coverage"]["basis"] == "holdings_proxy"
    assert result["coverage"]["proxy"]["weight_covered"] == pytest.approx(1.0)
    assert result["coverage"]["proxy"]["observations"] >= 30
    assert result["coverage"]["periods_per_year"] == 252
    assert result["summary"]["annualized_vol"] is not None
    assert result["summary"]["max_drawdown"] is not None
    assert any(row["status"] == "ok" for row in result["var"])
    assert result["beta"]["available"] is True
    assert result["risk_contribution"]["available"] is True
    assert any("holdings proxy" in w for w in result["coverage"]["warnings"])
    conn.close()


def test_risk_contribution_aggregates_contracts_sharing_a_symbol(monkeypatch, tmp_path):
    rng = np.random.default_rng(11)
    matrix = rng.normal(0.0004, 0.01, size=(60, 2))

    def fake_matrix(conn, databank_dir, account_id, symbols, start, end):
        return {
            "symbols": list(symbols),
            "excluded": [],
            "dates": [f"d{i:03d}" for i in range(len(matrix))],
            "matrix": matrix,
            "reason": None,
        }

    monkeypatch.setattr(risk_module, "live_return_matrix", fake_matrix)
    days = _days("2020-01-01", 5, 1)
    conn = _conn([(day, 100.0 + i) for i, day in enumerate(days)])
    for index, (symbol, value) in enumerate((("AAA", 60.0), ("AAA", 30.0), ("BBB", 10.0))):
        conn.execute(
            """INSERT INTO positions(account_id, as_of, symbol, sec_type, currency, con_id,
                   position, market_price, market_value, asset_class, source, ingested_at)
               VALUES ('U1', ?, ?, 'STK', 'USD', ?, 1, ?, ?, 'stock', 'manual', 'x')""",
            (days[-1], symbol, index + 1, value, value),
        )

    component = build_risk(conn, _settings(tmp_path))["risk_contribution"]
    assert component["available"] is True
    assert component["included_weight"] == pytest.approx(1.0)
    rows = {row["symbol"]: row for row in component["rows"]}
    # Two AAA rows are 90% of the book together, not 30% (the last row only).
    assert rows["AAA"]["weight_of_book"] == pytest.approx(0.9)
    assert rows["AAA"]["weight"] == pytest.approx(0.9)
    assert rows["BBB"]["weight_of_book"] == pytest.approx(0.1)
    conn.close()


def test_risk_contribution_scaling_is_invariant_to_snapshot_spacing(monkeypatch, tmp_path):
    rng = np.random.default_rng(7)
    matrix = rng.normal(0.0004, 0.01, size=(80, 2))

    def fake_matrix(conn, databank_dir, account_id, symbols, start, end):
        return {
            "symbols": list(symbols),
            "excluded": [],
            "dates": [f"d{i:03d}" for i in range(len(matrix))],
            "matrix": matrix,
            "reason": None,
        }

    monkeypatch.setattr(risk_module, "live_return_matrix", fake_matrix)
    dense_days = [(day, 100.0 + i) for i, day in enumerate(_days("2020-01-01", 61, 1))]
    sparse_days = [(day, 100.0 + i) for i, day in enumerate(_days("2020-01-01", 7, 10))]
    dense = build_risk(_book_conn(dense_days), _settings(tmp_path))
    sparse = build_risk(_book_conn(sparse_days), _settings(tmp_path))

    # The snapshot frequencies differ, but risk_contribution is built from
    # daily market returns and must always annualise with 252 days.
    assert dense["coverage"]["periods_per_year"] != pytest.approx(
        sparse["coverage"]["periods_per_year"]
    )
    cov = np.cov(matrix, rowvar=False, ddof=1)
    subset = np.array([0.6, 0.4])
    expected_portfolio_vol = math.sqrt(float(subset @ cov @ subset)) * math.sqrt(252)
    z = statistics.NormalDist().inv_cdf(0.95)
    for result in (dense, sparse):
        component = result["risk_contribution"]
        assert component["available"] is True
        assert component["portfolio_vol_annual"] == pytest.approx(expected_portfolio_vol)
        rows = {row["symbol"]: row for row in component["rows"]}
        assert rows["AAA"]["annual_vol"] == pytest.approx(math.sqrt(cov[0, 0] * 252))
        assert rows["BBB"]["annual_vol"] == pytest.approx(math.sqrt(cov[1, 1] * 252))
        daily_error = sum(row["component_var_95"] for row in component["rows"]) - z * math.sqrt(
            float(subset @ cov @ subset)
        )
        assert component["closure_error"] == pytest.approx(daily_error * math.sqrt(252))
    assert [row["annual_vol"] for row in dense["risk_contribution"]["rows"]] == pytest.approx(
        [row["annual_vol"] for row in sparse["risk_contribution"]["rows"]]
    )
