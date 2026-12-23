import statistics
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.db import SCHEMA  # noqa: E402
from backend.app.performance import book_index  # noqa: E402
from backend.app.risk import (  # noqa: E402
    beta_alpha,
    cornish_fisher_var,
    cornish_fisher_z,
    drawdown_episodes,
    historical_var_es,
    normal_var_es,
    quantile,
)


def test_quantile_interpolates():
    assert quantile([0.0, 1.0, 2.0, 3.0, 4.0], 0.5) == pytest.approx(2.0)
    assert quantile([0.0, 1.0, 2.0, 3.0, 4.0], 0.125) == pytest.approx(0.5)
    assert quantile([], 0.5) is None


def test_historical_var_es_hand_checked():
    returns = [-0.10] * 6 + [0.01] * 94
    var, es = historical_var_es(returns, 0.95)
    assert var == pytest.approx(0.10)
    assert es == pytest.approx(0.10)


def test_historical_var_requires_minimum_observations():
    var, es = historical_var_es([-0.01, 0.01] * 5, 0.95)
    assert var is None and es is None


def test_normal_var_matches_closed_form():
    returns = [-0.01, 0.01] * 20
    var, es = normal_var_es(returns, 0.95)
    sd = statistics.stdev(returns)
    z = statistics.NormalDist().inv_cdf(0.05)
    assert var == pytest.approx(-(z * sd))
    assert es > var


def test_cornish_fisher_reduces_to_normal_without_skew_and_kurtosis():
    z = statistics.NormalDist().inv_cdf(0.05)
    assert cornish_fisher_z(0.0, 0.0, 0.95) == pytest.approx(z)


def test_cornish_fisher_var_handles_constant_returns_without_type_error():
    # Constant returns have zero variance, so skewness/kurtosis are None.
    # The expansion must not receive None; it falls back to the normal z.
    result = cornish_fisher_var([0.01] * 40, 0.95)
    z = statistics.NormalDist().inv_cdf(0.05)
    assert result["z"] == pytest.approx(z)
    assert result["z_cf"] == pytest.approx(z)
    assert result["var"] == pytest.approx(-0.01)
    assert result["valid"] is False
    assert result["reason"] == "zero return variance"


def test_drawdown_episodes_peak_trough_recovery():
    index = [
        ("2020-01-01", 1.0),
        ("2020-01-02", 0.9),
        ("2020-01-03", 0.8),
        ("2020-01-04", 1.1),
        ("2020-01-05", 0.99),
    ]
    episodes = drawdown_episodes(index)
    assert len(episodes) == 2
    assert episodes[0]["depth"] == pytest.approx(0.8 / 1.0 - 1.0)
    assert episodes[0]["recovery"] == "2020-01-04"
    assert episodes[1]["recovery"] is None
    assert episodes[1]["depth"] == pytest.approx(0.99 / 1.1 - 1.0)


def test_beta_alpha_is_exact_for_two_times_benchmark():
    bench = {f"d{i:03d}": (0.01 if i % 2 else -0.01) for i in range(40)}
    port = {d: 2.0 * r for d, r in bench.items()}
    result = beta_alpha(port, bench)
    assert result["available"] is True
    assert result["beta"] == pytest.approx(2.0)
    assert result["r2"] == pytest.approx(1.0)
    assert result["alpha_annual"] == pytest.approx(0.0)


def test_beta_alpha_insufficient_data():
    result = beta_alpha({"a": 0.01}, {"a": 0.01})
    assert result["available"] is False
    assert "needs" in result["reason"]


def test_book_index_is_flow_adjusted(tmp_path):
    import sqlite3

    conn = sqlite3.connect(tmp_path / "toy.db")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    conn.execute(
        "INSERT INTO accounts(account_id, currency, created_at) VALUES ('A1', 'USD', '2020-01-01')"
    )
    for day, nav in (("2020-01-01", 100.0), ("2020-01-02", 150.0), ("2020-01-03", 165.0)):
        conn.execute(
            "INSERT INTO account_snapshots(account_id, as_of, net_liquidation, source, ingested_at)"
            " VALUES ('A1', ?, ?, 'manual', '2020-01-03')",
            (day, nav),
        )
    conn.execute(
        """INSERT INTO cash_flows(account_id, flow_date, kind, amount, external_id)
           VALUES ('A1', '2020-01-02', 'deposit', 50.0, 'x1')"""
    )
    book = book_index(conn, "A1")
    values = [round(value, 10) for _, value in book["index"]]
    # Deposit-neutral first day (0%), then +10%.
    assert values == [1.0, 1.0, pytest.approx(1.1)]
    conn.close()
