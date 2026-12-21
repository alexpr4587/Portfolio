import sys
from pathlib import Path

import cvxpy as cp
import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.optimizers import (
    black_litterman_score_weights,
    build_cardinality_mip_problem,
    cardinality_min_variance_weights,
    cvar_portfolio_stats,
    empirical_cvar_weights,
    equal_weight_weights,
    estimate_covariance,
    fractional_kelly_weights,
    hcp_weights,
    hrp_weights,
    levered_max_sharpe_weights,
    max_diversification_weights,
    max_sharpe_weights,
    mean_variance_utility_weights,
    min_correlation_weights,
    min_variance_weights,
    resampled_max_sharpe_weights,
    risk_parity_weights,
    sector_neutral_risk_parity_weights,
    sector_risk_contributions,
)
from src.portfolio_engine import black_litterman_expected_returns

TOY_COV = np.array(
    [
        [0.04, 0.01, 0.00],
        [0.01, 0.09, 0.02],
        [0.00, 0.02, 0.16],
    ]
)
TOY_ASSETS = ["A", "B", "C"]


def _toy_cov_df() -> pd.DataFrame:
    return pd.DataFrame(TOY_COV, index=TOY_ASSETS, columns=TOY_ASSETS)


def _toy_returns(rows: int = 240) -> pd.DataFrame:
    rng = np.random.default_rng(7)
    cov_daily = TOY_COV / 252.0
    draws = rng.multivariate_normal(np.array([0.0004, 0.0003, 0.0002]), cov_daily, size=rows)
    index = pd.bdate_range("2020-01-01", periods=rows)
    return pd.DataFrame(draws, index=index, columns=TOY_ASSETS)


def _assert_long_only(weights: pd.Series | np.ndarray, max_weight: float = 1.0, total: float = 1.0) -> None:
    arr = np.asarray(weights, dtype=float)
    assert np.all(np.isfinite(arr))
    assert np.all(arr >= -1e-7)
    assert np.all(arr <= max_weight + 1e-6)
    assert float(arr.sum()) == pytest.approx(total, abs=1e-5)


def test_toy_min_variance_matches_brute_force_grid():
    cov_df = _toy_cov_df()
    weights = min_variance_weights(cov_df)
    variance = float(weights.to_numpy() @ TOY_COV @ weights.to_numpy())
    best = np.inf
    step = 0.005
    for a in np.arange(0.0, 1.0 + step / 2, step):
        for b in np.arange(0.0, 1.0 - a + step / 2, step):
            c = 1.0 - a - b
            if c < -1e-12:
                continue
            grid_w = np.array([a, b, max(c, 0.0)])
            best = min(best, float(grid_w @ TOY_COV @ grid_w))
    assert variance == pytest.approx(best, abs=2e-4)


def test_toy_risk_parity_has_equal_risk_contributions():
    weights = risk_parity_weights(_toy_cov_df())
    contributions = weights.to_numpy() * (TOY_COV @ weights.to_numpy())
    contributions = contributions / contributions.sum()
    assert np.allclose(contributions, np.full(3, 1.0 / 3.0), atol=2e-4)


def test_toy_hrp_tree_and_ward_sum_one_and_are_nonnegative():
    cov_df = _toy_cov_df()
    for method in ("single", "ward", "average"):
        weights = hrp_weights(cov_df, linkage_method=method, bisection="tree")
        _assert_long_only(weights)
    halves = hrp_weights(cov_df, bisection="halves")
    _assert_long_only(halves)


def test_toy_cvar_lp_sums_to_one_and_reports_tail_count():
    returns = _toy_returns()
    for alpha in (0.99, 0.95):
        weights = empirical_cvar_weights(returns, alpha=alpha)
        _assert_long_only(weights, max_weight=0.40)
        stats = cvar_portfolio_stats(weights, returns, alpha=alpha)
        assert stats["n_tail_observations"] >= stats["n_expected_tail"] - 1
        assert stats["cvar"] > 0
    regularized = empirical_cvar_weights(
        returns, alpha=0.99, max_weight=0.60, min_weight=0.05, regularize=True
    )
    _assert_long_only(regularized, max_weight=0.60)
    assert regularized.min() >= 0.05 - 1e-6


def test_every_optimizer_satisfies_its_constraints():
    cov_df = _toy_cov_df()
    corr_df = pd.DataFrame(
        TOY_COV / np.outer(np.sqrt(np.diag(TOY_COV)), np.sqrt(np.diag(TOY_COV))),
        index=TOY_ASSETS,
        columns=TOY_ASSETS,
    )
    returns = _toy_returns()
    rf_annual = 0.03
    rf_daily = pd.Series(0.03 / 252.0, index=returns.index)
    mu = pd.Series([0.08, 0.07, 0.06], index=TOY_ASSETS)
    max_weight = 0.60
    sectors = pd.Series(["Tech", "Tech", "Health"], index=TOY_ASSETS)

    _assert_long_only(equal_weight_weights(TOY_ASSETS))
    _assert_long_only(min_variance_weights(cov_df, max_weight=1.0))
    _assert_long_only(min_variance_weights(cov_df, max_weight=0.50), max_weight=0.50)
    _assert_long_only(risk_parity_weights(cov_df, max_weight=1.0))
    _assert_long_only(hrp_weights(cov_df, bisection="tree"))
    _assert_long_only(hcp_weights(cov_df, n_clusters=2))
    _assert_long_only(min_correlation_weights(corr_df, max_weight=max_weight), max_weight=max_weight)
    _assert_long_only(
        max_diversification_weights(cov_df, max_weight=max_weight), max_weight=max_weight
    )
    _assert_long_only(
        max_sharpe_weights(mu, cov_df, rf_annual, max_weight=max_weight), max_weight=max_weight
    )
    utility = mean_variance_utility_weights(
        mu, cov_df, rf_annual, gamma=4.0, max_weight=max_weight, allow_cash=True
    )
    _assert_long_only(utility, max_weight=max_weight, total=min(1.0, float(utility.sum())))
    kelly = fractional_kelly_weights(
        returns,
        rf_daily,
        fraction=0.5,
        max_weight=0.60,
        max_leverage=1.30,
        borrow_spread=0.015,
    )
    _assert_long_only(kelly, max_weight=0.60, total=float(kelly.sum()))
    assert kelly.sum() <= 1.30 + 1e-5
    levered = levered_max_sharpe_weights(
        mu, cov_df, rf_annual, max_weight=max_weight, max_leverage=1.30, borrow_spread=0.015
    )
    _assert_long_only(levered, max_weight=max_weight, total=float(levered.sum()))
    assert levered.sum() <= 1.30 + 1e-5
    bl_weights, _, _ = black_litterman_score_weights(
        cov_df,
        rf_annual,
        pd.Series([0.5, 0.3, 0.2], index=TOY_ASSETS),
        pd.Series([0.5, -0.5, 0.1], index=TOY_ASSETS),
        view_confidence=0.35,
        max_weight=max_weight,
    )
    _assert_long_only(bl_weights, max_weight=max_weight)
    for alpha in (0.99, 0.95):
        cvar = empirical_cvar_weights(returns, alpha=alpha, max_weight=max_weight)
        _assert_long_only(cvar, max_weight=max_weight)
    sector = sector_neutral_risk_parity_weights(cov_df, sectors, max_weight=0.80)
    _assert_long_only(sector, max_weight=0.80)
    assert np.allclose(
        sector_risk_contributions(sector, cov_df, sectors).to_numpy(),
        np.full(2, 0.5),
        atol=2e-3,
    )
    resampled_mean, draws = resampled_max_sharpe_weights(
        returns, rf_annual, n_draws=8, block_size=10, max_weight=max_weight, seed=7
    )
    _assert_long_only(resampled_mean, max_weight=max_weight)
    assert draws.shape == (8, 3)
    assert np.allclose(draws.sum(axis=1), 1.0, atol=1e-5)


def test_black_litterman_omega_and_posterior_match_hand_computed_two_asset():
    sigma = np.array([[0.04, 0.01], [0.01, 0.09]])
    risk_free = 0.03
    market_weights = np.array([0.60, 0.40])
    risk_aversion = 2.5
    tau = 0.05
    pick = np.eye(2)
    views = np.array([0.08, 0.05])
    confidences = np.array([0.80, 0.50])
    pi_excess = risk_aversion * (sigma @ market_weights)
    tau_sigma = tau * sigma
    base_omega_diag = np.diag(pick @ tau_sigma @ pick.T)
    omega = np.diag(base_omega_diag / confidences)
    posterior_cov = np.linalg.inv(
        np.linalg.inv(tau_sigma) + pick.T @ np.linalg.inv(omega) @ pick
    )
    posterior_excess = posterior_cov @ (
        np.linalg.inv(tau_sigma) @ pi_excess
        + pick.T @ np.linalg.inv(omega) @ views
    )
    expected_posterior = risk_free + posterior_excess
    expected_prior = risk_free + pi_excess
    bl_total, prior_total = black_litterman_expected_returns(
        cov_matrix=sigma,
        risk_free_rate=risk_free,
        P=pick,
        Q=views,
        market_weights=market_weights,
        risk_aversion=risk_aversion,
        tau=tau,
        view_confidences=confidences,
    )
    assert np.allclose(base_omega_diag, tau * np.diag(sigma), atol=1e-12)
    assert np.allclose(bl_total, expected_posterior, atol=1e-12)
    assert np.allclose(prior_total, expected_prior, atol=1e-12)
    low_confidence, _ = black_litterman_expected_returns(
        sigma,
        risk_free,
        pick,
        views,
        market_weights=market_weights,
        risk_aversion=risk_aversion,
        tau=tau,
        view_confidences=np.array([0.40, 0.25]),
    )
    higher_confidence, _ = black_litterman_expected_returns(
        sigma,
        risk_free,
        pick,
        views,
        market_weights=market_weights,
        risk_aversion=risk_aversion,
        tau=tau,
        view_confidences=np.array([1.0, 1.0]),
    )
    assert np.all(
        np.abs(higher_confidence - risk_free - views)
        <= np.abs(low_confidence - risk_free - views)
        + 1e-12
    )


def test_cardinality_mip_formulation_and_enumeration_fallback():
    cov_df = _toy_cov_df()
    problem, weights, selected = build_cardinality_mip_problem(
        cov_df, cardinality=2, max_weight=0.80
    )
    assert isinstance(problem, cp.Problem)
    assert weights.shape == (3,)
    assert selected.shape == (3,)
    result = cardinality_min_variance_weights(cov_df, cardinality=2, max_weight=0.80)
    _assert_long_only(result["weights"])
    assert len(result["subset"]) == 2
    assert (result["weights"] > 1e-8).sum() == 2
    assert result["variance"] == pytest.approx(
        float(result["weights"].to_numpy() @ TOY_COV @ result["weights"].to_numpy()), abs=1e-12
    )
    if result["method"] == "exact subset enumeration fallback":
        assert "available=" in result["message"]
    else:
        assert "MIP" in result["method"]


def test_estimators_return_finite_deterministic_alternatives(tmp_path):
    from src.estimators import (
        capm_implied_expected_returns,
        hierarchical_bayesian_means,
        james_stein_expected_returns,
        load_or_estimate_hierarchical_means,
    )

    returns = _toy_returns()
    mu_js = james_stein_expected_returns(returns)
    assert mu_js.index.tolist() == TOY_ASSETS
    assert np.all(np.isfinite(mu_js))
    assert mu_js.std() <= (returns.mean() * 252).std() + 1e-12
    market = returns.mean(axis=1) + 0.0001
    rf_daily = pd.Series(0.03 / 252.0, index=returns.index)
    capm = capm_implied_expected_returns(returns, market, rf_daily, 0.03, 0.05)
    assert np.all(np.isfinite(capm))
    sectors = pd.Series(["Tech", "Tech", "Health"], index=TOY_ASSETS)
    monthly = (1.0 + returns).resample("ME").prod() - 1.0
    table = hierarchical_bayesian_means(monthly, sectors, sector_k=2.0)
    assert table.shape == (3, 5)
    path = tmp_path / "phase6_bayes.json"
    loaded, payload, status = load_or_estimate_hierarchical_means(
        path, monthly, sectors, sector_k=2.0, train_end="2099-12-31"
    )
    assert status == "estimated"
    assert path.exists()
    assert payload["frequency"] == "monthly"
    assert np.allclose(loaded["posterior_mean_ann"], table["posterior_mean_ann"])
    loaded_again, _, status_again = load_or_estimate_hierarchical_means(path)
    assert status_again == "loaded"
    assert np.allclose(loaded_again["posterior_mean_ann"], table["posterior_mean_ann"])
