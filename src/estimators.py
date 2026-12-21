"""Shared expected-return and covariance estimators for Phase 5/6.

All functions are deterministic and research-only.  Returns are daily unless a
function name says otherwise; covariance functions annualise by ``252`` by
default to match the construction lab.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy import linalg
from sklearn.covariance import LedoitWolf


TRADING_DAYS = 252


def james_stein_expected_returns(
    returns_df: pd.DataFrame,
    annualization: int = TRADING_DAYS,
) -> pd.Series:
    """Annualized James-Stein means shrunk toward the cross-sectional mean."""
    mu_daily = returns_df.mean()
    se2_daily = returns_df.var(ddof=1) / max(len(returns_df), 1)
    target = float(mu_daily.mean())
    k = len(mu_daily)
    denom = float(((mu_daily - target) ** 2).sum())
    if k > 3 and denom > 0:
        shrinkage = min(1.0, max(0.0, float((k - 3) * se2_daily.mean() / denom)))
    else:
        shrinkage = 0.0
    shrunk = (1.0 - shrinkage) * mu_daily + shrinkage * target
    return (shrunk * annualization).rename("james_stein_mean")


def capm_implied_expected_returns(
    returns_df: pd.DataFrame,
    market_returns: pd.Series,
    rf_daily: pd.Series,
    rf_annual: float,
    equity_risk_premium: float,
) -> pd.Series:
    """CAPM total expected returns from daily betas and an equity-premium input."""
    data = returns_df.join(market_returns.rename("market"), how="inner")
    rf = rf_daily.reindex(data.index).ffill().fillna(0.0)
    excess_assets = data.drop(columns="market").sub(rf, axis=0)
    excess_market = data["market"] - rf
    market_var = float(excess_market.var(ddof=1))
    if market_var <= 0:
        raise ValueError("Market excess-return variance must be positive.")
    betas = excess_assets.apply(
        lambda column: float(column.cov(excess_market) / market_var)
    )
    return (float(rf_annual) + betas * float(equity_risk_premium)).rename("capm_mean")


def empirical_bayes_means(
    monthly_returns: pd.DataFrame,
    sectors: pd.Series,
    min_sector_size: int = 3,
    annualization: int = 12,
) -> pd.DataFrame:
    """Empirical-Bayes normal means with MoM positive-part tau^2.

    The between-stock prior variance ``tau2`` is estimated by method of moments
    ``max(0, var(sample_means, ddof=1) - mean(se_i^2))``.  Sector pooling is
    used only when a sector has at least ``min_sector_size`` names; otherwise
    the prior for that stock is the grand mean.  A positive-part corrected
    ``tau2 = 0`` means all stocks shrink to their group/grand prior.
    """
    tickers = list(monthly_returns.columns)
    sector_series = pd.Series(sectors, dtype="object").reindex(tickers)
    if sector_series.isna().any():
        sector_series = sector_series.fillna("Unknown")

    means = monthly_returns.mean()
    variances = monthly_returns.var(ddof=1)
    counts = monthly_returns.count().clip(lower=1)
    se2 = variances / counts
    grand_mean = float(means.mean())
    total_var = float(means.var(ddof=1)) if len(means) > 1 else 0.0
    mean_se2 = float(se2.mean()) if len(se2) else 0.0
    tau2 = max(0.0, total_var - mean_se2)

    sector_counts = sector_series.value_counts()
    sector_means = means.groupby(sector_series).mean()
    sector_prior = {
        sector: (
            float(sector_means[sector])
            if int(sector_counts[sector]) >= int(min_sector_size)
            else grand_mean
        )
        for sector in sector_means.index
    }

    rows: list[dict[str, Any]] = []
    for ticker in tickers:
        sector = sector_series[ticker]
        prior_mean = float(sector_prior[sector])
        group_n = int(sector_counts[sector])
        shrink_weight = (
            float(tau2 / (tau2 + float(se2[ticker])))
            if (tau2 + float(se2[ticker])) > 0
            else 0.0
        )
        posterior = shrink_weight * float(means[ticker]) + (1.0 - shrink_weight) * prior_mean
        rows.append(
            {
                "ticker": ticker,
                "sector": sector,
                "pooling_group": sector if group_n >= int(min_sector_size) else "Grand mean",
                "group_n": group_n,
                "sample_mean_ann": float(means[ticker] * annualization),
                "sector_prior_ann": float(prior_mean * annualization),
                "shrink_weight_sample": shrink_weight,
                "posterior_mean_ann": float(posterior * annualization),
                "se2_monthly": float(se2[ticker]),
            }
        )
    table = pd.DataFrame(rows).set_index("ticker")
    table.attrs.update(
        {
            "method": "empirical Bayes normal means (MoM positive-part tau^2)",
            "min_sector_size": int(min_sector_size),
            "tau2_monthly": float(tau2),
            "tau2_ann": float(tau2 * annualization**2),
            "total_var_monthly": float(total_var),
            "mean_se2_monthly": float(mean_se2),
            "grand_mean_ann": float(grand_mean * annualization),
            "n_obs_months": int(monthly_returns.shape[0]),
        }
    )
    return table


def hierarchical_bayesian_means(
    monthly_returns: pd.DataFrame,
    sectors: pd.Series,
    sector_k: float = 2.0,
    min_sector_size: int = 3,
) -> pd.DataFrame:
    """Backward-compatible wrapper around :func:`empirical_bayes_means`.

    ``sector_k`` is accepted for compatibility with earlier Phase 5/6 calls but
    the corrected estimator uses the MoM ``tau2`` rule and only pools sectors
    with at least ``min_sector_size`` names.
    """
    full = empirical_bayes_means(
        monthly_returns,
        sectors,
        min_sector_size=int(min_sector_size),
    )
    table = full[
        [
            "sector",
            "sample_mean_ann",
            "sector_prior_ann",
            "shrink_weight_sample",
            "posterior_mean_ann",
        ]
    ].copy()
    table.attrs.update(full.attrs)
    table.attrs["sector_k_compat"] = float(sector_k)
    return table


def load_or_estimate_hierarchical_means(
    path: str | Path,
    monthly_returns: pd.DataFrame | None = None,
    sectors: pd.Series | None = None,
    sector_k: float = 2.0,
    train_end: str = "2021-12-31",
    force_estimate: bool = False,
) -> tuple[pd.DataFrame, dict[str, Any], str]:
    """Load saved Phase 6 empirical-Bayes means or estimate and persist them."""
    result_path = Path(path)
    if result_path.exists() and not force_estimate:
        payload = json.loads(result_path.read_text())
        table = pd.DataFrame(payload["rows"]).set_index("ticker")
        return table, payload, "loaded"
    if monthly_returns is None or sectors is None:
        raise FileNotFoundError(
            f"{result_path} does not exist and no monthly_returns/sectors were provided."
        )
    train = monthly_returns.loc[monthly_returns.index <= pd.Timestamp(train_end)]
    table = empirical_bayes_means(train, sectors, min_sector_size=3)
    payload = {
        "stage": "phase6_empirical_bayes_means",
        "method": table.attrs["method"],
        "frequency": "monthly",
        "train_end": train_end,
        "min_sector_size": int(table.attrs["min_sector_size"]),
        "tau2_monthly": float(table.attrs["tau2_monthly"]),
        "tau2_ann": float(table.attrs["tau2_ann"]),
        "total_var_monthly": float(table.attrs["total_var_monthly"]),
        "mean_se2_monthly": float(table.attrs["mean_se2_monthly"]),
        "grand_mean_ann": float(table.attrs["grand_mean_ann"]),
        "n_obs_months": int(train.shape[0]),
        "rows": table.reset_index().to_dict(orient="records"),
    }
    result_path.parent.mkdir(parents=True, exist_ok=True)
    result_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    return table, payload, "estimated"


def diagonal_shrinkage_covariance(
    returns_df: pd.DataFrame,
    prior_strength: float = 24.0,
    annualization: int = TRADING_DAYS,
) -> pd.DataFrame:
    """Inverse-Wishart analogue shrinking off-diagonals toward diagonal sample cov."""
    assets = list(returns_df.columns)
    sample = returns_df.cov().to_numpy(dtype=float)
    t = len(returns_df)
    prior = np.diag(np.diag(sample))
    cov = (float(prior_strength) * prior + float(t) * sample) / (
        float(prior_strength) + float(t)
    )
    cov = 0.5 * (cov + cov.T) * annualization
    return pd.DataFrame(cov, index=assets, columns=assets)


def ledoit_wolf_covariance(
    returns_df: pd.DataFrame,
    annualization: int = TRADING_DAYS,
) -> pd.DataFrame:
    """Ledoit-Wolf shrunk covariance, annualised."""
    assets = list(returns_df.columns)
    cov = LedoitWolf().fit(returns_df.to_numpy(dtype=float)).covariance_ * annualization
    return pd.DataFrame(0.5 * (cov + cov.T), index=assets, columns=assets)


def factor_structured_covariance(
    returns_df: pd.DataFrame,
    n_factors: int = 3,
    prior_strength: float = 24.0,
    annualization: int = TRADING_DAYS,
) -> pd.DataFrame:
    """Factor-structured prior plus diagonal idiosyncratic covariance.

    The daily sample covariance is decomposed into its top ``n_factors``
    eigen-components plus a diagonal residual.  The posterior is the
    pseudo-inverse-Wishart-style convex combination of that prior and the full
    sample covariance.
    """
    assets = list(returns_df.columns)
    sample = returns_df.cov().to_numpy(dtype=float)
    t = len(returns_df)
    k = max(1, min(int(n_factors), len(assets)))
    eigvals, eigvecs = np.linalg.eigh(0.5 * (sample + sample.T))
    order = np.argsort(eigvals)[::-1]
    eigvals = np.clip(eigvals[order], 0.0, None)
    eigvecs = eigvecs[:, order]
    factor_cov = eigvecs[:, :k] @ np.diag(eigvals[:k]) @ eigvecs[:, :k].T
    idio = np.maximum(np.diag(sample - factor_cov), 1e-12)
    prior = factor_cov + np.diag(idio)
    cov = (float(prior_strength) * prior + float(t) * sample) / (
        float(prior_strength) + float(t)
    )
    cov = 0.5 * (cov + cov.T) * annualization
    return pd.DataFrame(cov, index=assets, columns=assets)


def bayesian_covariance_estimators(
    returns_df: pd.DataFrame,
    n_factors: int = 3,
    prior_strength: float = 24.0,
) -> dict[str, pd.DataFrame]:
    """The three covariance estimators compared in Phase 6."""
    return {
        "Diagonal shrink": diagonal_shrinkage_covariance(
            returns_df, prior_strength=prior_strength
        ),
        "Ledoit-Wolf": ledoit_wolf_covariance(returns_df),
        "Factor prior": factor_structured_covariance(
            returns_df, n_factors=n_factors, prior_strength=prior_strength
        ),
    }


def covariance_daily_losses(
    forecast_cov: pd.DataFrame,
    realized_returns: pd.DataFrame,
    loss: str = "frobenius",
    annualization: int = TRADING_DAYS,
) -> pd.Series:
    """Daily covariance forecast loss against outer-product realised covariance."""
    assets = list(realized_returns.columns)
    sigma = forecast_cov.reindex(index=assets, columns=assets).to_numpy(dtype=float)
    sigma = sigma / annualization
    arr = realized_returns.to_numpy(dtype=float)
    diff = np.einsum("ti,tj->tij", arr, arr) - sigma[None, :, :]
    if loss == "frobenius":
        vals = np.sqrt(np.sum(diff**2, axis=(1, 2)))
    elif loss == "mse":
        vals = np.mean(diff**2, axis=(1, 2))
    else:
        raise ValueError(f"Unknown covariance loss: {loss}")
    return pd.Series(vals, index=realized_returns.index, name=f"cov_{loss}_loss")


def covariance_oos_summary(
    train_returns: pd.DataFrame,
    test_returns: pd.DataFrame,
    estimators: dict[str, pd.DataFrame] | None = None,
    baseline: str = "Ledoit-Wolf",
) -> tuple[pd.DataFrame, dict[str, pd.Series]]:
    """Evaluate covariance matrices on test realised cov and min-var vol."""
    if estimators is None:
        estimators = bayesian_covariance_estimators(train_returns)
    from src.optimizers import min_variance_weights

    target = test_returns.cov().to_numpy(dtype=float) * TRADING_DAYS
    rows: list[dict[str, Any]] = []
    losses: dict[str, pd.Series] = {}
    for name, cov in estimators.items():
        sigma = cov.reindex(index=train_returns.columns, columns=train_returns.columns)
        diff = sigma.to_numpy(dtype=float) - target
        frob = float(np.linalg.norm(diff, ord="fro"))
        rel_frob = frob / max(float(np.linalg.norm(target, ord="fro")), 1e-18)
        w = min_variance_weights(sigma, max_weight=1.0).reindex(test_returns.columns)
        port = test_returns @ w.to_numpy(dtype=float)
        realized_vol = float(port.std(ddof=1) * np.sqrt(TRADING_DAYS))
        daily = covariance_daily_losses(sigma, test_returns)
        losses[name] = daily
        rows.append(
            {
                "estimator": name,
                "frobenius_to_test_cov": frob,
                "relative_frobenius": rel_frob,
                "minvar_realized_vol": realized_vol,
                "mean_daily_frobenius": float(daily.mean()),
            }
        )
    summary = pd.DataFrame(rows).set_index("estimator")
    if baseline in summary.index:
        summary["frob_improvement_vs_baseline"] = (
            summary.loc[baseline, "frobenius_to_test_cov"] - summary["frobenius_to_test_cov"]
        )
        summary["vol_improvement_vs_baseline"] = (
            summary.loc[baseline, "minvar_realized_vol"] - summary["minvar_realized_vol"]
        )
    return summary, losses
