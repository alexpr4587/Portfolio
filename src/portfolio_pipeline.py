"""Reusable quantitative portfolio research mechanics for my notebook.

I keep data preparation, estimation, optimisation, simulation, backtesting,
table building, and chart styling here so my notebook stays focused on my
research choices, model inputs, and high-level analysis calls.
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.lines import Line2D
from scipy import stats

from src.portfolio_engine import (
    CONFIDENCE_LEVELS,
    MAX_WEIGHT,
    RISK_FREE_FALLBACK,
    TRADING_DAYS,
    _regularized_cholesky,
    black_litterman_expected_returns,
    build_tail_risk_table,
    distribution_diagnostics,
    drawdown_series,
    expected_return,
    fetch_adj_close,
    format_tail_table,
    get_risk_free_rate,
    historical_horizon_asset_simple_returns,
    historical_performance_summary,
    horizon_risk_free_simple,
    inverse_volatility_weights,
    max_drawdown_stats,
    max_sharpe_cvar_constrained,
    max_sharpe_weights,
    min_variance_portfolio_weights,
    neg_sharpe_ratio,
    oos_performance_summary,
    parametric_daily_cvar,
    parametric_var_cvar,
    rolling_average_pairwise_correlation,
    sample_var_cvar,
    sharpe_ratio,
    simulate_bootstrap_asset_returns,
    simulate_cholesky_asset_returns,
    standard_deviation,
    walk_forward_backtest,
)

# My warm, low-contrast palette for calm and readable research charts.
PALETTE = {
    "ink": "#30363b",
    "charcoal": "#4f565c",
    "sage": "#6f8f83",
    "teal": "#5f8484",
    "terracotta": "#c98467",
    "ochre": "#c7aa74",
    "slate": "#8195ab",
    "rose": "#b7848c",
    "sand": "#efe7da",
    "ivory": "#faf7f0",
    "panel": "#fffdf8",
    "grid": "#e5ddd0",
    "muted": "#9b948a",
}
PORTFOLIO_COLORS = {
    "SLSQP + Black-Litterman": PALETTE["terracotta"],
    "Minimum Variance": PALETTE["sage"],
    "Inverse-Volatility": PALETTE["ochre"],
    "Equal-Weight": PALETTE["slate"],
    "SPY": PALETTE["muted"],
    "SLSQP + CVaR-99 Constraint": PALETTE["rose"],
}
COZY_DIV = LinearSegmentedColormap.from_list(
    "cozy_div", [PALETTE["sage"], PALETTE["ivory"], PALETTE["terracotta"]]
)


def apply_research_style() -> None:
    """Apply my warm editorial matplotlib/seaborn theme."""
    sns.set_theme(style="whitegrid", context="notebook")
    plt.rcParams.update(
        {
            "figure.facecolor": PALETTE["ivory"],
            "axes.facecolor": PALETTE["panel"],
            "savefig.facecolor": PALETTE["ivory"],
            "axes.edgecolor": PALETTE["ink"],
            "axes.labelcolor": PALETTE["ink"],
            "axes.titlecolor": PALETTE["ink"],
            "axes.titlesize": 12.5,
            "axes.titleweight": "semibold",
            "axes.labelsize": 10.5,
            "xtick.color": PALETTE["charcoal"],
            "ytick.color": PALETTE["charcoal"],
            "grid.color": PALETTE["grid"],
            "grid.linewidth": 0.8,
            "grid.linestyle": ":",
            "grid.alpha": 0.7,
            "axes.axisbelow": True,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "legend.frameon": False,
            "figure.dpi": 120,
        }
    )


# ---------------------------------------------------------------------------
# Data preparation and diagnostics
# ---------------------------------------------------------------------------
def prepare_returns(
    adj_close_df: pd.DataFrame, trading_days: int = TRADING_DAYS
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Build daily log returns, exact simple returns, and simple-return covariance.

    Covariance uses simple returns so the risk model matches the simple-return
    P&L leg (``expm1(log_returns)``); log and simple covariance differ slightly.
    """
    log_returns = np.log(adj_close_df / adj_close_df.shift(1)).dropna()
    simple_returns = np.expm1(log_returns)
    cov_matrix = simple_returns.cov() * trading_days
    return log_returns, simple_returns, cov_matrix


def correlation_matrices(
    log_returns: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Compute my Pearson correlation, Spearman correlation, and their difference."""
    pearson_corr = log_returns.corr(method="pearson")
    spearman_corr = log_returns.corr(method="spearman")
    corr_diff = pearson_corr - spearman_corr
    return pearson_corr, spearman_corr, corr_diff


def mean_off_diagonal(corr_matrix: pd.DataFrame) -> float:
    """Average the off-diagonal entries of my correlation matrix."""
    values = corr_matrix.to_numpy()
    mask = ~np.eye(values.shape[0], dtype=bool)
    return float(values[mask].mean())


def build_returns_comparison(
    tickers: tuple[str, ...] | list[str],
    hist_returns: np.ndarray,
    eq_returns: np.ndarray,
    bl_returns: np.ndarray,
) -> pd.DataFrame:
    """Tabulate historical, equilibrium, and posterior expected returns."""
    return pd.DataFrame(
        {
            "Historical Mean": hist_returns,
            "BL Equilibrium (Prior)": eq_returns,
            "BL Posterior (Final)": bl_returns,
        },
        index=list(tickers),
    )


# ---------------------------------------------------------------------------
# Portfolio construction and summaries
# ---------------------------------------------------------------------------
def build_reference_portfolios(
    tickers: tuple[str, ...] | list[str],
    cov_matrix: pd.DataFrame | np.ndarray,
    simple_returns: pd.DataFrame,
    optimal_weights: np.ndarray,
    bl_returns: np.ndarray,
    risk_free_rate: float,
    max_weight: float = MAX_WEIGHT,
) -> tuple[dict[str, np.ndarray], dict[str, float] | None]:
    """Build my max-Sharpe portfolio, reference baselines, and optional CVaR variant."""
    min_variance_weights = min_variance_portfolio_weights(
        cov_matrix, max_weight=max_weight
    )
    inverse_vol_weights = inverse_volatility_weights(cov_matrix)
    equal_weights = np.full(len(tickers), 1.0 / len(tickers))
    spy_weights = np.array([1.0 if t == "SPY" else 0.0 for t in tickers])

    portfolios: dict[str, np.ndarray] = {
        "SLSQP + Black-Litterman": optimal_weights,
        "Minimum Variance": min_variance_weights,
        "Inverse-Volatility": inverse_vol_weights,
        "Equal-Weight": equal_weights,
        "SPY": spy_weights,
    }

    daily_scenarios = simple_returns.to_numpy()
    unconstrained_param_cvar99 = parametric_daily_cvar(
        optimal_weights, daily_scenarios, alpha=0.99
    )
    cvar_limit = max(0.005, 0.85 * unconstrained_param_cvar99)
    cvar_info: dict[str, float] | None = None
    try:
        cvar_constrained_weights = max_sharpe_cvar_constrained(
            exp_returns=bl_returns,
            cov_matrix=cov_matrix,
            risk_free_rate=risk_free_rate,
            scenario_returns=daily_scenarios,
            cvar_limit=cvar_limit,
            alpha=0.99,
            max_weight=max_weight,
        )
        constrained_param_cvar99 = parametric_daily_cvar(
            cvar_constrained_weights, daily_scenarios, alpha=0.99
        )
        portfolios["SLSQP + CVaR-99 Constraint"] = cvar_constrained_weights
        cvar_info = {
            "limit": float(cvar_limit),
            "unconstrained": float(unconstrained_param_cvar99),
            "constrained": float(constrained_param_cvar99),
        }
    except Exception as exc:
        warnings.warn(f"CVaR-constrained portfolio skipped: {exc}", RuntimeWarning)

    return portfolios, cvar_info


def compute_portfolio_returns(
    simple_returns: pd.DataFrame, portfolios: dict[str, np.ndarray]
) -> pd.DataFrame:
    """Compute daily portfolio simple returns for every weight vector."""
    return pd.DataFrame(
        {
            name: simple_returns.to_numpy() @ weights
            for name, weights in portfolios.items()
        },
        index=simple_returns.index,
    )


def rolling_volatility(
    portfolio_returns: pd.DataFrame, window: int, trading_days: int = TRADING_DAYS
) -> pd.DataFrame:
    """Annualised rolling volatility for each portfolio column."""
    return portfolio_returns.rolling(window).std() * np.sqrt(trading_days)


def build_drawdown_summary(portfolio_returns: pd.DataFrame) -> pd.DataFrame:
    """Maximum drawdown and underwater duration for every portfolio."""
    return pd.DataFrame(
        {
            name: max_drawdown_stats(portfolio_returns[name])
            for name in portfolio_returns.columns
        }
    ).T


def build_portfolio_summary(
    portfolios: dict[str, np.ndarray],
    portfolio_returns: pd.DataFrame,
    bl_returns: np.ndarray,
    cov_matrix: pd.DataFrame | np.ndarray,
    risk_free_rate: float,
    portfolio_diag: pd.DataFrame,
) -> pd.DataFrame:
    """Combine my BL expectations and realised performance diagnostics."""
    summary_rows: dict[str, dict[str, float]] = {}
    for name, weights in portfolios.items():
        hist_stats = historical_performance_summary(
            portfolio_returns[name], risk_free_rate
        )
        dd_stats = max_drawdown_stats(portfolio_returns[name])
        diag = portfolio_diag.loc[name]
        summary_rows[name] = {
            "BL Expected Return": expected_return(weights, bl_returns),
            "BL Expected Volatility": standard_deviation(weights, cov_matrix),
            "BL Sharpe": sharpe_ratio(
                weights, bl_returns, cov_matrix, risk_free_rate
            ),
            **hist_stats,
            "Max Drawdown": dd_stats["Max Drawdown"],
            "Max DD Duration (days)": dd_stats["Max DD Duration (days)"],
            "Skewness": float(diag["Skewness"]),
            "Excess Kurtosis": float(diag["Excess Kurtosis"]),
            "JB p-value": float(diag["JB p-value"]),
        }
    return pd.DataFrame(summary_rows).T


# ---------------------------------------------------------------------------
# Monte Carlo and tail-risk helpers
# ---------------------------------------------------------------------------
def simulate_multi_horizon_mc(
    log_returns: pd.DataFrame,
    horizons: dict[str, int],
    n_sims: int,
    seed: int,
    block_size: int = 5,
) -> dict[tuple[str, int], np.ndarray]:
    """Run my Cholesky and block-bootstrap simulations for each horizon."""
    mc_asset_returns: dict[tuple[str, int], np.ndarray] = {}
    for label, horizon in horizons.items():
        print(
            f"Simulating {label} horizon ({horizon} trading days), "
            f"N_SIMS={n_sims:,} ..."
        )
        mc_asset_returns[("Cholesky", horizon)] = simulate_cholesky_asset_returns(
            log_returns, horizon, n_sims, rng=np.random.default_rng(seed + horizon)
        )
        mc_asset_returns[("Bootstrap", horizon)] = simulate_bootstrap_asset_returns(
            log_returns,
            horizon,
            n_sims,
            rng=np.random.default_rng(seed + 1000 + horizon),
            block_size=block_size,
        )
        print(f"  done: Cholesky & Bootstrap ({label})")
    return mc_asset_returns


def build_mc_summary(
    mc_asset_returns: dict[tuple[str, int], np.ndarray],
    horizons: dict[str, int],
    weights: np.ndarray,
    risk_free_rate: float,
    trading_days: int = TRADING_DAYS,
) -> pd.DataFrame:
    """Summarise horizon return percentiles and loss probabilities for my portfolio."""
    w = np.asarray(weights, dtype=float)
    rows = []
    for label, horizon in horizons.items():
        rf_horizon = horizon_risk_free_simple(risk_free_rate, horizon, trading_days)
        for engine in ("Cholesky", "Bootstrap"):
            port_sims = mc_asset_returns[(engine, horizon)] @ w
            pct = np.percentile(port_sims, [5, 25, 50, 75, 95]) * 100.0
            rows.append(
                {
                    "Engine": engine,
                    "Horizon": label,
                    "P5 (%)": pct[0],
                    "P25 (%)": pct[1],
                    "Median (%)": pct[2],
                    "P75 (%)": pct[3],
                    "P95 (%)": pct[4],
                    "Prob Loss (%)": float(np.mean(port_sims < 0.0) * 100.0),
                    "Prob < Risk-Free (%)": float(
                        np.mean(port_sims < rf_horizon) * 100.0
                    ),
                }
            )
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Walk-forward and VaR exception helpers
# ---------------------------------------------------------------------------
def build_oos_strategies(
    oos_returns: pd.Series,
    simple_returns: pd.DataFrame,
    equal_weights: np.ndarray,
) -> dict[str, pd.Series]:
    """Create my out-of-sample strategy return series."""
    oos_simple = simple_returns.loc[oos_returns.index]
    oos_equal = pd.Series(
        oos_simple.to_numpy() @ equal_weights,
        index=oos_returns.index,
        name="Equal-Weight",
    )
    oos_spy = oos_simple["SPY"].rename("SPY")
    return {
        "SLSQP Walk-Forward": oos_returns,
        "Equal-Weight": oos_equal,
        "SPY": oos_spy,
    }


def build_oos_summary_table(
    oos_strategies: dict[str, pd.Series],
    risk_free_rate: float,
    wf_turnover: pd.Series,
    rebal_step: int,
    trading_days: int = TRADING_DAYS,
) -> pd.DataFrame:
    """Build my out-of-sample performance and turnover comparison table."""
    avg_turnover = float(wf_turnover.dropna().mean())
    ann_turnover = avg_turnover * trading_days / rebal_step
    rows = {}
    for name, ret in oos_strategies.items():
        record = oos_performance_summary(ret, risk_free_rate)
        if name == "SLSQP Walk-Forward":
            record["Avg One-Way Turnover / Rebalance"] = avg_turnover
            record["Annualized Turnover"] = ann_turnover
        else:
            record["Avg One-Way Turnover / Rebalance"] = np.nan
            record["Annualized Turnover"] = np.nan
        rows[name] = record
    return pd.DataFrame(rows).T


@dataclass
class VarExceptionResult:
    """My rolling historical 99% VaR exception-test results."""

    var_99: pd.Series
    valid: pd.Series
    exceptions: pd.Series
    n_valid: int
    n_breaches: int
    observed_rate: float
    expected_rate: float
    expected_breaches: float


def run_rolling_var_exception_test(
    oos_returns: pd.Series,
    window: int = 252,
    min_periods: int = 126,
    quantile: float = 0.01,
) -> VarExceptionResult:
    """Run my lagged rolling historical VaR exception test on OOS returns."""
    rolling_q = (
        oos_returns.rolling(window=window, min_periods=min_periods)
        .quantile(quantile)
        .shift(1)
    )
    var_99 = (-rolling_q).rename("VaR_99")
    valid = var_99.notna()
    exceptions = (oos_returns < -var_99) & valid
    n_valid = int(valid.sum())
    n_breaches = int(exceptions.sum())
    observed_rate = n_breaches / n_valid if n_valid > 0 else np.nan
    expected_rate = quantile
    expected_breaches = expected_rate * n_valid
    return VarExceptionResult(
        var_99=var_99,
        valid=valid,
        exceptions=exceptions,
        n_valid=n_valid,
        n_breaches=n_breaches,
        observed_rate=float(observed_rate),
        expected_rate=float(expected_rate),
        expected_breaches=float(expected_breaches),
    )


# ---------------------------------------------------------------------------
# Warm, focused chart helpers
# ---------------------------------------------------------------------------
def plot_correlation_heatmaps(
    pearson_corr: pd.DataFrame, corr_diff: pd.DataFrame
) -> plt.Figure:
    """Plot my Pearson correlation and Pearson-minus-Spearman heatmaps."""
    diff_limit = max(float(np.nanmax(np.abs(corr_diff.to_numpy()))), 0.01)
    fig, axes = plt.subplots(1, 2, figsize=(13, 5.2))
    for ax, (matrix, title, limit) in zip(
        axes,
        [
            (pearson_corr, "Pearson correlation", None),
            (corr_diff, "Pearson minus Spearman", diff_limit),
        ],
    ):
        vmin, vmax = (-1, 1) if limit is None else (-limit, limit)
        sns.heatmap(
            matrix,
            ax=ax,
            annot=True,
            fmt=".2f",
            cmap=COZY_DIV,
            vmin=vmin,
            vmax=vmax,
            center=0,
            square=True,
            linewidths=0.6,
            linecolor=PALETTE["panel"],
            annot_kws={"fontsize": 8},
            cbar_kws={"shrink": 0.78},
        )
        ax.set_title(title)
        ax.tick_params(axis="x", rotation=35)
        ax.tick_params(axis="y", rotation=0)
    fig.tight_layout()
    return fig


def plot_optimal_weights(
    tickers: tuple[str, ...] | list[str],
    weights: np.ndarray,
    max_weight: float = MAX_WEIGHT,
) -> plt.Figure:
    """Plot my Black-Litterman max-Sharpe weights against the position cap."""
    fig, ax = plt.subplots(figsize=(11, 5.0))
    bars = ax.bar(
        list(tickers),
        weights,
        color=PALETTE["terracotta"],
        edgecolor=PALETTE["panel"],
        linewidth=1.0,
        alpha=0.92,
    )
    for bar, value in zip(bars, weights):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + 0.008,
            f"{value:.1%}",
            ha="center",
            va="bottom",
            fontsize=9.5,
            color=PALETTE["ink"],
        )
    ax.axhline(
        max_weight,
        color=PALETTE["sage"],
        linestyle="--",
        linewidth=1.3,
        alpha=0.9,
    )
    ax.text(
        len(tickers) - 0.45,
        max_weight + 0.006,
        f"{max_weight:.0%} cap",
        ha="right",
        va="bottom",
        fontsize=9,
        color=PALETTE["sage"],
    )
    ax.set_title("My Black-Litterman max-Sharpe weights")
    ax.set_xlabel("Asset")
    ax.set_ylabel("Portfolio weight")
    ax.set_ylim(0, max(max_weight + 0.08, float(np.max(weights)) + 0.08))
    ax.grid(axis="y")
    sns.despine(ax=ax)
    fig.tight_layout()
    return fig


def plot_rolling_volatility(
    rolling_vol: pd.DataFrame,
    names: list[str],
    window: int = 63,
) -> plt.Figure:
    """Plot rolling volatility for my selected portfolios."""
    fig, ax = plt.subplots(figsize=(12, 5.0))
    for name in names:
        color = PORTFOLIO_COLORS[name]
        series = rolling_vol[name].dropna()
        ax.plot(
            series.index,
            series * 100,
            color=color,
            linewidth=1.7,
            alpha=0.95,
            label=f"{name} (latest {series.iloc[-1]:.0%})",
        )
    ax.set_title(f"Rolling {window}-day volatility (annualised)")
    ax.set_ylabel("Volatility (%)")
    ax.set_xlabel("Date")
    ax.set_xlim(
        rolling_vol.index.min(), rolling_vol.index.max() + pd.Timedelta(days=30)
    )
    ax.grid(axis="y")
    ax.legend(loc="upper left", fontsize=8.5)
    sns.despine(ax=ax)
    fig.tight_layout()
    return fig


def plot_rolling_correlation(
    avg_corr_series: dict[int, pd.Series],
    full_sample_avg_corr: float,
    windows: tuple[int, ...] | list[int],
) -> plt.Figure:
    """Plot my rolling average pairwise correlation and full-sample baseline."""
    fig, ax = plt.subplots(figsize=(12, 5.0))
    colors = {
        windows[0]: PALETTE["sage"],
        windows[1]: PALETTE["terracotta"],
    }
    for w in windows:
        series = avg_corr_series[w]
        color = colors[w]
        ax.plot(
            series.index,
            series,
            color=color,
            linewidth=1.6,
            label=f"{w}-day average (latest {series.iloc[-1]:.2f})",
        )
    ax.axhline(
        full_sample_avg_corr,
        color=PALETTE["ink"],
        linestyle="--",
        linewidth=1.0,
        alpha=0.55,
        label=f"Full-sample average ({full_sample_avg_corr:.2f})",
    )
    ax.set_title("Rolling average pairwise correlation")
    ax.set_ylabel("Average correlation")
    ax.set_xlabel("Date")
    ax.set_xlim(
        avg_corr_series[windows[0]].index.min(),
        avg_corr_series[windows[0]].index.max() + pd.Timedelta(days=30),
    )
    ax.grid(axis="y")
    ax.legend(loc="upper left", fontsize=8.5)
    sns.despine(ax=ax)
    fig.tight_layout()
    return fig


def plot_drawdowns(
    portfolio_returns: pd.DataFrame,
    names: list[str],
) -> plt.Figure:
    """Plot historical drawdowns for my selected portfolios."""
    fig, ax = plt.subplots(figsize=(12, 5.0))
    for name in names:
        dd = drawdown_series(portfolio_returns[name]) * 100
        color = PORTFOLIO_COLORS[name]
        ax.plot(
            dd.index,
            dd,
            color=color,
            linewidth=1.7 if "SLSQP" in name else 1.2,
            alpha=0.95,
            label=name,
        )
    slsqp_dd = drawdown_series(portfolio_returns["SLSQP + Black-Litterman"]) * 100
    ax.fill_between(
        slsqp_dd.index, slsqp_dd, 0, color=PALETTE["terracotta"], alpha=0.12
    )
    trough_date = slsqp_dd.idxmin()
    ax.annotate(
        f"SLSQP trough {slsqp_dd.min():.1f}%",
        xy=(trough_date, slsqp_dd.min()),
        xytext=(-10, -28),
        textcoords="offset points",
        fontsize=8.5,
        color=PALETTE["terracotta"],
        arrowprops={"arrowstyle": "-", "color": PALETTE["terracotta"], "lw": 0.8},
    )
    ax.axhline(0, color=PALETTE["ink"], linewidth=0.8, alpha=0.6)
    ax.set_title("Historical drawdown: SLSQP vs benchmarks")
    ax.set_ylabel("Drawdown (%)")
    ax.set_xlabel("Date")
    ax.grid(axis="y")
    ax.legend(loc="lower left", fontsize=8.5)
    sns.despine(ax=ax)
    fig.tight_layout()
    return fig


def plot_simulated_horizon_distribution(
    mc_asset_returns: dict[tuple[str, int], np.ndarray],
    label: str,
    horizon: int,
    weights: np.ndarray,
) -> plt.Figure:
    """Plot my Cholesky and bootstrap horizon distributions with tail markers."""
    w = np.asarray(weights, dtype=float)
    fig, axes = plt.subplots(1, 2, figsize=(13, 5.0), sharey=False)
    engine_colors = {"Cholesky": PALETTE["slate"], "Bootstrap": PALETTE["sage"]}

    for ax, engine in zip(axes, ("Cholesky", "Bootstrap")):
        port_sims = mc_asset_returns[(engine, horizon)] @ w
        lo, hi = np.percentile(port_sims, [0.5, 99.5])
        color = engine_colors[engine]

        ax.hist(
            port_sims * 100.0,
            bins=65,
            density=True,
            color=color,
            alpha=0.22,
            edgecolor="none",
        )
        grid = np.linspace(lo, hi, 500)
        kde = stats.gaussian_kde(port_sims)(grid) / 100.0
        ax.plot(grid * 100.0, kde, color=color, linewidth=2.0)

        var95, _ = sample_var_cvar(port_sims, 0.95)
        var99, cvar99 = sample_var_cvar(port_sims, 0.99)
        markers = [
            (var95, "VaR 95%", PALETTE["ochre"], "--"),
            (var99, "VaR 99%", PALETTE["terracotta"], "--"),
            (cvar99, "CVaR 99%", PALETTE["rose"], "-"),
        ]
        handles: list[Line2D] = []
        for value, text, marker_color, linestyle in markers:
            x = -value * 100.0
            ax.axvline(
                x,
                color=marker_color,
                linestyle=linestyle,
                linewidth=1.5,
                alpha=0.95,
            )
            handles.append(
                Line2D(
                    [0],
                    [0],
                    color=marker_color,
                    linestyle=linestyle,
                    linewidth=1.5,
                    label=f"{text} {value:.1%}",
                )
            )

        ax.axvline(0, color=PALETTE["ink"], linewidth=0.8, alpha=0.55)
        ax.set_xlim(lo * 100.0, hi * 100.0)
        ax.set_title(f"{engine}: {label} horizon")
        ax.set_xlabel("Horizon simple return (%)")
        ax.set_ylabel("Density")
        ax.grid(axis="y")
        ax.legend(handles=handles, loc="upper right", fontsize=8)
        sns.despine(ax=ax)

    fig.suptitle(
        f"Simulated {label} returns — SLSQP + Black-Litterman",
        fontsize=13,
        fontweight="semibold",
        color=PALETTE["ink"],
    )
    fig.tight_layout()
    return fig


def plot_oos_growth(oos_strategies: dict[str, pd.Series]) -> plt.Figure:
    """Plot out-of-sample cumulative growth of $1 for my strategies."""
    colors = {
        "SLSQP Walk-Forward": PALETTE["terracotta"],
        "Equal-Weight": PALETTE["slate"],
        "SPY": PALETTE["muted"],
    }
    fig, ax = plt.subplots(figsize=(12, 5.0))
    wealth = None
    for name, ret in oos_strategies.items():
        wealth = (1.0 + ret).cumprod()
        color = colors[name]
        ax.plot(
            wealth.index,
            wealth,
            color=color,
            linewidth=1.8 if "SLSQP" in name else 1.3,
            alpha=0.95,
            label=f"{name} ({wealth.iloc[-1]:.2f}x)",
        )
    ax.axhline(1.0, color=PALETTE["ink"], linewidth=0.8, alpha=0.55)
    ax.set_title("Out-of-sample cumulative growth of $1")
    ax.set_ylabel("Growth of $1")
    ax.set_xlabel("Date")
    if wealth is not None:
        ax.set_xlim(
            wealth.index.min(), wealth.index.max() + pd.Timedelta(days=30)
        )
    ax.grid(axis="y")
    ax.legend(loc="upper left", fontsize=8.5)
    sns.despine(ax=ax)
    fig.tight_layout()
    return fig


def plot_var_exception_test(
    oos_returns: pd.Series, result: VarExceptionResult
) -> plt.Figure:
    """Plot my realised OOS returns against the lagged rolling 99% VaR threshold."""
    fig, ax = plt.subplots(figsize=(12, 5.0))
    ax.plot(
        oos_returns.index,
        oos_returns * 100.0,
        color=PALETTE["muted"],
        linewidth=0.7,
        alpha=0.45,
        label="Realised daily return",
    )
    ax.plot(
        result.var_99.index,
        -result.var_99 * 100.0,
        color=PALETTE["terracotta"],
        linewidth=1.6,
        label="Rolling 99% VaR threshold",
    )
    if result.n_breaches > 0:
        ax.scatter(
            oos_returns.index[result.exceptions],
            oos_returns[result.exceptions] * 100.0,
            color=PALETTE["rose"],
            edgecolor=PALETTE["panel"],
            linewidth=0.5,
            s=32,
            zorder=5,
            label=f"Exceptions ({result.n_breaches})",
        )
    ax.axhline(0, color=PALETTE["ink"], linewidth=0.8, alpha=0.55)
    ax.set_title(
        f"VaR exception test: observed {result.observed_rate:.2%} "
        f"vs expected {result.expected_rate:.2%}"
    )
    ax.set_ylabel("Daily return / threshold (%)")
    ax.set_xlabel("Date")
    ax.grid(axis="y")
    ax.legend(loc="lower left", fontsize=8.5)
    sns.despine(ax=ax)
    fig.tight_layout()
    return fig


__all__ = [
    "CONFIDENCE_LEVELS",
    "COZY_DIV",
    "MAX_WEIGHT",
    "PALETTE",
    "PORTFOLIO_COLORS",
    "TRADING_DAYS",
    "VarExceptionResult",
    "_regularized_cholesky",
    "apply_research_style",
    "black_litterman_expected_returns",
    "build_drawdown_summary",
    "build_mc_summary",
    "build_oos_strategies",
    "build_oos_summary_table",
    "build_portfolio_summary",
    "build_reference_portfolios",
    "build_returns_comparison",
    "build_tail_risk_table",
    "compute_portfolio_returns",
    "correlation_matrices",
    "distribution_diagnostics",
    "drawdown_series",
    "expected_return",
    "fetch_adj_close",
    "format_tail_table",
    "get_risk_free_rate",
    "RISK_FREE_FALLBACK",
    "historical_horizon_asset_simple_returns",
    "historical_performance_summary",
    "horizon_risk_free_simple",
    "inverse_volatility_weights",
    "max_drawdown_stats",
    "max_sharpe_cvar_constrained",
    "max_sharpe_weights",
    "mean_off_diagonal",
    "min_variance_portfolio_weights",
    "neg_sharpe_ratio",
    "oos_performance_summary",
    "parametric_daily_cvar",
    "parametric_var_cvar",
    "plot_correlation_heatmaps",
    "plot_drawdowns",
    "plot_oos_growth",
    "plot_optimal_weights",
    "plot_rolling_correlation",
    "plot_rolling_volatility",
    "plot_simulated_horizon_distribution",
    "plot_var_exception_test",
    "prepare_returns",
    "rolling_average_pairwise_correlation",
    "rolling_volatility",
    "run_rolling_var_exception_test",
    "sample_var_cvar",
    "sharpe_ratio",
    "simulate_bootstrap_asset_returns",
    "simulate_cholesky_asset_returns",
    "simulate_multi_horizon_mc",
    "standard_deviation",
    "walk_forward_backtest",
]
