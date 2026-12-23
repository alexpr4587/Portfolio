import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.optimizer import (  # noqa: E402
    _project_capped_simplex,
    diversification_ratio,
    effective_n,
    equal_weights,
    hrp_weights,
    min_variance_weights,
    oas_shrinkage,
    portfolio_volatility,
    risk_parity_weights,
    turnover,
)

TOY_COV = np.array(
    [
        [0.04, 0.01, 0.00],
        [0.01, 0.09, 0.02],
        [0.00, 0.02, 0.16],
    ]
)


def test_projection_hits_simplex_and_cap():
    vector = np.array([3.0, -1.0, 0.5, 2.0])
    projected = _project_capped_simplex(vector, 0.5)
    assert projected.sum() == pytest.approx(1.0, abs=1e-9)
    assert (projected >= -1e-12).all()
    assert (projected <= 0.5 + 1e-9).all()


def test_min_variance_on_diagonal_covariance_is_inverse_variance():
    cov = np.diag([0.04, 0.09])
    weights = min_variance_weights(cov)
    expected = np.array([1 / 0.04, 1 / 0.09])
    expected /= expected.sum()
    assert np.allclose(weights, expected, atol=1e-3)


def test_min_variance_respects_cap():
    weights = min_variance_weights(np.diag([0.01, 0.09, 0.16]), max_weight=0.4)
    assert weights.sum() == pytest.approx(1.0, abs=1e-9)
    assert weights.max() <= 0.4 + 1e-9


def test_min_variance_beats_equal_weight_on_toy_covariance():
    weights = min_variance_weights(TOY_COV)
    assert portfolio_volatility(weights, TOY_COV) <= portfolio_volatility(
        equal_weights(3), TOY_COV
    ) + 1e-12


def test_risk_parity_equalises_risk_contributions():
    weights = risk_parity_weights(TOY_COV)
    contributions = weights * (TOY_COV @ weights)
    assert contributions.max() - contributions.min() < 1e-6
    assert weights.sum() == pytest.approx(1.0)


def test_risk_parity_on_diagonal_is_inverse_volatility():
    weights = risk_parity_weights(np.diag([0.04, 0.09]))
    expected = np.array([1 / 0.2, 1 / 0.3])
    expected /= expected.sum()
    assert np.allclose(weights, expected, atol=1e-8)


def test_risk_parity_handles_negative_correlation_without_domain_error():
    cov = np.array([[0.04, -0.03], [-0.03, 0.09]])
    weights = risk_parity_weights(cov)
    assert np.isfinite(weights).all()
    assert (weights > 0).all()
    assert weights.sum() == pytest.approx(1.0)
    contributions = weights * (cov @ weights)
    assert contributions.max() - contributions.min() < 1e-6


def test_risk_parity_falls_back_on_indefinite_covariance():
    cov = np.array([[0.04, 0.50], [0.50, 0.09]])  # not positive semi-definite
    weights = risk_parity_weights(cov)
    assert np.isfinite(weights).all()
    assert (weights > 0).all()
    assert weights.sum() == pytest.approx(1.0)


def test_oas_single_asset_is_finite_and_unshrunk():
    rng = np.random.default_rng(5)
    matrix = rng.normal(0.001, 0.02, size=(50, 1))
    cov, delta = oas_shrinkage(matrix)
    assert cov.shape == (1, 1)
    assert cov[0, 0] == pytest.approx(float(np.var(matrix[:, 0], ddof=0)) * 252)
    assert 0.0 <= delta <= 1.0


def test_hrp_is_long_only_and_normalised():
    weights = hrp_weights(TOY_COV)
    assert weights.sum() == pytest.approx(1.0)
    assert (weights >= 0).all()


def test_oas_shrinkage_is_symmetric_and_well_conditioned():
    rng = np.random.default_rng(3)
    matrix = rng.normal(0.0, 0.01, size=(240, 4))
    cov, delta = oas_shrinkage(matrix)
    assert 0.0 <= delta <= 1.0
    assert np.allclose(cov, cov.T)
    assert (np.diag(cov) > 0).all()
    assert np.linalg.cond(cov) <= np.linalg.cond(np.cov(matrix, rowvar=False)) + 1e-9


def test_diagnostics():
    weights = np.array([0.5, 0.5])
    assert effective_n(weights) == pytest.approx(2.0)
    assert turnover(weights, np.array([1.0, 0.0])) == pytest.approx(0.5)
    ratio = diversification_ratio(weights, np.eye(2) * 0.04)
    assert ratio == pytest.approx(1.0 / np.sqrt(0.5))


def test_oas_matches_independent_ml_covariance_reference():
    # Reference written from the OAS definition with the ML covariance
    # S = X^T X / n: mu = tr(S)/p, alpha = mean(S^2) = tr(S^2)/p^2,
    # delta = (alpha + mu^2) / ((n+1)(alpha - mu^2/p)).
    rng = np.random.default_rng(9)
    X = rng.normal(size=(80, 3))
    cov, delta = oas_shrinkage(X)
    S = np.cov(X, rowvar=False, ddof=0)
    p, n = 3, 80
    mu = np.trace(S) / p
    alpha = np.mean(S**2)
    expected_delta = min((alpha + mu**2) / ((n + 1) * (alpha - mu**2 / p)), 1.0)
    expected = ((1 - expected_delta) * S + expected_delta * mu * np.eye(p)) * 252
    assert delta == pytest.approx(expected_delta)
    assert np.allclose(cov, expected)
    assert np.linalg.eigvalsh(cov).min() > 0


def test_oas_is_positive_definite_even_when_underdetermined():
    rng = np.random.default_rng(4)
    X = rng.normal(size=(4, 10))  # fewer observations than assets
    cov, delta = oas_shrinkage(X)
    assert delta > 0
    assert np.linalg.eigvalsh(cov).min() > 0
