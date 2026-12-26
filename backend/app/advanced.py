"""Phase 6 advanced research: PCA, regimes and clustering on the live book.

Graduated from ``research/notebooks/Phases/06_advanced_lab.ipynb`` as
exploratory diagnostics with an out-of-sample mindset. These are *not*
allocation models: they describe structure (factor concentration, regimes,
clusters) and every one degrades to an explicit reason when the history is too
short. Heavy experiments (autoencoders, DCC-GARCH, forecasting suites) stay in
the notebook.
"""

from __future__ import annotations

import math
import sqlite3
from typing import Any

import numpy as np

from .analytics import (
    INVESTED_CLASSES,
    benchmark_returns,
    live_return_matrix,
    sync_missing_prices,
)
from .config import Settings
from .queries import get_account, latest_positions, latest_snapshot

MIN_OBS = 60
TRADING_DAYS = 252


# --------------------------------------------------------------------------- #
# Pure estimators (unit tested)
# --------------------------------------------------------------------------- #
def pca_summary(matrix: np.ndarray) -> dict[str, Any]:
    """Eigen-decomposition of the correlation matrix."""
    n_assets = matrix.shape[1]
    # A constant column (stale price, cash-like series) makes corrcoef NaN.
    # A float constant can have a std of ~1e-18, so compare with a tolerance.
    scale = max(1.0, float(np.nanmax(np.abs(matrix))))
    if not np.isfinite(matrix).all() or (np.nanstd(matrix, axis=0) <= 1e-12 * scale).any():
        return {
            "components": [],
            "n_components_80pct": None,
            "loadings": [],
            "effective_rank": None,
            "reason": "Constant or non-finite return series: PCA is undefined.",
        }
    corr = np.corrcoef(matrix, rowvar=False)
    if n_assets == 1:
        corr = np.array([[1.0]])
    eigenvalues, eigenvectors = np.linalg.eigh(corr)
    order = np.argsort(eigenvalues)[::-1]
    eigenvalues = eigenvalues[order]
    eigenvectors = eigenvectors[:, order]
    total = float(eigenvalues.sum())
    evr = eigenvalues / total if total > 0 else eigenvalues * 0

    components = []
    cumulative = 0.0
    for i in range(min(5, n_assets)):
        cumulative += float(evr[i])
        components.append(
            {
                "component": f"PC{i + 1}",
                "eigenvalue": float(eigenvalues[i]),
                "variance_explained": float(evr[i]),
                "cumulative": cumulative,
            }
        )
    return {
        "components": components,
        "n_components_80pct": int(np.searchsorted(np.cumsum(evr), 0.80) + 1),
        "loadings": np.round(eigenvectors, 6).tolist(),
        "effective_rank": float(np.exp(-np.sum(evr * np.log(evr + 1e-300)))),
    }


def two_regime_gmm(
    series: list[float] | np.ndarray, iterations: int = 300
) -> dict[str, Any]:
    """Two-state Gaussian mixture via EM, states labelled by variance."""
    x = np.asarray(series, dtype=float)
    if len(x) < MIN_OBS:
        return {"available": False, "reason": f"needs {MIN_OBS} observations", "states": []}
    spread = float(x.var()) or 1e-8
    means = np.quantile(x, [0.25, 0.75])
    variances = np.array([spread / 2.0, spread * 2.0])
    weights = np.array([0.5, 0.5])
    for _ in range(iterations):
        log_prob = (
            np.log(weights + 1e-300)[None, :]
            - 0.5 * np.log(2.0 * np.pi * variances)[None, :]
            - 0.5 * ((x[:, None] - means) ** 2) / variances[None, :]
        )
        peak = log_prob.max(axis=1, keepdims=True)
        resp = np.exp(log_prob - peak)
        resp /= resp.sum(axis=1, keepdims=True)
        counts = resp.sum(axis=0) + 1e-12
        weights = counts / len(x)
        means = (resp * x[:, None]).sum(axis=0) / counts
        variances = (resp * (x[:, None] - means) ** 2).sum(axis=0) / counts
        variances = np.clip(variances, 1e-12, None)

    order = np.argsort(variances)
    labels = ["low_vol", "high_vol"]
    states = []
    for position, index in enumerate(order):
        states.append(
            {
                "regime": labels[position],
                "mean_daily": float(means[index]),
                "vol_daily": float(math.sqrt(variances[index])),
                "vol_annual": float(math.sqrt(variances[index] * TRADING_DAYS)),
                "weight": float(weights[index]),
                "days": float(weights[index] * len(x)),
            }
        )
    posterior_last = resp[-1][order]
    current = labels[int(np.argmax(posterior_last))]
    return {
        "available": True,
        "states": states,
        "current_regime": current,
        "current_probability": float(np.max(posterior_last)),
        "reason": None,
    }


def single_linkage_clusters(corr: np.ndarray, k: int) -> list[list[int]]:
    """Agglomerative single linkage, cut at k clusters."""
    n = corr.shape[0]
    distance = np.sqrt(np.clip((1.0 - corr) / 2.0, 0.0, None))
    clusters: list[list[int]] = [[i] for i in range(n)]
    while len(clusters) > max(1, k):
        best = None
        for a in range(len(clusters)):
            for b in range(a + 1, len(clusters)):
                d = min(distance[i, j] for i in clusters[a] for j in clusters[b])
                if best is None or d < best[0]:
                    best = (d, a, b)
        _, a, b = best
        clusters[a] = clusters[a] + clusters[b]
        del clusters[b]
    return clusters


def beta_on(series: np.ndarray, dates: list[str], bench: dict[str, float]) -> dict[str, Any]:
    common = [(dates[i], float(series[i])) for i in range(len(dates)) if dates[i] in bench]
    if len(common) < MIN_OBS:
        return {"available": False, "reason": f"needs {MIN_OBS} overlapping days"}
    xs = np.array([bench[day] for day, _ in common])
    ys = np.array([value for _, value in common])
    var_x = float(xs.var(ddof=1))
    if var_x <= 0:
        return {"available": False, "reason": "benchmark returns are constant"}
    beta = float(np.cov(ys, xs, ddof=1)[0, 1] / var_x)
    corr = float(np.corrcoef(ys, xs)[0, 1])
    return {
        "available": True,
        "beta": beta,
        "r2": corr * corr,
        "alpha_annual": float((ys.mean() - beta * xs.mean()) * TRADING_DAYS),
        "n_obs": len(common),
    }


# --------------------------------------------------------------------------- #
# Public entry point
# --------------------------------------------------------------------------- #
def build_advanced(
    conn: sqlite3.Connection,
    settings: Settings,
    benchmark: str | None = None,
    window_days: int = 365,
    allow_network: bool = False,
) -> dict[str, Any]:
    account = get_account(conn)
    if account is None:
        return {"has_data": False, "message": "No data yet. Press Sync to connect to IB Gateway."}

    account_id = account["account_id"]
    snapshot = latest_snapshot(conn, account_id)
    as_of = str(snapshot["as_of"])[:10] if snapshot else None
    if not as_of:
        return {"has_data": False, "message": "No position snapshot yet."}

    from datetime import date, timedelta

    start = (date.fromisoformat(as_of) - timedelta(days=window_days)).isoformat()
    positions = [
        p for p in latest_positions(conn, account_id) if p["asset_class"] in INVESTED_CLASSES
    ]
    symbols = sorted({p["symbol"] for p in positions if p["symbol"]})
    benchmark = (benchmark or settings.default_benchmark).upper()

    if allow_network and symbols:
        # Holdings + benchmark first: fills the cache so the local matrix
        # below sees yfinance history for names the lake does not cover.
        sync_missing_prices(
            conn,
            settings.databank_dir,
            account_id,
            [*symbols, benchmark],
            start,
            as_of,
            allow_network=True,
        )

    matrix_info = live_return_matrix(
        conn, settings.databank_dir, account_id, symbols, start, as_of
    )
    matrix = matrix_info["matrix"]
    available = matrix_info["symbols"]

    payload: dict[str, Any] = {
        "has_data": True,
        "account_id": account_id,
        "as_of": as_of,
        "benchmark": benchmark,
        "symbols": available,
        "excluded": matrix_info["excluded"],
        "observations": int(matrix.shape[0]),
        "window": {
            "start": matrix_info["dates"][0] if matrix_info["dates"] else None,
            "end": matrix_info["dates"][-1] if matrix_info["dates"] else None,
        },
        "pca": None,
        "regimes": None,
        "clusters": [],
        "factor": None,
        "message": matrix_info["reason"],
        "notes": [
            "Diagnostics only: no Phase 6 method is promoted to allocation.",
            "PCA uses the correlation matrix of aligned daily returns.",
            "Regimes are a two-state Gaussian mixture on equal-weight book returns.",
        ],
    }
    if matrix_info["reason"] or len(matrix) < MIN_OBS:
        return payload

    payload["pca"] = pca_summary(matrix)
    basket = matrix.mean(axis=1)
    payload["regimes"] = two_regime_gmm(basket)
    payload["regimes"]["series_dates"] = matrix_info["dates"]

    corr = np.corrcoef(matrix, rowvar=False)
    k = min(4, max(2, len(available) // 3))
    clusters = single_linkage_clusters(corr, k)
    payload["clusters"] = [
        {
            "cluster": index + 1,
            "members": [available[i] for i in sorted(cluster)],
            "size": len(cluster),
        }
        for index, cluster in enumerate(sorted(clusters, key=len, reverse=True))
    ]

    bench = benchmark_returns(
        conn, settings.databank_dir, account_id, benchmark, start, as_of
    )
    payload["factor"] = beta_on(basket, matrix_info["dates"], bench)
    payload["factor"]["benchmark"] = benchmark
    return payload
