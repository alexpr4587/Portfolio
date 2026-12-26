"""Phase 5 construction: covariance and weighting schemes on the live book.

Graduated from ``research/notebooks/Phases/05_construction_lab.ipynb`` as the
deterministic, solver-free core. The notebook keeps the frontier enumeration,
Black-Litterman and bootstrap machinery; the dashboard implements transparent
methods that run with numpy only:

- OAS shrinkage covariance (Oracle Approximating Shrinkage),
- equal weight, long-only minimum variance (capped simplex),
- risk parity (cyclical coordinate descent),
- HRP (single-linkage quasi-diagonalisation + recursive bisection).

Every scheme is compared against the actual book weights on the same universe.
"""

from __future__ import annotations

import math
import sqlite3
from typing import Any

import numpy as np

from .analytics import INVESTED_CLASSES, live_return_matrix, sync_missing_prices
from .config import Settings
from .queries import get_account, latest_positions, latest_snapshot, snapshot_diagnostics

TRADING_DAYS = 252
MIN_OBS = 60
DEFAULT_MAX_WEIGHT = 0.35


# --------------------------------------------------------------------------- #
# Covariance
# --------------------------------------------------------------------------- #
def sample_covariance(
    matrix: np.ndarray, annualize: bool = True, ddof: int = 1
) -> np.ndarray:
    cov = np.cov(matrix, rowvar=False, ddof=ddof)
    if np.ndim(cov) == 0:  # one asset
        cov = np.array([[float(cov)]])
    return cov * TRADING_DAYS if annualize else cov


def oas_shrinkage(matrix: np.ndarray) -> tuple[np.ndarray, float]:
    """OAS shrinkage towards mu·I (Chen et al. 2010).

    Follows the standard large-p form (the 2/p terms of Eq. 23 are omitted,
    as in sklearn.covariance.OAS). The intensity is derived for the
    maximum-likelihood covariance (normalisation by n); using the unbiased
    (n-1) covariance with it would inflate the result by n/(n-1).
    """
    n_obs, n_assets = matrix.shape
    sample = sample_covariance(matrix, annualize=False, ddof=0)
    if n_assets == 1:
        # The shrinkage target mu*I equals the sample covariance itself, so the
        # OAS intensity is 0/0. Keep the ML variance and report no shrinkage.
        return np.array([[float(sample[0, 0]) * TRADING_DAYS]]), 0.0
    mu = float(np.trace(sample)) / n_assets
    alpha = float(np.mean(sample**2))
    denom = (n_obs + 1) * (alpha - (mu**2) / n_assets)
    delta = (alpha + mu**2) / denom if denom > 0 else 1.0
    delta = min(max(delta, 0.0), 1.0)
    shrunk = (1.0 - delta) * sample + delta * mu * np.eye(n_assets)
    return shrunk * TRADING_DAYS, delta


# --------------------------------------------------------------------------- #
# Weighting schemes
# --------------------------------------------------------------------------- #
def equal_weights(n_assets: int) -> np.ndarray:
    return np.full(n_assets, 1.0 / n_assets)


def _project_capped_simplex(vector: np.ndarray, max_weight: float) -> np.ndarray:
    """Euclidean projection onto {w : sum w = 1, 0 <= w <= max_weight}."""
    n = len(vector)
    if max_weight * n < 1.0:
        max_weight = 1.0
    lo, hi = float(vector.min()) - 1.0, float(vector.max()) + 1.0
    for _ in range(100):
        tau = (lo + hi) / 2.0
        total = np.clip(vector - tau, 0.0, max_weight).sum()
        if total > 1.0:
            lo = tau
        else:
            hi = tau
    return np.clip(vector - (lo + hi) / 2.0, 0.0, max_weight)


def min_variance_weights(
    cov: np.ndarray, max_weight: float = 1.0, iterations: int = 5000
) -> np.ndarray:
    """Long-only minimum variance by projected gradient descent."""
    n = cov.shape[0]
    weights = _project_capped_simplex(np.ones(n), max_weight)
    largest = float(np.linalg.eigvalsh(cov).max())
    step = 1.0 / (2.0 * largest) if largest > 0 else 0.0
    for _ in range(iterations):
        updated = _project_capped_simplex(weights - step * (2.0 * cov @ weights), max_weight)
        if float(np.max(np.abs(updated - weights))) < 1e-13:
            weights = updated
            break
        weights = updated
    return weights


def _safe_covariance(cov: np.ndarray) -> np.ndarray:
    """Symmetrise ``cov`` and clip it to the positive semi-definite cone.

    Risk parity only needs a usable quadratic form. Singular, indefinite or
    ill-conditioned estimates (pairwise-complete returns, few observations)
    would otherwise produce negative discriminants or a non-finite recursion.
    """
    matrix = np.asarray(cov, dtype=float)
    if matrix.ndim == 0:
        matrix = matrix.reshape(1, 1)
    if matrix.size == 0:
        return matrix
    matrix = (matrix + matrix.T) / 2.0
    if not np.all(np.isfinite(matrix)):
        return np.eye(matrix.shape[0])
    eigenvalues, eigenvectors = np.linalg.eigh(matrix)
    if not np.all(np.isfinite(eigenvalues)):
        return np.eye(matrix.shape[0])
    if eigenvalues.min() <= 0:
        floor = max(float(eigenvalues.max()), 1.0) * 1e-12
        eigenvalues = np.clip(eigenvalues, floor, None)
        matrix = (eigenvectors * eigenvalues) @ eigenvectors.T
        matrix = (matrix + matrix.T) / 2.0
    return matrix


def risk_parity_weights(
    cov: np.ndarray, iterations: int = 5000, tolerance: float = 1e-13
) -> np.ndarray:
    """Equal risk contribution by cyclical coordinate descent."""
    cov = _safe_covariance(cov)
    n = cov.shape[0]
    if n == 0:
        return np.empty(0)
    if n == 1:
        return np.array([1.0])
    diagonal = np.diag(cov)
    if not np.all(np.isfinite(diagonal)) or np.any(diagonal <= 0):
        return equal_weights(n)
    weights = 1.0 / np.sqrt(diagonal)
    weights /= weights.sum()
    for _ in range(iterations):
        previous = weights.copy()
        for i in range(n):
            if cov[i, i] <= 0:
                continue
            c_i = float(cov[i] @ weights - weights[i] * cov[i, i])
            total = float(weights @ cov @ weights)
            rest = total - (weights[i] ** 2 * cov[i, i] + 2.0 * weights[i] * c_i)
            a = (n - 1) * cov[i, i]
            b = (n - 2) * c_i
            if a <= 0:
                continue
            disc = b * b + 4.0 * a * rest
            if disc < 0:
                continue
            weights[i] = (-b + math.sqrt(disc)) / (2.0 * a)
        weights = np.clip(weights, 1e-12, None)
        total = float(weights.sum())
        if not np.isfinite(total) or total <= 0:
            return equal_weights(n)
        weights /= total
        if float(np.max(np.abs(weights - previous))) < tolerance:
            break
    if not np.all(np.isfinite(weights)) or float(weights.sum()) <= 0:
        return equal_weights(n)
    return weights


def _quasi_diagonal_order(corr: np.ndarray) -> list[int]:
    """Single-linkage agglomeration; returns indices in cluster order."""
    n = corr.shape[0]
    distance = np.sqrt(np.clip((1.0 - corr) / 2.0, 0.0, None))
    clusters: list[list[int]] = [[i] for i in range(n)]
    while len(clusters) > 1:
        best = None
        for a in range(len(clusters)):
            for b in range(a + 1, len(clusters)):
                d = min(distance[i, j] for i in clusters[a] for j in clusters[b])
                if best is None or d < best[0]:
                    best = (d, a, b)
        _, a, b = best
        clusters[a] = clusters[a] + clusters[b]
        del clusters[b]
    return clusters[0]


def _inverse_variance(cov: np.ndarray) -> np.ndarray:
    inverse = 1.0 / np.diag(cov)
    return inverse / inverse.sum()


def _cluster_variance(cov: np.ndarray, items: list[int]) -> float:
    sub = cov[np.ix_(items, items)]
    weights = _inverse_variance(sub)
    return float(weights @ sub @ weights)


def hrp_weights(cov: np.ndarray) -> np.ndarray:
    """Hierarchical Risk Parity (López de Prado) on a covariance matrix."""
    std = np.sqrt(np.diag(cov))
    corr = cov / np.outer(std, std)
    order = _quasi_diagonal_order(corr)
    weights = np.ones(len(order))
    clusters = [order]
    while clusters:
        next_clusters = []
        for cluster in clusters:
            if len(cluster) < 2:
                continue
            half = len(cluster) // 2
            left, right = cluster[:half], cluster[half:]
            var_left = _cluster_variance(cov, left)
            var_right = _cluster_variance(cov, right)
            alpha = 1.0 - var_left / (var_left + var_right) if (var_left + var_right) > 0 else 0.5
            for i in left:
                weights[i] *= alpha
            for i in right:
                weights[i] *= 1.0 - alpha
            next_clusters.extend([left, right])
        clusters = next_clusters
    out = np.empty(len(order))
    for position, index in enumerate(order):
        out[index] = weights[position]
    return out


# --------------------------------------------------------------------------- #
# Diagnostics
# --------------------------------------------------------------------------- #
def portfolio_volatility(weights: np.ndarray, cov: np.ndarray) -> float:
    return float(math.sqrt(max(float(weights @ cov @ weights), 0.0)))


def diversification_ratio(weights: np.ndarray, cov: np.ndarray) -> float | None:
    vol = portfolio_volatility(weights, cov)
    if vol <= 0:
        return None
    weighted_vol = float(weights @ np.sqrt(np.diag(cov)))
    return weighted_vol / vol


def effective_n(weights: np.ndarray) -> float:
    total = float(weights @ weights)
    return 1.0 / total if total > 0 else 0.0


def turnover(weights: np.ndarray, current: np.ndarray) -> float:
    return float(np.sum(np.abs(weights - current)) / 2.0)


# --------------------------------------------------------------------------- #
# Public entry point
# --------------------------------------------------------------------------- #
def build_construction(
    conn: sqlite3.Connection,
    settings: Settings,
    window_days: int = 365,
    max_weight: float = DEFAULT_MAX_WEIGHT,
    allow_price_sync: bool = False,
) -> dict[str, Any]:
    account = get_account(conn)
    if account is None:
        return {
            "has_data": False,
            "message": "No data yet. Press Sync to connect to IB Gateway.",
            "diagnostics": {
                **snapshot_diagnostics(conn, None),
                "required_common_return_dates": MIN_OBS,
                "common_return_dates": 0,
            },
        }

    account_id = account["account_id"]
    snapshot = latest_snapshot(conn, account_id)
    as_of = str(snapshot["as_of"])[:10] if snapshot else None
    if not as_of:
        return {
            "has_data": False,
            "message": "No position snapshot yet.",
            "diagnostics": {
                **snapshot_diagnostics(conn, account_id),
                "required_common_return_dates": MIN_OBS,
                "common_return_dates": 0,
            },
        }

    from datetime import date, timedelta

    start = (date.fromisoformat(as_of) - timedelta(days=window_days)).isoformat()
    positions = [
        p for p in latest_positions(conn, account_id) if p["asset_class"] in INVESTED_CLASSES
    ]
    total = sum(abs(p["market_value"] or 0.0) for p in positions)
    values: dict[str, float] = {}
    for p in positions:
        # Several rows can share a symbol (different contracts/currencies).
        values[p["symbol"]] = values.get(p["symbol"], 0.0) + abs(p["market_value"] or 0.0)
    book = {symbol: value / total for symbol, value in values.items()} if total else {}
    symbols = sorted(book)

    price_sync = sync_missing_prices(
        conn,
        settings.databank_dir,
        account_id,
        symbols,
        start,
        as_of,
        allow_network=allow_price_sync,
    )

    matrix_info = live_return_matrix(
        conn, settings.databank_dir, account_id, symbols, start, as_of
    )
    matrix = matrix_info["matrix"]
    available = matrix_info["symbols"]
    included_value = sum(values.get(symbol, 0.0) for symbol in available)
    coverage = {
        "included_symbols": available,
        "excluded_symbols": matrix_info["excluded"],
        "included_value": included_value,
        "total_value": total,
        "included_share": (included_value / total) if total else None,
        "holdings_included": len(available),
        "holdings_total": len(symbols),
        "backfilled_symbols": price_sync["backfilled"],
        "still_missing_symbols": price_sync["still_missing"],
        "price_sync": {
            "network_used": price_sync["network_used"],
            "errors": price_sync["errors"],
        },
    }
    if matrix_info["reason"] or len(matrix) < MIN_OBS:
        return {
            "has_data": True,
            "as_of": as_of,
            "window": {"start": start, "end": as_of},
            "observations": len(matrix),
            "symbols": available,
            "excluded": matrix_info["excluded"],
            "book_coverage": coverage,
            "schemes": [],
            "current": {"weights": book},
            "diagnostics": {
                **snapshot_diagnostics(conn, account_id),
                "required_common_return_dates": MIN_OBS,
                "common_return_dates": len(matrix),
                "history_coverage": matrix_info.get("history_coverage", {}),
                "available_symbols": available,
                "excluded_symbols": matrix_info["excluded"],
            },
            "message": matrix_info["reason"]
            or f"Need {MIN_OBS} common return dates, have {len(matrix)}.",
            "notes": ["Optimization needs overlapping price history for the held names."],
        }

    cov, shrinkage = oas_shrinkage(matrix)
    eigenvalues = np.linalg.eigvalsh(cov)
    condition = (
        float(eigenvalues.max() / eigenvalues.min()) if eigenvalues.min() > 0 else None
    )
    current = np.array([book[symbol] for symbol in available])
    current = current / current.sum()

    effective_cap = max_weight
    cap_warning = None
    if max_weight * len(available) < 1.0:
        cap_warning = (
            f"Max weight {max_weight:.0%} is infeasible for {len(available)} assets "
            f"(needs at least {1.0 / len(available):.0%}); the cap was ignored."
        )
        effective_cap = 1.0

    definitions = [
        ("equal_weight", "Equal weight", "1/N baseline", equal_weights(len(available))),
        (
            "min_variance",
            "Minimum variance",
            f"Long-only, max {effective_cap:.0%}",
            min_variance_weights(cov, effective_cap),
        ),
        (
            "risk_parity",
            "Risk parity",
            "Equal risk contribution (CCD)",
            risk_parity_weights(cov),
        ),
        ("hrp", "HRP", "Hierarchical risk parity", hrp_weights(cov)),
    ]

    schemes = []
    for key, label, description, weights in definitions:
        schemes.append(
            {
                "key": key,
                "label": label,
                "description": description,
                "weights": {
                    symbol: float(weight)
                    for symbol, weight in zip(available, weights)
                },
                "volatility_annual": portfolio_volatility(weights, cov),
                "diversification_ratio": diversification_ratio(weights, cov),
                "effective_n": effective_n(weights),
                "max_weight": float(weights.max()),
                "turnover_vs_book": turnover(weights, current),
            }
        )

    notes = [
        "Covariance: OAS shrinkage of daily returns, annualised with 252 days.",
        "All schemes are long-only; minimum variance respects the weight cap.",
        "Turnover is one-way versus the current book restricted to the same universe.",
        "Weights and turnover cover only the symbols with overlapping history: "
        "they are not the whole book.",
    ]
    if cap_warning:
        notes.append(cap_warning)
    if matrix_info["excluded"]:
        notes.append(
            "Excluded (no overlapping history): " + ", ".join(matrix_info["excluded"])
        )
    if price_sync["backfilled"]:
        notes.append("Backfilled price history: " + ", ".join(price_sync["backfilled"]))
    if price_sync["still_missing"]:
        notes.append("No price history yet: " + ", ".join(price_sync["still_missing"]))

    return {
        "has_data": True,
        "account_id": account_id,
        "as_of": as_of,
        "window": {"start": matrix_info["dates"][0], "end": matrix_info["dates"][-1]},
        "observations": len(matrix),
        "symbols": available,
        "excluded": matrix_info["excluded"],
        "book_coverage": coverage,
        "max_weight": {"requested": max_weight, "effective": effective_cap},
        "covariance": {
            "shrinkage": shrinkage,
            "condition_number": condition,
            "annualized_vol": {
                symbol: float(math.sqrt(cov[i, i])) for i, symbol in enumerate(available)
            },
        },
        "current": {
            "weights": {symbol: float(weight) for symbol, weight in zip(available, current)},
            "volatility_annual": portfolio_volatility(current, cov),
            "diversification_ratio": diversification_ratio(current, cov),
            "effective_n": effective_n(current),
        },
        "diagnostics": {
            **snapshot_diagnostics(conn, account_id),
            "required_common_return_dates": MIN_OBS,
            "common_return_dates": len(matrix),
            "history_coverage": matrix_info.get("history_coverage", {}),
            "available_symbols": available,
            "excluded_symbols": matrix_info["excluded"],
        },
        "schemes": schemes,
        "notes": notes,
    }
