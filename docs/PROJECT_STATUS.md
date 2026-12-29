# Project Status

_Generated from `features_status.yaml` by `scripts/render_features.py`. Do not edit by hand._

This is the current status map for the research stack and the Portfolio OS dashboard.
It supersedes historical planning text such as `docs/history/PLAN.md`, which predates
the integration of Phases 2–6 and still describes those phases as empty placeholders.

## Summary

- **Total features:** 95
- **Built:** 43
- **Partial:** 26
- **Planned:** 26

A feature marked **built** is implemented and executed in a research notebook or
backend module with inspectable outputs/tests; it is not automatically production-grade
or profitable. **Partial** means a useful foundation exists but an important piece is
missing. **Planned** means documented but not implemented.

## Status by section

| Section | Built | Partial | Planned | Total |
|---|---:|---:|---:|---:|
| 1.1 Return and Risk Modeling | 5 | 1 | 0 | 6 |
| 1.2 Factor Modeling | 1 | 2 | 1 | 4 |
| 1.3 Risk Decomposition | 5 | 0 | 0 | 5 |
| 2.1 Classical Optimization | 4 | 0 | 0 | 4 |
| 2.2 Robust Optimization | 1 | 3 | 1 | 5 |
| 2.3 Constraint Engineering | 2 | 3 | 1 | 6 |
| 2.4 Advanced Optimization | 7 | 0 | 2 | 9 |
| 3.1 Tail Risk Modeling | 3 | 1 | 0 | 4 |
| 3.2 Stress Testing | 2 | 1 | 0 | 3 |
| 3.3 Risk Measures | 3 | 1 | 1 | 5 |
| 4.1 Forecasting Models | 0 | 4 | 0 | 4 |
| 4.2 Clustering and Regime Detection | 4 | 0 | 0 | 4 |
| 4.3 Anomaly Detection | 3 | 0 | 0 | 3 |
| 4.4 Machine-Learning Optimization | 0 | 0 | 4 | 4 |
| 5.1 Data Engineering | 0 | 2 | 2 | 4 |
| 5.2 Compute and Architecture | 0 | 0 | 4 | 4 |
| 5.3 Backtesting and Simulation | 2 | 3 | 1 | 6 |
| 5.4 Deployment | 1 | 0 | 3 | 4 |
| 6. Non-Obvious, High-Signal Quant Techniques | 0 | 5 | 6 | 11 |

## Built features

| Section | Feature | Evidence | Test |
|---|---|---|---|
| 1.1 Return and Risk Modeling | Return decomposition — arithmetic vs geometric returns | `research/notebooks/Phases/01_portfolio_overview_lab.ipynb` — §5 attribution | none |
| 1.1 Return and Risk Modeling | Volatility modeling — historical, EWMA, GARCH(1,1) | `research/notebooks/Phases/03_risk_lab.ipynb` — §3 volatility | test_garch_walkforward_and_dcc_shapes_and_causality |
| 1.1 Return and Risk Modeling | Correlation and covariance estimation — sample covariance | `research/notebooks/Phases/02_analytics_lab.ipynb` — §4 covariance | test_covariance_estimators_are_psd_and_oos_summary_has_daily_losses |
| 1.1 Return and Risk Modeling | Correlation and covariance estimation — shrinkage (Ledoit–Wolf, OAS) | `research/notebooks/Phases/02_analytics_lab.ipynb` — §4 covariance | test_covariance_estimators_are_psd_and_oos_summary_has_daily_losses |
| 1.1 Return and Risk Modeling | Correlation and covariance estimation — factor-implied covariance | `research/notebooks/Phases/02_analytics_lab.ipynb` — §4 factor covariance | none |
| 1.2 Factor Modeling | Statistical factor models — PCA, ICA, NMF | `research/notebooks/Phases/06_advanced_lab.ipynb` — §3 factor models | none |
| 1.3 Risk Decomposition | Marginal contribution to risk (MCTR) | `research/notebooks/Phases/03_risk_lab.ipynb` — §7 risk decomposition | none |
| 1.3 Risk Decomposition | Component contribution to risk (CR) | `research/notebooks/Phases/03_risk_lab.ipynb` — §7 risk decomposition | none |
| 1.3 Risk Decomposition | Beta decomposition | `research/notebooks/Phases/03_risk_lab.ipynb` — §7 risk decomposition | none |
| 1.3 Risk Decomposition | Factor risk attribution | `research/notebooks/Phases/03_risk_lab.ipynb` — §7 risk attribution | none |
| 1.3 Risk Decomposition | Drawdown decomposition | `research/notebooks/Phases/01_portfolio_overview_lab.ipynb` — §5 drawdown | none |
| 2.1 Classical Optimization | Mean–variance optimization | `research/notebooks/Phases/05_construction_lab.ipynb` — §2 frontier | test_every_optimizer_satisfies_its_constraints |
| 2.1 Classical Optimization | Efficient frontier construction | `research/notebooks/Phases/05_construction_lab.ipynb` — §8 frontier | test_every_optimizer_satisfies_its_constraints |
| 2.1 Classical Optimization | Tangency portfolio | `research/notebooks/Phases/05_construction_lab.ipynb` — §2 frontier | test_every_optimizer_satisfies_its_constraints |
| 2.1 Classical Optimization | Minimum-variance portfolio | `research/notebooks/Phases/05_construction_lab.ipynb` — §2 min variance | test_toy_min_variance_matches_brute_force_grid |
| 2.2 Robust Optimization | Resampled efficient frontier (Michaud) | `research/notebooks/Phases/05_construction_lab.ipynb` — §6 resampling | test_every_optimizer_satisfies_its_constraints |
| 2.3 Constraint Engineering | Turnover constraints | `research/notebooks/Phases/05_construction_lab.ipynb` — §9 costs | test_every_optimizer_satisfies_its_constraints |
| 2.3 Constraint Engineering | Sector/industry caps | `research/notebooks/Phases/05_construction_lab.ipynb` — §6 constraints | test_every_optimizer_satisfies_its_constraints |
| 2.4 Advanced Optimization | Risk parity | `research/notebooks/Phases/05_construction_lab.ipynb` — §3 alternatives | test_toy_risk_parity_has_equal_risk_contributions |
| 2.4 Advanced Optimization | Hierarchical Risk Parity (HRP) | `research/notebooks/Phases/05_construction_lab.ipynb` — §3 alternatives | test_toy_hrp_tree_and_ward_sum_one_and_are_nonnegative |
| 2.4 Advanced Optimization | Hierarchical Clustering Portfolio (HCP) | `research/notebooks/Phases/05_construction_lab.ipynb` — §3 alternatives | test_every_optimizer_satisfies_its_constraints |
| 2.4 Advanced Optimization | Minimum correlation portfolio | `research/notebooks/Phases/05_construction_lab.ipynb` — §3 alternatives | test_every_optimizer_satisfies_its_constraints |
| 2.4 Advanced Optimization | Maximum diversification portfolio | `research/notebooks/Phases/05_construction_lab.ipynb` — §3 alternatives | test_every_optimizer_satisfies_its_constraints |
| 2.4 Advanced Optimization | Kelly criterion (fractional Kelly) | `tests/test_optimizers.py` — test_every_optimizer_satisfies_its_constraints | test_every_optimizer_satisfies_its_constraints |
| 2.4 Advanced Optimization | CVaR optimization (Rockafellar–Uryasev) | `research/notebooks/Phases/05_construction_lab.ipynb` — §4 CVaR | test_toy_cvar_lp_sums_to_one_and_reports_tail_count |
| 3.1 Tail Risk Modeling | Extreme value theory (EVT) | `research/notebooks/Phases/03_risk_lab.ipynb` — §5 EVT | none |
| 3.1 Tail Risk Modeling | Peak-over-threshold (POT) | `research/notebooks/Phases/03_risk_lab.ipynb` — §5 EVT | none |
| 3.1 Tail Risk Modeling | Cornish–Fisher expansion | `research/notebooks/Phases/03_risk_lab.ipynb` — §3 VaR | none |
| 3.2 Stress Testing | Historical scenarios | `research/notebooks/Phases/03_risk_lab.ipynb` — §6 stress | none |
| 3.2 Stress Testing | Hypothetical scenarios | `research/notebooks/Phases/03_risk_lab.ipynb` — §6 stress | none |
| 3.3 Risk Measures | VaR (parametric, historical, Monte Carlo) | `research/notebooks/Phases/03_risk_lab.ipynb` — §3 VaR | none |
| 3.3 Risk Measures | CVaR / Expected Shortfall | `research/notebooks/Phases/03_risk_lab.ipynb` — §3 CVaR | none |
| 3.3 Risk Measures | Drawdown risk | `research/notebooks/Phases/01_portfolio_overview_lab.ipynb` — §5 drawdown | none |
| 4.2 Clustering and Regime Detection | K-means, DBSCAN, spectral clustering | `research/notebooks/Phases/06_advanced_lab.ipynb` — §6 clustering | none |
| 4.2 Clustering and Regime Detection | Hierarchical clustering for HRP | `research/notebooks/Phases/05_construction_lab.ipynb` — §3 HRP | test_toy_hrp_tree_and_ward_sum_one_and_are_nonnegative |
| 4.2 Clustering and Regime Detection | Hidden Markov models | `research/notebooks/Phases/06_advanced_lab.ipynb` — §4 HMM | test_hmm_filter_is_causal_prefix_invariant_and_seed_stable |
| 4.2 Clustering and Regime Detection | Gaussian mixture models | `research/notebooks/Phases/06_advanced_lab.ipynb` — §4 GMM | none |
| 4.3 Anomaly Detection | Isolation Forest | `research/notebooks/Phases/06_advanced_lab.ipynb` — §9 anomaly | none |
| 4.3 Anomaly Detection | Autoencoder reconstruction error | `research/notebooks/Phases/06_advanced_lab.ipynb` — §9 anomaly | test_autoencoder_pca_comparison_and_anomaly_and_clustering |
| 4.3 Anomaly Detection | Mahalanobis distance outlier detection | `research/notebooks/Phases/06_advanced_lab.ipynb` — §9 anomaly | none |
| 5.3 Backtesting and Simulation | Monte Carlo simulation | `src/portfolio_engine.py` — simulate_cholesky_asset_returns | none |
| 5.3 Backtesting and Simulation | Bootstrap resampling | `src/portfolio_engine.py` — simulate_bootstrap_asset_returns | none |
| 5.4 Deployment | CI/CD for quant models | `scripts/check_consistency.py` — main | none |

## Partial features

| Section | Feature | What is missing / next step | Evidence |
|---|---|---|---|
| 1.1 Return and Risk Modeling | Correlation and covariance estimation — regime-switching covariance | Two-state HMM/GMM regime covariance matrices estimated and compared; out-of-sample stability and allocation are next. | `research/notebooks/Phases/06_advanced_lab.ipynb` — §4 regime covariance |
| 1.2 Factor Modeling | Linear factor models — CAPM, Fama–French, Carhart, Q-factor | CAPM, ETF-proxy Fama-French 3/5, and rate-augmented FF5 with train/test R²; Carhart/Q-factor need official factor data. | `research/notebooks/Phases/06_advanced_lab.ipynb` — §3 factor models |
| 1.2 Factor Modeling | Macro factor models — inflation, rates, credit, commodities | Daily `^TNX` rate-change factor added to ETF-proxy model. Point-in-time inflation/credit/commodity factors are planned. | `research/notebooks/Phases/06_advanced_lab.ipynb` — §3 factor models |
| 2.2 Robust Optimization | Bayesian mean–variance optimization | Hierarchical Bayesian means and inverse-Wishart covariance in advanced lab; posterior not yet passed to Phase 5 optimizer. | `research/notebooks/Phases/06_advanced_lab.ipynb` — §5 Bayesian covariance |
| 2.2 Robust Optimization | Black–Litterman model | BL update with explicit P/Q/confidences/risk_aversion/tau; equal-weight prior used, market-cap equilibrium prior pending verification. | `research/notebooks/Phases/05_construction_lab.ipynb` — §5 Black–Litterman |
| 2.2 Robust Optimization | Robust covariance shrinkage | Ledoit-Wolf and OAS compared; worst-case covariance and OOS likelihood selection planned. | `research/notebooks/Phases/05_construction_lab.ipynb` — §2 covariance |
| 2.3 Constraint Engineering | Transaction cost modeling | 10 bps cost and 10–100 bps cost/slippage grid; ticker-level spread/impact pending. | `research/notebooks/Phases/05_construction_lab.ipynb` — §9 costs |
| 2.3 Constraint Engineering | Leverage limits | Long-only, fully invested portfolios enforced; explicit leverage/margin/cash borrowing planned. | `tests/test_optimizers.py` — test_every_optimizer_satisfies_its_constraints |
| 2.3 Constraint Engineering | Cardinality constraints (mixed-integer programming) | Exact 4-of-8 minimum-variance enumeration; MIP formulations for larger universes planned. | `research/notebooks/Phases/05_construction_lab.ipynb` — §7 cardinality |
| 3.1 Tail Risk Modeling | Copula-based tail dependence | Empirical lower-tail co-exceedance vs Gaussian-copula benchmark; fitted t/vine copulas planned. | `research/notebooks/Phases/03_risk_lab.ipynb` — §8 copulas |
| 3.2 Stress Testing | Regime-switching models | Two-state Gaussian HMM, GMM, and regime-conditioned covariance; switching regressions/allocations planned. | `research/notebooks/Phases/06_advanced_lab.ipynb` — §4 regime models |
| 3.3 Risk Measures | Liquidity-adjusted VaR | Liquidity-adjusted VaR/CVaR exit-cost sensitivity table; position-level ADV/spread data pending. | `research/notebooks/Phases/03_risk_lab.ipynb` — §7 liquidity |
| 4.1 Forecasting Models | Time-series models — ARIMA, VAR, Prophet | ARIMA(1,0,0), local-level state-space, VAR(5) on SPY/rate changes; Prophet-style decomposition planned. | `research/notebooks/Phases/06_advanced_lab.ipynb` — §2 time series |
| 4.1 Forecasting Models | ML regressors — Random Forest, XGBoost, LightGBM | Tree ensembles vs naive baselines; none beats naive here; purged walk-forward next. | `research/notebooks/Phases/06_advanced_lab.ipynb` — §2 ML regressors |
| 4.1 Forecasting Models | Deep learning — LSTM, GRU, Temporal CNNs, Transformers | Simple GRU sequence forecast; LSTM/TCN/Transformer, walk-forward, seed stability planned. | `research/notebooks/Phases/06_advanced_lab.ipynb` — §2 deep learning |
| 4.1 Forecasting Models | Volatility forecasting — deep volatility models | MLP volatility baseline alongside GARCH(1,1)-t; deep volatility MSE/QLIKE comparisons planned. | `research/notebooks/Phases/06_advanced_lab.ipynb` — §7 volatility |
| 5.1 Data Engineering | ETL pipelines for market data/fundamentals/alternative data | `phase_utils.py` freezes yfinance into dated snapshots with manifests/hashes; orchestrated ETL planned. | `tests/test_rf.py` — test_daily_rf_is_positive_and_has_no_nans_after_first_valid |
| 5.1 Data Engineering | Corporate actions adjustment | Adjusted close prices and metadata checks; point-in-time ledger and manual audit planned. | `research/notebooks/Phases/02_analytics_lab.ipynb` — §2 metadata |
| 5.3 Backtesting and Simulation | Walk-forward analysis | Trailing 252-day re-estimation with monthly/drift rebalancing and costs; Portfolio-Research walk-forward not audited. | `research/notebooks/Phases/05_construction_lab.ipynb` — §9 walk-forward |
| 5.3 Backtesting and Simulation | Transaction cost modeling | 10 bps cost and 10–100 bps cost/slippage sensitivity grid; spread/commission/impact models next. | `research/notebooks/Phases/05_construction_lab.ipynb` — §9 costs |
| 5.3 Backtesting and Simulation | Slippage modeling | All-in cost/slippage grid 10–100 bps; explicit spread/square-root impact planned. | `research/notebooks/Phases/05_construction_lab.ipynb` — §9 costs |
| 6. Non-Obvious, High-Signal Quant Techniques | Implied risk premia extraction | Portfolio-Research equilibrium prior not audited; Phase 5 uses equal-weight prior. Market-cap equilibrium prior verification/port pending. | `research/notebooks/Phases/05_construction_lab.ipynb` — §5 Black–Litterman |
| 6. Non-Obvious, High-Signal Quant Techniques | Bayesian shrinkage of expected returns | Hierarchical Bayesian mean shrinkage in advanced lab; posterior integration into optimizer planned. | `research/notebooks/Phases/06_advanced_lab.ipynb` — §5 Bayesian means |
| 6. Non-Obvious, High-Signal Quant Techniques | Transaction-cost-aware rebalancing frequency optimization | Monthly vs 5pp drift band across 10–100 bps costs; explicit frequency optimization planned. | `research/notebooks/Phases/05_construction_lab.ipynb` — §9 costs |
| 6. Non-Obvious, High-Signal Quant Techniques | Portfolio turnover minimization via convex relaxation | Hard turnover constraint and turnover-penalized min-variance grid; convex-relaxation comparison planned. | `research/notebooks/Phases/05_construction_lab.ipynb` — §9 costs |
| 6. Non-Obvious, High-Signal Quant Techniques | Risk budgeting with nonlinear constraints | Risk parity implemented; nonlinear risk-budget constraints inside optimizer planned. | `research/notebooks/Phases/05_construction_lab.ipynb` — §3 alternatives |

## Planned features

| Section | Feature | Planned step |
|---|---|---|
| 1.2 Factor Modeling | Machine-learning factor extraction — autoencoders, manifold learning | Compare nonlinear factor extraction against PCA on the same train/test split before construction use. |
| 2.2 Robust Optimization | Worst-case optimization under uncertainty sets | Box/ellipsoidal uncertainty on returns and covariance vs Black-Litterman allocation. |
| 2.3 Constraint Engineering | ESG constraints | ESG data source, exclusion policy, and constraint tests without look-ahead scores pending. |
| 2.4 Advanced Optimization | Stochastic programming | Two-period rebalancing problem with costs and scenario-dependent constraints. |
| 2.4 Advanced Optimization | Reinforcement learning allocation policies | Test only after strong supervised baseline with purged walk-forward, costs, and simple policy comparison. |
| 3.3 Risk Measures | Portfolio greeks (for derivatives) | Cash equities/ETFs only; derivatives risk after modeling a derivatives book. |
| 4.4 Machine-Learning Optimization | Genetic algorithms | Compare genetic algorithm with mixed-integer and convex-relaxation baselines on toy problems first. |
| 4.4 Machine-Learning Optimization | Particle swarm optimization | Test swarm methods on toy problems before portfolio weights. |
| 4.4 Machine-Learning Optimization | Bayesian optimization for hyperparameters | Use for model selection/risk hyperparameters with nested walk-forward validation. |
| 4.4 Machine-Learning Optimization | Reinforcement learning allocation agents | Test only after strong walk-forward baseline, explicit costs, and simple policy benchmark. |
| 5.1 Data Engineering | Tick-to-bar aggregation | Daily bars only; add tick-to-bar when a tick source and execution question exist. |
| 5.1 Data Engineering | Survivorship-bias-free datasets | Current yfinance universe is survivorship-biased; point-in-time DATABANK extract is a priority. |
| 5.2 Compute and Architecture | Real-time streaming | Production engineering capability outside research notebooks. |
| 5.2 Compute and Architecture | Distributed computing | Single-machine notebooks; add Ray/Dask when runtime is the bottleneck. |
| 5.2 Compute and Architecture | GPU acceleration | Add GPU path only when a validated experiment needs it. |
| 5.2 Compute and Architecture | Cloud orchestration | Local Docker services for app/IBKR gateway; cloud orchestration planned for production pipelines. |
| 5.3 Backtesting and Simulation | Event-driven backtesting | Vectorized walk-forward/rebalancing only; event-driven engine for path-dependent execution planned. |
| 5.4 Deployment | REST APIs for optimization engines | Clean service interface after tests and model cards are ready. |
| 5.4 Deployment | Dash/Streamlit quant dashboards | Small dashboard after model registry and monitoring metrics are stable. |
| 5.4 Deployment | Model monitoring and drift detection | Rolling Sharpe, turnover, VaR exceptions, factor loadings, and input drift with review triggers. |
| 6. Non-Obvious, High-Signal Quant Techniques | Term-structure modeling (Nelson–Siegel, Svensson) | Single `^TNX` rate proxy; point-in-time Treasury curve and Nelson-Siegel/Svensson factors planned. |
| 6. Non-Obvious, High-Signal Quant Techniques | Copula-based portfolio construction | Compare t/vine-copula allocation with Gaussian covariance optimizer on stress losses. |
| 6. Non-Obvious, High-Signal Quant Techniques | Entropy pooling | Test as alternative to Black-Litterman views; compare constraints and stability. |
| 6. Non-Obvious, High-Signal Quant Techniques | Multi-period dynamic optimization | Two-period problem vs myopic rebalancing. |
| 6. Non-Obvious, High-Signal Quant Techniques | Multi-asset volatility targeting | Test across equity/bond/commodity proxies with costs and leverage limits. |
| 6. Non-Obvious, High-Signal Quant Techniques | Cross-asset lead–lag modeling | Lagged relationships with point-in-time data, multiple-testing controls, and out-of-sample checks. |

## Where the status lives

- Source of truth: `features_status.yaml`.
- Detailed map: `research/docs/features_status_generated.md`.
- Architecture and system boundaries: `ARCHITECTURE.md`.
- Method details and tests: `docs/METHODS.md`.
- Study path and interview preparation: `docs/GUIA_DE_ESTUDIO.md`.
