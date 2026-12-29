"""Regression tests for the Phase 3 audit fixes."""

from __future__ import annotations

import json
import sqlite3
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from backend.app import quant
from backend.app.db import SCHEMA
from backend.app.quant import _holm_adjust, _rf_history, _two_sided_bootstrap_p, _wf_stats
from src import portfolio_engine as pe


def test_sharpe_uses_arithmetic_daily_excess_returns():
    idx = pd.bdate_range("2020-01-01", periods=60)
    rets = pd.Series(np.linspace(-0.01, 0.02, len(idx)), index=idx)
    rf = pd.Series(np.linspace(0.01, 0.04, len(idx)), index=idx)
    daily_rf = (1.0 + rf) ** (1.0 / 252.0) - 1.0
    excess = rets - daily_rf
    expected = excess.mean() / excess.std(ddof=1) * np.sqrt(252.0)
    assert pe.sharpe_from_returns(rets, rf) == pytest.approx(expected)
    summary = pe.historical_performance_summary(rets, rf)
    assert summary["Historical Sharpe"] == pytest.approx(expected)
    old_geometric = (
        summary["Historical Ann. Return"] - float(rf.iloc[-1])
    ) / summary["Historical Ann. Volatility"]
    assert summary["Historical Sharpe"] != pytest.approx(old_geometric)


def test_risk_free_daily_aligns_series_causally_and_fills_gaps():
    idx = pd.bdate_range("2020-01-01", periods=4)
    annual = pd.Series([0.03, np.nan, 0.04, np.nan], index=idx)
    daily = pe.risk_free_daily(annual, idx)
    expected_annual = np.array([0.03, 0.03, 0.04, 0.04])
    assert np.allclose(daily.to_numpy(), (1.0 + expected_annual) ** (1.0 / 252.0) - 1.0)
    assert (daily > 0).all()


def test_walk_forward_trailing_views_are_causal_and_costs_charge_entry():
    rng = np.random.default_rng(2026)
    idx = pd.bdate_range("2020-01-01", periods=130)
    log_rets = pd.DataFrame(
        rng.normal(0.0004, 0.01, size=(len(idx), 4)),
        index=idx,
        columns=list("ABCD"),
    )
    rf = pd.Series(0.03, index=idx)
    P = np.array([[1.0, -1.0, 0.0, 0.0], [0.0, 0.0, 1.0, -1.0]])

    def run(frame: pd.DataFrame, cost_bps: float = 0.0):
        return pe.walk_forward_backtest(
            frame,
            rf,
            P=P,
            Q=None,
            view_confidences=[0.6, 0.7],
            est_window=40,
            rebal_step=10,
            max_weight=0.5,
            view_mode="trailing_momentum",
            view_window=20,
            cost_bps=cost_bps,
        )

    gross_ret, weights, turnover = run(log_rets, cost_bps=0.0)
    net_ret, _, net_turnover = run(log_rets, cost_bps=10.0)
    assert turnover.notna().all()
    assert turnover.iloc[0] > 0.0
    assert np.isclose(
        net_ret.iloc[0], gross_ret.iloc[0] - 0.001 * turnover.iloc[0]
    )
    assert net_ret.sum() < gross_ret.sum()

    cutoff = idx[70]
    mutated = log_rets.copy()
    mutated.loc[idx > cutoff] = mutated.loc[idx > cutoff] * 4.0 + 0.02
    alt_ret, alt_weights, _ = run(mutated, cost_bps=0.0)
    common = weights.index[weights.index <= cutoff]
    assert len(common) > 0
    pd.testing.assert_frame_equal(weights.loc[common], alt_weights.loc[common])
    assert np.allclose(gross_ret.loc[:cutoff], alt_ret.loc[:cutoff], atol=1e-12)

    with pytest.raises(ValueError):
        pe.walk_forward_backtest(
            log_rets, rf, P=P, Q=np.array([0.01, 0.01]), est_window=40
        )
    with pytest.raises(ValueError):
        pe.walk_forward_backtest(
            log_rets, rf, P=P, Q=None, view_mode="fixed", est_window=40
        )


def test_prepare_returns_covariance_matches_simple_returns():
    from src.portfolio_pipeline import prepare_returns

    rng = np.random.default_rng(7)
    idx = pd.bdate_range("2020-01-01", periods=80)
    prices = pd.DataFrame(
        np.exp(np.cumsum(rng.normal(0, 0.01, (80, 3)), axis=0)) * 100.0,
        index=idx,
        columns=["A", "B", "C"],
    )
    log_returns, simple_returns, cov = prepare_returns(prices, 252)
    pd.testing.assert_frame_equal(cov, simple_returns.cov() * 252)
    assert not np.allclose(cov.to_numpy(), log_returns.cov().to_numpy() * 252)


def test_dashboard_rf_history_is_causal_with_tnx_and_fallback(monkeypatch):
    def fake_histories(*_args, **_kwargs):
        return {
            "^IRX": {"2020-01-02": 2.0, "2020-01-04": 3.0},
            "^TNX": {"2020-01-03": 1.5},
        }

    monkeypatch.setattr(quant, "price_histories", fake_histories)
    dates = ["2020-01-01", "2020-01-02", "2020-01-03", "2020-01-04", "2020-01-05"]
    rates, source = _rf_history(None, None, "U1", dates)
    # 01-01 uses fallback; 01-02 uses IRX 2%; 01-03 carries IRX 2% (future
    # 01-04 rate is not used); 01-04 uses 3%; 01-05 carries 3%.
    assert np.allclose(rates, [0.03, 0.02, 0.02, 0.03, 0.03])
    assert "^IRX history" in source and "fallback" in source


def test_wf_stats_sharpe_uses_historical_rf_and_holm_is_monotone():
    net = np.array([0.001, -0.002, 0.003, 0.0005, -0.001, 0.002, 0.0015, -0.0005, 0.001, 0.0002])
    rf_daily = np.linspace(0.0, 0.001, len(net))
    st = _wf_stats(net, rf_daily)
    excess = net - rf_daily
    expected = excess.mean() / excess.std(ddof=1) * np.sqrt(252.0)
    assert st["sharpe"] == pytest.approx(expected)
    assert _holm_adjust([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])
    boots = np.array([0.01, 0.02, 0.03, 0.04])
    assert _two_sided_bootstrap_p(boots) == pytest.approx(2.0 / 5.0)
    assert _two_sided_bootstrap_p(-boots) == pytest.approx(2.0 / 5.0)


def _conn(positions):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    conn.execute(
        "INSERT INTO accounts(account_id, currency, created_at) VALUES ('U1','USD','2026-01-01')"
    )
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


def _fake_matrix():
    def fake(conn, databank_dir, account_id, symbols, start, end, min_obs=20):
        rng = np.random.default_rng(0)
        matrix = rng.normal(0.0004, 0.01, size=(140, len(symbols)))
        start_day = date(2026, 1, 1)
        dates = [(start_day + timedelta(days=i)).isoformat() for i in range(1, 141)]
        return {
            "symbols": list(symbols),
            "excluded": [],
            "dates": dates,
            "price_dates": dates,
            "matrix": matrix,
            "reason": None,
        }

    return fake


def test_build_walkforward_exposes_holm_current_book_and_cash_rf(monkeypatch, tmp_path):
    monkeypatch.setattr(quant, "live_return_matrix", _fake_matrix())

    def fake_histories(*_args, **_kwargs):
        return {
            "^IRX": {"2025-01-01": 4.0},
            "^TNX": {"2025-01-01": 3.5},
        }

    monkeypatch.setattr(quant, "price_histories", fake_histories)
    conn = _conn([("AAA", 50.0), ("BBB", 30.0), ("CCC", 20.0)])
    settings = SimpleNamespace(databank_dir=tmp_path, default_benchmark="SPY")
    result = quant.build_walkforward(conn, settings, allow_network=False)
    assert result["available"] is True
    assert result["universe_basis"] == "current_book"
    assert "current book" in result["notes"][0]
    assert "^IRX" in result["rf_source"]
    assert result["significance"]
    for row in result["significance"]:
        assert 0.0 <= row["p_value"] <= 1.0
        assert row["p_holm"] >= row["p_value"] - 1e-12
        assert row["p_holm"] <= 1.0
    # Vol-target holds cash and earns historical rf; entry cost is charged.
    assert result["stats"]
    assert all(np.isfinite(row["sharpe"]) for row in result["stats"])
    conn.close()


def test_notebooks_use_pinned_end_date_and_simple_covariance():
    root = Path(__file__).resolve().parents[1]
    cfg = (root / "config" / "research_config.yaml").read_text(encoding="utf-8")
    assert "notebook_backtest_end:" in cfg
    for name in ("Portfolio.ipynb", "Portfolio-Research.ipynb", "Portfolio-Copy1.ipynb"):
        nb = json.loads((root / "research" / "notebooks" / name).read_text(encoding="utf-8"))
        code = "\n".join("".join(c.get("source", [])) for c in nb["cells"] if c["cell_type"] == "code")
        assert "datetime.today()" not in code
        assert "notebook_backtest_end" in code
        if name != "Portfolio-Research.ipynb":
            assert "cov_matrix = simple_returns.cov() * TRADING_DAYS" in code
        assert 'view_mode="trailing_momentum"' in code


def test_hmm_state_selection_does_not_use_test_data():
    pytest.importorskip("hmmlearn")
    from src.advanced import select_hmm_state_count

    rng = np.random.default_rng(42)
    train = rng.normal(0.0, 1.0, size=(90, 2))
    val = rng.normal(0.0, 1.0, size=(40, 2))
    test = rng.normal(0.0, 1.0, size=(40, 2))
    table, best_k = select_hmm_state_count(train, val, test, state_grid=(2, 3), seed=42)
    changed_test = test * 5.0 + 3.0
    table2, best_k2 = select_hmm_state_count(train, val, changed_test, state_grid=(2, 3), seed=42)
    assert best_k == best_k2
    assert np.allclose(table["val_loglik"], table2["val_loglik"])
    assert not np.allclose(table["test_loglik"], table2["test_loglik"])
