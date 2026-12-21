"""Reusable portfolio optimizers, backtest engine, and diagnostics for Phase 5."""

from __future__ import annotations

import warnings
from dataclasses import dataclass
from itertools import combinations
from typing import Any, Callable, Literal

import cvxpy as cp
import numpy as np
import pandas as pd
from scipy.cluster.hierarchy import fcluster, linkage, to_tree
from scipy.optimize import minimize
from scipy.spatial.distance import squareform
from sklearn.covariance import LedoitWolf, OAS

from src.estimators import james_stein_expected_returns
from src.portfolio_engine import black_litterman_expected_returns

TRADING_DAYS = 252
MAX_WEIGHT = 0.40
MIP_SOLVERS = (
    "SCIP",
    "HIGHS",
    "GUROBI",
    "MOSEK",
    "CBC",
    "GLPK_MI",
    "CPLEX",
    "XPRESS",
)


def estimate_covariance(
    returns_df: pd.DataFrame,
    method: Literal["sample", "ewma", "ledoit_wolf", "oas"] = "ledoit_wolf",
    annualization: int = TRADING_DAYS,
    ewma_lambda: float = 0.94,
) -> pd.DataFrame:
    """Estimate an annualized covariance matrix from daily returns."""
    assets = list(returns_df.columns)
    if method == "sample":
        cov = returns_df.cov().to_numpy(dtype=float) * annualization
    elif method == "ewma":
        weights = (1.0 - ewma_lambda) * ewma_lambda ** np.arange(len(returns_df))[::-1]
        weights = weights / weights.sum()
        centered = returns_df - returns_df.mean()
        cov = (centered.mul(weights, axis=0).T @ centered).to_numpy(dtype=float)
        cov = cov * annualization
    elif method == "ledoit_wolf":
        cov = LedoitWolf().fit(returns_df.to_numpy(dtype=float)).covariance_ * annualization
    elif method == "oas":
        cov = OAS().fit(returns_df.to_numpy(dtype=float)).covariance_ * annualization
    else:
        raise ValueError(f"Unknown covariance method: {method}")
    cov = 0.5 * (np.asarray(cov, dtype=float) + np.asarray(cov, dtype=float).T)
    return pd.DataFrame(cov, index=assets, columns=assets)


def covariance_shrinkage(returns_df: pd.DataFrame, method: str) -> float:
    """Return sklearn shrinkage intensity for Ledoit-Wolf or OAS."""
    if method == "ledoit_wolf":
        return float(LedoitWolf().fit(returns_df.to_numpy(dtype=float)).shrinkage_)
    if method == "oas":
        return float(OAS().fit(returns_df.to_numpy(dtype=float)).shrinkage_)
    return float("nan")


def correlation_from_cov(cov: pd.DataFrame | np.ndarray) -> pd.DataFrame:
    """Convert a covariance matrix to a correlation matrix."""
    arr = np.asarray(cov, dtype=float)
    std = np.sqrt(np.maximum(np.diag(arr), 1e-18))
    corr = arr / np.outer(std, std)
    index = cov.index if isinstance(cov, pd.DataFrame) else None
    columns = cov.columns if isinstance(cov, pd.DataFrame) else None
    return pd.DataFrame(corr, index=index, columns=columns)


def _coerce_series(values: np.ndarray, index: pd.Index | list[str]) -> pd.Series:
    return pd.Series(np.asarray(values, dtype=float).ravel(), index=list(index))


def equal_weight_weights(assets: pd.Index | list[str]) -> pd.Series:
    """Equal-weight long-only portfolio."""
    labels = list(assets)
    if not labels:
        raise ValueError("At least one asset is required.")
    return pd.Series(1.0 / len(labels), index=labels, dtype=float)


def min_variance_weights(
    cov: pd.DataFrame | np.ndarray,
    max_weight: float = 1.0,
) -> pd.Series:
    """Long-only, fully invested minimum-variance portfolio via cvxpy."""
    sigma = np.asarray(cov, dtype=float)
    labels = list(cov.index) if isinstance(cov, pd.DataFrame) else list(range(len(sigma)))
    n = sigma.shape[0]
    w = cp.Variable(n)
    constraints = [cp.sum(w) == 1.0, w >= 0.0, w <= float(max_weight)]
    problem = cp.Problem(cp.Minimize(cp.quad_form(w, cp.psd_wrap(sigma))), constraints)
    problem.solve(solver="CLARABEL")
    if problem.status not in {"optimal", "optimal_inaccurate"}:
        raise RuntimeError(f"Min-variance failed: {problem.status}")
    result = np.clip(np.asarray(w.value, dtype=float).ravel(), 0.0, float(max_weight))
    return _coerce_series(result / result.sum(), labels)


def risk_parity_weights(
    cov: pd.DataFrame | np.ndarray,
    max_weight: float = 1.0,
) -> pd.Series:
    """Equal risk-contribution portfolio solved with SLSQP."""
    sigma = np.asarray(cov, dtype=float)
    labels = list(cov.index) if isinstance(cov, pd.DataFrame) else list(range(len(sigma)))
    n = sigma.shape[0]

    def objective(w: np.ndarray) -> float:
        contributions = w * (sigma @ w)
        total = float(contributions.sum())
        if total <= 0:
            return 1e9
        return float(np.sum((contributions / total - 1.0 / n) ** 2))

    initial = 1.0 / np.sqrt(np.maximum(np.diag(sigma), 1e-18))
    initial = np.minimum(initial / initial.sum(), max_weight)
    initial = initial / initial.sum()
    constraints = [{"type": "eq", "fun": lambda w: float(w.sum() - 1.0)}]
    bounds = [(0.0, float(max_weight))] * n
    result = minimize(
        objective,
        initial,
        method="SLSQP",
        bounds=bounds,
        constraints=constraints,
        options={"maxiter": 2000, "ftol": 1e-14},
    )
    if not result.success:
        warnings.warn(
            f"SLSQP risk parity did not fully converge: {result.message}",
            RuntimeWarning,
        )
    weights = np.clip(result.x, 0.0, max_weight)
    return _coerce_series(weights / weights.sum(), labels)


def levered_max_sharpe_weights(
    exp_returns: pd.Series | np.ndarray,
    cov: pd.DataFrame | np.ndarray,
    risk_free_rate: float,
    max_weight: float = MAX_WEIGHT,
    max_leverage: float = 1.30,
    borrow_spread: float = 0.015,
) -> pd.Series:
    """Max-Sharpe MVO with cash and borrowing at rf plus a spread."""
    mu = np.asarray(exp_returns, dtype=float).ravel()
    sigma = np.asarray(cov, dtype=float)
    labels = list(cov.index) if isinstance(cov, pd.DataFrame) else list(range(len(mu)))
    n = len(mu)
    max_leverage = float(max_leverage)
    borrow_cap = max(0.0, max_leverage - 1.0)

    def unpack(z: np.ndarray) -> tuple[np.ndarray, float, float]:
        return z[:n], float(z[n]), float(z[n + 1])

    def objective(z: np.ndarray) -> float:
        w, _, borrow = unpack(z)
        excess = float(w @ (mu - risk_free_rate) - borrow_spread * borrow)
        variance = float(w @ sigma @ w)
        if variance <= 1e-18:
            return 1e9
        return -excess / np.sqrt(variance)

    constraints = [
        {"type": "eq", "fun": lambda z: float(unpack(z)[0].sum() + unpack(z)[1] - unpack(z)[2] - 1.0)},
        {"type": "ineq", "fun": lambda z: float(max_leverage - unpack(z)[0].sum())},
    ]
    bounds = [(0.0, float(max_weight))] * n + [(0.0, 1.0), (0.0, borrow_cap)]
    initial = np.concatenate([np.full(n, 1.0 / n), np.array([0.0, 0.0])])
    result = minimize(
        objective,
        initial,
        method="SLSQP",
        bounds=bounds,
        constraints=constraints,
        options={"maxiter": 2000, "ftol": 1e-12},
    )
    if not result.success:
        warnings.warn(
            f"Levered MVO did not fully converge: {result.message}",
            RuntimeWarning,
        )
    weights = np.clip(result.x[:n], 0.0, max_weight)
    return _coerce_series(weights, labels)


def max_sharpe_weights(
    exp_returns: pd.Series | np.ndarray,
    cov: pd.DataFrame | np.ndarray,
    risk_free_rate: float,
    max_weight: float = MAX_WEIGHT,
    initial_weights: np.ndarray | None = None,
) -> pd.Series:
    """Long-only, fully invested max-Sharpe weights under a single-name cap."""
    mu = np.asarray(exp_returns, dtype=float).ravel()
    sigma = np.asarray(cov, dtype=float)
    labels = list(cov.index) if isinstance(cov, pd.DataFrame) else list(range(len(mu)))
    n = len(mu)
    initial = (
        np.full(n, 1.0 / n)
        if initial_weights is None
        else np.asarray(initial_weights, dtype=float)
    )

    def neg_sharpe(w: np.ndarray) -> float:
        variance = float(w @ sigma @ w)
        if variance <= 1e-18:
            return 1e9
        return -float((w @ mu - risk_free_rate) / np.sqrt(variance))

    constraints = [{"type": "eq", "fun": lambda w: float(w.sum() - 1.0)}]
    bounds = [(0.0, float(max_weight))] * n
    result = minimize(
        neg_sharpe,
        initial,
        method="SLSQP",
        bounds=bounds,
        constraints=constraints,
        options={"maxiter": 2000, "ftol": 1e-12},
    )
    if not result.success:
        warnings.warn(
            f"Max-Sharpe did not fully converge: {result.message}",
            RuntimeWarning,
        )
    weights = np.clip(result.x, 0.0, max_weight)
    return _coerce_series(weights / weights.sum(), labels)


def mean_variance_utility_weights(
    exp_returns: pd.Series | np.ndarray,
    cov: pd.DataFrame | np.ndarray,
    risk_free_rate: float,
    gamma: float = 4.0,
    max_weight: float = MAX_WEIGHT,
    allow_cash: bool = True,
) -> pd.Series:
    """Quadratic mean-variance utility with risk aversion gamma, not Kelly."""
    mu = np.asarray(exp_returns, dtype=float).ravel()
    sigma = np.asarray(cov, dtype=float)
    labels = list(cov.index) if isinstance(cov, pd.DataFrame) else list(range(len(mu)))
    n = len(mu)
    w = cp.Variable(n)
    objective = cp.Maximize(
        (mu - risk_free_rate) @ w - 0.5 * float(gamma) * cp.quad_form(w, cp.psd_wrap(sigma))
    )
    constraints: list[Any] = [w >= 0.0, w <= float(max_weight)]
    constraints.append(cp.sum(w) <= 1.0 if allow_cash else cp.sum(w) == 1.0)
    problem = cp.Problem(objective, constraints)
    problem.solve(solver="CLARABEL")
    if problem.status not in {"optimal", "optimal_inaccurate"}:
        raise RuntimeError(f"Mean-variance utility failed: {problem.status}")
    weights = np.clip(np.asarray(w.value, dtype=float).ravel(), 0.0, max_weight)
    return _coerce_series(weights, labels)


def fractional_kelly_weights(
    returns_df: pd.DataFrame,
    rf_daily: pd.Series,
    fraction: float = 0.5,
    max_weight: float = MAX_WEIGHT,
    max_leverage: float = 1.30,
    borrow_spread: float = 0.015,
) -> pd.Series:
    """True fractional Kelly from a log-growth objective on historical scenarios."""
    scenarios = returns_df.to_numpy(dtype=float)
    rf = rf_daily.reindex(returns_df.index).ffill().fillna(0.0).to_numpy(dtype=float)
    assets = list(returns_df.columns)
    n = len(assets)
    borrow_cap = max(0.0, float(max_leverage) - 1.0)
    daily_spread = float(borrow_spread) / TRADING_DAYS

    def unpack(z: np.ndarray) -> tuple[np.ndarray, float, float]:
        return z[:n], float(z[n]), float(z[n + 1])

    def portfolio_scenarios(z: np.ndarray) -> np.ndarray:
        w, cash, borrow = unpack(z)
        return scenarios @ w + cash * rf - borrow * (rf + daily_spread)

    def objective(z: np.ndarray) -> float:
        growth = 1.0 + portfolio_scenarios(z)
        if np.any(growth <= 1e-8):
            return 1e9 + float(np.sum(np.maximum(1e-8 - growth, 0.0) * 1e6))
        return -float(np.mean(np.log(growth)))

    constraints = [
        {"type": "eq", "fun": lambda z: float(unpack(z)[0].sum() + unpack(z)[1] - unpack(z)[2] - 1.0)},
        {"type": "ineq", "fun": lambda z: float(max_leverage - unpack(z)[0].sum())},
        {"type": "ineq", "fun": lambda z: float((1.0 + portfolio_scenarios(z)).min() - 1e-5)},
    ]
    bounds = [(0.0, float(max_weight))] * n + [(0.0, 1.0), (0.0, borrow_cap)]
    initial = np.concatenate([np.full(n, 1.0 / n), np.array([0.0, 0.0])])
    result = minimize(
        objective,
        initial,
        method="SLSQP",
        bounds=bounds,
        constraints=constraints,
        options={"maxiter": 1000, "ftol": 1e-10},
    )
    if not result.success:
        warnings.warn(
            f"Fractional Kelly did not fully converge: {result.message}",
            RuntimeWarning,
        )
    full_weights = np.clip(result.x[:n], 0.0, max_weight)
    scaled = float(fraction) * full_weights
    return _coerce_series(scaled, assets)


def hrp_weights(
    cov: pd.DataFrame,
    corr: pd.DataFrame | None = None,
    linkage_method: str = "single",
    bisection: Literal["tree", "halves"] = "tree",
) -> pd.Series:
    """Hierarchical risk parity with tree-based recursive bisection by default."""
    sigma = np.asarray(cov, dtype=float)
    labels = list(cov.index)
    n = sigma.shape[0]
    corr_df = correlation_from_cov(cov) if corr is None else corr
    corr_arr = np.asarray(corr_df, dtype=float)
    distance = np.sqrt(np.clip(0.5 * (1.0 - corr_arr), 0.0, 1.0))
    np.fill_diagonal(distance, 0.0)
    link = linkage(squareform(distance, checks=False), method=linkage_method)

    def cluster_variance(indices: list[int]) -> float:
        sub = sigma[np.ix_(indices, indices)]
        inverse_var = 1.0 / np.maximum(np.diag(sub), 1e-18)
        inverse_var = inverse_var / inverse_var.sum()
        return float(inverse_var @ sub @ inverse_var)

    if bisection == "tree":
        root = to_tree(link)

        def leaf_ids(node: Any) -> list[int]:
            if node.is_leaf():
                return [int(node.id)]
            return leaf_ids(node.left) + leaf_ids(node.right)

        def recurse(node: Any) -> tuple[list[int], np.ndarray]:
            leaves = leaf_ids(node)
            if len(leaves) == 1:
                return leaves, np.array([1.0])
            left_leaves = leaf_ids(node.left)
            right_leaves = leaf_ids(node.right)
            var_left = cluster_variance(left_leaves)
            var_right = cluster_variance(right_leaves)
            alpha = 1.0 - var_left / (var_left + var_right)
            left_order, left_w = recurse(node.left)
            right_order, right_w = recurse(node.right)
            return left_order + right_order, np.concatenate(
                [left_w * alpha, right_w * (1.0 - alpha)]
            )

        order, ordered_weights = recurse(root)
    elif bisection == "halves":
        from scipy.cluster.hierarchy import leaves_list

        order = [int(i) for i in leaves_list(link)]

        def recurse_halves(indices: list[int]) -> np.ndarray:
            if len(indices) == 1:
                return np.array([1.0])
            half = len(indices) // 2
            left, right = indices[:half], indices[half:]
            var_left = cluster_variance(left)
            var_right = cluster_variance(right)
            alpha = 1.0 - var_left / (var_left + var_right)
            return np.concatenate(
                [recurse_halves(left) * alpha, recurse_halves(right) * (1.0 - alpha)]
            )

        ordered_weights = recurse_halves(order)
    else:
        raise ValueError("bisection must be 'tree' or 'halves'")

    weights = np.empty(n)
    weights[np.asarray(order, dtype=int)] = ordered_weights
    return _coerce_series(weights, labels)


def hcp_weights(
    cov: pd.DataFrame,
    corr: pd.DataFrame | None = None,
    n_clusters: int = 3,
    linkage_method: str = "average",
) -> pd.Series:
    """Hierarchical clustering portfolios with equal cluster budgets."""
    sigma = np.asarray(cov, dtype=float)
    labels = list(cov.index)
    n = len(labels)
    corr_df = correlation_from_cov(cov) if corr is None else corr
    corr_arr = np.asarray(corr_df, dtype=float)
    distance = np.sqrt(np.clip(0.5 * (1.0 - corr_arr), 0.0, 1.0))
    np.fill_diagonal(distance, 0.0)
    link = linkage(squareform(distance, checks=False), method=linkage_method)
    cluster_count = max(1, min(int(n_clusters), n))
    cluster_labels = fcluster(link, cluster_count, criterion="maxclust")
    clusters = sorted(set(int(label) for label in cluster_labels))
    weights = np.zeros(n)
    for cluster in clusters:
        idx = np.where(cluster_labels == cluster)[0]
        sub = sigma[np.ix_(idx, idx)]
        inverse_vol = 1.0 / np.sqrt(np.maximum(np.diag(sub), 1e-18))
        inverse_vol = inverse_vol / inverse_vol.sum()
        weights[idx] = inverse_vol / len(clusters)
    return _coerce_series(weights, labels)


def min_correlation_weights(
    corr: pd.DataFrame,
    max_weight: float = MAX_WEIGHT,
) -> pd.Series:
    """Long-only minimum-correlation portfolio."""
    corr_arr = np.asarray(corr, dtype=float)
    labels = list(corr.index)
    n = len(labels)

    def objective(w: np.ndarray) -> float:
        return float(w @ corr_arr @ w)

    result = minimize(
        objective,
        np.full(n, 1.0 / n),
        method="SLSQP",
        bounds=[(0.0, float(max_weight))] * n,
        constraints=[{"type": "eq", "fun": lambda w: float(w.sum() - 1.0)}],
        options={"maxiter": 2000, "ftol": 1e-14},
    )
    if not result.success:
        warnings.warn(
            f"Min-correlation did not fully converge: {result.message}",
            RuntimeWarning,
        )
    weights = np.clip(result.x, 0.0, max_weight)
    return _coerce_series(weights / weights.sum(), labels)


def max_diversification_weights(
    cov: pd.DataFrame,
    max_weight: float = MAX_WEIGHT,
) -> pd.Series:
    """Long-only maximum-diversification portfolio."""
    sigma = np.asarray(cov, dtype=float)
    labels = list(cov.index)
    vols = np.sqrt(np.maximum(np.diag(sigma), 1e-18))
    n = len(labels)

    def objective(w: np.ndarray) -> float:
        denominator = np.sqrt(max(float(w @ sigma @ w), 1e-18))
        return -float((w @ vols) / denominator)

    result = minimize(
        objective,
        np.full(n, 1.0 / n),
        method="SLSQP",
        bounds=[(0.0, float(max_weight))] * n,
        constraints=[{"type": "eq", "fun": lambda w: float(w.sum() - 1.0)}],
        options={"maxiter": 2000, "ftol": 1e-14},
    )
    if not result.success:
        warnings.warn(
            f"Max-diversification did not fully converge: {result.message}",
            RuntimeWarning,
        )
    weights = np.clip(result.x, 0.0, max_weight)
    return _coerce_series(weights / weights.sum(), labels)


def empirical_cvar_weights(
    returns_df: pd.DataFrame,
    alpha: float = 0.99,
    max_weight: float = MAX_WEIGHT,
    min_weight: float = 0.0,
    regularize: bool = False,
    diversification_penalty: float = 0.005,
    solver: str = "CLARABEL",
) -> pd.Series:
    """Rockafellar-Uryasev empirical CVaR linear program."""
    scenarios = returns_df.to_numpy(dtype=float)
    assets = list(returns_df.columns)
    n_obs, n_assets = scenarios.shape
    weights = cp.Variable(n_assets)
    threshold = cp.Variable()
    excess = cp.Variable(n_obs)
    cvar_objective = threshold + (1.0 / (n_obs * (1.0 - float(alpha)))) * cp.sum(excess)
    objective: Any = cp.Minimize(cvar_objective)
    if regularize:
        target = np.full(n_assets, 1.0 / n_assets)
        objective = cp.Minimize(
            cvar_objective
            + float(diversification_penalty) * cp.sum_squares(weights - target)
        )
    constraints: list[Any] = [
        cp.sum(weights) == 1.0,
        weights >= float(min_weight),
        weights <= float(max_weight),
        excess >= 0.0,
        -scenarios @ weights - threshold <= excess,
    ]
    problem = cp.Problem(objective, constraints)
    problem.solve(solver=solver)
    if problem.status not in {"optimal", "optimal_inaccurate"}:
        raise RuntimeError(f"CVaR LP failed: {problem.status}")
    result = np.clip(np.asarray(weights.value, dtype=float).ravel(), 0.0, max_weight)
    return _coerce_series(result / result.sum(), assets)


def cvar_portfolio_stats(
    weights: pd.Series | np.ndarray,
    returns_df: pd.DataFrame,
    alpha: float = 0.99,
) -> dict[str, float]:
    """Empirical tail count, VaR, and CVaR for a weighted portfolio."""
    w = np.asarray(weights, dtype=float).ravel()
    portfolio = returns_df.to_numpy(dtype=float) @ w
    losses = -portfolio
    threshold = float(np.quantile(losses, float(alpha)))
    tail = losses[losses >= threshold - 1e-12]
    n_expected = int(np.ceil(len(losses) * (1.0 - float(alpha))))
    return {
        "threshold_var": threshold,
        "cvar": float(tail.mean()) if len(tail) else threshold,
        "n_tail_observations": int(len(tail)),
        "n_expected_tail": n_expected,
        "n_total_observations": int(len(losses)),
    }


def sector_neutral_risk_parity_weights(
    cov: pd.DataFrame,
    sectors: pd.Series,
    max_weight: float = MAX_WEIGHT,
) -> pd.Series:
    """Risk parity with equal total risk budget per sector."""
    sigma = np.asarray(cov, dtype=float)
    labels = list(cov.index)
    n = len(labels)
    sector_series = pd.Series(sectors, dtype="object").reindex(labels)
    unique_sectors = sorted(sector_series.dropna().unique().tolist())
    if len(unique_sectors) < 2:
        return risk_parity_weights(cov, max_weight=max_weight)
    masks = [sector_series.to_numpy() == sector for sector in unique_sectors]
    target = 1.0 / len(unique_sectors)

    def objective(w: np.ndarray) -> float:
        contributions = w * (sigma @ w)
        total = float(contributions.sum())
        if total <= 0:
            return 1e9
        sector_contributions = np.array(
            [float(contributions[mask].sum() / total) for mask in masks]
        )
        return float(np.sum((sector_contributions - target) ** 2))

    initial = np.full(n, 1.0 / n)
    result = minimize(
        objective,
        initial,
        method="SLSQP",
        bounds=[(0.0, float(max_weight))] * n,
        constraints=[{"type": "eq", "fun": lambda w: float(w.sum() - 1.0)}],
        options={"maxiter": 3000, "ftol": 1e-16},
    )
    if not result.success:
        warnings.warn(
            f"Sector-neutral risk parity did not fully converge: {result.message}",
            RuntimeWarning,
        )
    weights = np.clip(result.x, 0.0, max_weight)
    return _coerce_series(weights / weights.sum(), labels)


def sector_risk_contributions(
    weights: pd.Series | np.ndarray,
    cov: pd.DataFrame,
    sectors: pd.Series,
) -> pd.Series:
    """Euler risk contribution by sector."""
    w = np.asarray(weights, dtype=float).ravel()
    sigma = np.asarray(cov, dtype=float)
    labels = list(cov.index)
    contribution = w * (sigma @ w)
    total = float(contribution.sum())
    sector_series = pd.Series(sectors, dtype="object").reindex(labels)
    by_sector = (
        pd.Series(contribution / total, index=labels)
        .groupby(sector_series)
        .sum()
        .sort_index()
    )
    return by_sector.rename("risk_contribution")


def build_bl_score_views(
    prior_excess: np.ndarray | pd.Series,
    score_z: np.ndarray | pd.Series,
    tilt_scale: float = 0.01,
) -> tuple[np.ndarray, np.ndarray]:
    """Asset-level BL pick matrix and views from prior plus score tilt."""
    prior = np.asarray(prior_excess, dtype=float).ravel()
    scores = np.asarray(score_z, dtype=float).ravel()
    n = len(prior)
    if len(scores) != n:
        raise ValueError("score_z and prior_excess must have the same length.")
    pick = np.eye(n)
    views = prior + float(tilt_scale) * scores
    return pick, views


def black_litterman_score_weights(
    cov: pd.DataFrame,
    risk_free_rate: float,
    market_weights: pd.Series | np.ndarray,
    score_z: pd.Series | np.ndarray,
    risk_aversion: float = 2.5,
    tau: float = 0.05,
    view_confidence: float = 0.35,
    tilt_scale: float = 0.01,
    max_weight: float = MAX_WEIGHT,
) -> tuple[pd.Series, pd.Series, pd.Series]:
    """BL posterior expected returns and max-Sharpe weights from score views."""
    sigma = np.asarray(cov, dtype=float)
    labels = list(cov.index) if isinstance(cov, pd.DataFrame) else list(range(sigma.shape[0]))
    market = np.asarray(market_weights, dtype=float).ravel()
    if market.sum() <= 0:
        raise ValueError("Market weights must have positive sum.")
    market = market / market.sum()
    scores = np.asarray(score_z, dtype=float).ravel()
    prior_excess = float(risk_aversion) * (sigma @ market)
    pick, views = build_bl_score_views(prior_excess, scores, tilt_scale=tilt_scale)
    confidences = [float(view_confidence)] * len(labels)
    bl_total, prior_total = black_litterman_expected_returns(
        cov_matrix=sigma,
        risk_free_rate=float(risk_free_rate),
        P=pick,
        Q=views,
        market_weights=market,
        risk_aversion=float(risk_aversion),
        tau=float(tau),
        view_confidences=confidences,
    )
    posterior = pd.Series(bl_total, index=labels)
    prior = pd.Series(prior_total, index=labels)
    weights = max_sharpe_weights(posterior, cov, risk_free_rate, max_weight=max_weight)
    return weights, posterior, prior


def _bootstrap_indices(
    n_obs: int,
    block_size: int,
    n_draws: int,
    rng: np.random.Generator,
) -> np.ndarray:
    block_size = max(1, min(int(block_size), n_obs))
    n_blocks = int(np.ceil(n_obs / block_size))
    starts = rng.integers(0, n_obs, size=(n_draws, n_blocks))
    offsets = np.arange(block_size)
    indices = (starts[:, :, None] + offsets[None, None, :]) % n_obs
    return indices.reshape(n_draws, -1)[:, :n_obs]


def resampled_max_sharpe_weights(
    returns_df: pd.DataFrame,
    risk_free_rate: float,
    n_draws: int = 500,
    block_size: int = 20,
    max_weight: float = MAX_WEIGHT,
    seed: int = 42,
    use_james_stein: bool = True,
) -> tuple[pd.Series, pd.DataFrame]:
    """Block-bootstrap resampled max-Sharpe weights."""
    arr = returns_df.to_numpy(dtype=float)
    columns = list(returns_df.columns)
    rng = np.random.default_rng(int(seed))
    indices = _bootstrap_indices(len(returns_df), block_size, int(n_draws), rng)
    draws: list[np.ndarray] = []
    for draw_idx in indices:
        boot = pd.DataFrame(arr[draw_idx], columns=columns)
        cov = estimate_covariance(boot, method="ledoit_wolf")
        means = (
            james_stein_expected_returns(boot)
            if use_james_stein
            else boot.mean() * TRADING_DAYS
        )
        weights = max_sharpe_weights(means, cov, risk_free_rate, max_weight=max_weight)
        draws.append(weights.to_numpy(dtype=float))
    draw_frame = pd.DataFrame(draws, columns=columns)
    return draw_frame.mean().rename("resampled_mean"), draw_frame


def frontier_weights(
    exp_returns: pd.Series,
    cov: pd.DataFrame,
    target_return: float,
    max_weight: float = MAX_WEIGHT,
) -> pd.Series | None:
    """Minimum-variance portfolio at or above a target return."""
    mu = np.asarray(exp_returns, dtype=float).ravel()
    sigma = np.asarray(cov, dtype=float)
    assets = list(cov.index)
    n = len(assets)
    w = cp.Variable(n)
    constraints = [
        cp.sum(w) == 1.0,
        w >= 0.0,
        w <= float(max_weight),
        mu @ w >= float(target_return),
    ]
    problem = cp.Problem(cp.Minimize(cp.quad_form(w, cp.psd_wrap(sigma))), constraints)
    problem.solve(solver="CLARABEL")
    if problem.status not in {"optimal", "optimal_inaccurate"}:
        return None
    result = np.clip(np.asarray(w.value, dtype=float).ravel(), 0.0, max_weight)
    return _coerce_series(result, assets)


def efficient_frontier(
    exp_returns: pd.Series,
    cov: pd.DataFrame,
    max_weight: float = MAX_WEIGHT,
    n_points: int = 25,
) -> pd.DataFrame:
    """Trace a constrained long-only frontier over target returns."""
    mu = np.asarray(exp_returns, dtype=float).ravel()
    sigma = np.asarray(cov, dtype=float)
    assets = list(cov.index)
    n = len(assets)
    minimum = min_variance_weights(cov, max_weight=max_weight)
    w_max = cp.Variable(n)
    max_problem = cp.Problem(
        cp.Maximize(mu @ w_max),
        [cp.sum(w_max) == 1.0, w_max >= 0.0, w_max <= float(max_weight)],
    )
    max_problem.solve(solver="CLARABEL")
    if max_problem.status not in {"optimal", "optimal_inaccurate"}:
        raise RuntimeError(f"Maximum-return frontier anchor failed: {max_problem.status}")
    min_return = float(mu @ minimum.to_numpy(dtype=float))
    max_return = float(max_problem.value)
    rows: list[dict[str, float]] = []
    for target in np.linspace(min_return, max_return * 0.999, int(n_points)):
        weights = frontier_weights(exp_returns, cov, float(target), max_weight=max_weight)
        if weights is None:
            continue
        arr = weights.to_numpy(dtype=float)
        rows.append(
            {
                "target_return": float(target),
                "expected_return": float(mu @ arr),
                "volatility": float(np.sqrt(max(float(arr @ sigma @ arr), 0.0))),
                "n_effective": float(1.0 / np.sum(arr**2)),
                "max_weight": float(arr.max()),
            }
        )
    return pd.DataFrame(rows)


def cardinality_min_variance_enumeration(
    cov: pd.DataFrame,
    cardinality: int,
    max_weight: float = MAX_WEIGHT,
) -> tuple[pd.Series, float, list[str]]:
    """Exact minimum-variance portfolio over all cardinality-sized subsets."""
    assets = list(cov.index)
    n = len(assets)
    best_variance = np.inf
    best_weights: pd.Series | None = None
    best_subset: list[str] = []
    for subset in combinations(range(n), int(cardinality)):
        idx = list(subset)
        sub_cov = cov.iloc[idx, idx]
        try:
            sub_weights = min_variance_weights(sub_cov, max_weight=max_weight)
        except RuntimeError:
            continue
        arr = sub_weights.to_numpy(dtype=float)
        variance = float(arr @ sub_cov.to_numpy(dtype=float) @ arr)
        if variance < best_variance:
            best_variance = variance
            best_subset = [assets[i] for i in idx]
            best_weights = pd.Series(0.0, index=assets)
            best_weights.loc[best_subset] = arr
    if best_weights is None:
        raise RuntimeError("No feasible cardinality subset found.")
    return best_weights, best_variance, best_subset


def build_cardinality_mip_problem(
    cov: pd.DataFrame,
    cardinality: int,
    max_weight: float = MAX_WEIGHT,
) -> tuple[cp.Problem, cp.Variable, cp.Variable]:
    """Build the mixed-integer cardinality minimum-variance formulation."""
    sigma = np.asarray(cov, dtype=float)
    n = sigma.shape[0]
    weights = cp.Variable(n)
    selected = cp.Variable(n, boolean=True)
    constraints = [
        cp.sum(weights) == 1.0,
        cp.sum(selected) == int(cardinality),
        weights >= 0.0,
        weights <= float(max_weight) * selected,
    ]
    problem = cp.Problem(cp.Minimize(cp.quad_form(weights, cp.psd_wrap(sigma))), constraints)
    return problem, weights, selected


def solve_cardinality_min_variance_mip(
    cov: pd.DataFrame,
    cardinality: int,
    max_weight: float = MAX_WEIGHT,
) -> dict[str, Any]:
    """Attempt a MIP solve and report whether a MIP-capable solver is available."""
    problem, weights, _ = build_cardinality_mip_problem(cov, cardinality, max_weight)
    installed = set(cp.installed_solvers())
    candidates = [solver for solver in MIP_SOLVERS if solver in installed]
    if not candidates:
        return {
            "status": "fallback",
            "solver": None,
            "weights": None,
            "message": (
                f"No MIP-capable solver installed; available={sorted(installed)}"
            ),
        }
    solver = candidates[0]
    try:
        problem.solve(solver=solver)
    except Exception as exc:
        return {
            "status": "fallback",
            "solver": solver,
            "weights": None,
            "message": f"{solver} failed: {exc}",
        }
    if problem.status not in {"optimal", "optimal_inaccurate"}:
        return {
            "status": "fallback",
            "solver": solver,
            "weights": None,
            "message": f"{solver} status={problem.status}",
        }
    result = np.clip(np.asarray(weights.value, dtype=float).ravel(), 0.0, max_weight)
    return {
        "status": "optimal",
        "solver": solver,
        "weights": _coerce_series(result / result.sum(), list(cov.index)),
        "message": f"{solver} optimal",
    }


def cardinality_min_variance_weights(
    cov: pd.DataFrame,
    cardinality: int,
    max_weight: float = MAX_WEIGHT,
) -> dict[str, Any]:
    """Solve cardinality min-variance via MIP when possible, else enumeration."""
    mip = solve_cardinality_min_variance_mip(cov, cardinality, max_weight)
    if mip["weights"] is not None:
        weights = mip["weights"]
        variance = float(
            weights.to_numpy() @ cov.to_numpy(dtype=float) @ weights.to_numpy()
        )
        subset = weights[weights > 1e-8].index.tolist()
        return {
            "method": f"cvxpy MIP ({mip['solver']})",
            "weights": weights,
            "variance": variance,
            "subset": subset,
            "message": mip["message"],
        }
    weights, variance, subset = cardinality_min_variance_enumeration(
        cov, cardinality, max_weight
    )
    return {
        "method": "exact subset enumeration fallback",
        "weights": weights,
        "variance": variance,
        "subset": subset,
        "message": mip["message"],
    }


WALK_FORWARD_STRATEGIES = (
    "Equal weight",
    "Min variance",
    "Min variance cap 25%",
    "Risk parity",
    "HRP",
    "HCP",
    "Max diversification",
    "Min correlation",
    "Max Sharpe (JS)",
    "Mean-variance utility (gamma=4)",
    "Fractional Kelly (50%)",
    "CVaR 99%",
    "CVaR 95%",
    "CVaR 99% regularized",
    "Sector-neutral risk parity",
    "Resampled MS",
)


def _risk_free_known_at(history: pd.DataFrame, context: "StrategyContext") -> float:
    """Return the annual risk-free rate observed on or before the history end."""
    rate_series = context.risk_free_annual_series.sort_index()
    known = rate_series.loc[: history.index[-1]].dropna()
    if known.empty:
        raise ValueError("No risk-free rate observation on or before the rebalance date.")
    return float(known.iloc[-1])


def strategy_weights(
    name: str,
    history: pd.DataFrame,
    context: "StrategyContext",
) -> pd.Series:
    """Compute causal portfolio weights for a named strategy."""
    assets = list(history.columns)
    cov = estimate_covariance(history, method="ledoit_wolf")
    corr = correlation_from_cov(cov)
    if name == "Equal weight":
        return equal_weight_weights(assets)
    if name == "Min variance":
        return min_variance_weights(cov, max_weight=1.0)
    if name == "Min variance cap 25%":
        return min_variance_weights(cov, max_weight=context.minvar_cap)
    if name == "Risk parity":
        return risk_parity_weights(cov, max_weight=1.0)
    if name == "HRP":
        return hrp_weights(cov, corr, linkage_method="single", bisection="tree")
    if name == "HCP":
        return hcp_weights(cov, corr, n_clusters=context.hcp_clusters)
    if name == "Max diversification":
        return max_diversification_weights(cov, max_weight=context.max_weight)
    if name == "Min correlation":
        return min_correlation_weights(corr, max_weight=context.max_weight)
    if name == "Max Sharpe (JS)":
        means = james_stein_expected_returns(history)
        return max_sharpe_weights(
            means,
            cov,
            _risk_free_known_at(history, context),
            max_weight=context.max_weight,
        )
    if name == "Mean-variance utility (gamma=4)":
        means = james_stein_expected_returns(history)
        return mean_variance_utility_weights(
            means,
            cov,
            _risk_free_known_at(history, context),
            gamma=4.0,
            max_weight=context.max_weight,
            allow_cash=True,
        )
    if name == "Fractional Kelly (50%)":
        rf_hist = context.risk_free_daily.reindex(history.index).ffill().fillna(0.0)
        return fractional_kelly_weights(
            history,
            rf_hist,
            fraction=context.kelly_fraction,
            max_weight=context.kelly_max_weight,
            max_leverage=context.max_leverage,
            borrow_spread=context.borrow_spread,
        )
    if name == "CVaR 99%":
        return empirical_cvar_weights(
            history, alpha=0.99, max_weight=context.max_weight
        )
    if name == "CVaR 95%":
        return empirical_cvar_weights(
            history, alpha=0.95, max_weight=context.max_weight
        )
    if name == "CVaR 99% regularized":
        return empirical_cvar_weights(
            history,
            alpha=0.99,
            max_weight=context.cvar_reg_max_weight,
            min_weight=context.cvar_reg_min_weight,
            regularize=True,
            diversification_penalty=context.cvar_diversification_penalty,
        )
    if name == "Sector-neutral risk parity":
        return sector_neutral_risk_parity_weights(
            cov,
            context.sectors.reindex(assets),
            max_weight=context.sector_neutral_max_weight,
        )
    if name == "Resampled MS":
        mean_weights, _ = resampled_max_sharpe_weights(
            history,
            risk_free_rate=_risk_free_known_at(history, context),
            n_draws=context.resample_draws,
            block_size=context.resample_block,
            max_weight=context.max_weight,
            seed=context.resample_seed,
            use_james_stein=True,
        )
        return mean_weights
    raise ValueError(f"Unknown strategy: {name}")


@dataclass(frozen=True)
class StrategyContext:
    """Static, documented inputs shared by all strategy weight functions."""

    risk_free_annual_series: pd.Series
    risk_free_daily: pd.Series
    sectors: pd.Series
    market_returns: pd.Series | None = None
    equity_risk_premium: float = 0.05
    max_weight: float = MAX_WEIGHT
    minvar_cap: float = 0.25
    max_leverage: float = 1.30
    borrow_spread: float = 0.015
    hcp_clusters: int = 3
    cvar_reg_max_weight: float = 0.25
    cvar_reg_min_weight: float = 0.02
    cvar_diversification_penalty: float = 0.005
    kelly_fraction: float = 0.5
    kelly_max_weight: float = MAX_WEIGHT
    resample_draws: int = 10
    resample_block: int = 20
    resample_seed: int = 42
    sector_neutral_max_weight: float = MAX_WEIGHT


@dataclass
class BacktestResult:
    """Daily backtest output and trading diagnostics."""

    returns: pd.Series
    nav: pd.Series
    weights: pd.DataFrame
    total_turnover: float
    rebalances: int
    total_cost: float


def _target_weights(
    target: pd.Series,
    assets: list[str],
    max_weight_check: float = 1.0,
) -> pd.Series:
    series = pd.Series(target, dtype=float).reindex(assets).fillna(0.0).clip(lower=0.0)
    total = float(series.sum())
    if total <= 0:
        raise RuntimeError("Strategy returned zero invested weight.")
    if total > max_weight_check + 1e-6:
        series = series / total
    return series


def _trade_cost_flat(
    target: pd.Series,
    current: pd.Series,
    current_cash: float,
    cost_bps: float,
) -> tuple[float, float]:
    target_cash = 1.0 - float(target.sum())
    turnover = 0.5 * (
        float(np.abs(target - current).sum()) + abs(target_cash - current_cash)
    )
    return turnover * float(cost_bps) / 10_000.0, turnover


def _trade_cost_ticker(
    target: pd.Series,
    current: pd.Series,
    history: pd.DataFrame,
    cost_table: pd.DataFrame,
    parameters: dict[str, float],
) -> tuple[float, float]:
    assets = list(target.index)
    target_cash = 1.0 - float(target.sum())
    current_cash = 1.0 - float(current.sum())
    turnover = 0.5 * (
        float(np.abs(target - current).sum()) + abs(target_cash - current_cash)
    )
    trades = (target - current).abs()
    if float(trades.sum()) <= 1e-12:
        return 0.0, turnover
    trailing = history.iloc[-60:] if len(history) >= 60 else history
    daily_vol = trailing.std(ddof=1).reindex(assets).fillna(0.02).clip(lower=1e-4)
    portfolio_value = float(parameters.get("portfolio_value", 10_000_000.0))
    participation = float(parameters.get("participation_rate", 0.20))
    impact_coefficient = float(parameters.get("impact_coefficient", 0.10))
    rates = []
    for asset in assets:
        trade_weight = float(trades.get(asset, 0.0))
        if trade_weight <= 0.0:
            rates.append(0.0)
            continue
        half_spread = float(cost_table.loc[asset, "half_spread_bps"]) / 10_000.0
        adv_dollars = float(cost_table.loc[asset, "adv_dollars"])
        notional = trade_weight * portfolio_value
        days = notional / max(adv_dollars * participation, 1e-12)
        impact = impact_coefficient * float(daily_vol[asset]) * np.sqrt(max(days, 0.0))
        rates.append(trade_weight * (half_spread + impact))
    return float(sum(rates)), turnover


def run_backtest(
    returns_df: pd.DataFrame,
    weight_fn: Callable[[pd.DataFrame], pd.Series],
    risk_free_daily: pd.Series,
    lookback: int | Literal["expanding"] = 252,
    start: str = "2019-01-01",
    mode: Literal["monthly", "band"] = "monthly",
    drift_band: float = 0.05,
    cost_spec: dict[str, Any] | None = None,
    target_cache: dict[pd.Timestamp, pd.Series] | None = None,
) -> BacktestResult:
    """Backtest any causal weight function with monthly or band rebalancing."""
    assets = list(returns_df.columns)
    dates = returns_df.index
    asset_returns = returns_df.to_numpy(dtype=float)
    month_codes = dates.year.to_numpy() * 12 + dates.month.to_numpy()
    warmup = 252
    start_pos = max(warmup, int(np.searchsorted(dates, pd.Timestamp(start))))
    if start_pos >= len(dates):
        raise ValueError("Backtest start is after the available return dates.")
    rf = risk_free_daily.reindex(dates).ffill().fillna(0.0).to_numpy(dtype=float)
    cache = {} if target_cache is None else target_cache
    cost_spec = dict(cost_spec or {"mode": "flat", "cost_bps": 10.0})
    cost_mode = str(cost_spec.get("mode", "flat"))

    def history_at(position: int) -> pd.DataFrame:
        if lookback == "expanding":
            history = returns_df.iloc[:position]
        else:
            history = returns_df.iloc[max(0, position - int(lookback)) : position]
        if len(history) < 2:
            raise ValueError("Insufficient history for weight estimation.")
        return history

    def target_at(position: int) -> np.ndarray:
        date = dates[position]
        if date not in cache:
            raw_target = weight_fn(history_at(position))
            cache[date] = _target_weights(raw_target, assets)
        return cache[date].to_numpy(dtype=float)

    weights_current = np.zeros(len(assets), dtype=float)
    cash_current = 1.0
    nav = 1.0
    total_turnover = 0.0
    total_cost = 0.0
    rebalances = 0
    return_values: list[float] = []
    nav_values: list[float] = []
    weight_records: list[np.ndarray] = []
    weight_dates: list[pd.Timestamp] = []

    for position in range(start_pos, len(dates)):
        date = dates[position]
        is_review = position == start_pos or month_codes[position] != month_codes[position - 1]
        should_trade = False
        target = weights_current
        if is_review:
            target = target_at(position)
            target_cash = 1.0 - float(target.sum())
            if mode == "monthly":
                should_trade = True
            elif mode == "band":
                drift = max(
                    float(np.max(np.abs(target - weights_current))),
                    abs(target_cash - cash_current),
                )
                should_trade = drift > float(drift_band) or position == start_pos
            else:
                raise ValueError("mode must be 'monthly' or 'band'")
        cost_today = 0.0
        if should_trade:
            if cost_mode == "flat":
                target_cash = 1.0 - float(target.sum())
                turnover = 0.5 * (
                    float(np.abs(target - weights_current).sum())
                    + abs(target_cash - cash_current)
                )
                cost_today = turnover * float(cost_spec.get("cost_bps", 10.0)) / 10_000.0
            elif cost_mode == "ticker":
                target_series = pd.Series(target, index=assets)
                current_series = pd.Series(weights_current, index=assets)
                cost_today, turnover = _trade_cost_ticker(
                    target_series,
                    current_series,
                    history_at(position),
                    cost_spec["cost_table"],
                    cost_spec["parameters"],
                )
            else:
                raise ValueError(f"Unknown cost mode: {cost_mode}")
            nav *= max(0.0, 1.0 - cost_today)
            total_turnover += turnover
            total_cost += cost_today
            rebalances += 1
            weights_current = target.copy()
            cash_current = 1.0 - float(weights_current.sum())
            weight_records.append(weights_current.copy())
            weight_dates.append(date)

        day_returns = asset_returns[position]
        portfolio_return = float(weights_current @ day_returns + cash_current * rf[position])
        net_return = (1.0 - cost_today) * (1.0 + portfolio_return) - 1.0
        nav *= 1.0 + portfolio_return
        return_values.append(net_return)
        nav_values.append(nav)
        denominator = 1.0 + portfolio_return
        if denominator > 0:
            weights_current = weights_current * (1.0 + day_returns) / denominator
            cash_current = cash_current * (1.0 + rf[position]) / denominator

    out_index = dates[start_pos:]
    return_series = pd.Series(return_values, index=out_index, name="return")
    nav_series = pd.Series(nav_values, index=out_index, name="nav")
    weights_frame = pd.DataFrame(weight_records, index=pd.DatetimeIndex(weight_dates), columns=assets)
    return BacktestResult(
        returns=return_series,
        nav=nav_series,
        weights=weights_frame,
        total_turnover=float(total_turnover),
        rebalances=int(rebalances),
        total_cost=float(total_cost),
    )


def dynamic_sharpe(
    returns: pd.Series,
    rf_daily: pd.Series,
    periods: int = TRADING_DAYS,
) -> float:
    """Sharpe ratio using an aligned daily risk-free excess series."""
    r = pd.Series(returns, dtype=float).dropna()
    if len(r) < 2:
        return float("nan")
    rf = rf_daily.reindex(r.index).ffill().fillna(0.0)
    excess = r - rf
    std = float(excess.std(ddof=1))
    return float(excess.mean() / std * np.sqrt(periods)) if std > 0 else float("nan")


def active_return_and_ir(
    returns: pd.Series,
    benchmark: pd.Series,
    periods: int = TRADING_DAYS,
) -> tuple[float, float]:
    """Annualized arithmetic active return and information ratio."""
    joined = pd.concat([returns.rename("s"), benchmark.rename("b")], axis=1).dropna()
    if len(joined) < 2:
        return float("nan"), float("nan")
    active = joined["s"] - joined["b"]
    active_return = float(active.mean() * periods)
    std = float(active.std(ddof=1))
    ir = float(active.mean() / std * np.sqrt(periods)) if std > 0 else float("nan")
    return active_return, ir


def performance_metrics(
    returns: pd.Series,
    rf_daily: pd.Series,
    spy_returns: pd.Series | None = None,
    equal_weight_returns: pd.Series | None = None,
    total_turnover: float | None = None,
    rebalances: int | None = None,
    periods: int = TRADING_DAYS,
) -> dict[str, float]:
    """Compute CAGR, volatility, dynamic-rf Sharpe, drawdown, and active metrics."""
    r = pd.Series(returns, dtype=float).dropna()
    if r.empty:
        raise ValueError("Returns series is empty.")
    wealth = (1.0 + r).cumprod()
    cagr = float(wealth.iloc[-1] ** (periods / len(r)) - 1.0)
    vol = float(r.std(ddof=1) * np.sqrt(periods)) if len(r) > 1 else float("nan")
    sharpe = dynamic_sharpe(r, rf_daily, periods=periods)
    max_dd = float((wealth / wealth.cummax() - 1.0).min())
    row: dict[str, float] = {
        "CAGR": cagr,
        "Volatility": vol,
        "Sharpe": sharpe,
        "Max drawdown": max_dd,
    }
    if total_turnover is not None:
        row["Total one-way turnover"] = float(total_turnover)
    if rebalances is not None:
        row["Rebalances"] = int(rebalances)
    if spy_returns is not None:
        active, ir = active_return_and_ir(r, spy_returns, periods=periods)
        row["Excess vs SPY"] = active
        row["IR vs SPY"] = ir
    if equal_weight_returns is not None:
        active, ir = active_return_and_ir(r, equal_weight_returns, periods=periods)
        row["Excess vs EW"] = active
        row["IR vs EW"] = ir
    return row


def block_bootstrap_significance(
    strategy_returns: pd.Series,
    benchmark_returns: pd.Series,
    rf_daily: pd.Series,
    block_size: int = 20,
    n_draws: int = 500,
    seed: int = 42,
) -> dict[str, float]:
    """Paired circular block bootstrap of return and Sharpe differences."""
    joined = pd.concat(
        [strategy_returns.rename("strategy"), benchmark_returns.rename("benchmark")],
        axis=1,
        join="inner",
    ).dropna()
    if len(joined) < 2:
        raise ValueError("Need at least two aligned return observations.")
    rf = rf_daily.reindex(joined.index).ffill().fillna(0.0).to_numpy(dtype=float)
    strategy = joined["strategy"].to_numpy(dtype=float)
    benchmark = joined["benchmark"].to_numpy(dtype=float)
    active = strategy - benchmark
    excess_strategy = strategy - rf
    excess_benchmark = benchmark - rf
    point_active = float(active.mean() * TRADING_DAYS)
    std_active = float(active.std(ddof=1))
    point_sharpe_diff = dynamic_sharpe(
        joined["strategy"], rf_daily
    ) - dynamic_sharpe(joined["benchmark"], rf_daily)
    rng = np.random.default_rng(int(seed))
    indices = _bootstrap_indices(len(joined), block_size, n_draws, rng)
    active_draws = active[indices].mean(axis=1) * TRADING_DAYS
    strategy_excess_draws = excess_strategy[indices]
    benchmark_excess_draws = excess_benchmark[indices]
    strategy_sd = strategy_excess_draws.std(axis=1, ddof=1)
    benchmark_sd = benchmark_excess_draws.std(axis=1, ddof=1)
    strategy_sharpe = (
        strategy_excess_draws.mean(axis=1) / np.where(strategy_sd > 0, strategy_sd, np.nan)
    ) * np.sqrt(TRADING_DAYS)
    benchmark_sharpe = (
        benchmark_excess_draws.mean(axis=1) / np.where(benchmark_sd > 0, benchmark_sd, np.nan)
    ) * np.sqrt(TRADING_DAYS)
    sharpe_diff_draws = strategy_sharpe - benchmark_sharpe
    return {
        "active_return_ann": point_active,
        "active_ci_low": float(np.nanquantile(active_draws, 0.025)),
        "active_ci_high": float(np.nanquantile(active_draws, 0.975)),
        "sharpe_diff": float(point_sharpe_diff),
        "sharpe_diff_ci_low": float(np.nanquantile(sharpe_diff_draws, 0.025)),
        "sharpe_diff_ci_high": float(np.nanquantile(sharpe_diff_draws, 0.975)),
        "prob_sharpe_diff_gt0": float(np.nanmean(sharpe_diff_draws > 0.0)),
        "n_draws": int(n_draws),
        "block_size": int(block_size),
    }


def build_ticker_cost_table(
    tickers: list[str],
    snapshot_info: dict[str, dict[str, Any]],
    latest_prices: pd.Series,
    risk_config: dict[str, Any],
) -> pd.DataFrame:
    """Build ticker-level half-spread and ADV inputs from snapshot/config."""
    max_quote_spread = float(risk_config.get("max_quote_spread_bps", 100.0))
    fallback_spread = risk_config.get("fallback_spread_bps", {})
    fallback_adv = risk_config.get("fallback_adv_shares", {})
    rows: list[dict[str, Any]] = []
    for ticker in tickers:
        info = snapshot_info.get(ticker, {})
        bid = info.get("bid")
        ask = info.get("ask")
        source = "snapshot"
        valid_quote = (
            bid is not None
            and ask is not None
            and float(bid) > 0
            and float(ask) > 0
            and float(ask) > float(bid)
        )
        if valid_quote:
            mid = 0.5 * (float(bid) + float(ask))
            spread_bps = (float(ask) - float(bid)) / mid * 10_000.0
        else:
            spread_bps = float(fallback_spread.get(ticker, 5.0))
            source = "fallback"
        if not valid_quote or spread_bps > max_quote_spread:
            spread_bps = float(fallback_spread.get(ticker, 5.0))
            source = "fallback"
        volume = info.get("averageVolume")
        if volume is not None and np.isfinite(float(volume)) and float(volume) > 0:
            adv_shares = float(volume)
            adv_source = "snapshot"
        else:
            adv_shares = float(fallback_adv.get(ticker, 10_000_000.0))
            adv_source = "fallback"
        price = float(latest_prices.get(ticker, info.get("currentPrice", 1.0)))
        rows.append(
            {
                "ticker": ticker,
                "quote_spread_bps": spread_bps,
                "half_spread_bps": 0.5 * spread_bps,
                "spread_source": source,
                "adv_shares": adv_shares,
                "adv_source": adv_source,
                "adv_dollars": adv_shares * price,
            }
        )
    return pd.DataFrame(rows).set_index("ticker")


def volatility_target_overlay(
    base_returns: pd.Series,
    rf_daily: pd.Series,
    target_vol: float = 0.12,
    ewma_lambda: float = 0.94,
    leverage_cap: float = 1.0,
    borrow_spread: float = 0.015,
    min_vol: float = 0.02,
) -> tuple[pd.Series, pd.Series, pd.Series]:
    """Scale a base return stream to target EWMA volatility with a leverage cap."""
    r = pd.Series(base_returns, dtype=float).dropna()
    rf = rf_daily.reindex(r.index).ffill().fillna(0.0)
    variance = r.pow(2).ewm(alpha=1.0 - float(ewma_lambda), adjust=False).mean()
    sigma_prev = np.sqrt(variance.shift(1) * TRADING_DAYS).clip(lower=float(min_vol))
    exposure = (float(target_vol) / sigma_prev).clip(lower=0.0, upper=float(leverage_cap))
    exposure = exposure.fillna(0.0)
    daily_spread = float(borrow_spread) / TRADING_DAYS
    leveraged = exposure * r + (1.0 - exposure) * rf - np.maximum(exposure - 1.0, 0.0) * daily_spread
    leveraged = leveraged.where(exposure > 0.0, rf)
    return leveraged.rename("overlay_return"), exposure.rename("exposure"), sigma_prev.rename("ewma_vol")
