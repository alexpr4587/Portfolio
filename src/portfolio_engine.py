"""Reusable quantitative portfolio research mechanics.

This module keeps low-level NumPy, optimization, simulation, and table-building
details out of the notebook so the notebook can focus on hypotheses, parameters,
diagnostics, and interpretation.
"""

from __future__ import annotations

import os
import warnings
from datetime import datetime

import numpy as np
import pandas as pd
from scipy import stats
from scipy.optimize import minimize

try:  # optional at import time, required only for market-data helpers
    import yfinance as yf
except ImportError:  # pragma: no cover - exercised only when dependency missing
    yf = None

try:  # optional at import time, required only for FRED rates
    from fredapi import Fred
except ImportError:  # pragma: no cover - exercised only when dependency missing
    Fred = None

TRADING_DAYS = 252
MAX_WEIGHT = 0.40
CONFIDENCE_LEVELS = (0.95, 0.99)


# ---------------------------------------------------------------------------
# Data ingestion and risk-free rate
# ---------------------------------------------------------------------------
def fetch_adj_close(
    tickers: tuple[str, ...],
    start_date: datetime,
    end_date: datetime,
    trading_days: int = TRADING_DAYS,
    max_retries: int = 3,
) -> pd.DataFrame:
    """Download and validate adjusted close prices for each ticker."""
    if yf is None:
        raise ImportError("yfinance is required for market data. Install it with: pip install yfinance")

    frames: dict[str, pd.Series] = {}
    for ticker in tickers:
        last_error: Exception | None = None
        for attempt in range(1, max_retries + 1):
            try:
                data = yf.download(
                    ticker,
                    start=start_date,
                    end=end_date,
                    auto_adjust=False,
                    multi_level_index=False,
                    progress=False,
                    threads=False,
                )
                if data is None or data.empty or "Adj Close" not in data.columns:
                    raise ValueError(f"No adjusted-close data returned for {ticker}")

                prices = data["Adj Close"].squeeze()
                if (
                    not isinstance(prices, pd.Series)
                    or len(prices) < 2
                    or not pd.api.types.is_numeric_dtype(prices)
                    or not np.isfinite(prices.to_numpy()).all()
                    or (prices <= 0).any()
                ):
                    raise ValueError(f"Adjusted-close integrity check failed for {ticker}")

                frames[ticker] = prices.dropna().rename(ticker)
                break
            except Exception as exc:  # network, rate-limit, or schema error
                last_error = exc
                if attempt == max_retries:
                    raise RuntimeError(
                        f"Failed to download valid data for {ticker} after "
                        f"{max_retries} attempts: {last_error}"
                    ) from last_error

    prices_df = pd.concat(frames.values(), axis=1).sort_index()
    prices_df = prices_df.reindex(columns=list(tickers))

    if prices_df.isna().any().any():
        missing = prices_df.isna().sum()
        missing = missing[missing > 0]
        warnings.warn(
            "Missing prices detected after download; dropping affected dates: "
            + ", ".join(f"{k}={v}" for k, v in missing.items())
        )
        prices_df = prices_df.dropna()

    if len(prices_df) < trading_days:
        raise ValueError(
            f"Only {len(prices_df)} valid trading days returned; need at least {trading_days}."
        )
    return prices_df


RISK_FREE_FALLBACK = 0.03
RISK_FREE_CLAMP = (0.0, 0.08)


def _clamp_annual_rate(rate: float) -> float:
    lo, hi = RISK_FREE_CLAMP
    return float(min(max(float(rate), lo), hi))


def get_risk_free_rate(default: float = RISK_FREE_FALLBACK) -> float:
    """Latest 3-month T-bill yield (decimal) with explicit, shared fallbacks.

    Convention across the project: prefer ``^IRX`` (13-week T-bill), fall back
    to ``^TNX`` only when needed, clamp to 0–8%, and use a constant 3% only when
    every live source fails. FRED ``DTB3`` is the same 3-month bill family when
    a FRED API key is available.
    """
    api_key = os.getenv("FRED_API_KEY")
    if api_key and Fred is not None:
        try:
            fred = Fred(api_key=api_key.strip())
            series = fred.get_series_latest_release("DTB3").dropna()
            if len(series) == 0:
                raise ValueError("FRED returned an empty DTB3 series")
            rate = _clamp_annual_rate(float(series.iloc[-1]) / 100.0)
            print(f"Risk-Free Rate (FRED DTB3): {rate:.4%}")
            return rate
        except Exception as exc:
            warnings.warn(
                f"FRED DTB3 fetch failed ({exc}); falling back to Yahoo Finance ^IRX/^TNX.",
                RuntimeWarning,
            )
    else:
        if Fred is None:
            warnings.warn(
                "fredapi is not installed; set FRED_API_KEY and install fredapi for FRED data. "
                "Falling back to Yahoo Finance ^IRX/^TNX.",
                RuntimeWarning,
            )
        else:
            warnings.warn(
                "FRED_API_KEY environment variable is not set. "
                "Falling back to Yahoo Finance ^IRX/^TNX.",
                RuntimeWarning,
            )

    if yf is not None:
        for ticker in ("^IRX", "^TNX"):
            try:
                quote = yf.download(
                    ticker, period="5d", progress=False, auto_adjust=False, multi_level_index=False
                )
                if quote is not None and not quote.empty:
                    col = "Close" if "Close" in quote.columns else "Adj Close"
                    rate = _clamp_annual_rate(float(quote[col].dropna().iloc[-1]) / 100.0)
                    print(f"Risk-Free Rate fallback (Yahoo Finance {ticker}): {rate:.4%}")
                    return rate
            except Exception as exc:
                warnings.warn(
                    f"Fallback {ticker} fetch failed ({exc}).",
                    RuntimeWarning,
                )

    warnings.warn(
        f"All dynamic risk-free sources failed; using constant rate {default:.2%}.",
        RuntimeWarning,
    )
    print(f"Risk-Free Rate fallback (constant): {default:.4%}")
    return _clamp_annual_rate(default)


def risk_free_daily(
    risk_free_rate: float | pd.Series,
    index: pd.Index,
    trading_days: int = TRADING_DAYS,
) -> pd.Series:
    """Convert an annual decimal rate or annual-rate series to exact daily rates.

    Series inputs are aligned causally (forward-filled only) to ``index``.
    """
    idx = pd.Index(index)
    if isinstance(risk_free_rate, pd.Series):
        annual = risk_free_rate.astype(float).reindex(idx).ffill()
        annual = annual.fillna(0.0)
    else:
        annual = pd.Series(float(risk_free_rate), index=idx, dtype=float)
    return (1.0 + annual) ** (1.0 / float(trading_days)) - 1.0


def sharpe_from_returns(
    returns: pd.Series, risk_free_rate: float | pd.Series
) -> float:
    """Canonical Sharpe: mean daily excess return / std daily excess * √252."""
    r = pd.Series(returns, dtype=float).dropna()
    if len(r) < 2:
        return float("nan")
    rf_daily = risk_free_daily(risk_free_rate, r.index)
    excess = r - rf_daily
    std = float(excess.std(ddof=1))
    if not np.isfinite(std) or std <= 0:
        return float("nan")
    return float(excess.mean() / std * np.sqrt(TRADING_DAYS))


# ---------------------------------------------------------------------------
# Core risk / return metrics
# ---------------------------------------------------------------------------
def standard_deviation(weights: np.ndarray, cov_matrix: pd.DataFrame | np.ndarray) -> float:
    """Annualized portfolio volatility: sqrt(w^T @ Sigma @ w)."""
    w = np.asarray(weights, dtype=float)
    sigma = np.asarray(cov_matrix, dtype=float)
    variance = float(w.T @ sigma @ w)
    return float(np.sqrt(max(variance, 0.0)))


def expected_return(weights: np.ndarray, exp_returns: np.ndarray) -> float:
    """Expected annualized portfolio return: sum(w * mu)."""
    return float(np.asarray(exp_returns, dtype=float) @ np.asarray(weights, dtype=float))


def sharpe_ratio(
    weights: np.ndarray,
    exp_returns: np.ndarray,
    cov_matrix: pd.DataFrame | np.ndarray,
    risk_free_rate: float,
) -> float:
    """Annualized Sharpe ratio."""
    vol = standard_deviation(weights, cov_matrix)
    if vol <= 0:
        return np.nan
    return float((expected_return(weights, exp_returns) - risk_free_rate) / vol)


def neg_sharpe_ratio(
    weights: np.ndarray,
    exp_returns: np.ndarray,
    cov_matrix: pd.DataFrame | np.ndarray,
    risk_free_rate: float,
) -> float:
    """Negative Sharpe ratio for minimization."""
    return -sharpe_ratio(weights, exp_returns, cov_matrix, risk_free_rate)


# ---------------------------------------------------------------------------
# Black-Litterman
# ---------------------------------------------------------------------------
def black_litterman_expected_returns(
    cov_matrix: pd.DataFrame | np.ndarray,
    risk_free_rate: float,
    P: np.ndarray,
    Q: np.ndarray,
    market_weights: np.ndarray | None = None,
    risk_aversion: float = 2.5,
    tau: float = 0.05,
    view_confidences: list[float] | np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Compute interpretable Black-Litterman annualized expected returns.

    Parameters
    ----------
    cov_matrix : Annualized covariance matrix (n x n).
    risk_free_rate : Scalar annual risk-free rate.
    P : View pick matrix (k x n).
    Q : View expected excess returns (k,), annualized.
    market_weights : Prior reference weights (n,). Defaults to equal weights.
    risk_aversion : Market risk-aversion coefficient (delta).
    tau : Scalar uncertainty on the equilibrium prior.
    view_confidences : Optional confidences in (0, 1] per view; higher -> smaller Omega.

    Returns
    -------
    bl_total_returns, equilibrium_total_returns : Tuple of arrays (n,).
    """
    Sigma = np.asarray(cov_matrix, dtype=float)
    n_assets = Sigma.shape[0]
    P = np.asarray(P, dtype=float)
    Q = np.asarray(Q, dtype=float)

    if P.ndim != 2 or P.shape[1] != n_assets:
        raise ValueError(f"P must have shape (k, {n_assets}); got {P.shape}")

    if market_weights is None:
        w_mkt = np.ones(n_assets) / n_assets
    else:
        w_mkt = np.asarray(market_weights, dtype=float)
        if w_mkt.shape != (n_assets,):
            raise ValueError(f"market_weights must have shape ({n_assets},)")

    pi_excess = risk_aversion * (Sigma @ w_mkt)
    tau_sigma = tau * Sigma
    base_omega_diag = np.diag(P @ tau_sigma @ P.T)

    if view_confidences is not None:
        conf = np.clip(np.asarray(view_confidences, dtype=float), 1e-3, 1.0)
        omega = np.diag(base_omega_diag / conf)
    else:
        omega = np.diag(base_omega_diag)

    tau_sigma_inv = np.linalg.inv(tau_sigma)
    omega_inv = np.linalg.inv(omega)
    posterior_cov = np.linalg.inv(tau_sigma_inv + P.T @ omega_inv @ P)
    posterior_excess = posterior_cov @ (tau_sigma_inv @ pi_excess + P.T @ omega_inv @ Q)

    return risk_free_rate + posterior_excess, risk_free_rate + pi_excess


# ---------------------------------------------------------------------------
# Optimization
# ---------------------------------------------------------------------------
def max_sharpe_weights(
    exp_returns: np.ndarray,
    cov_matrix: pd.DataFrame | np.ndarray,
    risk_free_rate: float,
    max_weight: float = MAX_WEIGHT,
    initial_weights: np.ndarray | None = None,
) -> np.ndarray:
    """Maximize Sharpe ratio under long-only, full-investment, and max-weight constraints."""
    mu = np.asarray(exp_returns, dtype=float)
    sigma = np.asarray(cov_matrix, dtype=float)
    n_assets = len(mu)
    x0 = (
        np.full(n_assets, 1.0 / n_assets)
        if initial_weights is None
        else np.asarray(initial_weights, dtype=float)
    )
    constraints = [{"type": "eq", "fun": lambda w: np.sum(w) - 1.0}]
    bounds = [(0.0, max_weight) for _ in range(n_assets)]

    result = minimize(
        neg_sharpe_ratio,
        x0,
        args=(mu, sigma, risk_free_rate),
        method="SLSQP",
        bounds=bounds,
        constraints=constraints,
        options={"maxiter": 1000, "ftol": 1e-12},
    )
    if not result.success:
        warnings.warn(
            f"SLSQP max-Sharpe did not fully converge: {result.message}. "
            "Using best available weights.",
            RuntimeWarning,
        )

    weights = np.clip(result.x, 0.0, max_weight)
    total = float(weights.sum())
    if total <= 0:
        raise RuntimeError("Optimizer returned a zero-invested portfolio.")
    return weights / total


def min_variance_portfolio_weights(
    cov_matrix: pd.DataFrame | np.ndarray,
    max_weight: float = MAX_WEIGHT,
) -> np.ndarray:
    """Global minimum-variance weights under long-only / max-weight constraints."""
    sigma = np.asarray(cov_matrix, dtype=float)
    n_assets = sigma.shape[0]
    constraints = [{"type": "eq", "fun": lambda w: np.sum(w) - 1.0}]
    bounds = [(0.0, max_weight) for _ in range(n_assets)]

    result = minimize(
        lambda w: float(w @ sigma @ w),
        np.full(n_assets, 1.0 / n_assets),
        method="SLSQP",
        bounds=bounds,
        constraints=constraints,
        options={"maxiter": 1000, "ftol": 1e-12},
    )
    if not result.success:
        warnings.warn(
            f"SLSQP min-variance did not fully converge: {result.message}.",
            RuntimeWarning,
        )
    weights = np.clip(result.x, 0.0, max_weight)
    total = float(weights.sum())
    if total <= 0:
        raise RuntimeError("Optimizer returned a zero-invested portfolio.")
    return weights / total


def inverse_volatility_weights(cov_matrix: pd.DataFrame | np.ndarray) -> np.ndarray:
    """Risk-budgeted baseline: weights inversely proportional to asset volatility."""
    sigma = np.asarray(cov_matrix, dtype=float)
    vols = np.sqrt(np.diag(sigma))
    inv_vol = 1.0 / vols
    return inv_vol / inv_vol.sum()


def max_sharpe_cvar_constrained(
    exp_returns: np.ndarray,
    cov_matrix: pd.DataFrame | np.ndarray,
    risk_free_rate: float,
    scenario_returns: np.ndarray,
    cvar_limit: float,
    alpha: float = 0.99,
    max_weight: float = MAX_WEIGHT,
) -> np.ndarray:
    """Max-Sharpe with a smooth parametric normal CVaR constraint (positive loss).

    CVaR_alpha(w) = -w^T mu_d + sqrt(w^T Sigma_d w) * phi(z_alpha) / (1 - alpha).
    SLSQP requires inequality constraints in the form fun(x) >= 0, so the
    constraint returns cvar_limit - CVaR_alpha(w).
    """
    mu = np.asarray(exp_returns, dtype=float)
    sigma = np.asarray(cov_matrix, dtype=float)
    scenarios = np.asarray(scenario_returns, dtype=float)
    n_assets = len(mu)
    if scenarios.ndim != 2 or scenarios.shape[1] != n_assets:
        raise ValueError(f"scenario_returns must have shape (T, {n_assets})")

    mu_d = scenarios.mean(axis=0)
    cov_d = np.cov(scenarios, rowvar=False, ddof=1)
    z = float(stats.norm.ppf(alpha))
    tail_factor = float(stats.norm.pdf(z)) / (1.0 - alpha)

    def cvar_constraint(w: np.ndarray) -> float:
        port_mean = float(mu_d @ w)
        port_sigma = float(np.sqrt(max(float(w @ cov_d @ w), 0.0)))
        parametric_cvar = -port_mean + port_sigma * tail_factor
        return cvar_limit - parametric_cvar

    constraints = [
        {"type": "eq", "fun": lambda w: np.sum(w) - 1.0},
        {"type": "ineq", "fun": cvar_constraint},
    ]
    bounds = [(0.0, max_weight)] * n_assets

    result = minimize(
        neg_sharpe_ratio,
        np.full(n_assets, 1.0 / n_assets),
        args=(mu, sigma, risk_free_rate),
        method="SLSQP",
        bounds=bounds,
        constraints=constraints,
        options={"maxiter": 1000, "ftol": 1e-12},
    )
    if not result.success:
        warnings.warn(
            f"CVaR-constrained SLSQP did not fully converge: {result.message}.",
            RuntimeWarning,
        )
    weights = np.clip(result.x, 0.0, max_weight)
    total = float(weights.sum())
    if total <= 0:
        raise RuntimeError("CVaR-constrained optimizer returned a zero-invested portfolio.")
    return weights / total


# ---------------------------------------------------------------------------
# Distribution, rolling, and drawdown diagnostics
# ---------------------------------------------------------------------------
def distribution_diagnostics(returns: pd.Series | pd.DataFrame) -> pd.DataFrame:
    """Annualized moments and Jarque-Bera normality diagnostics on daily returns."""
    data = returns.to_frame() if isinstance(returns, pd.Series) else returns
    rows: dict[str, dict[str, float]] = {}
    for col in data.columns:
        x = data[col].dropna().to_numpy(dtype=float)
        jb = stats.jarque_bera(x)
        rows[col] = {
            "Ann. Mean": float(x.mean() * TRADING_DAYS),
            "Ann. Volatility": float(x.std(ddof=1) * np.sqrt(TRADING_DAYS)),
            "Skewness": float(stats.skew(x, bias=False)),
            "Excess Kurtosis": float(stats.kurtosis(x, fisher=True, bias=False)),
            "JB Statistic": float(jb.statistic),
            "JB p-value": float(jb.pvalue),
        }
    return pd.DataFrame(rows).T


def rolling_average_pairwise_correlation(returns_df: pd.DataFrame, window: int) -> pd.Series:
    """Average pairwise Pearson correlation across assets in a rolling window."""
    arr = returns_df.to_numpy(dtype=float)
    dates = returns_df.index
    values: list[float] = []
    out_dates: list[pd.Timestamp] = []
    n_assets = arr.shape[1]
    mask = ~np.eye(n_assets, dtype=bool)
    for i in range(window - 1, len(arr)):
        corr = np.corrcoef(arr[i - window + 1 : i + 1], rowvar=False)
        values.append(float(corr[mask].mean()))
        out_dates.append(dates[i])
    return pd.Series(values, index=pd.DatetimeIndex(out_dates), name=f"{window}D")


def drawdown_series(returns: pd.Series) -> pd.Series:
    """Underwater curve: wealth / running peak - 1."""
    wealth = (1.0 + returns.fillna(0.0)).cumprod()
    running_peak = wealth.cummax()
    return wealth / running_peak - 1.0


def max_drawdown_stats(returns: pd.Series) -> dict[str, float]:
    """Return max drawdown (negative fraction) and longest underwater duration in days."""
    dd = drawdown_series(returns)
    underwater = (dd < 0).to_numpy()
    longest = current = 0
    for flag in underwater:
        if flag:
            current += 1
            longest = max(longest, current)
        else:
            current = 0
    return {
        "Max Drawdown": float(dd.min()),
        "Max DD Duration (days)": float(longest),
    }


def historical_performance_summary(
    returns: pd.Series, risk_free_rate: float | pd.Series
) -> dict[str, float]:
    """Annualized performance statistics from daily simple returns.

    Sharpe is the canonical arithmetic definition: mean daily excess return
    divided by the standard deviation of daily excess returns, annualised by
    √252. It is not (geometric CAGR − rf) / volatility.
    """
    n = len(returns)
    ending_wealth = float((1.0 + returns).prod())
    ann_return = ending_wealth ** (TRADING_DAYS / n) - 1.0 if n > 0 else np.nan
    ann_vol = float(returns.std(ddof=1) * np.sqrt(TRADING_DAYS))
    sharpe = sharpe_from_returns(returns, risk_free_rate)
    return {
        "Historical Ann. Return": float(ann_return),
        "Historical Ann. Volatility": ann_vol,
        "Historical Sharpe": float(sharpe),
    }


# ---------------------------------------------------------------------------
# Tail risk and Monte Carlo
# ---------------------------------------------------------------------------
def sample_var_cvar(sample: np.ndarray, alpha: float) -> tuple[float, float]:
    """Empirical VaR and CVaR (positive loss fractions) at confidence alpha."""
    x = np.asarray(sample, dtype=float)
    x = x[np.isfinite(x)]
    if len(x) == 0:
        return np.nan, np.nan
    q = float(np.quantile(x, 1.0 - alpha))
    tail = x[x <= q]
    var = -q
    cvar = -float(tail.mean()) if len(tail) > 0 else var
    return float(var), float(cvar)


def parametric_var_cvar(
    daily_returns: np.ndarray, alpha: float, horizon: int
) -> tuple[float, float]:
    """Normal variance-covariance VaR and CVaR scaled to the horizon (positive losses)."""
    x = np.asarray(daily_returns, dtype=float)
    x = x[np.isfinite(x)]
    mu_h = float(x.mean()) * horizon
    sigma_h = float(x.std(ddof=1)) * np.sqrt(horizon)
    z = float(stats.norm.ppf(alpha))
    var = -(mu_h - z * sigma_h)
    cvar = -mu_h + sigma_h * float(stats.norm.pdf(z)) / (1.0 - alpha)
    return float(var), float(cvar)


def parametric_daily_cvar(
    weights: np.ndarray, daily_returns: np.ndarray, alpha: float = 0.99
) -> float:
    """Parametric normal daily CVaR (positive loss) for a portfolio weight vector."""
    w = np.asarray(weights, dtype=float)
    x = np.asarray(daily_returns, dtype=float)
    mu_d = x.mean(axis=0)
    cov_d = np.cov(x, rowvar=False, ddof=1)
    z = float(stats.norm.ppf(alpha))
    tail_factor = float(stats.norm.pdf(z)) / (1.0 - alpha)
    port_sigma = float(np.sqrt(max(float(w @ cov_d @ w), 0.0)))
    return float(-(mu_d @ w) + port_sigma * tail_factor)


def historical_horizon_asset_simple_returns(
    log_returns_df: pd.DataFrame, horizon: int
) -> np.ndarray:
    """Historical overlapping horizon simple returns for each asset."""
    if horizon <= 1:
        return np.expm1(log_returns_df.to_numpy(dtype=float))
    cumulative_log = log_returns_df.rolling(window=horizon).sum().dropna()
    return np.expm1(cumulative_log.to_numpy(dtype=float))


def _regularized_cholesky(cov: np.ndarray, eps_start: float = 1e-10) -> np.ndarray:
    """Return a lower Cholesky factor, adding diagonal jitter if covariance is not PD."""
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


def simulate_cholesky_asset_returns(
    log_returns: pd.DataFrame,
    horizon: int,
    n_sims: int,
    rng: np.random.Generator | None = None,
    chunk_size: int = 5_000,
) -> np.ndarray:
    """Simulate horizon simple returns via correlated Cholesky shocks with historical drift."""
    if rng is None:
        rng = np.random.default_rng(42)
    arr = log_returns.to_numpy(dtype=float)
    n_assets = arr.shape[1]
    daily_mean = arr.mean(axis=0)
    daily_cov = np.cov(arr, rowvar=False, ddof=1)
    L = _regularized_cholesky(daily_cov)

    out = np.empty((n_sims, n_assets), dtype=float)
    for start in range(0, n_sims, chunk_size):
        end = min(start + chunk_size, n_sims)
        m = end - start
        shocks = rng.standard_normal((m, horizon, n_assets))
        correlated = daily_mean + shocks @ L.T
        cumulative_log = correlated.sum(axis=1)
        out[start:end] = np.expm1(cumulative_log)
    return out


def simulate_bootstrap_asset_returns(
    log_returns: pd.DataFrame,
    horizon: int,
    n_sims: int,
    rng: np.random.Generator | None = None,
    block_size: int = 5,
    chunk_size: int = 5_000,
) -> np.ndarray:
    """Simulate horizon simple returns via circular block bootstrap of joint daily rows."""
    if rng is None:
        rng = np.random.default_rng(42)
    arr = log_returns.to_numpy(dtype=float)
    n_obs, n_assets = arr.shape
    block_size = max(1, min(int(block_size), n_obs))
    n_blocks = int(np.ceil(horizon / block_size))
    offsets = np.arange(block_size)

    out = np.empty((n_sims, n_assets), dtype=float)
    for start in range(0, n_sims, chunk_size):
        end = min(start + chunk_size, n_sims)
        m = end - start
        block_starts = rng.integers(0, n_obs, size=(m, n_blocks))
        idx = (block_starts[:, :, None] + offsets[None, None, :]) % n_obs
        idx = idx.reshape(m, -1)[:, :horizon]
        sampled = arr[idx]
        cumulative_log = sampled.sum(axis=1)
        out[start:end] = np.expm1(cumulative_log)
    return out


def build_tail_risk_table(
    portfolios: dict[str, np.ndarray],
    horizon: int,
    log_returns_df: pd.DataFrame,
    daily_simple_returns: pd.DataFrame,
    mc_asset_returns_map: dict[tuple[str, int], np.ndarray],
    capital: float,
    confidence_levels: tuple[float, ...] = CONFIDENCE_LEVELS,
) -> pd.DataFrame:
    """Build a wide comparison table of VaR/CVaR (%) and ($) across portfolios and methods."""
    hist_assets = historical_horizon_asset_simple_returns(log_returns_df, horizon)
    daily_arr = daily_simple_returns.to_numpy(dtype=float)
    records: list[dict[str, float | str]] = []
    methods = ["Historical", "Parametric", "MC Cholesky", "MC Bootstrap"]

    for name, weights in portfolios.items():
        w = np.asarray(weights, dtype=float)
        hist_rets = hist_assets @ w
        daily_port = daily_arr @ w
        mc_rets = {
            "MC Cholesky": mc_asset_returns_map[("Cholesky", horizon)] @ w,
            "MC Bootstrap": mc_asset_returns_map[("Bootstrap", horizon)] @ w,
        }

        estimates: dict[tuple[str, float], tuple[float, float]] = {}
        for alpha in confidence_levels:
            estimates[("Historical", alpha)] = sample_var_cvar(hist_rets, alpha)
            estimates[("Parametric", alpha)] = parametric_var_cvar(daily_port, alpha, horizon)
            for engine_key in mc_rets:
                estimates[(engine_key, alpha)] = sample_var_cvar(mc_rets[engine_key], alpha)

        for method in methods:
            record: dict[str, float | str] = {"Portfolio": name, "Method": method}
            for alpha in confidence_levels:
                tag = f"{int(round(alpha * 100))}"
                var, cvar = estimates[(method, alpha)]
                record[f"VaR {tag}% (%)"] = var * 100.0
                record[f"VaR {tag}% ($)"] = var * capital
                record[f"CVaR {tag}% (%)"] = cvar * 100.0
                record[f"CVaR {tag}% ($)"] = cvar * capital
            records.append(record)

    table = pd.DataFrame(records)
    ordered = ["Portfolio", "Method"]
    for alpha in confidence_levels:
        tag = f"{int(round(alpha * 100))}"
        ordered.extend(
            [
                f"VaR {tag}% (%)",
                f"VaR {tag}% ($)",
                f"CVaR {tag}% (%)",
                f"CVaR {tag}% ($)",
            ]
        )
    return table[ordered]


def format_tail_table(table: pd.DataFrame) -> pd.DataFrame:
    """Format percentage columns and dollar columns for display."""
    out = table.copy()
    for col in out.columns:
        if col.endswith("(%)"):
            out[col] = out[col].map(lambda x: f"{x:.2f}%")
        elif col.endswith("($)"):
            out[col] = out[col].map(lambda x: f"${x:,.0f}")
    return out


# ---------------------------------------------------------------------------
# Walk-forward backtest
# ---------------------------------------------------------------------------
def _trailing_momentum_views(
    simple_window: pd.DataFrame,
    P: np.ndarray,
    rf_annual: float,
    view_window: int,
) -> np.ndarray:
    """Causal BL view vector: trailing annualised returns mapped through P."""
    recent = simple_window.tail(max(1, int(view_window)))
    mu_ann = recent.mean().to_numpy(dtype=float) * TRADING_DAYS
    P_arr = np.asarray(P, dtype=float)
    return P_arr @ mu_ann - P_arr.sum(axis=1) * float(rf_annual)


def walk_forward_backtest(
    log_returns_df: pd.DataFrame,
    risk_free_rate: float | pd.Series,
    P: np.ndarray | None = None,
    Q: np.ndarray | None = None,
    view_confidences: list[float] | np.ndarray | None = None,
    est_window: int = 504,
    rebal_step: int = 21,
    max_weight: float = MAX_WEIGHT,
    risk_aversion: float = 2.5,
    tau: float = 0.05,
    *,
    view_mode: str = "trailing_momentum",
    view_window: int = 63,
    cost_bps: float = 10.0,
) -> tuple[pd.Series, pd.DataFrame, pd.Series]:
    """Causal rolling estimation / rebalancing backtest.

    - Covariance uses simple returns (consistent with the P&L leg).
    - Risk-free: pass a decimal Series (recommended, causal historical rf) or
      a scalar to make an explicit constant-rate assumption.
    - Views: ``view_mode='trailing_momentum'`` recomputes ``Q`` from trailing
      returns at each rebalance (never forward-looking). ``view_mode='fixed'``
      is available only when explicitly requested and must pass ``Q``.
    - Costs: one-way ``cost_bps`` is charged on entry and on every rebalance
      against the drifted pre-trade weights; weights drift between rebalances
      rather than resetting for free every day.
    """
    if view_mode not in {"trailing_momentum", "fixed", "none"}:
        raise ValueError("view_mode must be 'trailing_momentum', 'fixed' or 'none'.")
    if view_mode == "fixed" and (P is None or Q is None):
        raise ValueError("view_mode='fixed' requires P and Q.")
    if view_mode == "trailing_momentum" and Q is not None:
        raise ValueError(
            "Q was supplied with causal trailing views; pass Q=None or "
            "explicitly choose view_mode='fixed'."
        )
    if view_mode == "none" and P is not None:
        raise ValueError("view_mode='none' does not accept P.")

    simple_df = np.expm1(log_returns_df)
    dates = pd.DatetimeIndex(log_returns_df.index)
    assets = log_returns_df.columns.to_numpy()
    n_obs = len(log_returns_df)
    if n_obs <= est_window:
        raise ValueError("Not enough observations for the requested estimation window.")
    if risk_free_rate is None:
        raise ValueError("risk_free_rate is required.")
    annual_rf = (
        risk_free_rate.astype(float).reindex(dates).ffill().fillna(RISK_FREE_FALLBACK)
        if isinstance(risk_free_rate, pd.Series)
        else pd.Series(float(risk_free_rate), index=dates, dtype=float)
    )
    annual_rf = annual_rf.clip(*RISK_FREE_CLAMP)

    oos_parts: list[pd.Series] = []
    weight_rows: list[pd.Series] = []
    weight_dates: list[pd.Timestamp] = []
    turnover_records: list[tuple[pd.Timestamp, float]] = []
    prev_w = np.zeros(len(assets), dtype=float)
    prev_cash = 1.0
    cost_rate = max(0.0, float(cost_bps)) / 10_000.0

    pos = est_window
    while pos < n_obs:
        train_log = log_returns_df.iloc[pos - est_window : pos]
        train_simple = simple_df.iloc[pos - est_window : pos]
        cov_ann = train_simple.cov().to_numpy() * TRADING_DAYS
        rf_t = float(annual_rf.loc[dates[pos]])

        if view_mode == "none" or P is None:
            eq = np.full(len(assets), 1.0 / len(assets))
            bl_r = rf_t + risk_aversion * (cov_ann @ eq)
        else:
            Q_t = (
                _trailing_momentum_views(train_simple, P, rf_t, view_window)
                if view_mode == "trailing_momentum"
                else np.asarray(Q, dtype=float)
            )
            bl_r, _ = black_litterman_expected_returns(
                cov_matrix=cov_ann,
                risk_free_rate=rf_t,
                P=P,
                Q=Q_t,
                risk_aversion=risk_aversion,
                tau=tau,
                view_confidences=view_confidences,
            )
        x0 = prev_w if prev_w.sum() > 0 else np.full(len(assets), 1.0 / len(assets))
        w = max_sharpe_weights(
            bl_r, cov_ann, rf_t, max_weight=max_weight, initial_weights=x0
        )

        cash_new = max(0.0, 1.0 - float(w.sum()))
        turnover = float(0.5 * (np.abs(w - prev_w).sum() + abs(cash_new - prev_cash)))
        turnover_records.append((dates[pos], turnover))

        end = min(pos + rebal_step, n_obs)
        seg_ret = np.empty(end - pos, dtype=float)
        w_cur = w.copy()
        cash_cur = cash_new
        for offset, i in enumerate(range(pos, end)):
            r_vec = simple_df.iloc[i].to_numpy(dtype=float)
            rf_d = float((1.0 + annual_rf.loc[dates[i]]) ** (1.0 / TRADING_DAYS) - 1.0)
            pre_cost = float(w_cur @ r_vec + cash_cur * rf_d)
            seg_ret[offset] = pre_cost - (cost_rate * turnover if offset == 0 else 0.0)
            growth = 1.0 + pre_cost
            if growth > 0:
                w_cur = w_cur * (1.0 + r_vec) / growth
                cash_cur = cash_cur * (1.0 + rf_d) / growth

        oos_parts.append(pd.Series(seg_ret, index=dates[pos:end], name="strategy"))
        weight_rows.append(pd.Series(w, index=assets, name=dates[pos]))
        weight_dates.append(dates[pos])
        prev_w, prev_cash = w_cur, cash_cur
        pos = end

    oos_returns = pd.concat(oos_parts).sort_index()
    weights_history = pd.DataFrame(weight_rows, index=pd.DatetimeIndex(weight_dates))
    turnover = pd.Series(
        [t for _, t in turnover_records],
        index=pd.DatetimeIndex([d for d, _ in turnover_records]),
        name="one_way_turnover",
    )
    return oos_returns, weights_history, turnover


def oos_performance_summary(
    returns: pd.Series, risk_free_rate: float | pd.Series
) -> dict[str, float]:
    """Annualized out-of-sample summary; Sharpe uses arithmetic daily excess."""
    n = len(returns)
    ending_wealth = float((1.0 + returns).prod())
    ann_return = ending_wealth ** (TRADING_DAYS / n) - 1.0 if n > 0 else np.nan
    ann_vol = float(returns.std(ddof=1) * np.sqrt(TRADING_DAYS))
    sharpe = sharpe_from_returns(returns, risk_free_rate)
    dd_stats = max_drawdown_stats(returns)
    return {
        "OOS Ann. Return": float(ann_return),
        "OOS Ann. Volatility": ann_vol,
        "OOS Sharpe": float(sharpe),
        "Max Drawdown": dd_stats["Max Drawdown"],
        "Max DD Duration (days)": dd_stats["Max DD Duration (days)"],
    }


def horizon_risk_free_simple(rate: float, horizon: int, trading_days: int = TRADING_DAYS) -> float:
    """Compound the annual risk-free rate to a simple horizon return."""
    return float((1.0 + rate) ** (horizon / trading_days) - 1.0)
