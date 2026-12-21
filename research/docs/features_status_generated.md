# Generated Feature Status Map

_Generated from `features_status.yaml` by `scripts/render_features.py`. Do not edit by hand._

Total features: 95 | Built: 43 | Partial: 26 | Planned: 26

## Status legend

- **Built**: implemented and executed in a current research notebook or module, with inspectable outputs/tests.
- **Partial**: a useful foundation exists, but a key piece (point-in-time data, costs, out-of-sample validation, or a fuller model) is still missing.
- **Planned**: documented experiment; not yet implemented in the audited research stack.

## 1.1 Return and Risk Modeling

### Return decomposition — arithmetic vs geometric returns

- **ID:** r1_return_decomposition
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/01_portfolio_overview_lab.ipynb` — §5 attribution
- **Test:** none

`01_portfolio_overview_lab.ipynb` reconciles arithmetic, log, and geometric returns to flow-adjusted TWR and sector attribution. Factor-level attribution remains planned.

### Volatility modeling — historical, EWMA, GARCH(1,1)

- **ID:** r2_volatility_modeling
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/03_risk_lab.ipynb` — §3 volatility
- **Test:** test_garch_walkforward_and_dcc_shapes_and_causality

Historical/EWMA in risk and construction labs; GARCH(1,1)-t and MLP volatility baselines in advanced lab. Multivariate GARCH is planned.

### Correlation and covariance estimation — sample covariance

- **ID:** r3_sample_covariance
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/02_analytics_lab.ipynb` — §4 covariance
- **Test:** test_covariance_estimators_are_psd_and_oos_summary_has_daily_losses

Used in analytics, risk, and construction labs; condition numbers reported for the frozen 8-asset panel.

### Correlation and covariance estimation — shrinkage (Ledoit–Wolf, OAS)

- **ID:** r4_shrinkage_covariance
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/02_analytics_lab.ipynb` — §4 covariance
- **Test:** test_covariance_estimators_are_psd_and_oos_summary_has_daily_losses

Ledoit-Wolf and OAS compared with sample covariance; shrinkage intensities reported.

### Correlation and covariance estimation — factor-implied covariance

- **ID:** r5_factor_implied_covariance
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/02_analytics_lab.ipynb` — §4 factor covariance
- **Test:** none

ETF-proxy factor-implied covariance estimated and compared with sample covariance by condition number.

### Correlation and covariance estimation — regime-switching covariance

- **ID:** r6_regime_covariance
- **Status:** **partial**
- **Evidence:** `research/notebooks/Phases/06_advanced_lab.ipynb` — §4 regime covariance
- **Test:** test_regime_covariance_forecast_and_volatility_loss_helpers

Two-state HMM/GMM regime covariance matrices estimated and compared; out-of-sample stability and allocation are next.

## 1.2 Factor Modeling

### Linear factor models — CAPM, Fama–French, Carhart, Q-factor

- **ID:** r7_linear_factor_models
- **Status:** **partial**
- **Evidence:** `research/notebooks/Phases/06_advanced_lab.ipynb` — §3 factor models
- **Test:** test_factor_tests_separate_contemporaneous_and_lagged_predictive

CAPM, ETF-proxy Fama-French 3/5, and rate-augmented FF5 with train/test R²; Carhart/Q-factor need official factor data.

### Macro factor models — inflation, rates, credit, commodities

- **ID:** r8_macro_factor_models
- **Status:** **partial**
- **Evidence:** `research/notebooks/Phases/06_advanced_lab.ipynb` — §3 factor models
- **Test:** none

Daily `^TNX` rate-change factor added to ETF-proxy model. Point-in-time inflation/credit/commodity factors are planned.

### Statistical factor models — PCA, ICA, NMF

- **ID:** r9_statistical_factor_models
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/06_advanced_lab.ipynb` — §3 factor models
- **Test:** none

PCA with train/test explained variance and loading stability; FastICA and NMF loadings compared.

### Machine-learning factor extraction — autoencoders, manifold learning

- **ID:** r10_ml_factor_extraction
- **Status:** **planned**
- **Evidence:** `research/notebooks/Quant-Research-Stack.ipynb` — §8 next experiments
- **Test:** none

Compare nonlinear factor extraction against PCA on the same train/test split before construction use.

## 1.3 Risk Decomposition

### Marginal contribution to risk (MCTR)

- **ID:** r11_mctr
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/03_risk_lab.ipynb` — §7 risk decomposition
- **Test:** none

Explicit MCTR, component volatility, component share, and reconciliation to total risk.

### Component contribution to risk (CR)

- **ID:** r12_component_risk
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/03_risk_lab.ipynb` — §7 risk decomposition
- **Test:** none

Risk contributions sum to portfolio total; weights and covariance come from construction/risk labs.

### Beta decomposition

- **ID:** r13_beta_decomposition
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/03_risk_lab.ipynb` — §7 risk decomposition
- **Test:** none

Asset-beta contributions reconciled to portfolio beta; ETF-proxy factor beta decomposition added.

### Factor risk attribution

- **ID:** r14_factor_risk_attribution
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/03_risk_lab.ipynb` — §7 risk attribution
- **Test:** none

Portfolio factor exposures and contributions to factor/total variance using ETF-proxy model.

### Drawdown decomposition

- **ID:** r15_drawdown_decomposition
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/01_portfolio_overview_lab.ipynb` — §5 drawdown
- **Test:** none

Maximum drawdown decomposed peak-to-trough by position and sector.

## 2.1 Classical Optimization

### Mean–variance optimization

- **ID:** o1_mean_variance
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/05_construction_lab.ipynb` — §2 frontier
- **Test:** test_every_optimizer_satisfies_its_constraints

Max-Sharpe and min-variance with explicit views and constraints.

### Efficient frontier construction

- **ID:** o2_efficient_frontier
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/05_construction_lab.ipynb` — §8 frontier
- **Test:** test_every_optimizer_satisfies_its_constraints

Constrained target-return frontier with 40% cap, volatility, effective N, comparison plot.

### Tangency portfolio

- **ID:** o3_tangency
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/05_construction_lab.ipynb` — §2 frontier
- **Test:** test_every_optimizer_satisfies_its_constraints

Constrained max-Sharpe benchmark; BL and reference portfolios compared.

### Minimum-variance portfolio

- **ID:** o4_min_variance
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/05_construction_lab.ipynb` — §2 min variance
- **Test:** test_toy_min_variance_matches_brute_force_grid

Risk-only benchmark in construction lab.

## 2.2 Robust Optimization

### Resampled efficient frontier (Michaud)

- **ID:** o5_resampled
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/05_construction_lab.ipynb` — §6 resampling
- **Test:** test_every_optimizer_satisfies_its_constraints

Michaud-style resampled max-Sharpe over 100 bootstrap resamples with weight dispersion.

### Bayesian mean–variance optimization

- **ID:** o6_bayesian_mvo
- **Status:** **partial**
- **Evidence:** `research/notebooks/Phases/06_advanced_lab.ipynb` — §5 Bayesian covariance
- **Test:** test_empirical_bayes_positive_part_tau2_and_sector_pooling_rule

Hierarchical Bayesian means and inverse-Wishart covariance in advanced lab; posterior not yet passed to Phase 5 optimizer.

### Black–Litterman model

- **ID:** o7_black_litterman
- **Status:** **partial**
- **Evidence:** `research/notebooks/Phases/05_construction_lab.ipynb` — §5 Black–Litterman
- **Test:** test_black_litterman_omega_and_posterior_match_hand_computed_two_asset

BL update with explicit P/Q/confidences/risk_aversion/tau; equal-weight prior used, market-cap equilibrium prior pending verification.

### Robust covariance shrinkage

- **ID:** o8_robust_covariance
- **Status:** **partial**
- **Evidence:** `research/notebooks/Phases/05_construction_lab.ipynb` — §2 covariance
- **Test:** test_estimators_return_finite_deterministic_alternatives

Ledoit-Wolf and OAS compared; worst-case covariance and OOS likelihood selection planned.

### Worst-case optimization under uncertainty sets

- **ID:** o9_worst_case
- **Status:** **planned**
- **Evidence:** `research/notebooks/Quant-Research-Stack.ipynb` — §8 next experiments
- **Test:** none

Box/ellipsoidal uncertainty on returns and covariance vs Black-Litterman allocation.

## 2.3 Constraint Engineering

### Turnover constraints

- **ID:** o10_turnover_constraints
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/05_construction_lab.ipynb` — §9 costs
- **Test:** test_every_optimizer_satisfies_its_constraints

Turnover limit in cvxpy problem; turnover measured in backtests.

### Transaction cost modeling

- **ID:** o11_transaction_costs
- **Status:** **partial**
- **Evidence:** `research/notebooks/Phases/05_construction_lab.ipynb` — §9 costs
- **Test:** none

10 bps cost and 10–100 bps cost/slippage grid; ticker-level spread/impact pending.

### Leverage limits

- **ID:** o12_leverage_limits
- **Status:** **partial**
- **Evidence:** `tests/test_optimizers.py` — test_every_optimizer_satisfies_its_constraints
- **Test:** test_every_optimizer_satisfies_its_constraints

Long-only, fully invested portfolios enforced; explicit leverage/margin/cash borrowing planned.

### Sector/industry caps

- **ID:** o13_sector_caps
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/05_construction_lab.ipynb` — §6 constraints
- **Test:** test_every_optimizer_satisfies_its_constraints

Technology sector cap in constrained cvxpy example; 40% per-asset cap in Portfolio-Research.

### ESG constraints

- **ID:** o14_esg_constraints
- **Status:** **planned**
- **Evidence:** `research/notebooks/Quant-Research-Stack.ipynb` — §8 next experiments
- **Test:** none

ESG data source, exclusion policy, and constraint tests without look-ahead scores pending.

### Cardinality constraints (mixed-integer programming)

- **ID:** o15_cardinality
- **Status:** **partial**
- **Evidence:** `research/notebooks/Phases/05_construction_lab.ipynb` — §7 cardinality
- **Test:** test_cardinality_mip_formulation_and_enumeration_fallback

Exact 4-of-8 minimum-variance enumeration; MIP formulations for larger universes planned.

## 2.4 Advanced Optimization

### Risk parity

- **ID:** o16_risk_parity
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/05_construction_lab.ipynb` — §3 alternatives
- **Test:** test_toy_risk_parity_has_equal_risk_contributions

Risk-parity weights in construction lab; inverse-volatility baseline in Portfolio-Research.

### Hierarchical Risk Parity (HRP)

- **ID:** o17_hrp
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/05_construction_lab.ipynb` — §3 alternatives
- **Test:** test_toy_hrp_tree_and_ward_sum_one_and_are_nonnegative

HRP implemented with toy acceptance check and backtest comparison.

### Hierarchical Clustering Portfolio (HCP)

- **ID:** o18_hcp
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/05_construction_lab.ipynb` — §3 alternatives
- **Test:** test_every_optimizer_satisfies_its_constraints

HCP weights compared with HRP and alternatives in summary table.

### Minimum correlation portfolio

- **ID:** o19_min_correlation
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/05_construction_lab.ipynb` — §3 alternatives
- **Test:** test_every_optimizer_satisfies_its_constraints

Minimum-correlation portfolio implemented and compared with alternatives.

### Maximum diversification portfolio

- **ID:** o20_max_diversification
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/05_construction_lab.ipynb` — §3 alternatives
- **Test:** test_every_optimizer_satisfies_its_constraints

Maximum diversification implemented and compared with risk parity; rolling drawdown/turnover next.

### Kelly criterion (fractional Kelly)

- **ID:** o21_kelly
- **Status:** **built**
- **Evidence:** `tests/test_optimizers.py` — test_every_optimizer_satisfies_its_constraints
- **Test:** test_every_optimizer_satisfies_its_constraints

True log-growth fractional Kelly with cash allowed, max weight/leverage, and borrow spread.

### CVaR optimization (Rockafellar–Uryasev)

- **ID:** o22_cvar_optimization
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/05_construction_lab.ipynb` — §4 CVaR
- **Test:** test_toy_cvar_lp_sums_to_one_and_reports_tail_count

Empirical Rockafellar–Uryasev CVaR 99% LP with scenario losses; parametric CVaR-99 overlay retained.

### Stochastic programming

- **ID:** o23_stochastic_programming
- **Status:** **planned**
- **Evidence:** `research/notebooks/Quant-Research-Stack.ipynb` — §8 next experiments
- **Test:** none

Two-period rebalancing problem with costs and scenario-dependent constraints.

### Reinforcement learning allocation policies

- **ID:** o24_rl_allocation
- **Status:** **planned**
- **Evidence:** `research/notebooks/Quant-Research-Stack.ipynb` — §8 next experiments
- **Test:** none

Test only after strong supervised baseline with purged walk-forward, costs, and simple policy comparison.

## 3.1 Tail Risk Modeling

### Extreme value theory (EVT)

- **ID:** k1_evt
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/03_risk_lab.ipynb` — §5 EVT
- **Test:** none

GPD tail at 90% threshold; POT VaR/CVaR compared with historical, normal, Cornish-Fisher.

### Peak-over-threshold (POT)

- **ID:** k2_pot
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/03_risk_lab.ipynb` — §5 EVT
- **Test:** none

POT with 553 exceedances; GPD shape/scale and bootstrap tail intervals.

### Cornish–Fisher expansion

- **ID:** k3_cornish_fisher
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/03_risk_lab.ipynb` — §3 VaR
- **Test:** none

Historical, parametric, and Cornish-Fisher VaR/CVaR for 1D and 21D horizons.

### Copula-based tail dependence

- **ID:** k4_copula_tail
- **Status:** **partial**
- **Evidence:** `research/notebooks/Phases/03_risk_lab.ipynb` — §8 copulas
- **Test:** none

Empirical lower-tail co-exceedance vs Gaussian-copula benchmark; fitted t/vine copulas planned.

## 3.2 Stress Testing

### Historical scenarios

- **ID:** k5_historical_stress
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/03_risk_lab.ipynb` — §6 stress
- **Test:** none

GFC, COVID crash, 2022, taper tantrum, EM/China devaluation replays.

### Hypothetical scenarios

- **ID:** k6_hypothetical_stress
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/03_risk_lab.ipynb` — §6 stress
- **Test:** none

Technology -30%, equity -10% via beta, and 300 bps liquidity-freeze exit-cost scenario.

### Regime-switching models

- **ID:** k7_regime_switching
- **Status:** **partial**
- **Evidence:** `research/notebooks/Phases/06_advanced_lab.ipynb` — §4 regime models
- **Test:** test_hmm_filter_is_causal_prefix_invariant_and_seed_stable

Two-state Gaussian HMM, GMM, and regime-conditioned covariance; switching regressions/allocations planned.

## 3.3 Risk Measures

### VaR (parametric, historical, Monte Carlo)

- **ID:** k8_var
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/03_risk_lab.ipynb` — §3 VaR
- **Test:** none

Historical, parametric, Monte Carlo VaR at 95%/99% for 1M/1Y horizons.

### CVaR / Expected Shortfall

- **ID:** k9_cvar_es
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/03_risk_lab.ipynb` — §3 CVaR
- **Test:** none

Historical, parametric, Monte Carlo CVaR compared; parametric CVaR-99 constraint tested.

### Drawdown risk

- **ID:** k10_drawdown_risk
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/01_portfolio_overview_lab.ipynb` — §5 drawdown
- **Test:** none

Maximum drawdown and duration across overview, risk, construction, and Portfolio-Research labs.

### Liquidity-adjusted VaR

- **ID:** k11_liquidity_var
- **Status:** **partial**
- **Evidence:** `research/notebooks/Phases/03_risk_lab.ipynb` — §7 liquidity
- **Test:** none

Liquidity-adjusted VaR/CVaR exit-cost sensitivity table; position-level ADV/spread data pending.

### Portfolio greeks (for derivatives)

- **ID:** k12_portfolio_greeks
- **Status:** **planned**
- **Evidence:** `research/notebooks/Quant-Research-Stack.ipynb` — §8 next experiments
- **Test:** none

Cash equities/ETFs only; derivatives risk after modeling a derivatives book.

## 4.1 Forecasting Models

### Time-series models — ARIMA, VAR, Prophet

- **ID:** m1_time_series
- **Status:** **partial**
- **Evidence:** `research/notebooks/Phases/06_advanced_lab.ipynb` — §2 time series
- **Test:** test_forecast_model_wrappers_and_dm_metric_shapes

ARIMA(1,0,0), local-level state-space, VAR(5) on SPY/rate changes; Prophet-style decomposition planned.

### ML regressors — Random Forest, XGBoost, LightGBM

- **ID:** m2_ml_regressors
- **Status:** **partial**
- **Evidence:** `research/notebooks/Phases/06_advanced_lab.ipynb` — §2 ML regressors
- **Test:** test_forecast_model_wrappers_and_dm_metric_shapes

Tree ensembles vs naive baselines; none beats naive here; purged walk-forward next.

### Deep learning — LSTM, GRU, Temporal CNNs, Transformers

- **ID:** m3_deep_learning
- **Status:** **partial**
- **Evidence:** `research/notebooks/Phases/06_advanced_lab.ipynb` — §2 deep learning
- **Test:** test_torch_mlp_and_seed_average_fit_with_epoch_curves

Simple GRU sequence forecast; LSTM/TCN/Transformer, walk-forward, seed stability planned.

### Volatility forecasting — deep volatility models

- **ID:** m4_volatility_forecasting
- **Status:** **partial**
- **Evidence:** `research/notebooks/Phases/06_advanced_lab.ipynb` — §7 volatility
- **Test:** test_garch_walkforward_and_dcc_shapes_and_causality

MLP volatility baseline alongside GARCH(1,1)-t; deep volatility MSE/QLIKE comparisons planned.

## 4.2 Clustering and Regime Detection

### K-means, DBSCAN, spectral clustering

- **ID:** m5_clustering
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/06_advanced_lab.ipynb` — §6 clustering
- **Test:** none

Clustering on PCA loadings; cluster stability across windows next.

### Hierarchical clustering for HRP

- **ID:** m6_hrp_clustering
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/05_construction_lab.ipynb` — §3 HRP
- **Test:** test_toy_hrp_tree_and_ward_sum_one_and_are_nonnegative

Hierarchical clustering used by HRP with toy acceptance check.

### Hidden Markov models

- **ID:** m7_hmm
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/06_advanced_lab.ipynb` — §4 HMM
- **Test:** test_hmm_filter_is_causal_prefix_invariant_and_seed_stable

Two-state Gaussian HMM with train/test decode, transition matrix, state stability.

### Gaussian mixture models

- **ID:** m8_gmm
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/06_advanced_lab.ipynb` — §4 GMM
- **Test:** none

Two-component GMM regime model compared with HMM test-period state statistics.

## 4.3 Anomaly Detection

### Isolation Forest

- **ID:** m9_isolation_forest
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/06_advanced_lab.ipynb` — §9 anomaly
- **Test:** none

Isolation Forest, Mahalanobis distance, and MLP autoencoder reconstruction-error detector on daily returns.

### Autoencoder reconstruction error

- **ID:** m10_autoencoder
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/06_advanced_lab.ipynb` — §9 anomaly
- **Test:** test_autoencoder_pca_comparison_and_anomaly_and_clustering

Autoencoder reconstruction error compared with Mahalanobis and Isolation Forest scores; false-positive diagnostics needed.

### Mahalanobis distance outlier detection

- **ID:** m11_mahalanobis
- **Status:** **built**
- **Evidence:** `research/notebooks/Phases/06_advanced_lab.ipynb` — §9 anomaly
- **Test:** none

Mahalanobis distance with Ledoit-Wolf covariance; flagged days inspected.

## 4.4 Machine-Learning Optimization

### Genetic algorithms

- **ID:** m12_genetic
- **Status:** **planned**
- **Evidence:** `research/notebooks/Quant-Research-Stack.ipynb` — §8 next experiments
- **Test:** none

Compare genetic algorithm with mixed-integer and convex-relaxation baselines on toy problems first.

### Particle swarm optimization

- **ID:** m13_pso
- **Status:** **planned**
- **Evidence:** `research/notebooks/Quant-Research-Stack.ipynb` — §8 next experiments
- **Test:** none

Test swarm methods on toy problems before portfolio weights.

### Bayesian optimization for hyperparameters

- **ID:** m14_bayesian_opt
- **Status:** **planned**
- **Evidence:** `research/notebooks/Quant-Research-Stack.ipynb` — §8 next experiments
- **Test:** none

Use for model selection/risk hyperparameters with nested walk-forward validation.

### Reinforcement learning allocation agents

- **ID:** m15_rl_agents
- **Status:** **planned**
- **Evidence:** `research/notebooks/Quant-Research-Stack.ipynb` — §8 next experiments
- **Test:** none

Test only after strong walk-forward baseline, explicit costs, and simple policy benchmark.

## 5.1 Data Engineering

### ETL pipelines for market data/fundamentals/alternative data

- **ID:** d1_etl
- **Status:** **partial**
- **Evidence:** `tests/test_rf.py` — test_daily_rf_is_positive_and_has_no_nans_after_first_valid
- **Test:** test_daily_rf_is_positive_and_has_no_nans_after_first_valid

`phase_utils.py` freezes yfinance into dated snapshots with manifests/hashes; orchestrated ETL planned.

### Tick-to-bar aggregation

- **ID:** d2_tick_to_bar
- **Status:** **planned**
- **Evidence:** `research/notebooks/Quant-Research-Stack.ipynb` — §8 next experiments
- **Test:** none

Daily bars only; add tick-to-bar when a tick source and execution question exist.

### Corporate actions adjustment

- **ID:** d3_corporate_actions
- **Status:** **partial**
- **Evidence:** `research/notebooks/Phases/02_analytics_lab.ipynb` — §2 metadata
- **Test:** none

Adjusted close prices and metadata checks; point-in-time ledger and manual audit planned.

### Survivorship-bias-free datasets

- **ID:** d4_survivorship
- **Status:** **planned**
- **Evidence:** `research/notebooks/Quant-Research-Stack.ipynb` — §8 next experiments
- **Test:** none

Current yfinance universe is survivorship-biased; point-in-time DATABANK extract is a priority.

## 5.2 Compute and Architecture

### Real-time streaming

- **ID:** d5_streaming
- **Status:** **planned**
- **Evidence:** `research/notebooks/Quant-Research-Stack.ipynb` — §8 next experiments
- **Test:** none

Production engineering capability outside research notebooks.

### Distributed computing

- **ID:** d6_distributed
- **Status:** **planned**
- **Evidence:** `research/notebooks/Quant-Research-Stack.ipynb` — §8 next experiments
- **Test:** none

Single-machine notebooks; add Ray/Dask when runtime is the bottleneck.

### GPU acceleration

- **ID:** d7_gpu
- **Status:** **planned**
- **Evidence:** `research/notebooks/Quant-Research-Stack.ipynb` — §8 next experiments
- **Test:** none

Add GPU path only when a validated experiment needs it.

### Cloud orchestration

- **ID:** d8_cloud
- **Status:** **planned**
- **Evidence:** `research/notebooks/Quant-Research-Stack.ipynb` — §8 next experiments
- **Test:** none

Local Docker services for app/IBKR gateway; cloud orchestration planned for production pipelines.

## 5.3 Backtesting and Simulation

### Event-driven backtesting

- **ID:** b1_event_driven
- **Status:** **planned**
- **Evidence:** `research/notebooks/Quant-Research-Stack.ipynb` — §8 next experiments
- **Test:** none

Vectorized walk-forward/rebalancing only; event-driven engine for path-dependent execution planned.

### Monte Carlo simulation

- **ID:** b2_monte_carlo
- **Status:** **built**
- **Evidence:** `src/portfolio_engine.py` — simulate_cholesky_asset_returns
- **Test:** none

Cholesky and block-bootstrap Monte Carlo for 1M/1Y horizons.

### Bootstrap resampling

- **ID:** b3_bootstrap
- **Status:** **built**
- **Evidence:** `src/portfolio_engine.py` — simulate_bootstrap_asset_returns
- **Test:** none

Circular block bootstrap with block size 5 vs Cholesky.

### Walk-forward analysis

- **ID:** b4_walk_forward
- **Status:** **partial**
- **Evidence:** `research/notebooks/Phases/05_construction_lab.ipynb` — §9 walk-forward
- **Test:** test_walk_forward_embargo_and_refit_cadence_are_causal

Trailing 252-day re-estimation with monthly/drift rebalancing and costs; Portfolio-Research walk-forward not audited.

### Transaction cost modeling

- **ID:** b5_transaction_cost_backtest
- **Status:** **partial**
- **Evidence:** `research/notebooks/Phases/05_construction_lab.ipynb` — §9 costs
- **Test:** none

10 bps cost and 10–100 bps cost/slippage sensitivity grid; spread/commission/impact models next.

### Slippage modeling

- **ID:** b6_slippage_modeling
- **Status:** **partial**
- **Evidence:** `research/notebooks/Phases/05_construction_lab.ipynb` — §9 costs
- **Test:** none

All-in cost/slippage grid 10–100 bps; explicit spread/square-root impact planned.

## 5.4 Deployment

### REST APIs for optimization engines

- **ID:** d9_rest_api
- **Status:** **planned**
- **Evidence:** `research/notebooks/Quant-Research-Stack.ipynb` — §8 next experiments
- **Test:** none

Clean service interface after tests and model cards are ready.

### Dash/Streamlit quant dashboards

- **ID:** d10_dashboard
- **Status:** **planned**
- **Evidence:** `research/notebooks/Quant-Research-Stack.ipynb` — §8 next experiments
- **Test:** none

Small dashboard after model registry and monitoring metrics are stable.

### CI/CD for quant models

- **ID:** d11_ci_cd
- **Status:** **built**
- **Evidence:** `scripts/check_consistency.py` — main
- **Test:** none

Unit tests, deterministic seeds, model-card checks, and consistency checker in CI.

### Model monitoring and drift detection

- **ID:** d12_model_monitoring
- **Status:** **planned**
- **Evidence:** `research/notebooks/Quant-Research-Stack.ipynb` — §8 next experiments
- **Test:** none

Rolling Sharpe, turnover, VaR exceptions, factor loadings, and input drift with review triggers.

## 6. Non-Obvious, High-Signal Quant Techniques

### Implied risk premia extraction

- **ID:** h1_implied_risk_premia
- **Status:** **partial**
- **Evidence:** `research/notebooks/Phases/05_construction_lab.ipynb` — §5 Black–Litterman
- **Test:** none

Portfolio-Research equilibrium prior not audited; Phase 5 uses equal-weight prior. Market-cap equilibrium prior verification/port pending.

### Term-structure modeling (Nelson–Siegel, Svensson)

- **ID:** h2_term_structure
- **Status:** **planned**
- **Evidence:** `research/notebooks/Quant-Research-Stack.ipynb` — §8 next experiments
- **Test:** none

Single `^TNX` rate proxy; point-in-time Treasury curve and Nelson-Siegel/Svensson factors planned.

### Copula-based portfolio construction

- **ID:** h3_copula_construction
- **Status:** **planned**
- **Evidence:** `research/notebooks/Quant-Research-Stack.ipynb` — §8 next experiments
- **Test:** none

Compare t/vine-copula allocation with Gaussian covariance optimizer on stress losses.

### Entropy pooling

- **ID:** h4_entropy_pooling
- **Status:** **planned**
- **Evidence:** `research/notebooks/Quant-Research-Stack.ipynb` — §8 next experiments
- **Test:** none

Test as alternative to Black-Litterman views; compare constraints and stability.

### Bayesian shrinkage of expected returns

- **ID:** h5_bayesian_shrinkage
- **Status:** **partial**
- **Evidence:** `research/notebooks/Phases/06_advanced_lab.ipynb` — §5 Bayesian means
- **Test:** test_empirical_bayes_positive_part_tau2_and_sector_pooling_rule

Hierarchical Bayesian mean shrinkage in advanced lab; posterior integration into optimizer planned.

### Multi-period dynamic optimization

- **ID:** h6_multi_period
- **Status:** **planned**
- **Evidence:** `research/notebooks/Quant-Research-Stack.ipynb` — §8 next experiments
- **Test:** none

Two-period problem vs myopic rebalancing.

### Transaction-cost-aware rebalancing frequency optimization

- **ID:** h7_rebalance_frequency
- **Status:** **partial**
- **Evidence:** `research/notebooks/Phases/05_construction_lab.ipynb` — §9 costs
- **Test:** none

Monthly vs 5pp drift band across 10–100 bps costs; explicit frequency optimization planned.

### Portfolio turnover minimization via convex relaxation

- **ID:** h8_turnover_relaxation
- **Status:** **partial**
- **Evidence:** `research/notebooks/Phases/05_construction_lab.ipynb` — §9 costs
- **Test:** none

Hard turnover constraint and turnover-penalized min-variance grid; convex-relaxation comparison planned.

### Risk budgeting with nonlinear constraints

- **ID:** h9_risk_budgeting
- **Status:** **partial**
- **Evidence:** `research/notebooks/Phases/05_construction_lab.ipynb` — §3 alternatives
- **Test:** none

Risk parity implemented; nonlinear risk-budget constraints inside optimizer planned.

### Multi-asset volatility targeting

- **ID:** h10_vol_targeting
- **Status:** **planned**
- **Evidence:** `research/notebooks/Quant-Research-Stack.ipynb` — §8 next experiments
- **Test:** none

Test across equity/bond/commodity proxies with costs and leverage limits.

### Cross-asset lead–lag modeling

- **ID:** h11_lead_lag
- **Status:** **planned**
- **Evidence:** `research/notebooks/Quant-Research-Stack.ipynb` — §8 next experiments
- **Test:** none

Lagged relationships with point-in-time data, multiple-testing controls, and out-of-sample checks.

