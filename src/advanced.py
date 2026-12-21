"""Reusable Phase 6 advanced-research helpers.

Covers causal HMM filtering/model selection, regime covariance evaluation,
GARCH-family volatility paths, DCC-GARCH, PyTorch autoencoders, anomaly
detectors, clustering, and the computed out-of-sample scorecard.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable
import warnings

import numpy as np
import pandas as pd
from scipy import integrate, optimize, stats
from scipy.special import logsumexp
from scipy.cluster.hierarchy import linkage, fcluster
from scipy.spatial.distance import squareform
from sklearn.cluster import SpectralClustering
from sklearn.covariance import LedoitWolf
from sklearn.decomposition import PCA
from sklearn.ensemble import IsolationForest
from sklearn.metrics import adjusted_rand_score, silhouette_score
from sklearn.mixture import GaussianMixture
from sklearn.preprocessing import StandardScaler

try:
    from hmmlearn.hmm import GaussianHMM
except Exception:  # pragma: no cover
    GaussianHMM = None

try:
    from arch import arch_model
except Exception:  # pragma: no cover
    arch_model = None


TRADING_DAYS = 252


# ---------------------------------------------------------------------------
# HMM: causal filtered probabilities, selection, stability
# ---------------------------------------------------------------------------
def _log_gaussian_emissions(X: np.ndarray, means: np.ndarray, covars: np.ndarray) -> np.ndarray:
    T, p = X.shape
    K = means.shape[0]
    out = np.empty((T, K), dtype=float)
    for k in range(K):
        cov = np.asarray(covars[k], dtype=float).reshape(p, p)
        cov = 0.5 * (cov + cov.T) + np.eye(p) * 1e-10
        sign, logdet = np.linalg.slogdet(cov)
        if sign <= 0:
            cov = cov + np.eye(p) * 1e-6
            sign, logdet = np.linalg.slogdet(cov)
        inv = np.linalg.pinv(cov)
        diff = X - means[k]
        quad = np.einsum("ti,ij,tj->t", diff, inv, diff)
        out[:, k] = -0.5 * (p * np.log(2.0 * np.pi) + logdet + quad)
    return out


def hmm_filtered_probabilities(model: Any, X: np.ndarray) -> np.ndarray:
    """Causal forward filter: P(z_t = k | x_{1:t}) with no backward pass."""
    X = np.asarray(X, dtype=float)
    start = np.asarray(model.startprob_, dtype=float).copy()
    trans = np.asarray(model.transmat_, dtype=float).copy()
    means = np.asarray(model.means_, dtype=float)
    covars = np.asarray(model.covars_, dtype=float)
    start = np.clip(start, 1e-300, None)
    start = start / start.sum()
    trans = np.clip(trans, 1e-300, None)
    trans = trans / trans.sum(axis=1, keepdims=True)
    log_start = np.log(start)
    log_trans = np.log(trans)
    log_b = _log_gaussian_emissions(X, means, covars)
    T = len(X)
    K = len(start)
    log_alpha = np.empty((T, K), dtype=float)
    log_alpha[0] = log_start + log_b[0]
    log_alpha[0] -= logsumexp(log_alpha[0])
    for t in range(1, T):
        # alpha_t(j) = b_t(j) * sum_i alpha_{t-1}(i) P(i->j)
        step = logsumexp(log_alpha[t - 1][:, None] + log_trans, axis=0)
        log_alpha[t] = log_b[t] + step
        log_alpha[t] -= logsumexp(log_alpha[t])
    return np.exp(log_alpha)


def hmm_bic(model: Any, X: np.ndarray) -> float:
    """BIC for a full-covariance Gaussian HMM."""
    X = np.asarray(X, dtype=float)
    T, p = X.shape
    K = int(model.n_components)
    ll = float(model.score(X))
    n_params = (K - 1) + K * (K - 1) + K * p + K * p * (p + 1) / 2.0
    return -2.0 * ll + n_params * np.log(max(T, 1))


def hmm_heldout_loglik(model: Any, X_holdout: np.ndarray) -> dict[str, float]:
    X = np.asarray(X_holdout, dtype=float)
    total = float(model.score(X))
    return {"total_loglik": total, "per_obs_loglik": total / max(len(X), 1)}


def fit_hmm(
    X_train: np.ndarray,
    n_states: int = 2,
    seed: int = 42,
    n_iter: int = 200,
) -> Any:
    if GaussianHMM is None:
        raise ImportError("hmmlearn is required for HMM experiments")
    model = GaussianHMM(
        n_components=int(n_states),
        covariance_type="full",
        n_iter=int(n_iter),
        tol=1e-3,
        random_state=int(seed),
        min_covar=1e-4,
    )
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        model.fit(np.asarray(X_train, dtype=float))
    return model


def select_hmm_state_count(
    X_train: np.ndarray,
    X_val: np.ndarray,
    X_test: np.ndarray,
    state_grid: Iterable[int] = (2, 3, 4),
    seed: int = 42,
) -> tuple[pd.DataFrame, int]:
    """Compare state counts by BIC and held-out (validation) log-likelihood."""
    rows = []
    models: dict[int, Any] = {}
    for k in state_grid:
        model = fit_hmm(X_train, n_states=int(k), seed=seed)
        models[int(k)] = model
        val = hmm_heldout_loglik(model, X_val)
        test = hmm_heldout_loglik(model, X_test)
        rows.append(
            {
                "n_states": int(k),
                "bic": hmm_bic(model, X_train),
                "val_loglik": val["total_loglik"],
                "val_loglik_per_obs": val["per_obs_loglik"],
                "test_loglik": test["total_loglik"],
                "test_loglik_per_obs": test["per_obs_loglik"],
                "converged": bool(getattr(model, "monitor_.converged", True)),
                "n_iter": int(getattr(model, "monitor_.iter", -1)),
            }
        )
    table = pd.DataFrame(rows).set_index("n_states")
    best_k = int(table.sort_values(["val_loglik", "bic"], ascending=[False, True]).index[0])
    return table, best_k


def hmm_seed_stability(
    X_train: np.ndarray,
    X_test: np.ndarray,
    n_states: int,
    seeds: Iterable[int] = range(20),
) -> tuple[pd.DataFrame, list[Any], np.ndarray]:
    """Fit many seeds and quantify label stability with permutation-safe ARI."""
    seeds = [int(seed) for seed in seeds]
    models: list[Any] = []
    train_paths = []
    test_paths = []
    rows = []
    for seed in seeds:
        model = fit_hmm(X_train, n_states=int(n_states), seed=int(seed))
        fit_prob_train = hmm_filtered_probabilities(model, X_train)
        fit_prob_test = hmm_filtered_probabilities(model, X_test)
        train_states = fit_prob_train.argmax(axis=1)
        test_states = fit_prob_test.argmax(axis=1)
        models.append(model)
        train_paths.append(train_states)
        test_paths.append(test_states)
        rows.append(
            {
                "seed": int(seed),
                "train_loglik": float(model.score(X_train)),
                "bic": hmm_bic(model, X_train),
                "test_loglik": float(model.score(X_test)),
                "converged": bool(getattr(model, "monitor_.converged", True)),
                "train_state_counts": str(np.bincount(train_states, minlength=n_states).tolist()),
                "test_state_counts": str(np.bincount(test_states, minlength=n_states).tolist()),
            }
        )
    ari_matrix = np.ones((len(seeds), len(seeds)), dtype=float)
    for i in range(len(seeds)):
        for j in range(i + 1, len(seeds)):
            ari = adjusted_rand_score(train_paths[i], train_paths[j])
            ari_matrix[i, j] = ari_matrix[j, i] = ari
    # Full test-path ARI for each seed pair (still permutation-safe).
    test_ari = []
    for i in range(len(seeds)):
        for j in range(i + 1, len(seeds)):
            test_ari.append(adjusted_rand_score(test_paths[i], test_paths[j]))
    summary = pd.DataFrame(rows)
    summary.attrs["mean_pairwise_train_ARI"] = float(
        ari_matrix[np.triu_indices(len(seeds), 1)].mean()
    ) if len(seeds) > 1 else 1.0
    summary.attrs["mean_pairwise_test_ARI"] = float(np.mean(test_ari)) if test_ari else 1.0
    # Pick a deterministic, high-likelihood seed model for downstream analysis.
    best_idx = int(summary.sort_values("train_loglik", ascending=False).index[0])
    best_model = models[best_idx]
    best_probs = hmm_filtered_probabilities(best_model, X_test)
    return summary, models, best_probs


def order_states_by_volatility(
    train_features_vol: np.ndarray,
    state_probs_train: np.ndarray,
) -> list[int]:
    """Order states by weighted mean training volatility (low -> high)."""
    K = state_probs_train.shape[1]
    vols = []
    for k in range(K):
        w = state_probs_train[:, k]
        vols.append(float(np.sum(w * train_features_vol) / max(np.sum(w), 1e-12)))
    return list(np.argsort(vols))


def regime_covariances_from_filtered(
    returns: pd.DataFrame,
    state_probs: np.ndarray,
    annualization: int = TRADING_DAYS,
) -> dict[int, pd.DataFrame]:
    """Soft-assignment regime covariance matrices from filtered probabilities."""
    assets = list(returns.columns)
    arr = np.asarray(returns, dtype=float)
    out: dict[int, pd.DataFrame] = {}
    for k in range(state_probs.shape[1]):
        w = np.asarray(state_probs[:, k], dtype=float)
        w = w / max(w.sum(), 1e-12)
        mean = np.sum(arr * w[:, None], axis=0)
        centered = arr - mean
        cov = (centered * w[:, None]).T @ centered
        cov = 0.5 * (cov + cov.T) * annualization
        out[k] = pd.DataFrame(cov, index=assets, columns=assets)
    return out


def regime_covariance_forecast(
    state_probs_lagged: np.ndarray,
    regime_covs: dict[int, pd.DataFrame],
    assets: list[str],
) -> np.ndarray:
    """Forecast cov_t = sum_k p_{t-1,k} Sigma_k."""
    arrs = [regime_covs[k].reindex(index=assets, columns=assets).to_numpy(dtype=float) for k in range(state_probs_lagged.shape[1])]
    T = state_probs_lagged.shape[0]
    p = len(assets)
    out = np.zeros((T, p, p), dtype=float)
    for k, sigma in enumerate(arrs):
        out += state_probs_lagged[:, k][:, None, None] * sigma[None, :, :]
    return out


def covariance_forecast_losses(
    forecast_covs: np.ndarray,
    realized_returns: pd.DataFrame,
    annualization: int = TRADING_DAYS,
    portfolio_weights: pd.DataFrame | None = None,
) -> dict[str, Any]:
    """Frobenius and realized-variance losses for a sequence of covariance forecasts."""
    arr = np.asarray(realized_returns, dtype=float)
    T, p = arr.shape
    fc_daily = np.asarray(forecast_covs, dtype=float) / float(annualization)
    realized_cov = np.einsum("ti,tj->tij", arr, arr)
    frob = np.sqrt(np.sum((fc_daily - realized_cov) ** 2, axis=(1, 2)))
    # Minimum-variance weights each day from that day's forecast covariance.
    w = np.empty((T, p), dtype=float)
    for t in range(T):
        sigma = 0.5 * (fc_daily[t] + fc_daily[t].T) + np.eye(p) * 1e-12
        inv = np.linalg.pinv(sigma)
        ones = np.ones(p)
        raw = inv @ ones
        denom = float(ones @ raw)
        w[t] = raw / denom if abs(denom) > 1e-12 else np.full(p, 1.0 / p)
    realized_port_var = np.sum(w * arr, axis=1) ** 2
    forecast_port_var = np.einsum("ti,tij,tj->t", w, fc_daily, w)
    var_err = (forecast_port_var - realized_port_var) ** 2
    return {
        "frobenius": pd.Series(frob, index=realized_returns.index),
        "realized_var_error": pd.Series(var_err, index=realized_returns.index),
        "forecast_port_var": pd.Series(forecast_port_var, index=realized_returns.index),
        "realized_port_var": pd.Series(realized_port_var, index=realized_returns.index),
        "weights": pd.DataFrame(w, index=realized_returns.index, columns=realized_returns.columns),
    }


# ---------------------------------------------------------------------------
# GARCH-family and volatility forecasting
# ---------------------------------------------------------------------------
def _arch_fit(returns_pct: pd.Series, kind: str):
    if arch_model is None:
        raise ImportError("arch package is required")
    if kind == "GARCH":
        am = arch_model(returns_pct, mean="Constant", vol="Garch", p=1, o=0, q=1, dist="t")
    elif kind == "GJR":
        am = arch_model(returns_pct, mean="Constant", vol="Garch", p=1, o=1, q=1, dist="t")
    elif kind == "EGARCH":
        am = arch_model(returns_pct, mean="Constant", vol="EGARCH", p=1, o=1, q=1, dist="t")
    else:
        raise ValueError(f"Unknown GARCH kind: {kind}")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return am.fit(disp="off", show_warning=False, options={"maxiter": 200})


def _normal_abs_mean_t(df: float) -> float:
    """E|z| for a unit-variance Student-t (numerical integration)."""
    df = max(float(df), 2.5)
    # t scaled to unit variance: z = t / sqrt(df/(df-2)).
    scale = np.sqrt(df / (df - 2.0))
    def integrand(x):
        return float(abs(x) * stats.t.pdf(x * scale, df=df) * scale)
    val, _ = integrate.quad(integrand, -np.inf, np.inf, limit=200)
    return float(val)


def _garch_one_step_path(
    fit: Any,
    kind: str,
    future_returns_pct: np.ndarray,
    horizon: int,
) -> np.ndarray:
    """One-step variance forecasts for a block given a fitted arch model."""
    params = fit.params
    mu = float(params.get("mu", 0.0))
    omega = float(params.get("omega", 0.0))
    if kind in {"GARCH", "GJR"}:
        alpha = float(params.get("alpha[1]", 0.0))
        gamma = float(params.get("gamma[1]", 0.0)) if kind == "GJR" else 0.0
        beta = float(params.get("beta[1]", 0.0))
        var_prev = float(np.asarray(fit.conditional_volatility)[-1] ** 2)
        resid_prev = float(np.asarray(fit.resid)[-1])
        out = []
        for i in range(horizon):
            neg = 1.0 if resid_prev < 0 else 0.0
            var_next = omega + (alpha + gamma * neg) * resid_prev**2 + beta * var_prev
            out.append(max(var_next, 1e-10))
            if i < len(future_returns_pct):
                resid_prev = float(future_returns_pct[i]) - mu
                var_prev = max(var_next, 1e-10)
        return np.asarray(out, dtype=float)
    if kind == "EGARCH":
        alpha = float(params.get("alpha[1]", 0.0))
        gamma = float(params.get("gamma[1]", 0.0))
        beta = float(params.get("beta[1]", 0.0))
        df = float(params.get("nu", 6.0))
        eabs = _normal_abs_mean_t(df)
        var_prev = float(np.asarray(fit.conditional_volatility)[-1] ** 2)
        resid_prev = float(np.asarray(fit.resid)[-1])
        out = []
        for i in range(horizon):
            sig_prev = np.sqrt(max(var_prev, 1e-12))
            z_prev = resid_prev / sig_prev
            log_var_next = (
                omega
                + alpha * (abs(z_prev) - eabs)
                + gamma * z_prev
                + beta * np.log(max(var_prev, 1e-12))
            )
            var_next = float(np.exp(np.clip(log_var_next, -20.0, 20.0)))
            out.append(max(var_next, 1e-10))
            if i < len(future_returns_pct):
                resid_prev = float(future_returns_pct[i]) - mu
                var_prev = max(var_next, 1e-10)
        return np.asarray(out, dtype=float)
    raise ValueError(kind)


def garch_walkforward_variance(
    returns: pd.Series,
    kind: str = "GARCH",
    test_start: str = "2022-01-01",
    refit_every: int = 21,
) -> pd.Series:
    """Rolling-refit one-step variance forecasts (percent^2) for one asset."""
    r = returns.dropna().astype(float) * 100.0
    test_idx = r.index[r.index >= pd.Timestamp(test_start)]
    out = pd.Series(index=test_idx, dtype=float, name=f"{kind}_var")
    if len(test_idx) == 0:
        return out
    test_positions = np.where(r.index >= pd.Timestamp(test_start))[0]
    for block_start in range(0, len(test_positions), int(refit_every)):
        pos0 = int(test_positions[block_start])
        pos1 = int(test_positions[min(block_start + int(refit_every), len(test_positions)) - 1])
        train_hist = r.iloc[:pos0]
        if len(train_hist) < 100:
            continue
        try:
            fit = _arch_fit(train_hist, kind)
            fut = r.iloc[pos0 : pos1 + 1].to_numpy(dtype=float)
            var_path = _garch_one_step_path(fit, kind, fut, len(fut))
            out.iloc[block_start : block_start + len(var_path)] = var_path
        except Exception:
            out.iloc[block_start : block_start + (pos1 - pos0 + 1)] = np.nan
    return out


def ewma_variance_path(returns: pd.Series, lam: float = 0.94) -> pd.Series:
    """Causal one-step EWMA variance forecast in percent^2."""
    r = returns.dropna().astype(float) * 100.0
    r2 = r**2
    out = pd.Series(index=r.index, dtype=float, name="EWMA_var")
    # Strictly causal recursion: seed with the first observation only.
    if len(r2) == 0:
        return out
    var = float(r2.iloc[0])
    for date, value in r2.items():
        out.loc[date] = var
        var = lam * var + (1.0 - lam) * float(value)
    return out


def naive_variance_path(returns: pd.Series, window: int = 21) -> pd.Series:
    r = returns.dropna().astype(float) * 100.0
    return (r**2).rolling(int(window)).mean().shift(1).rename(f"Naive{window}_var")


def qlike_loss(realized_var: pd.Series, forecast_var: pd.Series) -> float:
    rv, fv = realized_var.align(forecast_var, join="inner")
    mask = np.isfinite(rv) & np.isfinite(fv) & (fv > 0)
    if not mask.any():
        return float("nan")
    rv = rv[mask].to_numpy(dtype=float)
    fv = fv[mask].to_numpy(dtype=float)
    # Standard QLIKE up to an additive constant: log(f) + r/f.
    return float(np.mean(np.log(fv) + rv / fv))


def variance_mse(realized_var: pd.Series, forecast_var: pd.Series) -> float:
    rv, fv = realized_var.align(forecast_var, join="inner")
    mask = np.isfinite(rv) & np.isfinite(fv)
    if not mask.any():
        return float("nan")
    return float(np.mean((rv[mask].to_numpy(dtype=float) - fv[mask].to_numpy(dtype=float)) ** 2))


def dm_pvalue_from_losses(
    loss_a: pd.Series,
    loss_b: pd.Series,
    h: int = 1,
) -> tuple[float, float]:
    """DM test for paired loss series: positive => A worse than B."""
    a, b = loss_a.align(loss_b, join="inner")
    mask = np.isfinite(a) & np.isfinite(b)
    a, b = a[mask].to_numpy(dtype=float), b[mask].to_numpy(dtype=float)
    n = len(a)
    if n < 5:
        return float("nan"), float("nan")
    d = a - b
    mean_d = float(np.mean(d))
    centered = d - mean_d
    lrv = float(np.mean(centered**2))
    for lag in range(1, max(int(h), 1)):
        lrv += 2.0 * (1.0 - lag / float(h)) * float(np.mean(centered[lag:] * centered[:-lag]))
    if lrv <= 0:
        return (0.0, 1.0) if abs(mean_d) < 1e-15 else (float(np.sign(mean_d) * np.inf), 0.0)
    stat = mean_d / np.sqrt(lrv / n)
    return float(stat), float(2.0 * stats.norm.sf(abs(stat)))


# ---------------------------------------------------------------------------
# DCC-GARCH(1,1) with GARCH(1,1) marginals
# ---------------------------------------------------------------------------
def _garch_marginal_filter(returns_pct: pd.DataFrame, split_date: str = "2021-12-31"):
    """Fit GARCH(1,1) marginals on train and return train/test variance paths."""
    train_mask = returns_pct.index <= pd.Timestamp(split_date)
    train = returns_pct.loc[train_mask]
    test = returns_pct.loc[~train_mask]
    train_var = pd.DataFrame(index=train.index, columns=train.columns, dtype=float)
    test_forecast = pd.DataFrame(index=test.index, columns=train.columns, dtype=float)
    fitted = {}
    for col in train.columns:
        fit = _arch_fit(train[col].astype(float), "GARCH")
        fitted[col] = fit
        train_var[col] = np.asarray(fit.conditional_volatility, dtype=float) ** 2
        test_path = _garch_one_step_path(
            fit, "GARCH", test[col].to_numpy(dtype=float), len(test)
        )
        test_forecast[col] = test_path
    return train_var, test_forecast, fitted


def _dcc_q_filter(z: np.ndarray, qbar: np.ndarray, a: float, b: float) -> tuple[np.ndarray, np.ndarray]:
    """Causal DCC recursion: Q_t uses only z through t-1."""
    T, p = z.shape
    Qs = np.empty((T, p, p), dtype=float)
    Q = qbar.copy()
    for t in range(T):
        Qs[t] = Q
        Q = (1.0 - a - b) * qbar + a * np.outer(z[t], z[t]) + b * Q
    return Qs, Q


def _dcc_negloglik(params: np.ndarray, z: np.ndarray, qbar: np.ndarray) -> float:
    a = float(params[0])
    b = float(params[1])
    if a < 0 or b < 0 or a + b >= 0.995:
        return 1e12
    T, p = z.shape
    Q = qbar.copy()
    ll = 0.0
    for t in range(T):
        diag = np.sqrt(np.maximum(np.diag(Q), 1e-12))
        R = Q / np.outer(diag, diag)
        R = 0.5 * (R + R.T) + np.eye(p) * 1e-8
        sign, logdet = np.linalg.slogdet(R)
        if sign <= 0:
            return 1e12
        inv = np.linalg.pinv(R)
        ll += logdet + float(z[t] @ inv @ z[t])
        Q = (1.0 - a - b) * qbar + a * np.outer(z[t], z[t]) + b * Q
    return 0.5 * ll


def fit_dcc_garch(
    returns: pd.DataFrame,
    split_date: str = "2021-12-31",
    test_start: str = "2022-01-01",
    maxiter: int = 80,
) -> dict[str, Any]:
    """Two-step DCC-GARCH(1,1) forecast over the held-out test period.

    Marginals are GARCH(1,1)-t on percent returns.  DCC parameters (a, b) are
    estimated by Gaussian quasi-likelihood on training standardized residuals;
    test covariance forecasts use only information through the prior day.
    """
    assets = list(returns.columns)
    returns_pct = returns[assets].astype(float) * 100.0
    train_var, test_var, fitted = _garch_marginal_filter(returns_pct, split_date=split_date)
    train = returns_pct.loc[returns_pct.index <= pd.Timestamp(split_date)]
    z_train = (train.to_numpy(dtype=float) / train_var.to_numpy(dtype=float))
    z_train_mean = z_train.mean(axis=0)
    z_train = z_train - z_train_mean
    qbar = np.corrcoef(z_train, rowvar=False)
    qbar = np.nan_to_num(qbar, nan=0.0)
    np.fill_diagonal(qbar, 1.0)
    res = optimize.minimize(
        _dcc_negloglik,
        x0=np.array([0.05, 0.90]),
        args=(z_train, qbar),
        method="L-BFGS-B",
        bounds=[(0.0, 0.5), (0.0, 0.99)],
        options={"maxiter": int(maxiter)},
    )
    a, b = float(res.x[0]), float(res.x[1])
    if a + b >= 0.995:
        scale = 0.99 / (a + b)
        a, b = a * scale, b * scale
    test = returns_pct.loc[returns_pct.index >= pd.Timestamp(test_start)]
    test_var = test_var.reindex(test.index)
    # Q state after training incorporates z through the last training day.
    _, Q_last = _dcc_q_filter(z_train, qbar, a, b)
    z_test = test.to_numpy(dtype=float) / test_var.to_numpy(dtype=float)
    # Centre with the training mean only: no test-period look-ahead.
    z_test = z_test - z_train_mean
    T, p = test.shape
    covs = np.empty((T, p, p), dtype=float)
    Q = Q_last.copy()
    for t in range(T):
        # Forecast at t uses the DCC state built through t-1 only.
        diag = np.sqrt(np.maximum(np.diag(Q), 1e-12))
        R = Q / np.outer(diag, diag)
        R = 0.5 * (R + R.T) + np.eye(p) * 1e-8
        std = np.sqrt(np.maximum(test_var.iloc[t].to_numpy(dtype=float), 1e-12))
        covs[t] = (R * np.outer(std, std)) / 10000.0  # decimal returns covariance
        Q = (1.0 - a - b) * qbar + a * np.outer(z_test[t], z_test[t]) + b * Q
    return {
        "alpha": a,
        "beta": b,
        "a_plus_b": a + b,
        "optimizer_success": bool(res.success),
        "train_z": z_train,
        "test_covs": covs,
        "test_index": test.index,
        "assets": assets,
        "marginal_fits": fitted,
        "test_var": test_var,
    }


def ewma_covariance_forecasts(
    returns: pd.DataFrame,
    split_date: str = "2021-12-31",
    test_start: str = "2022-01-01",
    lam: float = 0.94,
) -> np.ndarray:
    """Causal EWMA covariance forecasts for each test day."""
    data = returns.astype(float)
    train = data.loc[data.index <= pd.Timestamp(split_date)].to_numpy(dtype=float)
    test_idx = data.index[data.index >= pd.Timestamp(test_start)]
    test = data.loc[test_idx].to_numpy(dtype=float)
    p = data.shape[1]
    # Initialise from exponentially weighted train covariance with same lambda.
    weights = (1.0 - lam) * lam ** np.arange(len(train))[::-1]
    weights = weights / weights.sum()
    mean = np.sum(train * weights[:, None], axis=0)
    centered = train - mean
    cov = (centered * weights[:, None]).T @ centered
    prev = train[-1]
    covs = np.empty((len(test), p, p), dtype=float)
    for t in range(len(test)):
        cov = lam * cov + (1.0 - lam) * np.outer(prev, prev)
        covs[t] = cov
        prev = test[t]
    return covs


# ---------------------------------------------------------------------------
# PyTorch autoencoder
# ---------------------------------------------------------------------------
class TorchAutoencoder:
    """Linear PyTorch autoencoder with standardisation, weight decay, early stop."""

    def __init__(
        self,
        n_features: int,
        bottleneck: int = 3,
        hidden: int = 16,
        epochs: int = 120,
        patience: int = 12,
        batch_size: int = 64,
        weight_decay: float = 1e-4,
        lr: float = 1e-3,
        seed: int = 42,
    ):
        import torch
        import torch.nn as nn

        self.torch = torch
        self.nn = nn
        self.config = dict(
            n_features=int(n_features),
            bottleneck=int(bottleneck),
            hidden=int(hidden),
            epochs=int(epochs),
            patience=int(patience),
            batch_size=int(batch_size),
            weight_decay=float(weight_decay),
            lr=float(lr),
            seed=int(seed),
        )
        torch.manual_seed(int(seed))
        np.random.seed(int(seed))
        self.scaler_ = StandardScaler()
        self.model_ = None
        self.history_: list[dict[str, float]] = []
        self.best_epoch_: int | None = None

    def _build(self):
        nn = self.nn
        h = self.config["hidden"]
        h2 = max(h * 2, 8)
        return nn.Sequential(
            nn.Linear(self.config["n_features"], h2),
            nn.ReLU(),
            nn.Linear(h2, h),
            nn.ReLU(),
            nn.Linear(h, self.config["bottleneck"]),
            nn.Linear(self.config["bottleneck"], h),
            nn.ReLU(),
            nn.Linear(h, h2),
            nn.ReLU(),
            nn.Linear(h2, self.config["n_features"]),
        )

    def fit(self, X_train: np.ndarray) -> "TorchAutoencoder":
        torch = self.torch
        nn = self.nn
        cfg = self.config
        x = self.scaler_.fit_transform(np.asarray(X_train, dtype=float))
        n = len(x)
        n_val = max(10, int(round(n * 0.15)))
        n_fit = max(10, n - n_val)
        x_fit = torch.tensor(x[:n_fit], dtype=torch.float32)
        x_val = torch.tensor(x[n_fit:], dtype=torch.float32)
        model = self._build()
        opt = torch.optim.Adam(
            model.parameters(), lr=cfg["lr"], weight_decay=cfg["weight_decay"]
        )
        loss_fn = nn.MSELoss()
        rng = np.random.default_rng(cfg["seed"])
        best_val = float("inf")
        best_state = None
        best_epoch = 0
        patience_count = 0
        history = []
        for epoch in range(1, cfg["epochs"] + 1):
            model.train()
            perm = rng.permutation(n_fit)
            for start in range(0, n_fit, cfg["batch_size"]):
                idx = torch.tensor(perm[start : start + cfg["batch_size"]], dtype=torch.long)
                opt.zero_grad()
                loss = loss_fn(model(x_fit[idx]), x_fit[idx])
                loss.backward()
                opt.step()
            model.eval()
            with torch.no_grad():
                val_loss = float(loss_fn(model(x_val), x_val).detach())
                train_loss = float(loss_fn(model(x_fit), x_fit).detach())
            history.append({"epoch": epoch, "train_loss": train_loss, "val_loss": val_loss})
            if val_loss < best_val - 1e-12:
                best_val = val_loss
                best_epoch = epoch
                best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
                patience_count = 0
            else:
                patience_count += 1
                if patience_count >= cfg["patience"]:
                    break
        if best_state is not None:
            model.load_state_dict(best_state)
        model.eval()
        self.model_ = model
        self.history_ = history
        self.best_epoch_ = best_epoch
        return self

    def reconstruct(self, X: np.ndarray) -> np.ndarray:
        torch = self.torch
        arr = self.scaler_.transform(np.asarray(X, dtype=float))
        with torch.no_grad():
            out = self.model_(torch.tensor(arr, dtype=torch.float32)).cpu().numpy()
        return out

    def reconstruction_error(self, X: np.ndarray) -> np.ndarray:
        arr = self.scaler_.transform(np.asarray(X, dtype=float))
        rec = self.reconstruct(X)
        return np.mean((arr - rec) ** 2, axis=1)

    def history_frame(self) -> pd.DataFrame:
        return pd.DataFrame(self.history_)

    def compare_pca(self, X_train: np.ndarray, X_test: np.ndarray) -> dict[str, float]:
        x_train = self.scaler_.fit_transform(np.asarray(X_train, dtype=float))
        x_test = self.scaler_.transform(np.asarray(X_test, dtype=float))
        # Refit scaler state is unchanged because fit was already called on train.
        pca = PCA(n_components=self.config["bottleneck"]).fit(x_train)
        pca_rec = pca.inverse_transform(pca.transform(x_test))
        pca_mse = float(np.mean((x_test - pca_rec) ** 2))
        ae_mse = float(np.mean(self.reconstruction_error(X_test)))
        return {"autoencoder_mse": ae_mse, "pca_mse": pca_mse, "pca_explained": float(pca.explained_variance_ratio_.sum())}


# ---------------------------------------------------------------------------
# Anomaly detection
# ---------------------------------------------------------------------------
def stress_day_labels(spy_returns: pd.Series, span: int = 60, threshold: float = 3.0) -> pd.Series:
    """Objective stress label: |r_t| > threshold * trailing EWMA sigma_{t-1}."""
    r = spy_returns.dropna().astype(float)
    sigma = r.ewm(span=int(span), adjust=False).std().shift(1)
    labels = (r.abs() > float(threshold) * sigma).fillna(False).astype(int)
    return labels.rename("stress_day")


def rolling_mahalanobis(
    returns: pd.DataFrame,
    test_start: str = "2022-01-01",
    window: int = 252,
) -> pd.Series:
    """Trailing re-estimated Mahalanobis distance (uses data through t-1)."""
    data = returns.astype(float)
    test_idx = data.index[data.index >= pd.Timestamp(test_start)]
    arr = data.to_numpy(dtype=float)
    pos_map = {date: i for i, date in enumerate(data.index)}
    out = pd.Series(index=test_idx, dtype=float, name="mahalanobis_rolling")
    for date in test_idx:
        pos = pos_map[date]
        if pos < int(window) + 1:
            out.loc[date] = np.nan
            continue
        hist = arr[pos - int(window) : pos]  # through t-1
        mean = hist.mean(axis=0)
        cov = np.cov(hist, rowvar=False) + np.eye(hist.shape[1]) * 1e-8
        inv = np.linalg.pinv(cov)
        diff = arr[pos] - mean
        out.loc[date] = float(np.sqrt(max(diff @ inv @ diff, 0.0)))
    return out


def static_mahalanobis(
    returns: pd.DataFrame,
    train_end: str = "2021-12-31",
) -> tuple[pd.Series, pd.Series]:
    data = returns.astype(float)
    train = data.loc[data.index <= pd.Timestamp(train_end)]
    test = data.loc[data.index > pd.Timestamp(train_end)]
    lw = LedoitWolf().fit(train.to_numpy(dtype=float))
    mean = train.mean().to_numpy(dtype=float)
    inv = np.linalg.pinv(lw.covariance_)
    diff = test.to_numpy(dtype=float) - mean
    maha = pd.Series(
        np.sqrt(np.einsum("ti,ij,tj->t", diff, inv, diff)),
        index=test.index,
        name="mahalanobis_static",
    )
    return maha, pd.Series(np.sqrt(np.maximum(np.diag(lw.covariance_), 1e-18)) * np.sqrt(252), index=train.columns)


def anomaly_precision_recall(
    labels: pd.Series,
    scores: pd.Series,
    thresholds: Iterable[float],
) -> pd.DataFrame:
    """Precision/recall/F1 for score >= threshold at several thresholds."""
    y, s = labels.align(scores, join="inner")
    mask = np.isfinite(s)
    y, s = y[mask].astype(int), s[mask]
    rows = []
    for thr in thresholds:
        flag = (s >= float(thr)).astype(int)
        tp = int(((flag == 1) & (y == 1)).sum())
        fp = int(((flag == 1) & (y == 0)).sum())
        fn = int(((flag == 0) & (y == 1)).sum())
        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0
        rows.append(
            {
                "threshold": float(thr),
                "n_flagged": int(flag.sum()),
                "precision": float(precision),
                "recall": float(recall),
                "f1": float(f1),
            }
        )
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Clustering
# ---------------------------------------------------------------------------
def correlation_distance(returns: pd.DataFrame) -> np.ndarray:
    corr = returns.corr().to_numpy(dtype=float)
    corr = np.clip(np.nan_to_num(corr, nan=0.0), -1.0, 1.0)
    np.fill_diagonal(corr, 1.0)
    dist = 1.0 - corr
    np.fill_diagonal(dist, 0.0)
    return np.maximum(dist, 0.0)


def cluster_hierarchical(returns: pd.DataFrame, n_clusters: int = 3) -> pd.Series:
    dist = correlation_distance(returns)
    Z = linkage(squareform(dist, checks=False), method="average")
    labels = fcluster(Z, t=int(n_clusters), criterion="maxclust")
    return pd.Series(labels, index=returns.columns, name="hierarchical")


def cluster_spectral(returns: pd.DataFrame, n_clusters: int = 3, seed: int = 42) -> pd.Series:
    dist = correlation_distance(returns)
    # Convert correlation distance to a non-negative similarity in [0, 1].
    sim = np.clip(1.0 - dist, 0.0, 1.0)
    np.fill_diagonal(sim, 1.0)
    model = SpectralClustering(
        n_clusters=int(n_clusters),
        affinity="precomputed",
        random_state=int(seed),
        assign_labels="kmeans",
        n_init=10,
    )
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        labels = model.fit_predict(sim)
    return pd.Series(labels, index=returns.columns, name="spectral")


def _cluster_dispersion(dist: np.ndarray, labels: np.ndarray) -> float:
    n = len(labels)
    within = 0.0
    for label in np.unique(labels):
        idx = np.where(labels == label)[0]
        if len(idx) <= 1:
            continue
        sub = dist[np.ix_(idx, idx)]
        within += float(np.sum(np.triu(sub, 1))) / max(len(idx), 1)
    return max(within, 1e-12)


def _reference_corr_distance(n_obs: int, p: int, rng: np.random.Generator) -> np.ndarray:
    x = rng.normal(size=(max(int(n_obs), p + 2), int(p)))
    corr = np.corrcoef(x, rowvar=False)
    corr = np.clip(np.nan_to_num(corr, nan=0.0), -1.0, 1.0)
    np.fill_diagonal(corr, 1.0)
    dist = 1.0 - corr
    np.fill_diagonal(dist, 0.0)
    return np.maximum(dist, 0.0)


def choose_cluster_count(
    returns: pd.DataFrame,
    method: str = "hierarchical",
    k_range: Iterable[int] = (2, 3, 4, 5, 6),
    n_refs: int = 10,
    seed: int = 42,
) -> tuple[pd.DataFrame, int]:
    """Silhouette and gap-statistic table for K selection."""
    data = returns.dropna()
    dist = correlation_distance(data)
    p = data.shape[1]
    rng = np.random.default_rng(int(seed))
    ks = [int(k) for k in k_range if 2 <= int(k) < p]
    rows = []
    for k in ks:
        if method == "hierarchical":
            labels = cluster_hierarchical(data, k).to_numpy()
        else:
            labels = cluster_spectral(data, k, seed=seed).to_numpy()
        sil = float(silhouette_score(dist, labels, metric="precomputed")) if len(np.unique(labels)) > 1 else np.nan
        log_w = np.log(_cluster_dispersion(dist, labels))
        ref_logs = []
        for _ in range(int(n_refs)):
            ref_dist = _reference_corr_distance(len(data), p, rng)
            if method == "hierarchical":
                Z = linkage(squareform(ref_dist, checks=False), method="average")
                ref_labels = fcluster(Z, t=k, criterion="maxclust")
            else:
                sim = np.clip(1.0 - ref_dist, 0.0, 1.0)
                np.fill_diagonal(sim, 1.0)
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    ref_labels = SpectralClustering(
                        n_clusters=k,
                        affinity="precomputed",
                        random_state=seed,
                        assign_labels="kmeans",
                        n_init=5,
                    ).fit_predict(sim)
            ref_logs.append(np.log(_cluster_dispersion(ref_dist, ref_labels)))
        gap = float(np.mean(ref_logs) - log_w)
        gap_se = float(np.std(ref_logs, ddof=1) * np.sqrt(1.0 + 1.0 / max(n_refs, 1)))
        rows.append(
            {
                "k": k,
                "silhouette": sil,
                "gap": gap,
                "gap_se": gap_se,
                "log_within": float(log_w),
            }
        )
    table = pd.DataFrame(rows).set_index("k")
    if table.empty:
        return table, 1
    best_k = int(table["silhouette"].idxmax())
    return table, best_k


def clustering_rolling_stability(
    returns: pd.DataFrame,
    method: str = "hierarchical",
    n_clusters: int = 3,
    window: int = 252,
    step: int = 63,
    start: str = "2017-01-01",
    seed: int = 42,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Rolling clustering labels and consecutive adjusted Rand index."""
    data = returns.dropna()
    dates = data.index[data.index >= pd.Timestamp(start)]
    labels_by_window = {}
    window_dates = []
    for end_pos in range(window, len(data) + 1, int(step)):
        end_date = data.index[end_pos - 1]
        if end_date < pd.Timestamp(start):
            continue
        sub = data.iloc[end_pos - int(window) : end_pos]
        if len(sub) < int(window):
            continue
        if method == "hierarchical":
            labels = cluster_hierarchical(sub, n_clusters)
        else:
            labels = cluster_spectral(sub, n_clusters, seed=seed)
        key = str(end_date.date())
        labels_by_window[key] = labels
        window_dates.append(key)
    if not labels_by_window:
        return pd.DataFrame(), pd.DataFrame()
    labels_df = pd.DataFrame(labels_by_window).T
    ari_rows = []
    keys = list(labels_by_window)
    for i in range(1, len(keys)):
        prev = labels_by_window[keys[i - 1]].reindex(data.columns).to_numpy()
        cur = labels_by_window[keys[i]].reindex(data.columns).to_numpy()
        ari_rows.append(
            {
                "window_end": keys[i],
                "ari_vs_previous": float(adjusted_rand_score(prev, cur)),
                "n_clusters_found": int(len(np.unique(cur))),
            }
        )
    return labels_df, pd.DataFrame(ari_rows)


def gap_selection_k(table: pd.DataFrame) -> int:
    """Gap statistic threshold rule: smallest K with gap(k) >= gap(k+1) - se(k+1)."""
    if table.empty:
        return 1
    ks = list(table.index)
    for i, k in enumerate(ks[:-1]):
        nxt = ks[i + 1]
        if table.loc[k, "gap"] >= table.loc[nxt, "gap"] - table.loc[nxt, "gap_se"]:
            return int(k)
    return int(ks[-1])


# ---------------------------------------------------------------------------
# Scorecard
# ---------------------------------------------------------------------------
def build_scorecard(
    rows: list[dict[str, Any]],
    alpha: float = 0.10,
    min_subperiod_wins: int = 2,
) -> pd.DataFrame:
    """Compute improvement and a binary verdict from documented fields.

    Required row keys: experiment, train_window, test_window, baseline, metric,
    value, baseline_value, higher_is_better, p_value, subperiod_wins.
    A result survives only when it improves on the baseline, p < alpha, and
    wins at least ``min_subperiod_wins`` of 3 chronological sub-periods.
    """
    out = []
    for row in rows:
        r = dict(row)
        value = float(r["value"])
        baseline = float(r["baseline_value"])
        higher = bool(r.get("higher_is_better", True))
        improvement = value - baseline if higher else baseline - value
        p_value = float(r.get("p_value", np.nan))
        wins = int(r.get("subperiod_wins", 0))
        survived = bool(
            np.isfinite(improvement)
            and improvement > 0
            and np.isfinite(p_value)
            and p_value < float(alpha)
            and wins >= int(min_subperiod_wins)
        )
        r.update(
            {
                "improvement": float(improvement),
                "relative_improvement": float(improvement / abs(baseline)) if abs(baseline) > 1e-15 else np.nan,
                "p_value": p_value,
                "subperiod_wins": wins,
                "verdict": "survives" if survived else "failed",
                "rule": f"improves OOS, p<{alpha:.2f}, wins >= {min_subperiod_wins}/3 sub-periods",
            }
        )
        out.append(r)
    columns = [
        "experiment",
        "train_window",
        "test_window",
        "baseline",
        "metric",
        "value",
        "baseline_value",
        "improvement",
        "relative_improvement",
        "p_value",
        "subperiod_wins",
        "verdict",
        "rule",
    ]
    return pd.DataFrame(out)[columns]


def subperiod_wins_from_series(
    loss_model: pd.Series,
    loss_baseline: pd.Series,
    n_subperiods: int = 3,
) -> int:
    a, b = loss_model.align(loss_baseline, join="inner")
    mask = np.isfinite(a) & np.isfinite(b)
    a, b = a[mask], b[mask]
    if len(a) == 0:
        return 0
    wins = 0
    for idx in np.array_split(np.arange(len(a)), int(n_subperiods)):
        if len(idx) == 0:
            continue
        if float(a.iloc[idx].mean()) < float(b.iloc[idx].mean()):
            wins += 1
    return wins
