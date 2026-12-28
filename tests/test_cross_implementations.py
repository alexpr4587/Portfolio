"""Cross-implementation tests for duplicated portfolio methods.

The backend dashboard and the research library carry separate implementations of
the same portfolio methods. These tests feed identical inputs to each copy,
assert where they agree, and deliberately characterise where they differ so the
duplication is visible before any consolidation.
"""

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app import optimizer as backend_optimizer  # noqa: E402
from backend.app import quant as backend_quant  # noqa: E402
from src import optimizers as src_optimizers  # noqa: E402
from src import portfolio_engine  # noqa: E402

ASSETS = ["A", "B", "C", "D"]
TOY_COV = np.array(
    [
        [0.0400, 0.0120, 0.0040, 0.0000],
        [0.0120, 0.0900, 0.0180, 0.0060],
        [0.0040, 0.0180, 0.0225, 0.0070],
        [0.0000, 0.0060, 0.0070, 0.1600],
    ]
)
TOY_MU = np.array([0.08, 0.10, 0.07, 0.12])


def _toy_cov_df() -> pd.DataFrame:
    return pd.DataFrame(TOY_COV, index=ASSETS, columns=ASSETS)


def _assert_weights(weights: np.ndarray, cap: float = 1.0) -> None:
    weights = np.asarray(weights, dtype=float)
    assert np.all(np.isfinite(weights))
    assert weights.sum() == pytest.approx(1.0, abs=1e-6)
    assert weights.min() >= -1e-8
    assert weights.max() <= cap + 1e-8


@pytest.mark.parametrize("cap", [1.0, 0.4])
def test_cross_min_variance_agrees(cap):
    cov_df = _toy_cov_df()
    backend = backend_optimizer.min_variance_weights(TOY_COV, max_weight=cap)
    research = src_optimizers.min_variance_weights(cov_df, max_weight=cap).to_numpy()
    engine = portfolio_engine.min_variance_portfolio_weights(TOY_COV, max_weight=cap)

    _assert_weights(backend, cap)
    _assert_weights(research, cap)
    _assert_weights(engine, cap)
    assert np.allclose(backend, research, atol=1e-4)
    assert np.allclose(backend, engine, atol=1e-4)
    assert np.allclose(research, engine, atol=1e-4)


def test_cross_risk_parity_agrees_and_inverse_vol_is_distinct():
    cov_df = _toy_cov_df()
    backend = backend_optimizer.risk_parity_weights(TOY_COV)
    research = src_optimizers.risk_parity_weights(cov_df).to_numpy()
    inverse_vol = portfolio_engine.inverse_volatility_weights(TOY_COV)

    _assert_weights(backend)
    _assert_weights(research)
    assert np.allclose(backend, research, atol=1e-5)

    contributions = backend * (TOY_COV @ backend)
    contributions = contributions / contributions.sum()
    assert np.allclose(contributions, np.full(len(ASSETS), 1.0 / len(ASSETS)), atol=1e-5)

    # The research engine only implements inverse volatility, which is exact
    # risk parity on a diagonal covariance but not with correlations.
    assert np.max(np.abs(backend - inverse_vol)) > 0.01
    diagonal = np.diag(np.diag(TOY_COV))
    assert np.allclose(
        portfolio_engine.inverse_volatility_weights(diagonal),
        backend_optimizer.risk_parity_weights(diagonal),
        atol=1e-8,
    )


def test_cross_hrp_variants_differ_by_bisection_and_leaf_order():
    cov_df = _toy_cov_df()
    backend = backend_optimizer.hrp_weights(TOY_COV)
    research_tree = src_optimizers.hrp_weights(cov_df).to_numpy()
    research_halves = src_optimizers.hrp_weights(cov_df, bisection="halves").to_numpy()

    _assert_weights(backend)
    _assert_weights(research_tree)
    _assert_weights(research_halves)

    backend_vs_tree = float(np.max(np.abs(backend - research_tree)))
    backend_vs_halves = float(np.max(np.abs(backend - research_halves)))
    assert backend_vs_tree > 0.02, backend_vs_tree
    assert backend_vs_halves > 0.02, backend_vs_halves


def test_cross_oas_and_ledoit_wolf_match_sklearn_references():
    rng = np.random.default_rng(123)
    matrix = rng.normal(0.0, 0.01, size=(240, 4))
    matrix[:, 0] += 0.0004
    returns = pd.DataFrame(matrix, columns=ASSETS)

    backend_cov, backend_delta = backend_optimizer.oas_shrinkage(matrix)
    research_cov = src_optimizers.estimate_covariance(returns, method="oas").to_numpy()
    research_delta = src_optimizers.covariance_shrinkage(returns, "oas")
    assert np.allclose(backend_cov, research_cov, atol=1e-10)
    assert backend_delta == pytest.approx(research_delta, abs=1e-10)

    from sklearn.covariance import LedoitWolf

    quant_cov, quant_delta = backend_quant.ledoit_wolf_covariance(matrix)
    sklearn = LedoitWolf().fit(matrix)
    assert quant_delta == pytest.approx(float(sklearn.shrinkage_), abs=1e-10)
    assert np.allclose(quant_cov, sklearn.covariance_ * 252.0, atol=1e-10)


def test_cross_black_litterman_agrees():
    risk_free = 0.03
    prior_weights = np.array([0.30, 0.25, 0.25, 0.20])
    pick = np.array([[1.0, -1.0, 0.0, 0.0], [0.0, 0.0, 1.0, -1.0]])
    views = np.array([0.05, -0.02])
    confidences = np.array([0.60, 0.25])
    kwargs = dict(
        risk_aversion=2.5,
        tau=0.05,
    )

    engine_posterior, engine_prior = portfolio_engine.black_litterman_expected_returns(
        cov_matrix=TOY_COV,
        risk_free_rate=risk_free,
        P=pick,
        Q=views,
        market_weights=prior_weights,
        view_confidences=confidences,
        **kwargs,
    )
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        result = backend_quant.black_litterman_posterior(
            TOY_COV, risk_free, prior_weights, pick, views, confidences, **kwargs
        )
    assert np.allclose(engine_posterior, result["posterior"], atol=1e-12)
    assert np.allclose(engine_prior, result["equilibrium"], atol=1e-12)


@pytest.mark.parametrize("cap", [1.0, 0.35])
def test_cross_max_sharpe_agrees(cap):
    cov_df = _toy_cov_df()
    risk_free = 0.03
    engine = portfolio_engine.max_sharpe_weights(
        TOY_MU, TOY_COV, risk_free, max_weight=cap
    )
    research = src_optimizers.max_sharpe_weights(
        TOY_MU, cov_df, risk_free, max_weight=cap
    ).to_numpy()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        quant = backend_quant.max_sharpe_weights_grad(
            TOY_MU, TOY_COV, risk_free, max_weight=cap
        )

    _assert_weights(engine, cap)
    _assert_weights(research, cap)
    _assert_weights(quant, cap)
    assert np.allclose(engine, research, atol=1e-8)
    assert np.allclose(engine, quant, atol=1e-4)
    assert np.allclose(research, quant, atol=1e-4)

    def sharpe(weights: np.ndarray) -> float:
        return float((TOY_MU @ weights - risk_free) / np.sqrt(weights @ TOY_COV @ weights))

    assert sharpe(engine) == pytest.approx(sharpe(quant), abs=1e-7)
