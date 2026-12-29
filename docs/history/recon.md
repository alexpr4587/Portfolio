# Stage 0 recon — environment, constants, risk-free rate, Black-Litterman

Generated during Stage 0 (no code changed). Full tree: `docs/tree_2levels.txt`; full environment snapshot: `docs/env_before.txt`.

## 1. Environment and repository state

- Python: 3.11.14
- Git: repository had no commits at Stage 0 start; switched to branch `audit-fixes`.
- Key research dependencies present in `pip freeze`: `numpy==2.2.6`, `pandas==2.3.3`, `scipy==1.15.3`, `statsmodels==0.15.0`, `scikit-learn==1.7.2`, `cvxpy==1.7.5`, `arch==8.0.0`, `hmmlearn==0.3.3`, `torch==2.14.1`, `xgboost==3.2.0`, `lightgbm==4.7.0`, `yfinance==1.7.0`, `matplotlib==3.10.9`, `seaborn==0.13.2`, `nbconvert==7.17.1`, `nbformat==5.11.1`, `pyarrow==25.0.1`, `pytest==9.1.1`.
- `requirements-research.txt` lists the research stack; `requirements.txt` is the base stack.
- Price cache: `research/data/phase_universe_prices.parquet`; metadata cache: `research/data/phase_metadata.json`; Phase 4 output: `research/data/fundamental_features_latest.parquet` (written by Phase 4, only existence-checked by the master notebook).

### Shared constants location

All shared universe constants are defined in `research/notebooks/Phases/phase_utils.py` (not in `src/`):

| Constant | Lines | Value |
|---|---|---|
| `SAMPLE_TICKERS` | 25 | `AAPL, MSFT, NVDA, JPM, XOM, JNJ, PG, HD` |
| `BENCHMARK` | 26 | `SPY` |
| `FACTOR_ETFS` | 27 | `SPY, IWM, IWD, IWF, QUAL, USMV` |
| `EXTRA_TICKERS` | 28 | `QQQ, ^TNX, ^IRX` |
| `RISK_FREE_TICKERS` | 29 | `^IRX, ^TNX` (preference order) |
| `UNIVERSE` | 30 | ordered union of the above (17 symbols) |
| `SAMPLE_WEIGHTS` | 32–41 | AAPL 0.18, MSFT 0.18, NVDA 0.12, JPM 0.12, XOM 0.10, JNJ 0.10, PG 0.10, HD 0.10 |
| `SECTOR_MAP` | 43–54 | 8 holdings + QQQ/SPY |
| `PALETTE`, `SERIES_PALETTE` | 56–76 | warm chart theme colours |

`src/portfolio_engine.py` defines only `TRADING_DAYS = 252`, `MAX_WEIGHT = 0.40`, `CONFIDENCE_LEVELS = (0.95, 0.99)`.

## 2. `research/notebooks/Phases/phase_utils.py` — public functions

| Function | Inputs | Output | What it does |
|---|---|---|---|
| `project_root()` | none | `Path` | Walks cwd and parents for `research/notebooks/Phases` or `research/` + `PLAN.md`; raises `FileNotFoundError` if absent. |
| `cache_dir()` | none | `Path` | `project_root()/research/data`, creates it. |
| `apply_theme()` | none | `dict` (`PALETTE`) | Sets warm matplotlib rcParams used across notebooks. |
| `load_prices(start="2005-01-01", end=None, tickers=UNIVERSE, use_cache=True)` | date strings, tuple of tickers, bool | `DataFrame` (dates × tickers) | Reads parquet cache; if all tickers present returns cached slice; if some missing downloads only the missing symbols via `yf.download(auto_adjust=True)`, merges outer, rewrites cache; otherwise downloads all and writes cache. Close is a total-return proxy. |
| `risk_free_annual_series(prices, tickers=RISK_FREE_TICKERS)` | price frame, ticker preference | `Series` named `rf_annual` | See Section 3. |
| `risk_free_daily_series(prices, periods=252, tickers=RISK_FREE_TICKERS)` | price frame, periods | `Series` named `rf_daily` | See Section 3. |
| `latest_risk_free_rate(prices, tickers=RISK_FREE_TICKERS)` | price frame | `float` | Last non-null value of `risk_free_annual_series`. |
| `load_metadata(tickers=SAMPLE_TICKERS, use_cache=True)` | tickers, bool | `DataFrame` indexed by ticker | Reads `phase_metadata.json`; fetches `yf.Ticker(t).info` for missing tickers (name, sector, industry, country, marketCap, trailingPE, priceToBook, returnOnEquity, operatingMargins, revenueGrowth, earningsGrowth, beta); writes cache on every call. |
| `annualized_return(returns, periods=252)` | returns Series | `float` | Geometric: `(1+r).prod()**(periods/n) - 1`. |
| `annualized_volatility(returns, periods=252)` | returns Series | `float` | `std(ddof=1) * sqrt(periods)`. |
| `max_drawdown(series)` | returns Series | `float` | Minimum of `wealth / cummax(wealth) - 1`, first NaN filled with 0. |
| `drawdown_series(series)` | returns Series | `Series` | Underwater curve `wealth / cummax - 1`. |

## 3. Risk-free rate functions — how each actually works

### `phase_utils.risk_free_annual_series(prices, tickers=("^IRX", "^TNX"))`
1. Iterates `tickers` in order; prefers `^IRX` (13-week T-bill) and falls back to `^TNX` (10-year yield) only if the preferred column is absent or entirely non-numeric.
2. Converts the column with `pd.to_numeric(..., errors="coerce").ffill()`.
3. Divides by 100 (yfinance quotes these in percent) and returns a **daily series of annualised yields** named `rf_annual`.
4. Raises `KeyError` if no requested column is present/non-null.
5. It is a yield-to-maturity quote, forward-filled, not a compounded return.

### `phase_utils.risk_free_daily_series(prices, periods=252, tickers=("^IRX", "^TNX"))`
- Calls `risk_free_annual_series` and converts to exact daily compounding: `(1 + annual) ** (1/periods) - 1`, named `rf_daily`.

### `phase_utils.latest_risk_free_rate(prices, tickers=("^IRX", "^TNX"))`
- Takes `risk_free_annual_series(...).dropna().iloc[-1]` as a scalar decimal; raises `ValueError` if empty.

### `src.portfolio_engine.get_risk_free_rate(default=0.04)`
A **different** chain from `phase_utils`:
1. If `FRED_API_KEY` is set and `fredapi` is importable, fetch latest `GS10` (10-year Treasury, constant maturity) from FRED, `/100`, return it.
2. Otherwise (or on exception) warn and try Yahoo with `period="5d"` for `^IRX` then `^TNX`, using `Close` (or `Adj Close`) of the last non-null quote, `/100`.
3. If all fail, warn and return `default` (0.04).

Consequence: `phase_utils` prefers the 13-week bill `^IRX`; `portfolio_engine.get_risk_free_rate` prefers FRED `GS10` (10-year). The two can disagree by the term premium.

## 4. `src/portfolio_engine.py` — public functions

| Function | Inputs | Output | What it does |
|---|---|---|---|
| `fetch_adj_close(tickers, start_date, end_date, trading_days=252, max_retries=3)` | tickers, dates, min rows, retries | `DataFrame` | Per-ticker `yf.download(auto_adjust=False)`, takes `Adj Close`, checks finite/positive/≥2 rows, drops dates with missing values after warning, requires `len >= trading_days`. |
| `get_risk_free_rate(default=0.04)` | default scalar | `float` | See Section 3. |
| `standard_deviation(weights, cov_matrix)` | weight vector, covariance | `float` | `sqrt(w' Σ w)` (annualised if Σ is annualised), floored at 0. |
| `expected_return(weights, exp_returns)` | weight vector, expected returns | `float` | `mu' w`. |
| `sharpe_ratio(weights, exp_returns, cov_matrix, risk_free_rate)` | weights, mu, Σ, scalar rf | `float` | `(mu'w - rf) / sqrt(w'Σw)`; NaN if vol ≤ 0. |
| `neg_sharpe_ratio(...)` | same | `float` | Negative of `sharpe_ratio` for minimisation. |
| `black_litterman_expected_returns(cov_matrix, risk_free_rate, P, Q, market_weights=None, risk_aversion=2.5, tau=0.05, view_confidences=None)` | annualised Σ, scalar rf, pick matrix P (k×n), view returns Q (k,), prior weights (default 1/N), delta, tau, confidences | `(bl_total_returns, equilibrium_total_returns)` arrays (n,) | See Section 5. Returns `rf + posterior_excess` and `rf + pi_excess`. |
| `max_sharpe_weights(exp_returns, cov_matrix, risk_free_rate, max_weight=0.40, initial_weights=None)` | mu, Σ, rf, cap, start weights | `ndarray` (n,) | SLSQP minimising `neg_sharpe_ratio`, long-only, `sum=1`, each weight ≤ cap; clips and renormalises; warns if not converged. |
| `min_variance_portfolio_weights(cov_matrix, max_weight=0.40)` | Σ, cap | `ndarray` | SLSQP minimising `w'Σw`, long-only, `sum=1`, cap; clips/renormalises; warns if not converged. |
| `inverse_volatility_weights(cov_matrix)` | Σ | `ndarray` | `1/vol` normalised to sum 1. |
| `max_sharpe_cvar_constrained(exp_returns, cov_matrix, risk_free_rate, scenario_returns, cvar_limit, alpha=0.99, max_weight=0.40)` | mu, Σ, rf, daily scenario matrix, CVaR limit, alpha, cap | `ndarray` | SLSQP max-Sharpe with inequality `cvar_limit - CVaR_normal(w) >= 0`, where parametric daily CVaR = `-mu_d'w + sqrt(w'Σ_d w) * phi(z_alpha)/(1-alpha)` using scenario mean/cov. |
| `distribution_diagnostics(returns)` | Series or DataFrame | `DataFrame` (rows per column) | Ann. Mean, Ann. Vol, Skewness, Excess Kurtosis, Jarque-Bera stat and p-value. |
| `rolling_average_pairwise_correlation(returns_df, window)` | returns frame, window | `Series` | Mean off-diagonal Pearson correlation in each rolling window. |
| `drawdown_series(returns)` | returns | `Series` | `wealth / cummax - 1` with NaN→0. |
| `max_drawdown_stats(returns)` | returns | `dict` | `Max Drawdown` and `Max DD Duration (days)` (longest consecutive underwater stretch). |
| `historical_performance_summary(returns, risk_free_rate)` | returns, scalar rf | `dict` | Historical Ann. Return (geometric), Ann. Volatility, Sharpe using scalar rf. |
| `sample_var_cvar(sample, alpha)` | return sample, confidence | `(var, cvar)` | Empirical quantile VaR and mean-tail CVaR, positive loss fractions. |
| `parametric_var_cvar(daily_returns, alpha, horizon)` | daily returns, alpha, horizon | `(var, cvar)` | Normal approximation scaled to horizon: `mu*H`, `sigma*sqrt(H)`; positive losses. |
| `parametric_daily_cvar(weights, daily_returns, alpha=0.99)` | weights, daily scenario matrix, alpha | `float` | Normal CVaR of `w` using scenario mean/cov, positive loss. |
| `historical_horizon_asset_simple_returns(log_returns_df, horizon)` | log returns, horizon | `ndarray` (T-H+1 × n) | Overlapping horizon simple returns: `expm1(rolling H sum)`. |
| `_regularized_cholesky(cov, eps_start=1e-10)` | covariance | `ndarray` | Private helper (re-exported by pipeline): Cholesky with diagonal jitter/eigenvalue repair. |
| `simulate_cholesky_asset_returns(log_returns, horizon, n_sims, rng=None, chunk_size=5000)` | log returns, horizon, sims, RNG (default `default_rng(42)`), chunk | `ndarray` (n_sims × n_assets) | Correlated normal log-return paths using historical mean/cov via Cholesky, converted to horizon simple returns. |
| `simulate_bootstrap_asset_returns(log_returns, horizon, n_sims, rng=None, block_size=5, chunk_size=5000)` | log returns, horizon, sims, RNG, block size | `ndarray` | Circular moving-block bootstrap of joint daily rows, horizon sums converted to simple returns. |
| `build_tail_risk_table(portfolios, horizon, log_returns_df, daily_simple_returns, mc_asset_returns_map, capital, confidence_levels=(0.95, 0.99))` | portfolio weights dict, horizon, return data, MC arrays keyed `("Cholesky"/"Bootstrap", horizon)`, capital | `DataFrame` | VaR/CVaR in % and $ for Historical, Parametric, MC Cholesky, MC Bootstrap at each confidence. |
| `format_tail_table(table)` | tail table | `DataFrame` | Formats `%` columns as `xx.xx%`, `($)` columns as dollars. |
| `walk_forward_backtest(log_returns_df, risk_free_rate, P, Q, view_confidences, est_window=504, rebal_step=21, max_weight=0.40, risk_aversion=2.5, tau=0.05)` | log returns, scalar rf, BL views/confidences, trailing window, rebalance step | `(oos_returns Series, weights_history DataFrame, turnover Series)` | Trailing `est_window` estimation, every `rebal_step` days: BL posterior with default equal prior (market weights not passed) and scalar rf, then max-Sharpe; one-way turnover `0.5*sum|Δw|`; first rebalance turnover NaN; applies weights to next segment. |
| `oos_performance_summary(returns, risk_free_rate)` | returns, scalar rf | `dict` | OOS Ann. Return, Volatility, Sharpe, Max Drawdown, Max DD Duration. |
| `horizon_risk_free_simple(rate, horizon, trading_days=252)` | annual rate, horizon | `float` | `(1+rate)**(horizon/252) - 1`. |

## 5. Black-Litterman — how Omega is built from `view_confidences`

In `src/portfolio_engine.py:202-259`:

1. `w_mkt` defaults to equal weights `1/N` if `market_weights` is `None` (no market-cap input in the function itself).
2. Equilibrium excess return prior: `pi_excess = risk_aversion * (Sigma @ w_mkt)`.
3. Prior uncertainty matrix: `tau_sigma = tau * Sigma`.
4. Base view-variance diagonal: `base_omega_diag = np.diag(P @ tau_sigma @ P.T)` (view variance under the prior, `P (tau Σ) P'`).
5. Omega construction:
   - If `view_confidences` is `None`: `omega = diag(base_omega_diag)`.
   - Else: `conf = np.clip(view_confidences, 1e-3, 1.0)` and `omega = np.diag(base_omega_diag / conf)`.
   - So each view's variance is the prior view variance divided by its confidence: confidence 1.0 → prior variance; 0.5 → twice the variance; 0.001 → 1000× variance. Omega is always diagonal (views treated as uncorrelated) and there is no percentage-of-prior-variance calibration beyond this scaling.
6. Posterior precision: `posterior_cov = inv(inv(tau_sigma) + P' inv(omega) P)`.
7. Posterior excess mean: `posterior_excess = posterior_cov @ (inv(tau_sigma) @ pi_excess + P' inv(omega) @ Q)`.
8. Return: `(risk_free_rate + posterior_excess, risk_free_rate + pi_excess)` — i.e. both outputs are total (not excess) returns.

Note: `walk_forward_backtest` calls this function without `market_weights`, so its prior is equal-weight; `Q` is passed as view excess returns per docstring. This matches the audit finding that BL is effectively an equal-weight prior with arbitrary views.

## 6. `src/portfolio_pipeline.py` — public functions

| Function | Inputs | Output | What it does |
|---|---|---|---|
| `apply_research_style()` | none | `None` | `sns.set_theme(style="whitegrid", context="notebook")` plus warm palette rcParams. |
| `prepare_returns(adj_close_df, trading_days=252)` | adjusted close frame | `(log_returns, simple_returns, cov_matrix)` | Log returns, exact simple returns `expm1`, sample cov of log returns × 252. |
| `correlation_matrices(log_returns)` | log returns | `(pearson, spearman, pearson-spearman)` | Pearson and Spearman correlation matrices and their difference. |
| `mean_off_diagonal(corr_matrix)` | correlation matrix | `float` | Mean of off-diagonal entries. |
| `build_returns_comparison(tickers, hist_returns, eq_returns, bl_returns)` | tickers + 3 return vectors | `DataFrame` | Columns: Historical Mean, BL Equilibrium (Prior), BL Posterior (Final). |
| `build_reference_portfolios(tickers, cov_matrix, simple_returns, optimal_weights, bl_returns, risk_free_rate, max_weight=0.40)` | universe, Σ, daily scenarios, BL-max-Sharpe weights, BL returns, scalar rf, cap | `(dict[str, ndarray], dict[str,float]|None)` | Adds MinVar, Inverse-Vol, Equal-Weight, SPY (one-hot), and optionally CVaR-constrained max-Sharpe (limit = `max(0.005, 0.85 * unconstrained parametric daily CVaR99)`); catches CVaR failures with warning. |
| `compute_portfolio_returns(simple_returns, portfolios)` | daily simple returns, weights dict | `DataFrame` | Daily portfolio simple returns per weight vector. |
| `rolling_volatility(portfolio_returns, window, trading_days=252)` | returns frame, window | `DataFrame` | Rolling std × sqrt(252). |
| `build_drawdown_summary(portfolio_returns)` | returns frame | `DataFrame` | Max drawdown and duration per column. |
| `build_portfolio_summary(portfolios, portfolio_returns, bl_returns, cov_matrix, risk_free_rate, portfolio_diag)` | weights, returns, BL mu, Σ, scalar rf, diagnostics | `DataFrame` | BL Expected Return/Volatility/Sharpe plus realised performance, drawdown, skew/kurtosis/JB p-value per portfolio. |
| `simulate_multi_horizon_mc(log_returns, horizons, n_sims, seed, block_size=5)` | log returns, `{label: horizon}`, sims, seed | `dict[(engine, horizon), ndarray]` | Runs Cholesky with rng `seed+horizon` and Bootstrap with `seed+1000+horizon` for each horizon; prints progress. |
| `build_mc_summary(mc_asset_returns, horizons, weights, risk_free_rate, trading_days=252)` | MC arrays, horizons, weights, scalar rf | `DataFrame` | P5/P25/Median/P75/P95 (%), Prob Loss, Prob below horizon risk-free. |
| `build_oos_strategies(oos_returns, simple_returns, equal_weights)` | OOS series, full returns, EW weights | `dict[str, Series]` | SLSQP Walk-Forward, Equal-Weight, SPY over the OOS index. |
| `build_oos_summary_table(oos_strategies, risk_free_rate, wf_turnover, rebal_step, trading_days=252)` | strategy series, scalar rf, turnover series, rebal step | `DataFrame` | OOS stats per strategy; turnover stats (mean one-way, annualised) for SLSQP only. |
| `VarExceptionResult` | dataclass | — | Fields: `var_99`, `valid`, `exceptions`, `n_valid`, `n_breaches`, `observed_rate`, `expected_rate`, `expected_breaches`. |
| `run_rolling_var_exception_test(oos_returns, window=252, min_periods=126, quantile=0.01)` | OOS returns, window, min periods, quantile | `VarExceptionResult` | Rolling historical quantile VaR shifted by 1 (no look-ahead), exceptions where return < −VaR, counts and rates. |
| `plot_correlation_heatmaps(pearson_corr, corr_diff)` | matrices | `Figure` | Two heatmaps: Pearson and Pearson−Spearman. |
| `plot_optimal_weights(tickers, weights, max_weight=0.40)` | labels, weights, cap | `Figure` | Bar chart of BL max-Sharpe weights with cap line. |
| `plot_rolling_volatility(rolling_vol, names, window=63)` | rolling vol frame, names, window | `Figure` | Annualised rolling vol lines. |
| `plot_rolling_correlation(avg_corr_series, full_sample_avg_corr, windows)` | dict window→series, baseline, windows | `Figure` | Rolling average pairwise correlation vs full-sample baseline. |
| `plot_drawdowns(portfolio_returns, names)` | returns frame, names | `Figure` | Drawdown curves, SLSQP fill/annotation. |
| `plot_simulated_horizon_distribution(mc_asset_returns, label, horizon, weights)` | MC arrays, label, horizon, weights | `Figure` | Cholesky vs bootstrap horizon return histograms with KDE and VaR/CVaR markers. |
| `plot_oos_growth(oos_strategies)` | strategy series dict | `Figure` | OOS cumulative growth of $1. |
| `plot_var_exception_test(oos_returns, result)` | returns, `VarExceptionResult` | `Figure` | Returns vs lagged 99% VaR threshold and exception markers. |

`__all__` in `portfolio_pipeline.py` re-exports the helpers imported from `portfolio_engine` (including `_regularized_cholesky`) as part of the pipeline surface.
