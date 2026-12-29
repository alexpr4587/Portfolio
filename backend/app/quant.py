"""Quant Lab: Monte Carlo, Black-Litterman, frontier and factor diagnostics.

Graduated from the research notebooks (``03_risk_lab``, ``05_construction_lab``,
``06_advanced_lab`` and ``src/portfolio_engine.py``) onto the live book of
record. Everything here is computed from the current holdings held constant
over the trailing price window (cache / DATABANK / yfinance backfill when
allowed) and is labelled as such; nothing is a forecast and no view is
invented silently — the Black-Litterman view set is a mechanical trailing
momentum rule whose parameters are echoed in the payload.

Numpy only, deterministic seeds, solver-free optimisers (projected gradient
on the capped simplex, Dirichlet-sampled frontier), matching the rest of the
backend. Pure helpers at the top are unit tested without a database.
"""

from __future__ import annotations

import math
import sqlite3
from bisect import bisect_right
from datetime import date, timedelta
from typing import Any

import numpy as np

from .analytics import (
    INVESTED_CLASSES,
    benchmark_returns,
    live_return_matrix,
    price_histories,
    sync_missing_prices,
)
from .advanced import MIN_OBS as ADV_MIN_OBS  # noqa: F401  (kept for parity notes)
from .config import Settings
from .optimizer import (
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
from .queries import get_account, latest_positions, latest_snapshot
from .risk import (
    TRADING_DAYS,
    cornish_fisher_var,
    excess_kurtosis,
    historical_var_es,
    normal_var_es,
    skewness,
)

MIN_MATRIX_OBS = 60
SEED = 42
RF_FALLBACK = 0.03


# --------------------------------------------------------------------------- #
# Pure helpers (unit tested)
# --------------------------------------------------------------------------- #
def regularized_cholesky(cov: np.ndarray, eps_start: float = 1e-10) -> np.ndarray:
    """Lower Cholesky factor with jitter / eigen-repair for non-PD inputs."""
    cov = np.asarray(cov, dtype=float)
    cov = 0.5 * (cov + cov.T)
    eps = eps_start
    for _ in range(10):
        try:
            return np.linalg.cholesky(cov)
        except np.linalg.LinAlgError:
            cov = cov + eps * np.eye(cov.shape[0])
            eps *= 10.0
    eigvals, eigvecs = np.linalg.eigh(cov)
    eigvals = np.maximum(eigvals, eps_start)
    repaired = eigvecs @ np.diag(eigvals) @ eigvecs.T
    return np.linalg.cholesky(repaired)


def simulate_cholesky_wealth(
    log_returns: np.ndarray,
    weights: np.ndarray,
    horizon: int,
    n_sims: int,
    seed: int = SEED,
    chunk: int = 500,
) -> np.ndarray:
    """Correlated-Gaussian portfolio wealth paths, shape (n_sims, horizon+1)."""
    arr = np.asarray(log_returns, dtype=float)
    w = np.asarray(weights, dtype=float)
    rng = np.random.default_rng(seed)
    mean = arr.mean(axis=0)
    cov = np.cov(arr, rowvar=False, ddof=1)
    cov = np.atleast_2d(cov)
    chol = regularized_cholesky(cov)
    wealth = np.empty((n_sims, horizon + 1), dtype=float)
    wealth[:, 0] = 1.0
    for start in range(0, n_sims, chunk):
        end = min(start + chunk, n_sims)
        shocks = rng.standard_normal((end - start, horizon, arr.shape[1]))
        steps = (mean + shocks @ chol.T) @ w
        wealth[start:end, 1:] = np.exp(np.cumsum(steps, axis=1))
    return wealth


def simulate_bootstrap_wealth(
    port_log_returns: np.ndarray,
    horizon: int,
    n_sims: int,
    seed: int = SEED + 1,
    block_size: int = 5,
    chunk: int = 500,
) -> np.ndarray:
    """Circular block-bootstrap portfolio wealth paths (joint-row resampling
    projected through the weights is identical to resampling the portfolio
    log-return series with the same indices)."""
    x = np.asarray(port_log_returns, dtype=float)
    n_obs = len(x)
    block = max(1, min(int(block_size), n_obs))
    n_blocks = int(math.ceil(horizon / block))
    offsets = np.arange(block)
    rng = np.random.default_rng(seed)
    wealth = np.empty((n_sims, horizon + 1), dtype=float)
    wealth[:, 0] = 1.0
    for start in range(0, n_sims, chunk):
        end = min(start + chunk, n_sims)
        m = end - start
        starts = rng.integers(0, n_obs, size=(m, n_blocks))
        idx = ((starts[:, :, None] + offsets[None, None, :]) % n_obs).reshape(m, -1)[:, :horizon]
        steps = x[idx]
        wealth[start:end, 1:] = np.exp(np.cumsum(steps, axis=1))
    return wealth


def _var_es_np(returns: np.ndarray, confidence: float) -> tuple[float, float]:
    q = float(np.quantile(returns, 1.0 - confidence))
    tail = returns[returns <= q]
    return -q, (-float(tail.mean()) if len(tail) else -q)


def _path_stats(wealth: np.ndarray, horizon: int) -> dict[str, Any]:
    """Terminal + drawdown stats at 21d and at the full horizon."""
    out: dict[str, Any] = {}
    for label, h in (("21d", 21), ("horizon", horizon)):
        h_eff = min(h, wealth.shape[1] - 1)
        rets = wealth[:, h_eff] - 1.0
        var95, es95 = _var_es_np(rets, 0.95)
        var99, es99 = _var_es_np(rets, 0.99)
        out[label] = {
            "horizon_days": h_eff,
            "mean": float(rets.mean()),
            "median": float(np.median(rets)),
            "p05": float(np.quantile(rets, 0.05)),
            "p95": float(np.quantile(rets, 0.95)),
            "prob_loss": float(np.mean(rets < 0.0)),
            "var95": var95,
            "es95": es95,
            "var99": var99,
            "es99": es99,
        }
    if wealth.shape[1] > 2:
        running_peak = np.maximum.accumulate(wealth, axis=1)
        dd = wealth / running_peak - 1.0
        max_dd = dd.min(axis=1)
        out["max_drawdown"] = {
            "median": float(np.median(max_dd)),
            "p05": float(np.quantile(max_dd, 0.05)),
            "p95_worst": float(np.quantile(max_dd, 0.95)),
        }
    return out


def black_litterman_posterior(
    cov_ann: np.ndarray,
    risk_free: float,
    prior_weights: np.ndarray,
    P: np.ndarray,
    Q: np.ndarray,
    confidences: np.ndarray | list[float],
    risk_aversion: float = 2.5,
    tau: float = 0.05,
) -> dict[str, Any]:
    """Black-Litterman posterior (Idzorek-style confidence-scaled Omega).

    Returns equilibrium (prior-implied) total returns, posterior total
    returns, posterior covariance of the mean vector and the Omega diagonal.
    """
    sigma = np.asarray(cov_ann, dtype=float)
    w_prior = np.asarray(prior_weights, dtype=float)
    P = np.asarray(P, dtype=float)
    Q = np.asarray(Q, dtype=float)
    conf = np.clip(np.asarray(confidences, dtype=float), 1e-3, 1.0)
    pi_excess = risk_aversion * (sigma @ w_prior)
    tau_sigma = tau * sigma
    base = np.diag(P @ tau_sigma @ P.T)
    omega = np.diag(base / conf)
    tau_inv = np.linalg.inv(tau_sigma)
    omega_inv = np.linalg.inv(omega)
    post_cov = np.linalg.inv(tau_inv + P.T @ omega_inv @ P)
    post_excess = post_cov @ (tau_inv @ pi_excess + P.T @ omega_inv @ Q)
    return {
        "equilibrium": risk_free + pi_excess,
        "posterior": risk_free + post_excess,
        "posterior_cov": post_cov,
        "omega_diag": np.diag(omega),
        "prior_excess": pi_excess,
    }


def max_sharpe_weights_grad(
    mu: np.ndarray,
    cov: np.ndarray,
    risk_free: float,
    max_weight: float = 0.35,
    start: np.ndarray | None = None,
    iterations: int = 400,
) -> np.ndarray:
    """Long-only max-Sharpe by projected gradient ascent with backtracking."""
    mu = np.asarray(mu, dtype=float)
    cov = np.asarray(cov, dtype=float)
    excess = mu - risk_free
    n = len(mu)
    w = (
        np.full(n, 1.0 / n)
        if start is None
        else _project_capped_simplex(np.asarray(start, dtype=float), max_weight)
    )

    def sharpe(v: np.ndarray) -> float:
        vol = math.sqrt(max(float(v @ cov @ v), 0.0))
        return float(excess @ v) / vol if vol > 0 else -1e18

    best = sharpe(w)
    largest = float(np.linalg.eigvalsh(cov).max()) if n else 0.0
    step0 = 0.02 / largest if largest > 0 else 0.01
    for _ in range(iterations):
        var = float(w @ cov @ w)
        vol = math.sqrt(max(var, 0.0))
        if vol <= 0:
            break
        grad = excess / vol - sharpe(w) * (cov @ w) / var
        step = step0
        improved = False
        for _ in range(40):
            cand = _project_capped_simplex(w + step * grad, max_weight)
            val = sharpe(cand)
            if val > best + 1e-12:
                if float(np.max(np.abs(cand - w))) < 1e-12:
                    improved = False
                else:
                    w, best, improved = cand, val, True
                break
            step *= 0.5
        if not improved:
            break
    return w


def _project_capped_fast(vector: np.ndarray, max_weight: float, iterations: int = 45) -> np.ndarray:
    """Capped-simplex projection with fewer bisection steps (sampling use)."""
    v = np.asarray(vector, dtype=float)
    n = len(v)
    cap = max_weight if max_weight * n >= 1.0 else 1.0
    lo, hi = float(v.min()) - 1.0, float(v.max()) + 1.0
    for _ in range(iterations):
        tau = (lo + hi) / 2.0
        if np.clip(v - tau, 0.0, cap).sum() > 1.0:
            lo = tau
        else:
            hi = tau
    return np.clip(v - (lo + hi) / 2.0, 0.0, cap)


def sample_frontier(
    mu: np.ndarray,
    cov: np.ndarray,
    risk_free: float,
    max_weight: float,
    scheme_weights: list[np.ndarray],
    n_samples: int = 3000,
    seed: int = SEED,
) -> dict[str, np.ndarray]:
    """Deterministic sampled frontier: Dirichlet draws + scheme blends,
    projected onto the capped simplex; Pareto envelope extracted."""
    mu = np.asarray(mu, dtype=float)
    cov = np.asarray(cov, dtype=float)
    n = len(mu)
    rng = np.random.default_rng(seed)
    weights = np.empty((n_samples, n), dtype=float)
    schemes = [np.asarray(s, dtype=float) for s in scheme_weights if len(s) == n]
    for i in range(n_samples):
        u = rng.random()
        if u < 0.55 or not schemes:
            raw = rng.dirichlet(np.ones(n))
        elif u < 0.75:
            raw = rng.dirichlet(np.full(n, 0.3))
        else:
            a, b = schemes[rng.integers(0, len(schemes))], schemes[rng.integers(0, len(schemes))]
            alpha = float(rng.random())
            raw = alpha * a + (1.0 - alpha) * b
        weights[i] = _project_capped_fast(raw, max_weight)
    rets = weights @ mu
    vols = np.sqrt(np.maximum(np.einsum("ij,jk,ik->i", weights, cov, weights), 0.0))
    sharpes = np.where(vols > 0, (rets - risk_free) / np.where(vols > 0, vols, 1.0), -np.inf)
    order = np.argsort(vols)
    envelope_vol: list[float] = []
    envelope_ret: list[float] = []
    best = -np.inf
    for idx in order:
        if rets[idx] > best:
            best = float(rets[idx])
            envelope_vol.append(float(vols[idx]))
            envelope_ret.append(float(rets[idx]))
    return {
        "weights": weights,
        "vol": vols,
        "ret": rets,
        "sharpe": sharpes,
        "envelope_vol": np.array(envelope_vol),
        "envelope_ret": np.array(envelope_ret),
    }


def gmm_regime_series(returns: np.ndarray, iterations: int = 300) -> dict[str, Any]:
    """Two-state Gaussian mixture (EM) with the full posterior series."""
    x = np.asarray(returns, dtype=float)
    if len(x) < MIN_MATRIX_OBS:
        return {"available": False, "reason": f"needs {MIN_MATRIX_OBS} observations", "states": [], "posterior_high": []}
    spread = float(x.var()) or 1e-8
    means = np.quantile(x, [0.25, 0.75]).astype(float)
    variances = np.array([spread / 2.0, spread * 2.0])
    mix = np.array([0.5, 0.5])
    resp = np.full((len(x), 2), 0.5)
    for _ in range(iterations):
        log_prob = (
            np.log(mix + 1e-300)[None, :]
            - 0.5 * np.log(2.0 * np.pi * variances)[None, :]
            - 0.5 * ((x[:, None] - means) ** 2) / variances[None, :]
        )
        peak = log_prob.max(axis=1, keepdims=True)
        resp = np.exp(log_prob - peak)
        resp /= resp.sum(axis=1, keepdims=True)
        counts = resp.sum(axis=0) + 1e-12
        mix = counts / len(x)
        means = (resp * x[:, None]).sum(axis=0) / counts
        variances = np.clip((resp * (x[:, None] - means) ** 2).sum(axis=0) / counts, 1e-12, None)
    order = np.argsort(variances)  # [low, high]
    labels = ["low_vol", "high_vol"]
    states = []
    for pos, idx in enumerate(order):
        states.append(
            {
                "regime": labels[pos],
                "mean_daily": float(means[idx]),
                "vol_annual": float(math.sqrt(variances[idx] * TRADING_DAYS)),
                "weight": float(mix[idx]),
            }
        )
    posterior_high = resp[:, order[1]]
    current = labels[int(np.argmax(resp[-1][order]))]
    return {
        "available": True,
        "states": states,
        "current_regime": current,
        "current_probability": float(np.max(resp[-1][order])),
        "posterior_high": [float(v) for v in posterior_high],
        "reason": None,
    }


def _rolling_beta_vol_corr(
    port: np.ndarray, bench: np.ndarray | None, matrix: np.ndarray, window: int = 63
) -> dict[str, list[Any]]:
    """Rolling 63d annualised vol, beta vs benchmark, mean pairwise corr."""
    n = len(port)
    vol: list[Any] = [None] * n
    beta: list[Any] = [None] * n
    corr: list[Any] = [None] * n
    if n < window:
        return {"vol": vol, "beta": beta, "avg_corr": corr}
    mask = ~np.eye(matrix.shape[1], dtype=bool) if matrix.shape[1] > 1 else None
    for end in range(window - 1, n):
        lo = end - window + 1
        seg = port[lo : end + 1]
        vol[end] = float(seg.std(ddof=1) * math.sqrt(TRADING_DAYS))
        if bench is not None:
            b = bench[lo : end + 1]
            if float(b.var(ddof=1)) > 0:
                beta[end] = float(np.cov(seg, b, ddof=1)[0, 1] / b.var(ddof=1))
        if mask is not None and matrix.shape[1] > 1:
            c = np.corrcoef(matrix[lo : end + 1], rowvar=False)
            if np.isfinite(c[mask]).all():
                corr[end] = float(c[mask].mean())
    return {"vol": vol, "beta": beta, "avg_corr": corr}


def _ewma_vol_series(returns: np.ndarray, lam: float = 0.94) -> list[float]:
    out: list[float] = []
    if len(returns) < 2:
        return out
    variance = float(np.var(returns[: min(20, len(returns))], ddof=1)) if len(returns) > 1 else 0.0
    for r in returns:
        variance = lam * variance + (1.0 - lam) * float(r) * float(r)
        out.append(math.sqrt(max(variance, 0.0)) * math.sqrt(TRADING_DAYS))
    return out


def _asset_betas(matrix: np.ndarray, bench_aligned: np.ndarray | None) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if bench_aligned is None:
        return rows
    for j in range(matrix.shape[1]):
        y = matrix[:, j]
        var_x = float(bench_aligned.var(ddof=1))
        if var_x <= 0 or float(y.var(ddof=1)) <= 0:
            rows.append({"beta": None, "corr": None})
            continue
        rows.append(
            {
                "beta": float(np.cov(y, bench_aligned, ddof=1)[0, 1] / var_x),
                "corr": float(np.corrcoef(y, bench_aligned)[0, 1]),
            }
        )
    return rows


def _asset_betas_masked(matrix: np.ndarray, bench: np.ndarray | None) -> list[dict[str, Any]]:
    """Per-asset beta/corr vs a factor series that may contain NaNs."""
    rows: list[dict[str, Any]] = []
    if bench is None:
        return [{"beta": None, "corr": None}] * matrix.shape[1]
    b = np.asarray(bench, dtype=float)
    for j in range(matrix.shape[1]):
        y = matrix[:, j]
        ok = np.isfinite(b) & np.isfinite(y)
        if ok.sum() < 20:
            rows.append({"beta": None, "corr": None})
            continue
        xs, ys = b[ok], y[ok]
        var_x = float(xs.var(ddof=1))
        if var_x <= 0 or float(ys.var(ddof=1)) <= 0:
            rows.append({"beta": None, "corr": None})
            continue
        rows.append(
            {
                "beta": float(np.cov(ys, xs, ddof=1)[0, 1] / var_x),
                "corr": float(np.corrcoef(ys, xs)[0, 1]),
            }
        )
    return rows


def _rolling_beta_series_masked(y: np.ndarray, x: np.ndarray, window: int = 126) -> list[Any]:
    out: list[Any] = [None] * len(y)
    if len(y) < window:
        return out
    for end in range(window - 1, len(y)):
        lo = end - window + 1
        xs = x[lo : end + 1]
        ys = y[lo : end + 1]
        ok = np.isfinite(xs) & np.isfinite(ys)
        if ok.sum() < 40:
            continue
        xv, yv = xs[ok], ys[ok]
        var_x = float(xv.var(ddof=1))
        if var_x > 0:
            out[end] = float(np.cov(yv, xv, ddof=1)[0, 1] / var_x)
    return out


def _ewma_avg_corr_series(matrix: np.ndarray, lam: float = 0.94) -> list[Any]:
    x = np.asarray(matrix, dtype=float)
    n, p = x.shape
    if n < 2 or p < 2:
        return [None] * n
    xc = x - x.mean(axis=0)
    cov = np.cov(xc[: min(20, n)], rowvar=False, ddof=1)
    cov = np.atleast_2d(cov)
    mask = ~np.eye(p, dtype=bool)
    out: list[Any] = []
    for t in range(n):
        cov = lam * cov + (1.0 - lam) * np.outer(xc[t], xc[t])
        std = np.sqrt(np.maximum(np.diag(cov), 1e-24))
        corr = cov / np.outer(std, std)
        out.append(float(corr[mask].mean()) if np.isfinite(corr[mask]).all() else None)
    return out


def _pca_split_stability(matrix: np.ndarray) -> dict[str, Any]:
    """Split-half PCA: train EVR vs test EVR under train loadings, alignment cosines."""
    x = np.asarray(matrix, dtype=float)
    n = len(x)
    if n < 2 * MIN_MATRIX_OBS or x.shape[1] < 2:
        return {"available": False, "reason": "needs 120+ observations", "components": [], "alignment": []}
    half = n // 2
    train, test = x[:half], x[half:]

    def eig(seg):
        c = np.corrcoef(seg, rowvar=False)
        vals, vecs = np.linalg.eigh(c)
        order = np.argsort(vals)[::-1]
        return vals[order], vecs[:, order], c

    vals_tr, vecs_tr, _ = eig(train)
    vals_te, vecs_te, _ = eig(test)
    total_tr = float(vals_tr.sum()) or 1.0
    # Test variance captured by train PCs: var of projected standardised test data.
    te_std = (test - test.mean(axis=0)) / np.maximum(test.std(axis=0, ddof=1), 1e-24)
    scores = te_std @ vecs_tr
    test_evr_under_train = scores.var(axis=0, ddof=1) / float(te_std.var(axis=0, ddof=1).sum())
    comps = []
    for i in range(min(5, x.shape[1])):
        comps.append(
            {
                "component": f"PC{i + 1}",
                "train_evr": float(vals_tr[i] / total_tr),
                "test_evr_train_loadings": float(test_evr_under_train[i]),
                "test_evr_own": float(vals_te[i] / (float(vals_te.sum()) or 1.0)),
            }
        )
    alignment = []
    for i in range(min(3, x.shape[1])):
        cos = float(abs(vecs_tr[:, i] @ vecs_te[:, i]))
        alignment.append({"component": f"PC{i + 1}", "abs_cosine": cos})
    return {"available": True, "components": comps, "alignment": alignment}


def _cluster_stability_series(matrix, symbols, window: int = 126, step: int = 21, k: int = 4):
    from .advanced import single_linkage_clusters

    x = np.asarray(matrix, dtype=float)
    if len(x) < window + step or x.shape[1] < 3:
        return {"available": False, "reason": "needs window+step observations", "dates": [], "ari": []}
    # dates filled by caller via window end index mapping in payload assembly below
    labels_prev: list[int] | None = None
    out_dates_idx: list[int] = []
    out_ari: list[Any] = []
    for end in range(window, len(x) + 1, step):
        seg = x[end - window : end]
        corr = np.corrcoef(seg, rowvar=False)
        if not np.isfinite(corr).all():
            continue
        clusters = single_linkage_clusters(corr, k)
        labels = [0] * x.shape[1]
        for ci, members in enumerate(clusters):
            for m in members:
                labels[m] = ci
        out_dates_idx.append(end - 1)
        out_ari.append(None if labels_prev is None else adjusted_rand(labels_prev, labels))
        labels_prev = labels
    return {"available": True, "window_end_idx": out_dates_idx, "ari": out_ari, "window_days": window, "step_days": step}


# --------------------------------------------------------------------------- #
# Universe assembly from the book of record
# --------------------------------------------------------------------------- #
def _rf_rate(conn, databank_dir, account_id: str, as_of: str) -> tuple[float, str]:
    try:
        start = (date.fromisoformat(as_of) - timedelta(days=90)).isoformat()
    except ValueError:
        return RF_FALLBACK, "fallback 3.00% (no ^IRX/^TNX in cache)"
    histories = price_histories(conn, databank_dir, account_id, ["^IRX", "^TNX"], start, as_of)
    for ticker in ("^IRX", "^TNX"):
        series = histories.get(ticker) or {}
        if series:
            latest_day = max(series)
            rate = min(max(float(series[latest_day]) / 100.0, 0.0), 0.08)
            return rate, f"{ticker} latest {latest_day}"
    return RF_FALLBACK, "fallback 3.00% (no ^IRX/^TNX in cache)"


def _last_rate_on_or_before(
    series: dict[str, float], ordered: list[str], day: str
) -> float | None:
    pos = bisect_right(ordered, day) - 1
    if pos < 0:
        return None
    return float(series[ordered[pos]]) / 100.0


def _rf_history(
    conn,
    databank_dir,
    account_id: str,
    dates: list[str],
) -> tuple[np.ndarray, str]:
    """Causal annual risk-free path aligned to ``dates`` (^IRX then ^TNX)."""
    if not dates:
        return np.array([], dtype=float), "no dates"
    start, end = dates[0], dates[-1]
    histories = price_histories(
        conn, databank_dir, account_id, ["^IRX", "^TNX"], start, end
    )
    irx = histories.get("^IRX") or {}
    tnx = histories.get("^TNX") or {}
    irx_days = sorted(irx)
    tnx_days = sorted(tnx)
    rates: list[float] = []
    last: float | None = None
    n_fallback = 0
    n_tnx = 0
    for day in dates:
        rate = _last_rate_on_or_before(irx, irx_days, day)
        if rate is None:
            rate = _last_rate_on_or_before(tnx, tnx_days, day)
            if rate is not None:
                n_tnx += 1
        if rate is None:
            rate = last if last is not None else RF_FALLBACK
            n_fallback += 1
        rate = min(max(float(rate), 0.0), 0.08)
        last = rate
        rates.append(rate)
    parts = []
    if irx:
        parts.append("^IRX history")
    if n_tnx:
        parts.append(f"^TNX fallback on {n_tnx}d")
    if n_fallback:
        parts.append(f"3.00% fallback on {n_fallback}d")
    return np.asarray(rates, dtype=float), "; ".join(parts) or "3.00% fallback (no ^IRX/^TNX in cache)"


def _universe(
    conn: sqlite3.Connection,
    settings: Settings,
    benchmark: str | None,
    window_days: int,
    allow_network: bool,
    universe: list[str] | None = None,
) -> dict[str, Any]:
    account = get_account(conn)
    if account is None:
        return {"has_data": False, "message": "No data yet. Press Sync to connect to IB Gateway."}
    account_id = account["account_id"]
    snapshot = latest_snapshot(conn, account_id)
    as_of = str(snapshot["as_of"])[:10] if snapshot else None
    if not as_of:
        return {"has_data": False, "message": "No position snapshot yet."}
    benchmark = (benchmark or settings.default_benchmark).upper()
    if universe:
        symbols = list(dict.fromkeys(str(s).upper() for s in universe if str(s).strip()))
        book_all = {s: 1.0 / len(symbols) for s in symbols}
        universe_basis = "explicit"
    else:
        positions = [
            p for p in latest_positions(conn, account_id) if p["asset_class"] in INVESTED_CLASSES
        ]
        values: dict[str, float] = {}
        for p in positions:
            values[p["symbol"]] = values.get(p["symbol"], 0.0) + abs(p["market_value"] or 0.0)
        total = sum(values.values())
        book_all = {s: v / total for s, v in values.items()} if total else {}
        symbols = sorted(book_all, key=lambda s: -book_all[s])
        universe_basis = "current_book"
    try:
        start = (date.fromisoformat(as_of) - timedelta(days=window_days)).isoformat()
    except ValueError:
        start = as_of
    if allow_network and symbols:
        sync_missing_prices(
            conn, settings.databank_dir, account_id, [*symbols, benchmark, "^IRX", "^TNX"],
            start, as_of, allow_network=True,
        )
    info = live_return_matrix(conn, settings.databank_dir, account_id, symbols, start, as_of)
    matrix = np.asarray(info["matrix"], dtype=float) if len(info.get("matrix", [])) else np.empty((0, 0))
    available = info["symbols"]
    base: dict[str, Any] = {
        "has_data": True,
        "account_id": account_id,
        "as_of": as_of,
        "benchmark": benchmark,
        "symbols": available,
        "excluded": info["excluded"],
        "observations": int(matrix.shape[0]) if matrix.size else 0,
        "window": {
            "start": info["dates"][0] if info.get("dates") else None,
            "end": info["dates"][-1] if info.get("dates") else None,
        },
        "dates": list(info.get("dates") or []),
        "available": False,
        "reason": info.get("reason"),
        "universe_basis": universe_basis,
        "notes": [],
    }
    if info.get("reason") or matrix.ndim != 2 or len(matrix) < MIN_MATRIX_OBS or len(available) < 2:
        base["reason"] = info.get("reason") or f"Need {MIN_MATRIX_OBS}+ common return dates, have {int(matrix.shape[0]) if matrix.size else 0}."
        return base
    book = np.array([book_all[s] for s in available], dtype=float)
    covered = float(book.sum())
    book = book / covered if covered > 0 else equal_weights(len(available))
    cov_ann, shrinkage = oas_shrinkage(matrix)
    cov_sample = np.cov(matrix, rowvar=False, ddof=1) * TRADING_DAYS
    cov_sample = np.atleast_2d(cov_sample)
    mu_ann = matrix.mean(axis=0) * TRADING_DAYS
    rf_series, rf_source = _rf_history(
        conn, settings.databank_dir, account_id, list(base["dates"])
    )
    rf = float(rf_series[-1]) if len(rf_series) else RF_FALLBACK
    rf_daily_series = (1.0 + rf_series) ** (1.0 / TRADING_DAYS) - 1.0
    bench_dict = benchmark_returns(conn, settings.databank_dir, account_id, benchmark, start, as_of)
    bench_aligned_arr = np.array(
        [bench_dict.get(d) for d in base["dates"]], dtype=object
    )
    bench_aligned: np.ndarray | None = None
    if bench_aligned_arr.size and all(v is not None for v in bench_aligned_arr):
        bench_aligned = bench_aligned_arr.astype(float)
    port_returns = matrix @ book
    return {
        **base,
        "available": True,
        "reason": None,
        "matrix": matrix,
        "book_weights": book,
        "book_coverage": covered,
        "cov_ann": cov_ann,
        "cov_sample": cov_sample,
        "shrinkage": shrinkage,
        "mu_ann": mu_ann,
        "rf": rf,
        "rf_source": rf_source,
        "rf_series": rf_series,
        "rf_daily_series": rf_daily_series,
        "universe_basis": universe_basis,
        "port_returns": port_returns,
        "bench_aligned": bench_aligned,
        "bench_dict": bench_dict,
        "log_returns": np.log1p(matrix),
        "port_log_returns": np.log1p(port_returns),
    }


def _schemes(u: dict[str, Any], max_weight: float) -> dict[str, np.ndarray]:
    cov = u["cov_ann"]
    n = len(u["symbols"])
    return {
        "book": u["book_weights"],
        "equal_weight": equal_weights(n),
        "min_variance": min_variance_weights(cov, max_weight),
        "risk_parity": risk_parity_weights(cov),
        "hrp": hrp_weights(cov),
        "max_sharpe_hist": max_sharpe_weights_grad(u["mu_ann"], cov, u["rf"], max_weight, u["book_weights"]),
    }


def _scheme_rows(u: dict[str, Any], schemes: dict[str, np.ndarray], mu: np.ndarray | None = None) -> list[dict[str, Any]]:
    cov = u["cov_ann"]
    mu = u["mu_ann"] if mu is None else mu
    rows = []
    for key, w in schemes.items():
        vol = portfolio_volatility(w, cov)
        ret = float(mu @ w)
        rows.append(
            {
                "key": key,
                "label": key.replace("_", " ").title(),
                "volatility_annual": vol,
                "expected_return": ret,
                "sharpe": float((ret - u["rf"]) / vol) if vol > 0 else None,
                "diversification_ratio": diversification_ratio(w, cov),
                "effective_n": effective_n(w),
                "turnover_vs_book": turnover(w, u["book_weights"]),
                "weights": {s: float(x) for s, x in zip(u["symbols"], w)},
            }
        )
    return rows


# --------------------------------------------------------------------------- #
# Monte Carlo
# --------------------------------------------------------------------------- #
def build_montecarlo(
    conn: sqlite3.Connection,
    settings: Settings,
    benchmark: str | None = None,
    window_days: int = 365,
    horizon: int = 252,
    n_sims: int = 2000,
    allow_network: bool = False,
) -> dict[str, Any]:
    u = _universe(conn, settings, benchmark, window_days, allow_network)
    if not u.get("available"):
        return {k: u[k] for k in u if k not in ("matrix", "log_returns")}
    horizon = int(min(max(horizon, 21), 504))
    n_sims = int(min(max(n_sims, 200), 10000))
    checkpoints = sorted({0, max(1, horizon // 12), horizon // 4, horizon // 2, (3 * horizon) // 4, horizon})
    engines: dict[str, Any] = {}
    for name, wealth in (
        ("cholesky", simulate_cholesky_wealth(u["log_returns"], u["book_weights"], horizon, n_sims)),
        ("bootstrap", simulate_bootstrap_wealth(u["port_log_returns"], horizon, n_sims)),
    ):
        pct = np.percentile(wealth[:, checkpoints], [5, 25, 50, 75, 95], axis=0)
        stride = max(1, n_sims // 24)
        sample_paths = wealth[::stride][:24, checkpoints]
        term = wealth[:, -1] - 1.0
        lo, hi = np.quantile(term, [0.002, 0.998])
        counts, edges = np.histogram(np.clip(term, lo, hi), bins=36)
        engines[name] = {
            "fan": {
                "checkpoints": checkpoints,
                "p05": [float(v) for v in pct[0]],
                "p25": [float(v) for v in pct[1]],
                "median": [float(v) for v in pct[2]],
                "p75": [float(v) for v in pct[3]],
                "p95": [float(v) for v in pct[4]],
            },
            "sample_paths": [[float(v) for v in row] for row in sample_paths],
            "terminal_hist": [
                {"x0": float(edges[i]), "x1": float(edges[i + 1]), "count": int(counts[i])}
                for i in range(len(counts))
            ],
            "stats": _path_stats(wealth, horizon),
        }
    return {
        "has_data": True,
        "available": True,
        "as_of": u["as_of"],
        "benchmark": u["benchmark"],
        "symbols": u["symbols"],
        "excluded": u["excluded"],
        "observations": u["observations"],
        "window": u["window"],
        "horizon_days": horizon,
        "n_sims": n_sims,
        "seed": SEED,
        "checkpoints": checkpoints,
        "engines": engines,
        "notes": [
            "Current book weights held constant; paths are simulated from trailing-window daily log returns (OAS/Cholesky Gaussian vs circular block bootstrap, block 5).",
            "Fan bands are cross-path percentiles of wealth (start = 1.00). Terminal stats use simple horizon returns; VaR/ES are positive losses.",
            "Simulation describes the return distribution implied by the estimation window — not a forecast of the book.",
        ],
    }


# --------------------------------------------------------------------------- #
# Black-Litterman
# --------------------------------------------------------------------------- #
def build_black_litterman(
    conn: sqlite3.Connection,
    settings: Settings,
    benchmark: str | None = None,
    window_days: int = 365,
    risk_aversion: float = 2.5,
    tau: float = 0.05,
    confidence: float = 0.6,
    view_spread: float = 0.05,
    max_weight: float = 0.35,
    allow_network: bool = False,
) -> dict[str, Any]:
    u = _universe(conn, settings, benchmark, window_days, allow_network)
    if not u.get("available"):
        return {k: u[k] for k in u if k not in ("matrix", "log_returns")}
    symbols: list[str] = u["symbols"]
    n = len(symbols)
    logrets = u["log_returns"]
    lookback = min(63, logrets.shape[0])
    momentum = logrets[-lookback:].sum(axis=0)
    order = np.argsort(momentum)
    k = max(1, n // 3)
    bottom_idx = list(order[:k])
    top_idx = list(order[-k:][::-1])
    P_row = np.zeros(n)
    for i in top_idx:
        P_row[i] += 1.0 / k
    for i in bottom_idx:
        P_row[i] -= 1.0 / k
    P = P_row.reshape(1, -1)
    Q = np.array([float(view_spread)])
    conf = np.array([float(np.clip(confidence, 0.05, 0.95))])
    result = black_litterman_posterior(
        u["cov_ann"], u["rf"], u["book_weights"], P, Q, conf,
        risk_aversion=float(risk_aversion), tau=float(tau),
    )
    post_std = np.sqrt(np.maximum(np.diag(result["posterior_cov"]), 0.0))
    schemes = _schemes(u, max_weight)
    bl_weights = max_sharpe_weights_grad(
        result["posterior"], u["cov_ann"], u["rf"], max_weight, u["book_weights"]
    )
    rows = []
    for i, symbol in enumerate(symbols):
        rows.append(
            {
                "symbol": symbol,
                "equilibrium_return": float(result["equilibrium"][i]),
                "posterior_return": float(result["posterior"][i]),
                "posterior_std": float(post_std[i]),
                "historical_return": float(u["mu_ann"][i]),
                "view_loading": float(P_row[i]),
                "book_weight": float(u["book_weights"][i]),
                "bl_weight": float(bl_weights[i]),
                "minvar_weight": float(schemes["min_variance"][i]),
                "momentum_63d": float(momentum[i]),
            }
        )
    rows.sort(key=lambda r: -abs(r["posterior_return"] - r["equilibrium_return"]))
    view = {
        "label": "Trailing-63d momentum: top tercile minus bottom tercile",
        "top": [symbols[i] for i in top_idx],
        "bottom": [symbols[i] for i in bottom_idx],
        "q_annual_excess": float(view_spread),
        "confidence": float(conf[0]),
        "omega_var": float(result["omega_diag"][0]),
    }
    return {
        "has_data": True,
        "available": True,
        "as_of": u["as_of"],
        "benchmark": u["benchmark"],
        "risk_free": u["rf"],
        "rf_source": u["rf_source"],
        "symbols": symbols,
        "excluded": u["excluded"],
        "observations": u["observations"],
        "window": u["window"],
        "params": {
            "risk_aversion": float(risk_aversion),
            "tau": float(tau),
            "confidence": float(conf[0]),
            "view_spread": float(view_spread),
            "max_weight": float(max_weight),
            "prior": "current book weights (equilibrium prior)",
        },
        "view": view,
        "rows": rows,
        "bl_portfolio": {
            "expected_return": float(result["posterior"] @ bl_weights),
            "volatility_annual": portfolio_volatility(bl_weights, u["cov_ann"]),
            "turnover_vs_book": turnover(bl_weights, u["book_weights"]),
        },
        "book_portfolio": {
            "expected_return_posterior": float(result["posterior"] @ u["book_weights"]),
            "volatility_annual": portfolio_volatility(u["book_weights"], u["cov_ann"]),
        },
        "notes": [
            "Equilibrium prior: Π = rf + δ·Σ·w_book (δ = risk aversion). The single mechanical view is trailing-63d momentum (top tercile − bottom tercile) at the stated annual spread and confidence; adjust the parameters above to resample.",
            "Posterior band = ±1.96·√diag(posterior covariance of the mean). BL weights maximise Sharpe on posterior means under the same long-only cap as Construction.",
            "This is an explicit-view sensitivity calculation on the current book, not a return forecast. OAS annualised covariance, trailing window only.",
        ],
    }


# --------------------------------------------------------------------------- #
# Efficient frontier (sampled)
# --------------------------------------------------------------------------- #
def build_frontier(
    conn: sqlite3.Connection,
    settings: Settings,
    benchmark: str | None = None,
    window_days: int = 365,
    max_weight: float = 0.35,
    n_samples: int = 3000,
    allow_network: bool = False,
) -> dict[str, Any]:
    u = _universe(conn, settings, benchmark, window_days, allow_network)
    if not u.get("available"):
        return {k: u[k] for k in u if k not in ("matrix", "log_returns")}
    schemes = _schemes(u, max_weight)
    sampled = sample_frontier(
        u["mu_ann"], u["cov_ann"], u["rf"], max_weight,
        list(schemes.values()), n_samples=int(min(max(n_samples, 500), 8000)),
    )
    idx = np.linspace(0, len(sampled["vol"]) - 1, min(1200, len(sampled["vol"]))).astype(int)
    env_idx = np.linspace(0, len(sampled["envelope_vol"]) - 1, min(80, len(sampled["envelope_vol"]))).astype(int) if len(sampled["envelope_vol"]) else np.array([], dtype=int)
    best_i = int(np.argmax(sampled["sharpe"]))

    # CVaR-filtered best sample: empirical 99% daily CVaR on historical scenarios.
    matrix_f = u["matrix"]
    scen = sampled["weights"] @ matrix_f.T
    losses_s = -scen
    k_tail = max(1, int(0.01 * losses_s.shape[1]))
    cvar99_samples = np.partition(losses_s, -k_tail, axis=1)[:, -k_tail:].mean(axis=1)
    book_losses = -(matrix_f @ u["book_weights"])
    book_cvar99 = float(np.partition(book_losses, -k_tail)[-k_tail:].mean())
    feasible = cvar99_samples <= book_cvar99
    cvar_marker = None
    if feasible.any():
        cand = np.where(feasible, sampled["sharpe"], -np.inf)
        ci = int(np.argmax(cand))
        cvar_marker = {
            "key": "cvar_filtered",
            "label": "CVaR-filtered best",
            "volatility_annual": float(sampled["vol"][ci]),
            "expected_return": float(sampled["ret"][ci]),
            "sharpe": float(sampled["sharpe"][ci]),
            "cvar99_daily": float(cvar99_samples[ci]),
            "book_cvar99_daily": book_cvar99,
            "weights": {s: float(x) for s, x in zip(u["symbols"], sampled["weights"][ci])},
        }

    # Split-half realised marker: fit max-Sharpe on first half, evaluate on second.
    split_marker = None
    half = len(matrix_f) // 2
    if half >= 60:
        mu1 = matrix_f[:half].mean(axis=0) * TRADING_DAYS
        cov1, _ = oas_shrinkage(matrix_f[:half])
        w_split = max_sharpe_weights_grad(mu1, cov1, u["rf"], max_weight, u["book_weights"])
        mu2 = matrix_f[half:].mean(axis=0) * TRADING_DAYS
        cov2 = np.atleast_2d(np.cov(matrix_f[half:], rowvar=False, ddof=1)) * TRADING_DAYS
        vol2 = portfolio_volatility(w_split, cov2)
        ret2 = float(mu2 @ w_split)
        split_marker = {
            "key": "split_realized",
            "label": "Split-half realised",
            "volatility_annual": float(vol2),
            "expected_return": ret2,
            "sharpe": float((ret2 - u["rf"]) / vol2) if vol2 > 0 else None,
            "weights": {s: float(x) for s, x in zip(u["symbols"], w_split)},
        }

    # Michaud resampled frontier: weight dispersion over row-bootstrap resamples.
    rng = np.random.default_rng(SEED)
    n_res = 36
    res_weights = np.empty((n_res, len(u["symbols"])))
    for b in range(n_res):
        res_idx = rng.integers(0, len(matrix_f), size=len(matrix_f))
        res_mat = matrix_f[res_idx]
        cov_b, _ = oas_shrinkage(res_mat)
        mu_b = res_mat.mean(axis=0) * TRADING_DAYS
        res_weights[b] = max_sharpe_weights_grad(mu_b, cov_b, u["rf"], max_weight, u["book_weights"], iterations=70)
    resampled_rows = [
        {
            "symbol": u["symbols"][i],
            "p10": float(np.quantile(res_weights[:, i], 0.10)),
            "median": float(np.median(res_weights[:, i])),
            "p90": float(np.quantile(res_weights[:, i], 0.90)),
            "mean": float(res_weights[:, i].mean()),
            "full_sample_weight": float(schemes["max_sharpe_hist"][i]),
        }
        for i in range(len(u["symbols"]))
    ]

    markers = _scheme_rows(u, schemes)
    if cvar_marker:
        markers.append(cvar_marker)
    if split_marker:
        markers.append(split_marker)
    return {
        "has_data": True,
        "available": True,
        "as_of": u["as_of"],
        "benchmark": u["benchmark"],
        "risk_free": u["rf"],
        "rf_source": u["rf_source"],
        "symbols": u["symbols"],
        "excluded": u["excluded"],
        "observations": u["observations"],
        "window": u["window"],
        "n_samples": int(len(sampled["vol"])),
        "max_weight": float(max_weight),
        "cloud": [
            {"vol": float(sampled["vol"][i]), "ret": float(sampled["ret"][i])} for i in idx
        ],
        "envelope": [
            {"vol": float(sampled["envelope_vol"][i]), "ret": float(sampled["envelope_ret"][i])}
            for i in env_idx
        ],
        "best_sample": {
            "vol": float(sampled["vol"][best_i]),
            "ret": float(sampled["ret"][best_i]),
            "sharpe": float(sampled["sharpe"][best_i]),
            "weights": {s: float(x) for s, x in zip(u["symbols"], sampled["weights"][best_i])},
        },
        "markers": markers,
        "resampled": {"n_resamples": n_res, "rows": resampled_rows},
        "notes": [
            "Sampled frontier (deterministic seed): Dirichlet draws and scheme blends projected onto the long-only capped simplex; the curve is the Pareto envelope of the cloud.",
            "Expected returns are in-sample trailing-window means (annualised) — the frontier inherits their estimation error; compare marker Sharpes, do not trade the cloud.",
            "Covariance: OAS shrinkage, annualised. Max-Sharpe marker uses historical means (Construction uses the same schemes without a return estimate).",
            "CVaR-filtered marker: best sampled Sharpe among portfolios whose empirical daily CVaR99 (historical scenarios) does not exceed the book's. Split-half realised marker fits on the first half and is evaluated on the second. Resampled block: Michaud-style weight dispersion over 60 row-bootstrap max-Sharpe solutions.",
        ],
    }


# --------------------------------------------------------------------------- #
# Factor structure: PCA, rolling series, regimes, clusters
# --------------------------------------------------------------------------- #
def build_factors(
    conn: sqlite3.Connection,
    settings: Settings,
    benchmark: str | None = None,
    window_days: int = 365,
    allow_network: bool = False,
) -> dict[str, Any]:
    u = _universe(conn, settings, benchmark, window_days, allow_network)
    if not u.get("available"):
        return {k: u[k] for k in u if k not in ("matrix", "log_returns")}
    from .advanced import pca_summary, single_linkage_clusters
    from .optimizer import _quasi_diagonal_order

    matrix = u["matrix"]
    symbols: list[str] = u["symbols"]
    pca = pca_summary(matrix)
    corr = np.corrcoef(matrix, rowvar=False) if matrix.shape[1] > 1 else np.array([[1.0]])
    order_idx = _quasi_diagonal_order(corr)
    k = min(4, max(2, len(symbols) // 3))
    clusters_idx = single_linkage_clusters(corr, k)
    cluster_of: dict[str, int] = {}
    clusters_out = []
    for ci, members in enumerate(sorted(clusters_idx, key=len, reverse=True)):
        names = [symbols[i] for i in sorted(members)]
        clusters_out.append({"cluster": ci + 1, "members": names, "size": len(names)})
        for name in names:
            cluster_of[name] = ci + 1
    loadings: list[list[float]] = pca.get("loadings") or []
    load_rows = [
        {
            "symbol": symbols[i],
            "pc1": float(loadings[i][0]) if loadings and len(loadings[i]) > 0 else None,
            "pc2": float(loadings[i][1]) if loadings and len(loadings[i]) > 1 else None,
            "pc3": float(loadings[i][2]) if loadings and len(loadings[i]) > 2 else None,
            "book_weight": float(u["book_weights"][i]),
            "cluster": cluster_of.get(symbols[i]),
        }
        for i in range(len(symbols))
    ]
    bench = u["bench_aligned"]
    rolling = _rolling_beta_vol_corr(u["port_returns"], bench, matrix, window=63)
    ewma = _ewma_vol_series(u["port_returns"])
    regimes = gmm_regime_series(u["port_returns"])
    betas = _asset_betas(matrix, bench)
    asset_rows = [
        {
            "symbol": symbols[i],
            "beta": betas[i].get("beta") if i < len(betas) else None,
            "corr": betas[i].get("corr") if i < len(betas) else None,
            "vol_annual": float(np.sqrt(u["cov_ann"][i, i])),
            "book_weight": float(u["book_weights"][i]),
        }
        for i in range(len(symbols))
    ]

    # --- Multi-factor exposures (ETF proxies + rates), rolling factor betas ---
    factor_tickers: list[tuple[str, str]] = []
    for label, ticker in (
        ("Market", u["benchmark"]),
        ("Growth QQQ", "QQQ"),
        ("Small-cap IWM", "IWM"),
        ("Rates ^TNX", "^TNX"),
    ):
        if ticker not in [t for _, t in factor_tickers]:
            factor_tickers.append((label, ticker))
    if allow_network and u["window"].get("start"):
        sync_missing_prices(
            conn, settings.databank_dir, u["account_id"],
            [t for _, t in factor_tickers],
            u["window"]["start"], u["as_of"], allow_network=True,
        )
    factor_exposures: list[dict[str, Any]] = []
    rolling_factor_betas: dict[str, list[Any]] = {}
    dates_all: list[str] = u["dates"]
    for label, ticker in factor_tickers:
        if ticker == u["benchmark"] and bench is not None:
            farr = bench
        else:
            fdict = benchmark_returns(conn, settings.databank_dir, u["account_id"], ticker, u["window"]["start"] or dates_all[0], u["as_of"]) if dates_all else {}
            vals = [fdict.get(d) for d in dates_all]
            if not vals or sum(v is not None for v in vals) < 0.8 * len(vals):
                continue
            farr = np.array([v if v is not None else np.nan for v in vals], dtype=float)
            ok = np.isfinite(farr)
            if ok.sum() < MIN_MATRIX_OBS:
                continue
            # Restrict regressions to finite pairs via a masked copy.
            farr = np.where(ok, farr, np.nan)
        per_asset = _asset_betas_masked(matrix, farr)
        beta_vals = np.array([r.get("beta") if r.get("beta") is not None else np.nan for r in per_asset], dtype=float)
        if np.isfinite(beta_vals).sum() < 2:
            continue
        bmean = float(np.nanmean(beta_vals))
        bstd = float(np.nanstd(beta_vals, ddof=1)) if np.isfinite(beta_vals).sum() > 1 else 0.0
        z_vals = (beta_vals - bmean) / bstd if bstd > 0 else np.zeros_like(beta_vals)
        w = u["book_weights"]
        port_beta = float(np.nansum(w * np.where(np.isfinite(beta_vals), beta_vals, 0.0)))
        port_z = float(np.nansum(w * np.where(np.isfinite(z_vals), z_vals, 0.0)))
        factor_exposures.append(
            {
                "factor": label,
                "ticker": ticker,
                "portfolio_beta": port_beta,
                "ew_beta": bmean,
                "portfolio_z": port_z,
                "per_asset": [
                    {
                        "symbol": symbols[i],
                        "beta": per_asset[i].get("beta"),
                        "corr": per_asset[i].get("corr"),
                        "z": float(z_vals[i]) if np.isfinite(z_vals[i]) else None,
                    }
                    for i in range(len(symbols))
                ],
            }
        )
        rolling_factor_betas[label] = _rolling_beta_series_masked(u["port_returns"], farr, window=126)

    # --- Rolling correlation: 60d / 126d / EWMA ---
    roll60 = _rolling_beta_vol_corr(u["port_returns"], None, matrix, window=60)
    roll126 = _rolling_beta_vol_corr(u["port_returns"], None, matrix, window=126)
    ewma_corr = _ewma_avg_corr_series(matrix, lam=0.94)

    # --- Split-half PCA stability ---
    pca_stability = _pca_split_stability(matrix)

    # --- HMM regimes (causal forward filter) ---
    hmm = fit_hmm_2state(u["port_returns"])

    # --- Rolling Mahalanobis anomaly + cluster stability (ARI) ---
    maha = rolling_mahalanobis(matrix, window=60)
    finite_maha = [(d, float(v)) for d, v in zip(dates_all, maha) if v is not None]
    top_anomalies = [
        {"date": d, "distance": v} for d, v in sorted(finite_maha, key=lambda t: -t[1])[:8]
    ]
    _cs = _cluster_stability_series(matrix, symbols, window=126, step=21, k=4)
    cluster_stability = {
        "available": _cs.get("available", False),
        "reason": _cs.get("reason"),
        "dates": [dates_all[i] for i in _cs.get("window_end_idx") or []],
        "ari": _cs.get("ari") or [],
        "window_days": _cs.get("window_days", 126),
    }
    return {
        "has_data": True,
        "available": True,
        "as_of": u["as_of"],
        "benchmark": u["benchmark"],
        "symbols": symbols,
        "excluded": u["excluded"],
        "observations": u["observations"],
        "window": u["window"],
        "pca": {
            "components": pca.get("components") or [],
            "n_components_80pct": pca.get("n_components_80pct"),
            "effective_rank": pca.get("effective_rank"),
            "reason": pca.get("reason"),
            "loadings": load_rows,
        },
        "rolling": {
            "dates": u["dates"],
            "vol63": rolling["vol"],
            "beta63": rolling["beta"],
            "avg_corr63": rolling["avg_corr"],
            "ewma_vol": ewma,
            "window_days": 63,
        },
        "regimes": {
            "available": regimes.get("available", False),
            "reason": regimes.get("reason"),
            "states": regimes.get("states") or [],
            "current_regime": regimes.get("current_regime"),
            "current_probability": regimes.get("current_probability"),
            "posterior_high_vol": regimes.get("posterior_high") or [],
        },
        "clusters": {
            "order": [symbols[i] for i in order_idx],
            "cluster_of": cluster_of,
            "clusters": clusters_out,
        },
        "asset_beta": asset_rows,
        "factor_exposures": factor_exposures,
        "rolling_factor_betas": {"dates": dates_all, "series": rolling_factor_betas, "window_days": 126},
        "rolling_corr": {
            "dates": dates_all,
            "corr60": roll60["avg_corr"],
            "corr126": roll126["avg_corr"],
            "ewma_corr": ewma_corr,
        },
        "pca_stability": pca_stability,
        "hmm": {
            "available": hmm.get("available", False),
            "reason": hmm.get("reason"),
            "states": hmm.get("states") or [],
            "transition": hmm.get("transition") or [],
            "current_regime": hmm.get("current_regime"),
            "current_probability": hmm.get("current_probability"),
            "posterior_high_vol": hmm.get("posterior_high") or [],
        },
        "mahalanobis": {"dates": dates_all, "values": maha, "top": top_anomalies},
        "cluster_stability": cluster_stability,
        "notes": [
            "PCA on the return-correlation matrix; rolling series use 63 trading days on book-weighted portfolio returns (holdings proxy).",
            "Regimes: two-state Gaussian mixture plus a two-state Gaussian HMM (causal forward-filtered probabilities; transition matrix in payload).",
            "Factor exposures are univariate betas vs ETF/rate proxies, winsorised z-scores within the held universe; portfolio exposure is book-weighted, EW is the universe mean.",
            "Rolling Mahalanobis uses the trailing 60d asset-return covariance (prior window only); cluster stability is the ARI between consecutive 126d single-linkage clusterings stepped 21d.",
            "Cluster strip is the HRP quasi-diagonal order (single linkage on correlation distance) coloured by cluster.",
        ],
    }


# --------------------------------------------------------------------------- #
# Return diagnostics (distribution, QQ, underwater, VaR backtest)
# --------------------------------------------------------------------------- #
def build_riskcharts(
    conn: sqlite3.Connection,
    settings: Settings,
    benchmark: str | None = None,
    window_days: int = 365,
    allow_network: bool = False,
) -> dict[str, Any]:
    u = _universe(conn, settings, benchmark, window_days, allow_network)
    if not u.get("available"):
        return {k: u[k] for k in u if k not in ("matrix", "log_returns")}
    rets = u["port_returns"]
    dates: list[str] = u["dates"]
    lo, hi = np.quantile(rets, [0.001, 0.999])
    counts, edges = np.histogram(np.clip(rets, lo, hi), bins=48)
    width = float(edges[1] - edges[0]) if len(edges) > 1 else 0.0
    mu_r, sd_r = float(rets.mean()), float(rets.std(ddof=1))
    xs = np.linspace(lo, hi, 81)
    normal_curve = [
        {"x": float(x), "density_count": float(np.exp(-0.5 * ((x - mu_r) / sd_r) ** 2) / (sd_r * math.sqrt(2 * math.pi)) * len(rets) * width)}
        for x in xs
    ] if sd_r > 0 else []
    sorted_rets = np.sort(rets)
    probs = (np.arange(1, len(sorted_rets) + 1) - 0.5) / len(sorted_rets)
    # NormalDist ppf without scipy.
    import statistics as _stats

    nd = _stats.NormalDist(mu_r, sd_r) if sd_r > 0 else None
    qq_idx = np.linspace(0, len(sorted_rets) - 1, min(140, len(sorted_rets))).astype(int)
    qq = [
        {"theoretical": float(nd.inv_cdf(float(probs[i]))), "empirical": float(sorted_rets[i])}
        for i in qq_idx
    ] if nd else []
    wealth = np.cumprod(1.0 + rets)
    peak = np.maximum.accumulate(np.concatenate([[1.0], wealth]))[1:]
    underwater_vals = wealth / peak - 1.0
    underwater = [{"date": d, "value": float(v)} for d, v in zip(dates, underwater_vals)]
    roll63 = _rolling_beta_vol_corr(rets, None, np.asarray(rets).reshape(-1, 1), window=63)
    tail_rows = []
    for confidence in (0.90, 0.95, 0.99):
        h_var, h_es = historical_var_es(list(rets), confidence)
        n_var, n_es = normal_var_es(list(rets), confidence)
        cf = cornish_fisher_var(list(rets), confidence)
        tail_rows.append(
            {
                "confidence": confidence,
                "historical_var": h_var,
                "historical_es": h_es,
                "normal_var": n_var,
                "normal_es": n_es,
                "cf_var": cf["var"] if cf["valid"] else None,
                "cf_valid": bool(cf["valid"]),
                "cf_reason": cf.get("reason"),
            }
        )
    # Rolling 60d historical VaR95 backtest (next-day exceedances).
    backtest: dict[str, Any] = {"available": False, "reason": None, "daily": []}
    win = 60
    if len(rets) > win + 10:
        daily = []
        exceed_dates: list[str] = []
        for i in range(win, len(rets)):
            window_rets = sorted(float(v) for v in rets[i - win : i])
            cut = window_rets[int(0.05 * (len(window_rets) - 1))]
            var95 = -cut
            exceeded = float(rets[i]) < cut
            if exceeded:
                exceed_dates.append(dates[i])
            daily.append(
                {"date": dates[i], "var95": float(var95), "ret": float(rets[i]), "exceed": bool(exceeded)}
            )
        expected = 0.05 * len(daily)
        backtest = {
            "available": True,
            "reason": None,
            "window_days": win,
            "n_predictions": len(daily),
            "expected_exceedances": float(expected),
            "actual_exceedances": len(exceed_dates),
            "exceedance_dates": exceed_dates,
            "daily": daily,
        }
    else:
        backtest["reason"] = f"needs >{win} returns, have {len(rets)}"

    # --- Monthly compounding, cumulative exceedances, buy-hold vs rebalanced ---
    monthly_map: dict[str, list[float]] = {}
    for d, r in zip(dates, rets):
        monthly_map.setdefault(str(d)[:7], []).append(float(r))
    monthly_rows = [
        {
            "month": m,
            "year": int(m[:4]),
            "month_num": int(m[5:7]),
            "ret": float(np.prod(1.0 + np.array(v)) - 1.0),
            "days": len(v),
        }
        for m, v in sorted(monthly_map.items())
    ]
    cum_exceed: dict[str, Any] = {"available": False, "dates": [], "actual_cum": [], "expected_cum": []}
    if backtest.get("available"):
        daily_bt = backtest["daily"]
        actual_cum: list[float] = []
        running = 0.0
        for row in daily_bt:
            running += 1.0 if row["exceed"] else 0.0
            actual_cum.append(running)
        cum_exceed = {
            "available": True,
            "dates": [row["date"] for row in daily_bt],
            "actual_cum": actual_cum,
            "expected_cum": [0.05 * (i + 1) for i in range(len(daily_bt))],
        }

    matrix_r = u["matrix"]
    symbols_r: list[str] = u["symbols"]
    w_r = u["book_weights"]
    asset_wealth = np.cumprod(1.0 + matrix_r, axis=0)
    buyhold = asset_wealth @ w_r
    rebalanced = wealth
    buyhold_series = {
        "dates": dates,
        "buy_hold": [float(v) for v in buyhold],
        "rebalanced": [float(v) for v in rebalanced],
    }

    # --- Drawdown decomposition (worst episode, buy-and-hold attribution) ---
    trough_i = int(np.argmin(underwater_vals)) if len(underwater_vals) else 0
    peak_i = int(np.argmax(wealth[: trough_i + 1])) if trough_i >= 0 else 0
    seg = matrix_r[peak_i + 1 : trough_i + 1] if trough_i > peak_i else np.empty((0, matrix_r.shape[1]))
    if len(seg):
        growth = np.prod(1.0 + seg, axis=0) - 1.0
        contrib = w_r * growth
    else:
        growth = np.zeros(len(symbols_r))
        contrib = np.zeros(len(symbols_r))
    sector_of: dict[str, str] = {}
    placeholders = ",".join("?" for _ in symbols_r) if symbols_r else ""
    if placeholders:
        for row in conn.execute(
            f"SELECT symbol, sector FROM instrument_meta WHERE symbol IN ({placeholders})", symbols_r
        ):
            sector_of[row["symbol"]] = row["sector"] or "Unclassified"
    dd_rows = [
        {
            "symbol": symbols_r[i],
            "sector": sector_of.get(symbols_r[i], "Unclassified"),
            "weight": float(w_r[i]),
            "asset_return_episode": float(growth[i]),
            "contribution": float(contrib[i]),
        }
        for i in range(len(symbols_r))
    ]
    dd_rows.sort(key=lambda r: r["contribution"])
    sector_contrib: dict[str, float] = {}
    for r in dd_rows:
        sector_contrib[r["sector"]] = sector_contrib.get(r["sector"], 0.0) + r["contribution"]
    period_contrib_rows = []
    if len(matrix_r):
        total_growth = np.prod(1.0 + matrix_r, axis=0) - 1.0
        for i in range(len(symbols_r)):
            period_contrib_rows.append(
                {
                    "symbol": symbols_r[i],
                    "weight": float(w_r[i]),
                    "asset_return_total": float(total_growth[i]),
                    "contribution": float(w_r[i] * total_growth[i]),
                }
            )
        period_contrib_rows.sort(key=lambda r: r["contribution"])
    drawdown_decomp = {
        "peak_date": dates[peak_i] if dates and peak_i < len(dates) else None,
        "trough_date": dates[trough_i] if dates and trough_i < len(dates) else None,
        "depth": float(underwater_vals[trough_i]) if len(underwater_vals) else None,
        "rows": dd_rows,
        "by_sector": [
            {"sector": s, "contribution": float(v)} for s, v in sorted(sector_contrib.items(), key=lambda kv: kv[1])
        ],
        "period_rows": period_contrib_rows,
    }

    # --- ACF, seasonality, rolling moments ---
    acf_vals: list[float] = []
    centered = rets - rets.mean()
    denom = float(centered @ centered)
    for lag in range(1, 21):
        acf_vals.append(float((centered[:-lag] @ centered[lag:]) / denom) if denom > 0 else 0.0)
    acf_band = 1.96 / math.sqrt(len(rets)) if len(rets) else 0.0
    weekday_labels = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    weekday_vals: list[Any] = [None] * 7
    month_labels = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    month_vals: list[Any] = [None] * 12
    buckets_wd: list[list[float]] = [[] for _ in range(7)]
    buckets_mo: list[list[float]] = [[] for _ in range(12)]
    for d, r in zip(dates, rets):
        try:
            parsed = date.fromisoformat(str(d)[:10])
        except ValueError:
            continue
        buckets_wd[parsed.weekday()].append(float(r))
        buckets_mo[parsed.month - 1].append(float(r))
    for i in range(7):
        weekday_vals[i] = float(np.mean(buckets_wd[i])) if buckets_wd[i] else None
    for i in range(12):
        month_vals[i] = float(np.mean(buckets_mo[i])) if buckets_mo[i] else None
    rolling_moments = {"dates": dates, "skew63": [None] * len(dates), "exkurt63": [None] * len(dates)}
    if len(rets) >= 63:
        for end in range(62, len(rets)):
            seg_r = list(rets[end - 62 : end + 1])
            rolling_moments["skew63"][end] = skewness(seg_r)
            rolling_moments["exkurt63"][end] = excess_kurtosis(seg_r)

    return {
        "has_data": True,
        "available": True,
        "as_of": u["as_of"],
        "benchmark": u["benchmark"],
        "symbols": u["symbols"],
        "excluded": u["excluded"],
        "observations": u["observations"],
        "window": u["window"],
        "basis": "holdings_proxy (current weights, trailing daily prices)",
        "monthly": monthly_rows,
        "cum_exceedances": cum_exceed,
        "buyhold_vs_rebalanced": buyhold_series,
        "drawdown_decomp": drawdown_decomp,
        "acf": {"lags": list(range(1, 21)), "values": acf_vals, "band95": acf_band},
        "seasonality": {
            "weekday_labels": weekday_labels,
            "weekday_mean": weekday_vals,
            "month_labels": month_labels,
            "month_mean": month_vals,
        },
        "rolling_moments": rolling_moments,
        "histogram": [
            {"x0": float(edges[i]), "x1": float(edges[i + 1]), "count": int(counts[i])}
            for i in range(len(counts))
        ],
        "normal_curve": normal_curve,
        "qq": qq,
        "underwater": underwater,
        "rolling_vol": {
            "dates": dates,
            "vol21": _rolling_beta_vol_corr(rets, None, np.asarray(rets).reshape(-1, 1), 21)["vol"],
            "vol63": roll63["vol"],
        },
        "moments": {
            "mean_daily": mu_r,
            "vol_daily": sd_r,
            "vol_annual": float(sd_r * math.sqrt(TRADING_DAYS)),
            "skew": skewness(list(rets)),
            "excess_kurtosis": excess_kurtosis(list(rets)),
            "min": float(rets.min()),
            "max": float(rets.max()),
        },
        "tail": tail_rows,
        "var_backtest": backtest,
        "notes": [
            "All diagnostics use the book-weighted holdings-proxy return series over the trailing window (current weights held constant).",
            "QQ plot: empirical quantiles vs the fitted normal — points below the 45° line in the left tail mean losses heavier than Gaussian.",
            "VaR backtest: expanding-before-day 60d rolling historical VaR 95%, next-day exceedance flagged.",
        ],
    }


# --------------------------------------------------------------------------- #
# Stress scenarios
# --------------------------------------------------------------------------- #
STRESS_BENCH_SHOCKS = (
    ("Benchmark −30%", -0.30, "hypothetical"),
    ("Benchmark −20%", -0.20, "hypothetical"),
    ("Benchmark −10%", -0.10, "hypothetical"),
    ("Benchmark +10%", 0.10, "hypothetical"),
)
HISTORICAL_WINDOWS = (
    ("GFC crash", "2008-09-15", "2009-03-09"),
    ("COVID crash", "2020-02-19", "2020-03-23"),
    ("2022 bear", "2022-01-03", "2022-10-14"),
    ("Taper tantrum", "2013-05-22", "2013-06-24"),
)


def build_stress(
    conn: sqlite3.Connection,
    settings: Settings,
    benchmark: str | None = None,
    window_days: int = 365,
    allow_network: bool = False,
) -> dict[str, Any]:
    u = _universe(conn, settings, benchmark, window_days, allow_network)
    if not u.get("available"):
        return {k: u[k] for k in u if k not in ("matrix", "log_returns")}
    from .benchmarks import get_benchmark_series

    symbols: list[str] = u["symbols"]
    betas = _asset_betas(u["matrix"], u["bench_aligned"])
    beta_by_symbol = {s: (betas[i].get("beta") if i < len(betas) else None) for i, s in enumerate(symbols)}
    port_beta = float(np.dot(u["book_weights"], [beta_by_symbol[s] or 0.0 for s in symbols])) if any(
        beta_by_symbol[s] is not None for s in symbols
    ) else None
    scenarios: list[dict[str, Any]] = []
    for label, shock, kind in STRESS_BENCH_SHOCKS:
        scenarios.append(
            {
                "scenario": label,
                "kind": kind,
                "benchmark_return": shock,
                "portfolio_return": float(port_beta * shock) if port_beta is not None else None,
                "status": "ok" if port_beta is not None else "no_beta",
            }
        )
    for label, w_start, w_end in HISTORICAL_WINDOWS:
        bench = get_benchmark_series(
            conn, settings.databank_dir, u["benchmark"], w_start, w_end, allow_network=allow_network
        )
        points = bench.get("series") or []
        if len(points) >= 2 and points[0].get("close"):
            bench_ret = float(points[-1]["close"]) / float(points[0]["close"]) - 1.0
            scenarios.append(
                {
                    "scenario": label,
                    "kind": "historical",
                    "window": f"{w_start} → {w_end}",
                    "benchmark_return": bench_ret,
                    "portfolio_return": float(port_beta * bench_ret) if port_beta is not None else None,
                    "status": "ok" if port_beta is not None else "no_beta",
                    "source": bench.get("source"),
                }
            )
        else:
            scenarios.append(
                {
                    "scenario": label,
                    "kind": "historical",
                    "window": f"{w_start} → {w_end}",
                    "benchmark_return": None,
                    "portfolio_return": None,
                    "status": "no_local_data",
                }
            )
    contrib_shock = -0.20
    contributions = []
    for i, symbol in enumerate(symbols):
        beta = beta_by_symbol.get(symbol)
        asset_shock = float(beta * contrib_shock) if beta is not None else None
        contributions.append(
            {
                "symbol": symbol,
                "weight": float(u["book_weights"][i]),
                "beta": beta,
                "asset_shock": asset_shock,
                "contribution": float(u["book_weights"][i] * asset_shock) if asset_shock is not None else None,
            }
        )
    contributions.sort(key=lambda r: r["contribution"] if r["contribution"] is not None else 0.0)
    return {
        "has_data": True,
        "available": True,
        "as_of": u["as_of"],
        "benchmark": u["benchmark"],
        "portfolio_beta": port_beta,
        "symbols": symbols,
        "excluded": u["excluded"],
        "observations": u["observations"],
        "window": u["window"],
        "scenarios": scenarios,
        "contributions_minus20": contributions,
        "asset_beta": [
            {"symbol": s, "beta": beta_by_symbol.get(s), "weight": float(u["book_weights"][i])}
            for i, s in enumerate(symbols)
        ],
        "notes": [
            "First-order repricing: asset shock = βᵢ(asset vs benchmark) × benchmark shock; portfolio shock = Σ wᵢ·shockᵢ. No convexity, liquidity or correlation-break effects.",
            "Historical rows replay the benchmark window through the same beta lens (current book, not the book held then).",
            "Waterfall contributions are for the −20% benchmark scenario, sorted worst first.",
        ],
    }


# --------------------------------------------------------------------------- #
# Covariance estimators (Ledoit-Wolf, 1-factor) and EB means — pure helpers
# --------------------------------------------------------------------------- #
def ledoit_wolf_covariance(matrix: np.ndarray) -> tuple[np.ndarray, float]:
    """Ledoit-Wolf shrinkage to scaled identity. Returns (annualised cov, intensity)."""
    x = np.asarray(matrix, dtype=float)
    n_obs, p = x.shape
    if p == 1 or n_obs < 3:
        cov = np.cov(x, rowvar=False, ddof=1) if n_obs > 1 else np.zeros((p, p))
        return np.atleast_2d(cov) * TRADING_DAYS, 0.0
    xc = x - x.mean(axis=0)
    sample = (xc.T @ xc) / n_obs
    mu = float(np.trace(sample)) / p
    diff = sample - mu * np.eye(p)
    d2 = float(np.sum(diff**2))
    if d2 <= 0:
        return sample * TRADING_DAYS, 0.0
    fro_s2 = float(np.sum(sample**2))
    quad = np.einsum("ij,jk,ik->i", xc, sample, xc)
    norms_sq = (xc**2).sum(axis=1) ** 2
    b2 = float(np.mean(norms_sq - 2.0 * quad + fro_s2)) / n_obs
    b2 = min(max(b2, 0.0), d2)
    intensity = b2 / d2
    shrunk = (1.0 - intensity) * sample + intensity * mu * np.eye(p)
    return shrunk * TRADING_DAYS, float(intensity)


def factor_implied_covariance(matrix: np.ndarray, bench: np.ndarray) -> np.ndarray:
    """One-factor (market) structured covariance, annualised."""
    x = np.asarray(matrix, dtype=float)
    b = np.asarray(bench, dtype=float)
    var_m = float(b.var(ddof=1))
    if var_m <= 0:
        return np.cov(x, rowvar=False, ddof=1) * TRADING_DAYS
    bc = b - b.mean()
    betas = (x - x.mean(axis=0)).T @ bc / (float(bc @ bc))
    resid = (x - x.mean(axis=0)) - np.outer(bc, betas)
    resid_var = resid.var(axis=0, ddof=1)
    cov = var_m * np.outer(betas, betas) + np.diag(resid_var)
    return cov * TRADING_DAYS


def eb_shrunk_means(mu_daily: np.ndarray, var_daily: np.ndarray, n_obs: int) -> np.ndarray:
    """Positive-part empirical-Bayes shrinkage of daily means to the grand mean."""
    mu = np.asarray(mu_daily, dtype=float)
    s2 = np.asarray(var_daily, dtype=float) / max(n_obs, 1)
    grand = float(mu.mean())
    tau2 = max(0.0, float(mu.var(ddof=1)) - float(s2.mean())) if len(mu) > 1 else 0.0
    w = tau2 / (tau2 + s2) if tau2 > 0 else np.zeros_like(mu)
    return grand + w * (mu - grand)


def gpd_mom(excess: np.ndarray) -> tuple[float, float]:
    """Method-of-moments GPD(shape xi, scale beta) for positive exceedances."""
    x = np.asarray(excess, dtype=float)
    x = x[np.isfinite(x) & (x > 0)]
    if len(x) < 5:
        return 0.0, float(x.mean()) if len(x) else 0.0
    m = float(x.mean())
    v = float(x.var(ddof=1))
    if v <= 0 or m <= 0:
        return 0.0, m
    xi = 0.5 * (1.0 - (m * m) / v)
    xi = float(min(max(xi, -0.45), 0.9))
    beta = m * (1.0 - xi)
    return xi, float(max(beta, 1e-12))


def pot_var_es(losses: np.ndarray, threshold_q: float, confidence: float) -> dict[str, Any]:
    """POT/GPD VaR and ES (positive losses) at a confidence level."""
    x = np.asarray(losses, dtype=float)
    u = float(np.quantile(x, threshold_q))
    exc = x[x > u] - u
    xi, beta = gpd_mom(exc)
    n = len(x)
    nu = len(exc)
    if nu == 0:
        return {"var": None, "es": None, "xi": xi, "beta": beta, "threshold": u, "n_exceed": 0}
    tail_p = 1.0 - confidence
    if abs(xi) < 1e-8:
        var = u + beta * math.log(nu / (n * tail_p)) if nu > n * tail_p else u
        es = var + beta
    else:
        var = u + (beta / xi) * (((n * tail_p) / nu) ** (-xi) - 1.0) if nu > n * tail_p else u
        es = (var + beta - xi * u) / (1.0 - xi) if xi < 1.0 else var
    return {
        "var": float(var),
        "es": float(es),
        "xi": float(xi),
        "beta": float(beta),
        "threshold": u,
        "n_exceed": int(nu),
    }


def hill_tail_index(losses: np.ndarray, frac: float = 0.05) -> float | None:
    """Hill estimator of the extreme-value index on the upper tail of losses."""
    x = np.sort(np.asarray(losses, dtype=float)[np.isfinite(losses)])
    x = x[x > 0]
    if len(x) < 20:
        return None
    k = max(5, int(round(frac * len(x))))
    k = min(k, len(x) - 1)
    thresh = x[-k - 1]
    if thresh <= 0:
        return None
    return float(np.mean(np.log(x[-k:] / thresh)))


# --------------------------------------------------------------------------- #
# Two-state Gaussian HMM (EM + forward filter) — pure helpers
# --------------------------------------------------------------------------- #
def _hmm_forward(x, means, variances, trans, pi):
    """Scaled forward pass; returns filtered probs (n,2) and loglik."""
    n = len(x)
    emis = np.exp(
        -0.5 * np.log(2 * np.pi * variances)[None, :]
        - 0.5 * ((x[:, None] - means[None, :]) ** 2) / variances[None, :]
    )
    alpha = np.empty((n, 2))
    scale = np.empty(n)
    a = pi * emis[0]
    scale[0] = a.sum() or 1e-300
    alpha[0] = a / scale[0]
    for t in range(1, n):
        a = (alpha[t - 1] @ trans) * emis[t]
        scale[t] = a.sum() or 1e-300
        alpha[t] = a / scale[t]
    loglik = float(np.sum(np.log(scale)))
    return alpha, loglik, emis


def _hmm_backward(x, emis, trans):
    n = len(x)
    beta = np.empty((n, 2))
    beta[-1] = 1.0
    for t in range(n - 2, -1, -1):
        b = trans @ (emis[t + 1] * beta[t + 1])
        s = b.sum() or 1e-300
        beta[t] = b / s
    return beta


def hmm_filter_pass(x, means, variances, trans, pi):
    """Causal filtered state probabilities for fixed parameters (prefix-invariant)."""
    alpha, _, _ = _hmm_forward(np.asarray(x, dtype=float), means, variances, trans, pi)
    return alpha


def fit_hmm_2state(x: np.ndarray, iterations: int = 120) -> dict[str, Any]:
    """EM fit of a 2-state univariate Gaussian HMM; states sorted by volatility."""
    x = np.asarray(x, dtype=float)
    if len(x) < MIN_MATRIX_OBS or float(x.var()) <= 0:
        return {"available": False, "reason": f"needs {MIN_MATRIX_OBS}+ observations", "states": [], "posterior_high": [], "transition": []}
    spread = float(x.var())
    means = np.quantile(x, [0.25, 0.75]).astype(float)
    variances = np.array([spread / 2.0, spread * 2.0])
    trans = np.array([[0.9, 0.1], [0.1, 0.9]])
    pi = np.array([0.5, 0.5])
    for _ in range(iterations):
        alpha, _, emis = _hmm_forward(x, means, variances, trans, pi)
        beta = _hmm_backward(x, emis, trans)
        gamma = alpha * beta
        gamma /= gamma.sum(axis=1, keepdims=True)
        # xi_t(i,j) ∝ alpha_t(i) T_ij emis_{t+1}(j) beta_{t+1}(j)
        xi = (
            alpha[:-1, :, None]
            * trans[None, :, :]
            * (emis[1:] * beta[1:])[:, None, :]
        )
        xi /= np.maximum(xi.sum(axis=(1, 2), keepdims=True), 1e-300)
        counts = gamma.sum(axis=0) + 1e-12
        pi = gamma[0]
        means = (gamma * x[:, None]).sum(axis=0) / counts
        variances = np.clip((gamma * (x[:, None] - means[None, :]) ** 2).sum(axis=0) / counts, 1e-12, None)
        trans = xi.sum(axis=0) + 1e-9
        trans /= trans.sum(axis=1, keepdims=True)
    order = np.argsort(variances)
    means_s = means[order]
    vars_s = variances[order]
    trans_s = trans[order][:, order]
    weights = gamma.mean(axis=0)[order]
    filtered = hmm_filter_pass(x, means, variances, trans, pi)[:, order]
    posterior_high = filtered[:, 1]
    states = [
        {
            "regime": "low_vol" if i == 0 else "high_vol",
            "mean_daily": float(means_s[i]),
            "vol_annual": float(math.sqrt(vars_s[i] * TRADING_DAYS)),
            "weight": float(weights[i]),
        }
        for i in range(2)
    ]
    current_idx = int(np.argmax(filtered[-1]))
    return {
        "available": True,
        "states": states,
        "transition": [[float(trans_s[i, j]) for j in range(2)] for i in range(2)],
        "current_regime": "low_vol" if current_idx == 0 else "high_vol",
        "current_probability": float(filtered[-1, current_idx]),
        "posterior_high": [float(v) for v in posterior_high],
        "reason": None,
    }


def rolling_mahalanobis(matrix: np.ndarray, window: int = 60) -> list[Any]:
    """Daily multivariate Mahalanobis distance vs the trailing window."""
    x = np.asarray(matrix, dtype=float)
    n = len(x)
    out: list[Any] = [None] * n
    if n <= window or x.shape[1] < 1:
        return out
    for t in range(window, n):
        seg = x[t - window : t]
        mu = seg.mean(axis=0)
        cov = np.cov(seg, rowvar=False, ddof=1)
        cov = np.atleast_2d(cov)
        cov += np.eye(cov.shape[0]) * (float(np.trace(cov)) / cov.shape[0] * 0.02 + 1e-12)
        d = x[t] - mu
        try:
            sol = np.linalg.solve(cov, d)
        except np.linalg.LinAlgError:
            continue
        val = float(d @ sol)
        out[t] = math.sqrt(max(val, 0.0))
    return out


def adjusted_rand(labels_a: list[int], labels_b: list[int]) -> float:
    """Adjusted Rand index between two cluster labelings."""
    n = len(labels_a)
    if n < 2:
        return 1.0
    from collections import Counter

    pairs: dict[tuple[int, int], int] = Counter(zip(labels_a, labels_b))
    sum_ij = sum(c * (c - 1) // 2 for c in pairs.values())
    a_counts = Counter(labels_a)
    b_counts = Counter(labels_b)
    sum_a = sum(c * (c - 1) // 2 for c in a_counts.values())
    sum_b = sum(c * (c - 1) // 2 for c in b_counts.values())
    total = n * (n - 1) // 2
    if total == 0:
        return 1.0
    expected = sum_a * sum_b / total
    maximum = 0.5 * (sum_a + sum_b)
    if maximum - expected == 0:
        return 1.0
    return float((sum_ij - expected) / (maximum - expected))


def best_subset_minvar(cov: np.ndarray, symbols: list[str], k: int, max_weight: float) -> dict[str, Any] | None:
    """Exhaustive k-subset minimum-variance (analytic pre-rank, gradient refine)."""
    from itertools import combinations

    n = len(symbols)
    if k < 1 or k > n:
        return None

    def subset_vol(idx, weights_sub):
        sub = cov[np.ix_(idx, idx)]
        return float(math.sqrt(max(float(weights_sub @ sub @ weights_sub), 0.0)))

    scored: list[tuple[float, tuple[int, ...]]] = []
    for idx in combinations(range(n), k):
        sub = cov[np.ix_(idx, idx)]
        try:
            raw = np.linalg.solve(sub, np.ones(k))
        except np.linalg.LinAlgError:
            continue
        if raw.sum() <= 0:
            continue
        w = raw / raw.sum()
        w = np.clip(w, 0.0, max_weight)
        if w.sum() <= 0:
            continue
        w = w / w.sum()
        scored.append((subset_vol(list(idx), w), idx))
    if not scored:
        return None
    scored.sort(key=lambda t: t[0])
    best = None
    for _, idx in scored[:5]:
        sub = cov[np.ix_(idx, idx)]
        w_sub = min_variance_weights(sub, max_weight)
        vol = subset_vol(list(idx), w_sub)
        if best is None or vol < best[0]:
            best = (vol, idx, w_sub)
    vol, idx, w_sub = best
    full = np.zeros(n)
    for pos, i in enumerate(idx):
        full[i] = float(w_sub[pos])
    return {
        "k": k,
        "symbols": [symbols[i] for i in idx],
        "volatility_annual": float(vol),
        "weights": {symbols[i]: float(full[i]) for i in idx},
    }


# --------------------------------------------------------------------------- #
# Covariance lab
# --------------------------------------------------------------------------- #
def build_covariance(
    conn: sqlite3.Connection,
    settings: Settings,
    benchmark: str | None = None,
    window_days: int = 365,
    allow_network: bool = False,
) -> dict[str, Any]:
    u = _universe(conn, settings, benchmark, window_days, allow_network)
    if not u.get("available"):
        return {k: u[k] for k in u if k not in ("matrix", "log_returns")}
    matrix = u["matrix"]
    symbols: list[str] = u["symbols"]
    bench = u["bench_aligned"]
    lw_cov, lw_intensity = ledoit_wolf_covariance(matrix)
    estimators: dict[str, np.ndarray] = {
        "sample": u["cov_sample"],
        "oas": u["cov_ann"],
        "ledoit_wolf": lw_cov,
    }
    if bench is not None and len(bench) == len(matrix):
        estimators["factor_1f"] = factor_implied_covariance(matrix, bench)

    def condition(cov: np.ndarray) -> float | None:
        eig = np.linalg.eigvalsh((cov + cov.T) / 2.0)
        lo = float(eig.min())
        return float(eig.max() / lo) if lo > 0 else None

    vol_rows = []
    for i, symbol in enumerate(symbols):
        row: dict[str, Any] = {"symbol": symbol}
        for name, cov in estimators.items():
            row[name] = float(math.sqrt(max(float(cov[i, i]), 0.0)))
        vol_rows.append(row)
    corr = np.corrcoef(matrix, rowvar=False) if matrix.shape[1] > 1 else np.array([[1.0]])
    eig_corr = sorted((float(v) for v in np.linalg.eigvalsh(corr)), reverse=True)

    # Expanding-window OOS evaluation, monthly steps.
    w_book = u["book_weights"]
    start_idx = min(252, max(126, len(matrix) // 3))
    oos_rows: list[dict[str, Any]] = []
    idx = start_idx
    dates: list[str] = u["dates"]
    while idx + 21 <= len(matrix):
        train = matrix[:idx]
        nxt = matrix[idx : idx + 21]
        realized_cov_d = np.cov(nxt, rowvar=False, ddof=1)
        realized_cov_d = np.atleast_2d(realized_cov_d)
        realized_vol = float((nxt @ w_book).std(ddof=1) * math.sqrt(TRADING_DAYS))
        fcsts: dict[str, np.ndarray] = {
            "sample": np.atleast_2d(np.cov(train, rowvar=False, ddof=1)) * TRADING_DAYS,
            "oas": oas_shrinkage(train)[0],
            "ledoit_wolf": ledoit_wolf_covariance(train)[0],
        }
        if bench is not None and len(bench) == len(matrix):
            fcsts["factor_1f"] = factor_implied_covariance(train, bench[:idx])
        for name, cov_ann in fcsts.items():
            f_vol = portfolio_volatility(w_book, cov_ann)
            frob = float(np.linalg.norm(cov_ann / TRADING_DAYS - realized_cov_d)) * 1000.0
            oos_rows.append(
                {
                    "date": dates[min(idx + 20, len(dates) - 1)],
                    "estimator": name,
                    "forecast_vol": float(f_vol),
                    "realized_vol": realized_vol,
                    "frobenius": frob,
                }
            )
        idx += 21

    full_minvar_vol = portfolio_volatility(_schemes(u, 0.35)["min_variance"], u["cov_ann"])
    cardinality = []
    for k in (3, 4, 5):
        if k < len(symbols):
            best = best_subset_minvar(u["cov_ann"], symbols, k, 0.35)
            if best:
                cardinality.append({**best, "vol_saving_vs_full": float(full_minvar_vol - best["volatility_annual"])})

    mu_daily = matrix.mean(axis=0)
    var_daily = matrix.var(axis=0, ddof=1)
    eb_ann = eb_shrunk_means(mu_daily, var_daily, len(matrix)) * TRADING_DAYS
    mean_rows = [
        {
            "symbol": symbols[i],
            "historical_ann": float(u["mu_ann"][i]),
            "eb_shrunk_ann": float(eb_ann[i]),
            "grand_mean_ann": float(u["mu_ann"].mean()),
        }
        for i in range(len(symbols))
    ]

    return {
        "has_data": True,
        "available": True,
        "as_of": u["as_of"],
        "benchmark": u["benchmark"],
        "symbols": symbols,
        "excluded": u["excluded"],
        "observations": u["observations"],
        "window": u["window"],
        "estimators": {
            name: {
                "condition_number": condition(cov),
                "ledoit_wolf_intensity": float(lw_intensity) if name == "ledoit_wolf" else None,
                "oas_shrinkage": float(u["shrinkage"]) if name == "oas" else None,
            }
            for name, cov in estimators.items()
        },
        "vol_by_estimator": vol_rows,
        "corr_eigenvalues": eig_corr,
        "oos": oos_rows,
        "cardinality": cardinality,
        "full_minvar_vol": float(full_minvar_vol),
        "mean_estimates": mean_rows,
        "notes": [
            "Estimators: sample, OAS and Ledoit-Wolf shrinkage, plus a one-factor (benchmark) structured covariance. Condition numbers >100 warn of near-singular estimation.",
            "OOS block: expanding-window fits refit monthly; forecast book vol vs realised next-month vol, and Frobenius distance to the realised covariance.",
            "Cardinality: exhaustive best-subset minimum-variance at each k (analytic pre-rank, gradient-refined), capped at 35%.",
            "Expected returns: historical annualised means vs positive-part empirical-Bayes shrinkage toward the grand mean (τ² from cross-sectional dispersion net of sampling noise).",
        ],
    }


# --------------------------------------------------------------------------- #
# EVT tail lab
# --------------------------------------------------------------------------- #
def build_tail(
    conn: sqlite3.Connection,
    settings: Settings,
    benchmark: str | None = None,
    window_days: int = 365,
    allow_network: bool = False,
) -> dict[str, Any]:
    u = _universe(conn, settings, benchmark, window_days, allow_network)
    if not u.get("available"):
        return {k: u[k] for k in u if k not in ("matrix", "log_returns")}
    port = u["port_returns"]
    losses = -port
    matrix = u["matrix"]
    symbols: list[str] = u["symbols"]

    threshold_rows = []
    for q in (0.90, 0.92, 0.94, 0.95, 0.96, 0.97, 0.98, 0.99):
        u_q = float(np.quantile(losses, q))
        exc = losses[losses > u_q] - u_q
        xi, beta = gpd_mom(exc)
        p99 = pot_var_es(losses, q, 0.99)
        p95 = pot_var_es(losses, q, 0.95)
        threshold_rows.append(
            {
                "q": q,
                "threshold": u_q,
                "n_exceed": int(len(exc)),
                "mean_excess": float(exc.mean()) if len(exc) else None,
                "xi": float(xi),
                "beta": float(beta),
                "var99_pot": p99["var"],
                "es99_pot": p99["es"],
                "var95_pot": p95["var"],
            }
        )
    selected_q = 0.90
    for row in sorted(threshold_rows, key=lambda r: -r["q"]):
        if row["n_exceed"] >= 30:
            selected_q = row["q"]
            break
    rows_cmp = []
    for conf in (0.95, 0.99):
        pot = pot_var_es(losses, selected_q, conf)
        h_var, h_es = historical_var_es(list(port), conf)
        n_var, n_es = normal_var_es(list(port), conf)
        rows_cmp.append(
            {
                "confidence": conf,
                "pot_var": pot["var"],
                "pot_es": pot["es"],
                "historical_var": float(h_var) if h_var is not None else None,
                "historical_es": float(h_es) if h_es is not None else None,
                "normal_var": float(n_var) if n_var is not None else None,
                "normal_es": float(n_es) if n_es is not None else None,
            }
        )

    # Lower-tail dependence: empirical vs Gaussian-copula benchmark (numeric integration).
    import statistics as _stats

    nd = _stats.NormalDist()

    def gaussian_lambda(rho: float, q: float) -> float:
        zq = nd.inv_cdf(q)
        if abs(rho) >= 0.999:
            return 1.0
        sd = math.sqrt(max(1.0 - rho * rho, 1e-9))
        xs = np.linspace(-6.0, zq, 240)
        pdf = np.exp(-0.5 * xs**2) / math.sqrt(2 * math.pi)
        cond = np.array([nd.cdf((zq - rho * x) / sd) for x in xs])
        num = float(np.trapezoid(pdf * cond, xs)) if hasattr(np, "trapezoid") else float(np.trapz(pdf * cond, xs))
        return num / max(q, 1e-12)

    tail_dep = []
    corr = np.corrcoef(matrix, rowvar=False) if matrix.shape[1] > 1 else np.array([[1.0]])
    for q in (0.05, 0.10):
        thr = np.quantile(matrix, q, axis=0)
        in_tail = matrix <= thr[None, :]
        emp_vals: list[float] = []
        gau_vals: list[float] = []
        pairs = 0
        for i in range(len(symbols)):
            for j in range(i + 1, len(symbols)):
                denom = int(in_tail[:, i].sum())
                if denom < 3:
                    continue
                emp_vals.append(float(np.mean(in_tail[in_tail[:, i], j])))
                rho = float(corr[i, j]) if np.isfinite(corr[i, j]) else 0.0
                gau_vals.append(gaussian_lambda(min(max(rho, -0.99), 0.99), q))
                pairs += 1
        tail_dep.append(
            {
                "q": q,
                "pairs": pairs,
                "empirical_lambda": float(np.mean(emp_vals)) if emp_vals else None,
                "gaussian_lambda": float(np.mean(gau_vals)) if gau_vals else None,
                "max_empirical_pair": float(np.max(emp_vals)) if emp_vals else None,
            }
        )

    return {
        "has_data": True,
        "available": True,
        "as_of": u["as_of"],
        "benchmark": u["benchmark"],
        "symbols": symbols,
        "excluded": u["excluded"],
        "observations": u["observations"],
        "window": u["window"],
        "selected_q": selected_q,
        "thresholds": threshold_rows,
        "comparison": rows_cmp,
        "hill_index": hill_tail_index(losses),
        "tail_dependence": tail_dep,
        "notes": [
            f"POT/GPD tail fit on daily losses (method of moments, threshold q={selected_q:.0%}: {next((r['n_exceed'] for r in threshold_rows if r['q'] == selected_q), 'n/a')} exceedances). POT extrapolates beyond the sample worst loss; treat xi≥0.5..1 as heavy-tail warnings.",
            "Threshold-stability table mirrors the risk-lab EVT exhibits: xi and beta should be roughly constant and VaR99/ES99 stable across thresholds for a credible fit.",
            "Lower-tail dependence: empirical co-exceedance rate at the q-quantile vs the Gaussian-copula benchmark at the same correlations. Empirical ≫ Gaussian in stress regimes means joint crashes are under-priced by covariance models.",
        ],
    }


# --------------------------------------------------------------------------- #
# Walk-forward backtest (causal, monthly rebalance, cost grid)
# --------------------------------------------------------------------------- #
def _wf_stats(net: np.ndarray, rf_daily: np.ndarray | float) -> dict[str, float]:
    net = np.asarray(net, dtype=float)
    n = len(net)
    if n < 10:
        return {"cagr": 0.0, "vol": 0.0, "sharpe": 0.0, "max_dd": 0.0}
    rf_arr = np.asarray(rf_daily, dtype=float)
    if rf_arr.ndim == 0:
        rf_arr = np.full(n, float(rf_arr))
    if len(rf_arr) != n:
        raise ValueError("rf_daily must be scalar or aligned with net returns")
    wealth = np.cumprod(1.0 + net)
    cagr = float(wealth[-1] ** (TRADING_DAYS / n) - 1.0) if wealth[-1] > 0 else -1.0
    vol = float(net.std(ddof=1) * math.sqrt(TRADING_DAYS))
    excess = net - rf_arr
    excess_vol = float(excess.std(ddof=1))
    sharpe = float(excess.mean() / excess_vol * math.sqrt(TRADING_DAYS)) if excess_vol > 0 else 0.0
    peak = np.maximum.accumulate(wealth)
    max_dd = float((wealth / peak - 1.0).min())
    return {"cagr": cagr, "vol": vol, "sharpe": sharpe, "max_dd": max_dd}


def _two_sided_bootstrap_p(boots: np.ndarray) -> float:
    boots = np.asarray(boots, dtype=float)
    if len(boots) == 0:
        return float("nan")
    n = len(boots)
    lower = (1.0 + float(np.sum(boots <= 0))) / (n + 1.0)
    upper = (1.0 + float(np.sum(boots >= 0))) / (n + 1.0)
    return float(min(1.0, 2.0 * min(lower, upper)))


def _holm_adjust(pvalues: list[float]) -> list[float]:
    m = len(pvalues)
    if m == 0:
        return []
    order = sorted(range(m), key=lambda i: pvalues[i])
    adjusted = [1.0] * m
    running = 0.0
    for rank, idx in enumerate(order, start=1):
        val = min(1.0, float(pvalues[idx]) * (m - rank + 1))
        running = max(running, val)
        adjusted[idx] = running
    return adjusted


def build_walkforward(
    conn: sqlite3.Connection,
    settings: Settings,
    benchmark: str | None = None,
    window_days: int = 1095,
    train_days: int = 252,
    step: int = 21,
    max_weight: float = 0.35,
    allow_network: bool = False,
    universe: list[str] | None = None,
) -> dict[str, Any]:
    u = _universe(
        conn, settings, benchmark, window_days, allow_network, universe=universe
    )
    if not u.get("available"):
        return {k: u[k] for k in u if k not in ("matrix", "log_returns")}
    matrix = u["matrix"]
    symbols: list[str] = u["symbols"]
    dates: list[str] = u["dates"]
    rf_series = np.asarray(u["rf_series"], dtype=float)
    rf_daily_series = np.asarray(u["rf_daily_series"], dtype=float)
    train_eff = train_days
    if len(matrix) < train_days + 2 * step:
        # Live cache/DATABANK coverage is often ~1y: shorten the estimation
        # window (still strictly trailing) rather than refusing to run.
        train_eff = max(84, len(matrix) // 3)
    if len(matrix) < train_eff + 2 * step:
        return {
            "has_data": True,
            "available": False,
            "reason": f"Walk-forward needs >{train_eff + 2 * step} common dates (train {train_eff}d + OOS), have {len(matrix)} over {u['window']}. Widen the window or backfill prices.",
            "as_of": u["as_of"],
            "symbols": symbols,
            "excluded": u["excluded"],
            "observations": u["observations"],
            "window": u["window"],
            "universe_basis": u["universe_basis"],
        }
    train_days = train_eff
    scheme_keys = ["equal_weight", "min_variance", "risk_parity", "hrp", "max_sharpe", "vol_target"]
    gross: dict[str, list[float]] = {k: [] for k in scheme_keys}
    reb_turnover: dict[str, list[tuple[int, float]]] = {k: [] for k in scheme_keys}
    n_assets = len(symbols)
    prev_w: dict[str, np.ndarray] = {k: np.zeros(n_assets, dtype=float) for k in scheme_keys}
    prev_cash: dict[str, float] = {k: 1.0 for k in scheme_keys}
    first_oos: int | None = None
    t = train_days
    while t < len(matrix):
        if first_oos is None:
            first_oos = t
        train = matrix[t - train_days : t]
        cov_ann, _ = oas_shrinkage(train)
        mu_ann = train.mean(axis=0) * TRADING_DAYS
        n = len(symbols)
        rf_t = float(rf_series[t])
        fits: dict[str, np.ndarray] = {
            "equal_weight": equal_weights(n),
            "min_variance": min_variance_weights(cov_ann, max_weight, iterations=700),
            "risk_parity": risk_parity_weights(cov_ann, iterations=350, tolerance=1e-10),
            "hrp": hrp_weights(cov_ann),
            "max_sharpe": max_sharpe_weights_grad(
                mu_ann, cov_ann, rf_t, max_weight, prev_w["max_sharpe"]
            ),
        }
        mv = fits["min_variance"]
        mv_vol = portfolio_volatility(mv, cov_ann)
        scale = min(1.0, 0.15 / mv_vol) if mv_vol > 0 else 1.0
        fits["vol_target"] = mv * scale
        end = min(t + step, len(matrix))
        for key in scheme_keys:
            w = fits[key]
            cash_new = max(0.0, 1.0 - float(w.sum()))
            to = 0.5 * (
                float(np.abs(w - prev_w[key]).sum()) + abs(cash_new - prev_cash[key])
            )
            reb_turnover[key].append((len(gross[key]), float(to)))
            w_cur = w.copy()
            cash_cur = cash_new
            for j in range(t, end):
                r_vec = matrix[j]
                rf_d = float(rf_daily_series[j])
                # Buy-and-hold within the block: weights drift with prices and
                # cash earns the historical risk-free rate.
                pre = float(w_cur @ r_vec + cash_cur * rf_d)
                gross[key].append(pre)
                growth = 1.0 + pre
                if growth > 0:
                    w_cur = w_cur * (1.0 + r_vec) / growth
                    cash_cur = cash_cur * (1.0 + rf_d) / growth
            prev_w[key] = w_cur
            prev_cash[key] = cash_cur
        t = end
    oos_dates = dates[first_oos:] if first_oos is not None else []

    def net_series(key: str, cost_bps: float) -> np.ndarray:
        arr = np.array(gross[key], dtype=float)
        if cost_bps > 0:
            for pos, to in reb_turnover[key]:
                if pos < len(arr):
                    arr[pos] -= (cost_bps / 10000.0) * to
        return arr

    headline_cost = 10.0
    navs: dict[str, list[float]] = {}
    stats_rows = []
    for key in scheme_keys:
        net = net_series(key, headline_cost)
        wealth = np.cumprod(1.0 + net)
        navs[key] = [1.0] + [float(v) for v in wealth]
        st = _wf_stats(net, rf_daily_series[first_oos:])
        avg_to = float(np.mean([to for _, to in reb_turnover[key]])) if reb_turnover[key] else 0.0
        stats_rows.append(
            {
                "key": key,
                "label": key.replace("_", " ").title(),
                "cagr": st["cagr"],
                "vol": st["vol"],
                "sharpe": st["sharpe"],
                "max_dd": st["max_dd"],
                "avg_turnover_per_rebalance": avg_to,
                "annual_turnover": avg_to * (TRADING_DAYS / step),
            }
        )
    cost_grid = []
    for bps in (0.0, 10.0, 25.0, 50.0, 100.0):
        for key in scheme_keys:
            st = _wf_stats(net_series(key, bps), rf_daily_series[first_oos:])
            cost_grid.append(
                {"scheme": key, "cost_bps": bps, "cagr": st["cagr"], "sharpe": st["sharpe"]}
            )

    # Paired block-bootstrap significance vs equal weight (net of 10bps costs):
    # two-sided empirical p-values, Holm-adjusted across the comparisons.
    rng = np.random.default_rng(SEED)
    significance = []
    ew_net = net_series("equal_weight", headline_cost)
    for key in ("min_variance", "max_sharpe", "risk_parity"):
        diff = net_series(key, headline_cost) - ew_net
        if len(diff) < 30:
            continue
        block = 10
        n_blocks = int(math.ceil(len(diff) / block))
        offsets = np.arange(block)
        starts = rng.integers(0, len(diff), size=(2000, n_blocks))
        idx = ((starts[:, :, None] + offsets[None, None, :]) % len(diff)).reshape(2000, -1)[:, : len(diff)]
        boots = diff[idx].mean(axis=1)
        significance.append(
            {
                "scheme": key,
                "mean_daily_diff": float(diff.mean()),
                "ann_diff": float(diff.mean() * TRADING_DAYS),
                "p_value": _two_sided_bootstrap_p(boots),
                "p_holm": None,
            }
        )
    holm = _holm_adjust([row["p_value"] for row in significance])
    for row, p_adj in zip(significance, holm):
        row["p_holm"] = p_adj

    turnover_points = {
        key: [
            {"date": oos_dates[pos], "turnover": to}
            for pos, to in reb_turnover[key]
            if pos < len(oos_dates)
        ]
        for key in scheme_keys
    }
    universe_note = (
        f"Universe: {u['universe_basis']}"
        + (
            " (current book holdings held constant over history — selection bias; pass an explicit universe for a cleaner test)."
            if u["universe_basis"] == "current_book"
            else "."
        )
    )
    return {
        "has_data": True,
        "available": True,
        "as_of": u["as_of"],
        "benchmark": u["benchmark"],
        "risk_free": u["rf"],
        "rf_source": u["rf_source"],
        "universe_basis": u["universe_basis"],
        "symbols": symbols,
        "excluded": u["excluded"],
        "observations": u["observations"],
        "window": u["window"],
        "train_days": train_days,
        "step_days": step,
        "oos_window": {"start": oos_dates[0] if oos_dates else None, "end": oos_dates[-1] if oos_dates else None, "days": len(oos_dates)},
        "dates": oos_dates,
        "navs": navs,
        "stats": stats_rows,
        "cost_grid": cost_grid,
        "significance": significance,
        "turnover": turnover_points,
        "notes": [
            f"Causal walk-forward: {train_days}d trailing estimation, monthly rebalance, long-only capped schemes refit at each step (first OOS day {oos_dates[0] if oos_dates else 'n/a'}). Weights drift between rebalances; headline NAVs are net of 10bps one-way cost on entry and rebalance turnover. {universe_note}",
            "Risk-free path uses historical ^IRX (with ^TNX/3% fallbacks), aligned to each date. Vol-target holds min-variance scaled to a 15% predicted-vol target and earns the same risk-free rate on cash. Cost grid replays the same weight paths at 0–100bps; significance uses two-sided paired circular-block bootstrap p-values (block 10, 2,000 reps) Holm-adjusted across the three comparisons vs equal weight.",
            "Estimation-window means drive max-Sharpe; in-sample optimism survives causal fitting — compare OOS Sharpe/maxDD, not the training fit. Sharpe is arithmetic mean daily excess / std daily excess × √252.",
        ],
    }
