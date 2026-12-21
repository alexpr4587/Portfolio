# Hard-Coded Parameter Register (generated)

_Generated from `config/research_config.yaml` by `docs/build_docs.py --assumptions`. Do not edit by hand._

| Parameter | Type | Value |
|---|---|---|
| snapshot.date | scalar | 2026-12-19 |
| snapshot.path | scalar | research/data/snapshots/2026-12-19 |
| snapshot.prices_file | scalar | prices.parquet |
| snapshot.prices_universe50_file | scalar | prices_universe50.parquet |
| universe.sample | list | AAPL, MSFT, NVDA, JPM, XOM, JNJ, PG, HD |
| universe.benchmark | scalar | SPY |
| universe.factor_proxies | list | SPY, IWM, IWD, IWF, QUAL, USMV |
| universe.extra | list | QQQ, ^IRX, ^TNX |
| universe.broad_factor_config | scalar | research/config/benchmark_factor_universe.csv |
| universe.broad_factor_names | scalar | 50 |
| universe.sectors.Technology | scalar | 14 |
| universe.sectors.Financial Services | scalar | 7 |
| universe.sectors.Healthcare | scalar | 6 |
| universe.sectors.Communication Services | scalar | 6 |
| universe.sectors.Consumer Cyclical | scalar | 5 |
| universe.sectors.Consumer Defensive | scalar | 5 |
| universe.sectors.Industrials | scalar | 5 |
| universe.sectors.Energy | scalar | 2 |
| weights.sample_target.AAPL | scalar | 0.18 |
| weights.sample_target.MSFT | scalar | 0.18 |
| weights.sample_target.NVDA | scalar | 0.12 |
| weights.sample_target.JPM | scalar | 0.12 |
| weights.sample_target.XOM | scalar | 0.1 |
| weights.sample_target.JNJ | scalar | 0.1 |
| weights.sample_target.PG | scalar | 0.1 |
| weights.sample_target.HD | scalar | 0.1 |
| weights.initial_capital | scalar | 100000 |
| weights.flows.deposit_1 | scalar | 10000 |
| weights.flows.deposit_2 | scalar | 5000 |
| weights.flows.withdrawal | scalar | -8000 |
| windows.phase1_book_start | scalar | 2019-01-01 |
| windows.phase2_price_window | scalar | 2019-01-03 -> 2026-12-18 |
| windows.phase3_risk_window | scalar | 2005-01-04 -> 2026-12-18 |
| windows.phase5_backtest_start | scalar | 2019-01-01 |
| windows.phase5_primary_lookback | scalar | 252 |
| windows.phase5_primary_mode | scalar | monthly |
| windows.phase5_frontier_train_end | scalar | 2021-12-31 |
| windows.phase5_frontier_oos_start | scalar | 2022-01-01 |
| windows.phase6_factor_start | scalar | 2015-01-01 |
| windows.phase6_train_end | scalar | 2021-12-31 |
| windows.phase6_test_start | scalar | 2022-01-01 |
| seeds.global | scalar | 42 |
| seeds.numpy | scalar | 42 |
| seeds.python_hash | scalar | 42 |
| seeds.torch | scalar | 42 |
| risk_free.preferred_ticker | scalar | ^IRX |
| risk_free.fallback_ticker | scalar | ^TNX |
| risk_free.periods_per_year | scalar | 252 |
| covariance.ewma_lambda | scalar | 0.94 |
| covariance.shrink_target | scalar | scaled_identity |
| covariance.condition_number_monitor | scalar | True |
| risk_measures.confidence_levels | list | 0.95, 0.99 |
| risk_measures.horizons | list | 1, 21 |
| risk_measures.pot_threshold_quantile | scalar | 0.9 |
| risk_measures.cf_invalid_abs_z | scalar | 4 |
| risk_measures.rolling_var_lookback | scalar | 250 |
| stress.shocks.equity | list | -0.2, -0.1 |
| stress.shocks.rate_bp | scalar | 200 |
| stress.shocks.technology | scalar | -0.3 |
| stress.shocks.liquidity_bp | scalar | 300 |
| stress.windows | list | Global financial crisis (2008-09 to 2009-03), COVID crash (2020-02 to 2020-03), 2022 rate/equity shock (2022 full year), Taper tantrum (2013-05-22 to 2013-06-24), EM/China devaluation (2015-08-10 to 2015-08-26) |
| pOT.block_size | scalar | 20 |
| pOT.bootstrap_draws | scalar | 500 |
| pOT.co_exceedance_quantile | scalar | 0.05 |
| liquidity.portfolio_value | scalar | 1e+07 |
| liquidity.participation_rate | scalar | 0.2 |
| liquidity.impact_coefficient | scalar | 0.1 |
| liquidity.max_quote_spread_bps | scalar | 100 |
| liquidity.fallback_adv_shares.AAPL | scalar | 40000000 |
| liquidity.fallback_adv_shares.MSFT | scalar | 25000000 |
| liquidity.fallback_adv_shares.NVDA | scalar | 200000000 |
| liquidity.fallback_adv_shares.JPM | scalar | 8000000 |
| liquidity.fallback_adv_shares.XOM | scalar | 14000000 |
| liquidity.fallback_adv_shares.JNJ | scalar | 8000000 |
| liquidity.fallback_adv_shares.PG | scalar | 9500000 |
| liquidity.fallback_adv_shares.HD | scalar | 5000000 |
| liquidity.fallback_spread_bps.AAPL | scalar | 5 |
| liquidity.fallback_spread_bps.MSFT | scalar | 5 |
| liquidity.fallback_spread_bps.NVDA | scalar | 5 |
| liquidity.fallback_spread_bps.JPM | scalar | 5 |
| liquidity.fallback_spread_bps.XOM | scalar | 5 |
| liquidity.fallback_spread_bps.JNJ | scalar | 5 |
| liquidity.fallback_spread_bps.PG | scalar | 5 |
| liquidity.fallback_spread_bps.HD | scalar | 5 |
| phase4.config | scalar | research/config/fundamentals_config.json |
| phase4.universe_file | scalar | research/config/benchmark_factor_universe.csv |
| phase4.pe_vendor_divergence_threshold | scalar | 0.25 |
| phase4.equity_risk_premium | scalar | 0.05 |
| phase4.cost_debt_spread_default | scalar | 0.015 |
| phase4.terminal_growth | scalar | 0.025 |
| phase4.discount_rate_sensitivity | list | 0.07, 0.08, 0.09, 0.1, 0.11, 0.12 |
| phase4.terminal_growth_sensitivity | list | 0.015, 0.02, 0.025, 0.03, 0.035 |
| phase4.valuation_weight_default | scalar | 0.1 |
| phase4.valuation_weight_grid | list | 0.1, 0.25, 0.4 |
| phase4.roic_persistence_threshold | scalar | 0.15 |
| phase4.tax_fallback | scalar | 0.21 |
| phase4.tax_clip | list | 0, 0.5 |
| phase5.config | scalar | research/config/construction_config.json |
| phase5.max_weight | scalar | 0.4 |
| phase5.min_variance_binding_cap | scalar | 0.25 |
| phase5.max_leverage | scalar | 1.3 |
| phase5.borrow_spread | scalar | 0.015 |
| phase5.equity_risk_premium | scalar | 0.05 |
| phase5.bl_risk_aversion | scalar | 2.5 |
| phase5.bl_tau | scalar | 0.05 |
| phase5.bl_view_confidence | scalar | 0.35 |
| phase5.bl_view_tilt_scale | scalar | 0.01 |
| phase5.bl_tau_grid | list | 0.01, 0.05, 0.1, 0.25 |
| phase5.bl_confidence_scale_grid | list | 0.1, 0.25, 0.5, 1 |
| phase5.hcp_clusters | scalar | 3 |
| phase5.resample_draws | scalar | 500 |
| phase5.backtest_resample_draws | scalar | 10 |
| phase5.resample_block_size | scalar | 20 |
| phase5.bootstrap_draws | scalar | 500 |
| phase5.cvar_alphas | list | 0.99, 0.95 |
| phase5.cvar_regularized_max_weight | scalar | 0.25 |
| phase5.cvar_regularized_min_weight | scalar | 0.02 |
| phase5.cvar_diversification_penalty | scalar | 0.005 |
| phase5.vol_target | scalar | 0.12 |
| phase5.vol_target_ewma_lambda | scalar | 0.94 |
| phase5.vol_target_caps | list | 1, 1.5 |
| phase5.cost_grid_bps | list | 10, 25, 50, 100 |
| phase5.cardinality_k | scalar | 4 |
| phase5.drift_band | scalar | 0.05 |
| phase6.config | scalar | research/config/advanced_config.json |
| phase6.hmm_state_grid | list | 2, 3, 4 |
| phase6.hmm_validation_fraction | scalar | 0.2 |
| phase6.hmm_seeds | scalar | 20 |
| phase6.scorecard_alpha | scalar | 0.1 |
| phase6.scorecard_min_subperiod_wins | scalar | 2 |
| phase6.pca_loading_stability_threshold | scalar | 0.7 |
| phase6.clustering.k_range | list | 2, 3, 4, 5, 6 |
| phase6.clustering.rolling_window | scalar | 252 |
| phase6.clustering.step | scalar | 63 |
| phase6.clustering.gap_refs | scalar | 10 |
| phase6.autoencoder.epochs | scalar | 120 |
| phase6.autoencoder.bottleneck | scalar | 3 |
| phase6.autoencoder.hidden | scalar | 16 |
| phase6.autoencoder.batch_size | scalar | 64 |
| phase6.autoencoder.patience | scalar | 12 |
| phase6.autoencoder.seed | scalar | 42 |
| phase6.anomaly.rolling_window | scalar | 252 |
| phase6.anomaly.thresholds | list | 3, 5, 7, 10 |
