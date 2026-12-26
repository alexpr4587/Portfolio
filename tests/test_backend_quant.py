import sqlite3
from datetime import date, timedelta
from types import SimpleNamespace

import numpy as np
import pytest

from backend.app import quant
from backend.app.db import SCHEMA
from backend.app.quant import (
    black_litterman_posterior,
    build_black_litterman,
    build_montecarlo,
    gmm_regime_series,
    max_sharpe_weights_grad,
    sample_frontier,
    simulate_bootstrap_wealth,
    simulate_cholesky_wealth,
)


def _toy_returns(n=160, k=4, seed=3):
    rng = np.random.default_rng(seed)
    drift = np.linspace(-0.0002, 0.0012, k)
    return rng.normal(0.0, 0.012, size=(n, k)) + drift


# --------------------------------------------------------------------------- #
# Monte Carlo
# --------------------------------------------------------------------------- #
def test_cholesky_wealth_is_deterministic_and_ordered():
    rets = _toy_returns()
    w = np.array([0.4, 0.3, 0.2, 0.1])
    a = simulate_cholesky_wealth(np.log1p(rets), w, horizon=60, n_sims=300)
    b = simulate_cholesky_wealth(np.log1p(rets), w, horizon=60, n_sims=300)
    assert a.shape == (300, 61)
    assert np.allclose(a, b)
    assert (a[:, 0] == 1.0).all()
    assert np.isfinite(a).all() and (a > 0).all()


def test_bootstrap_wealth_is_deterministic_and_finite():
    port = _toy_returns() @ np.array([0.25, 0.25, 0.25, 0.25])
    a = simulate_bootstrap_wealth(np.log1p(port), horizon=40, n_sims=200)
    b = simulate_bootstrap_wealth(np.log1p(port), horizon=40, n_sims=200)
    assert a.shape == (200, 41)
    assert np.allclose(a, b)


def test_path_stats_percentiles_ordered_and_var_positive():
    rng = np.random.default_rng(11)
    rets = rng.normal(0.0, 0.012, size=(160, 4))
    wealth = simulate_cholesky_wealth(np.log1p(rets), np.full(4, 0.25), 252, 800)
    stats = quant._path_stats(wealth, 252)
    for key in ("21d", "horizon"):
        s = stats[key]
        assert s["p05"] <= s["median"] <= s["p95"]
        assert 0.0 <= s["prob_loss"] <= 1.0
        assert s["var99"] >= s["var95"] > 0
        assert s["es99"] >= s["var99"]
    assert stats["max_drawdown"]["p05"] <= stats["max_drawdown"]["median"] <= 0


# --------------------------------------------------------------------------- #
# Black-Litterman
# --------------------------------------------------------------------------- #
def test_bl_posterior_moves_toward_view_and_confidence_monotonic():
    cov = np.array([[0.04, 0.006], [0.006, 0.09]])
    w = np.array([0.5, 0.5])
    P = np.array([[1.0, -1.0]])
    Q = np.array([0.08])
    low = black_litterman_posterior(cov, 0.02, w, P, Q, [0.2])
    high = black_litterman_posterior(cov, 0.02, w, P, Q, [0.9])
    # Posterior spread widens toward the view as confidence rises.
    assert (high["posterior"][0] - high["posterior"][1]) > (low["posterior"][0] - low["posterior"][1])
    # Never overshoots the view spread by construction of the blend bounds here.
    assert (high["posterior"][0] - high["posterior"][1]) < 0.08 + 1e-9
    # Equilibrium is rf + δΣw.
    expected_pi = 0.02 + 2.5 * (cov @ w)
    assert np.allclose(low["equilibrium"], expected_pi)


def test_bl_rows_and_view_on_live_book_fixture(monkeypatch, tmp_path):
    monkeypatch.setattr(quant, "live_return_matrix", _fake_matrix())
    conn = _conn([("AAA", 50.0), ("BBB", 30.0), ("CCC", 20.0)])
    result = build_black_litterman(
        conn, SimpleNamespace(databank_dir=tmp_path, default_benchmark="SPY"),
        confidence=0.8, allow_network=False,
    )
    assert result["available"] is True
    assert result["view"]["confidence"] == 0.8
    assert set(result["view"]["top"]) | set(result["view"]["bottom"]) <= {"AAA", "BBB", "CCC"}
    for row in result["rows"]:
        assert abs(sum(r["bl_weight"] for r in result["rows"]) - 1.0) < 1e-6
        assert row["posterior_std"] >= 0
        assert row["book_weight"] > 0
    conn.close()


def test_montecarlo_builder_smoke(monkeypatch, tmp_path):
    monkeypatch.setattr(quant, "live_return_matrix", _fake_matrix())
    conn = _conn([("AAA", 50.0), ("BBB", 30.0), ("CCC", 20.0)])
    result = build_montecarlo(
        conn, SimpleNamespace(databank_dir=tmp_path, default_benchmark="SPY"),
        horizon=63, n_sims=300, allow_network=False,
    )
    assert result["available"] is True
    for engine in ("cholesky", "bootstrap"):
        fan = result["engines"][engine]["fan"]
        assert fan["p05"][-1] <= fan["median"][-1] <= fan["p95"][-1]
        assert len(result["engines"][engine]["terminal_hist"]) == 36
    conn.close()


# --------------------------------------------------------------------------- #
# Frontier / max-Sharpe / regimes
# --------------------------------------------------------------------------- #
def test_sample_frontier_envelope_is_pareto_and_caps_respected():
    rets = _toy_returns()
    mu = rets.mean(axis=0) * 252
    cov = np.cov(rets, rowvar=False) * 252
    out = sample_frontier(mu, cov, 0.02, 0.35, [np.full(4, 0.25)], n_samples=600)
    assert (out["weights"].sum(axis=1) - 1.0).max() < 1e-6
    assert out["weights"].max() <= 0.35 + 1e-9
    env_ret = out["envelope_ret"]
    assert np.all(np.diff(env_ret) >= -1e-12)


def test_max_sharpe_grad_beats_equal_weight_on_toy():
    rets = _toy_returns()
    mu = rets.mean(axis=0) * 252
    cov = np.cov(rets, rowvar=False) * 252
    w = max_sharpe_weights_grad(mu, cov, 0.02, 0.5)
    assert abs(w.sum() - 1.0) < 1e-6 and w.min() >= -1e-12 and w.max() <= 0.5 + 1e-9

    def sharpe(v):
        return float((mu - 0.02) @ v) / math_sqrt(float(v @ cov @ v))

    assert sharpe(w) >= sharpe(np.full(4, 0.25)) - 1e-9


def math_sqrt(x):
    import math

    return math.sqrt(x)


def test_gmm_regime_series_labels_high_vol():
    rng = np.random.default_rng(5)
    series = np.concatenate([rng.normal(0, 0.005, 120), rng.normal(0, 0.03, 120)])
    out = gmm_regime_series(series)
    assert out["available"] is True
    assert out["states"][0]["regime"] == "low_vol"
    assert out["states"][1]["vol_annual"] > out["states"][0]["vol_annual"]
    assert len(out["posterior_high"]) == 240
    assert out["posterior_high"][-1] > out["posterior_high"][0]


# --------------------------------------------------------------------------- #
# DB fixtures (same pattern as test_backend_construction)
# --------------------------------------------------------------------------- #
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


def _fake_matrix():
    def fake(conn, databank_dir, account_id, symbols, start, end, min_obs=20):
        available = list(symbols)
        excluded: list[str] = []
        rng = np.random.default_rng(0)
        matrix = rng.normal(0.0004, 0.01, size=(140, len(available)))
        start_day = date(2026, 1, 1)
        dates = [
            (start_day + timedelta(days=i)).isoformat() for i in range(1, 141)
        ]
        return {
            "symbols": available,
            "excluded": excluded,
            "dates": dates,
            "price_dates": dates,
            "matrix": matrix,
            "reason": None,
        }

    return fake


def test_ledoit_wolf_and_factor_cov_are_psd():
    rets = _toy_returns(n=200, k=4)
    lw, intensity = quant.ledoit_wolf_covariance(rets)
    assert 0.0 <= intensity <= 1.0
    assert np.linalg.eigvalsh(lw).min() > 0
    bench = rets.mean(axis=1)
    fc = quant.factor_implied_covariance(rets, bench)
    assert np.linalg.eigvalsh(fc).min() > -1e-12
    sample_vol = np.sqrt(np.diag(np.cov(rets, rowvar=False) * 252))
    lw_vol = np.sqrt(np.diag(lw))
    assert np.all(np.abs(lw_vol - sample_vol) / sample_vol < 0.35)


def test_eb_shrunk_means_pull_extremes_inward():
    mu = np.array([0.004, 0.0, 0.0, 0.0])
    var = np.full(4, 0.0004)
    shrunk = quant.eb_shrunk_means(mu, var, n_obs=100)
    assert shrunk[0] < mu[0]
    assert shrunk[0] > mu.mean()


def test_gpd_mom_recovers_shape_on_simulated_exceedances():
    rng = np.random.default_rng(7)
    xi_true, beta_true = 0.3, 0.01
    u = rng.random(4000)
    exc = (beta_true / xi_true) * ((1 - u) ** (-xi_true) - 1)
    xi, beta = quant.gpd_mom(exc)
    assert abs(xi - xi_true) < 0.18
    assert beta > 0


def test_pot_var_es_ordering():
    rng = np.random.default_rng(9)
    losses = -rng.normal(0.0005, 0.012, size=800)
    losses[:15] *= 6
    p95 = quant.pot_var_es(losses, 0.90, 0.95)
    p99 = quant.pot_var_es(losses, 0.90, 0.99)
    assert p99["var"] > p95["var"] > 0
    assert p99["es"] >= p99["var"]
    assert p99["n_exceed"] >= 50


def test_hmm_filter_is_prefix_invariant():
    rng = np.random.default_rng(4)
    x = np.concatenate([rng.normal(0, 0.006, 100), rng.normal(0, 0.025, 100)])
    fit = quant.fit_hmm_2state(x)
    assert fit["available"] is True
    means = np.array([s["mean_daily"] for s in fit["states"]])
    variances = np.array([(s["vol_annual"] ** 2) / 252 for s in fit["states"]])
    trans = np.array(fit["transition"])
    pi = np.array([fit["states"][0]["weight"], fit["states"][1]["weight"]])
    full = quant.hmm_filter_pass(x, means, variances, trans, pi)
    prefix = quant.hmm_filter_pass(x[:80], means, variances, trans, pi)
    assert np.allclose(full[:80], prefix, atol=1e-10)


def test_adjusted_rand_identical_is_one():
    labels = [0, 0, 1, 1, 2, 2]
    assert quant.adjusted_rand(labels, labels) == 1.0
    rng_labels = [0, 1, 2, 0, 1, 2]
    assert quant.adjusted_rand(labels, rng_labels) < 0.5


def test_best_subset_minvar_returns_k_names():
    rets = _toy_returns(n=200, k=5)
    cov = np.cov(rets, rowvar=False) * 252
    out = quant.best_subset_minvar(cov, ["A", "B", "C", "D", "E"], 3, 0.35)
    assert out is not None and len(out["symbols"]) == 3
    assert abs(sum(out["weights"].values()) - 1.0) < 1e-6
    assert out["volatility_annual"] > 0


@pytest.mark.parametrize("builder_name", ["covariance", "tail", "walkforward"])
def test_new_quant_builders_smoke(monkeypatch, tmp_path, builder_name):
    monkeypatch.setattr(quant, "live_return_matrix", _fake_matrix())
    positions = [("AAA", 30.0), ("BBB", 25.0), ("CCC", 20.0), ("DDD", 15.0), ("EEE", 10.0)]
    conn = _conn(positions if builder_name == "covariance" else positions[:3])
    settings = SimpleNamespace(databank_dir=tmp_path, default_benchmark="SPY")
    fn = {
        "covariance": quant.build_covariance,
        "tail": quant.build_tail,
        "walkforward": quant.build_walkforward,
    }[builder_name]
    result = fn(conn, settings, allow_network=False)
    assert result["available"] is True
    if builder_name == "walkforward":
        assert result["navs"]["equal_weight"][0] == 1.0
        assert len(result["dates"]) > 0
    if builder_name == "covariance":
        assert result["vol_by_estimator"] and result["cardinality"]
    if builder_name == "tail":
        assert result["comparison"] and result["thresholds"]
    conn.close()


@pytest.mark.parametrize("builder", ["factors", "riskcharts", "stress", "frontier"])
def test_other_quant_builders_smoke(monkeypatch, tmp_path, builder):
    monkeypatch.setattr(quant, "live_return_matrix", _fake_matrix())
    conn = _conn([("AAA", 50.0), ("BBB", 30.0), ("CCC", 20.0)])
    settings = SimpleNamespace(databank_dir=tmp_path, default_benchmark="SPY")
    fn = {
        "factors": quant.build_factors,
        "riskcharts": quant.build_riskcharts,
        "stress": quant.build_stress,
        "frontier": quant.build_frontier,
    }[builder]
    kwargs = {"n_samples": 500} if builder == "frontier" else {}
    result = fn(conn, settings, allow_network=False, **kwargs)
    assert result["available"] is True
    conn.close()
