# Methods — formulas, assumptions, interpretation, limits and tests

This is the method register for the research labs and the dashboard backend.
Each row gives the formula, the assumptions that make it meaningful, how to read
the result, the main limitation, and where the code and tests live.

Notebook cells refer to the executed notebooks under
`research/notebooks/Phases/`. The research library lives in `src/`; the dashboard
has a separate implementation in `backend/app/`. Where both implement the same
idea, `tests/test_cross_implementations.py` documents agreement and differences.

## Conventions used across methods

- **Return type:** research covariance and risk math use simple returns
  (`expm1(log returns)` when starting from log prices). Do not mix log-return
  covariance with simple-return P&L.
- **Risk-free rate:** causal daily series from `^IRX`, falling back to `^TNX`
  where `^IRX` is missing, forward-filled after the first valid observation.
  Dashboard research fallbacks use a documented clamp/fallback policy rather
  than a flat historical rate.
- **Sharpe:** canonical research Sharpe is arithmetic mean daily excess return
  divided by daily excess standard deviation, annualised by `sqrt(252)`. The
  dashboard `sharpe_rf0` field is explicitly labelled as using rf = 0 and is not
  the canonical Sharpe.
- **Annualisation:** research uses trading periods where stated; dashboard
  performance/risk annualises with elapsed calendar time and observed frequency
  so irregular snapshot spacing does not fabricate extra observations.
- **Time discipline:** backtests use trailing/expanding windows. Views, scaling,
  regime labels and model selection must use information available at the
  decision date. Future data must not change weights on a rebalance date.
- **Status meaning:** “built” means implemented, executed and inspectable; it
  does not mean production-grade, profitable or free of the limitation noted.

---

## Phase 1 — Accounting and attribution

| Method | Formula | Assumptions | Interpretation | Limitations | Source and test |
|---|---|---|---|---|---|
| Flow-adjusted return | `r_t = (NAV_t - F_t) / NAV_{t-1} - 1` | External flows occur at period end; NAV and flow signs are correct | Removes the mechanical effect of deposits/withdrawals on period return | Sparse or intraday flows are approximated by dated snapshots | `phase_utils.py`; `backend/app/performance.py`; `tests/test_backend_performance.py` |
| TWR index | `I_t = product(1 + r_t)`; `TWR = I_last - 1` | Same flow timing as above; consistent snapshot frequency | Investment performance independent of external-flow timing | Not dollar-weighted; a single snapshot has no return | Phase 1 notebook; `performance.py::_twr_index`; `tests/test_phase3_audit.py` |
| MWR / XIRR | solve `sum C_t / (1+r)^((d_t-d_0)/365.25) = 0` with Brent/bisection | External flows and terminal value are dated; annualised only when window is long enough and flows exist | Investor-dollar experience including timing of contributions | Short windows are reported as cumulative period MWR, not annualised; no-flow windows omit MWR | Phase 1 notebook; `performance.py::_xirr`, `_mwr`; `tests/test_backend_performance.py` |
| NAV reconciliation | `NAV = holdings value + cash`; asset/cash daily contributions sum to flow-adjusted return | Position marks, cash and flows are on the same date/currency basis | Accounting identities catch stale marks or missing cash | FX is not converted in the dashboard; reconciled residual is not economic alpha | Phase 1 notebook cells; `tests/test_backend_reconciliation.py` |
| Carino log attribution | `k_t = ln(1+R_t)/R_t`, `K = ln(1+R)/R`; contribution `= sum c_it * k_t / K` | Period returns above `-1`; daily contributions from the same book | Multi-period additive contributions compound back to cumulative TWR | Sensitive to large negative or zero returns; still an attribution approximation | Phase 1 notebook; `tests/test_phase3_audit.py`; notebook assertions |
| Brinson–Fachler attribution | Allocation `(w_p - w_b)(r_b - r_total)`, selection `w_b(r_p - r_b)`, interaction | Sector weights/returns and benchmark sector mapping are complete | Splits active return into sector allocation and security selection | Sensitive to sector taxonomy and benchmark proxy; interaction is not skill by itself | Phase 1 notebook cell; model card `phase1_attribution_2026-12-19.md` |
| Factor-proxy regression attribution | Regress portfolio/factor returns; contribution from beta times factor return | Factor proxies are approximate and contemporaneous | Describes co-movement with value/quality/growth/momentum/size proxies | Proxies are not official Fama–French factors; correlation is not causation | Phase 1 notebook; Phase 2 factor code; `tests/test_phase6_advanced.py::test_factor_tests_separate_contemporaneous_and_lagged_predictive` |
| Drawdown | `wealth_t / cummax(wealth_t) - 1`; peak, trough, recovery dates | Wealth index is positive and uses the same flow policy | Shows path loss from a prior high, not just endpoint volatility | Depends on sample start/end; no intrayday drawdown | Phase 1/3 notebooks; `backend/app/risk.py::drawdown_episodes`; `tests/test_backend_risk.py::test_drawdown_episodes_peak_trough_recovery` |

---

## Phase 2 — Exposures, covariance and factors

| Method | Formula | Assumptions | Interpretation | Limitations | Source and test |
|---|---|---|---|---|---|
| Cross-sectional z-score exposure | Winsorise at 5th/95th percentiles, then `z = (x - mean)/std` within universe or broad market | Fundamental inputs are on a comparable fiscal basis; current-vintage data for snapshot analysis | Positive = above peers; negative = below peers | Current-vintage metadata, not point-in-time; winsorisation is a modelling choice | Phase 2 notebook cell; `src/factors.py`; `tests/test_backend_quant.py` factor tests |
| Sample covariance | `S = X^T X / (T-1)` on simple returns | IID-ish stationary returns, enough observations relative to assets | Baseline dispersion and correlation estimate | Noisy and ill-conditioned when assets are many or history is short | `src/estimators.py`; `backend/app/optimizer.py`; `tests/test_phase6_advanced.py::test_covariance_estimators_are_psd_and_oos_summary_has_daily_losses` |
| Ledoit–Wolf / OAS shrinkage | `Sigma_hat = (1 - delta) S + delta * mu I` | Shrinkage target is a scaled identity; delta estimated from sample | Pulls extreme eigenvalues inward and improves conditioning | Not a guarantee of better out-of-sample weights; delta is sample-specific | `sklearn.covariance.LedoitWolf`, `OAS`; `src/estimators.py`; `tests/test_cross_implementations.py::test_cross_oas_and_ledoit_wolf_match_sklearn_references` |
| Factor-implied covariance | `Sigma_factor = B Sigma_F B^T + Psi` | Factor exposures and factor covariance are stable; residual variance is diagonal | Low-dimensional covariance with explicit systematic and specific risk | Misspecified factors or unstable loadings distort risk; proxy factors are approximate | Phase 2 notebook; `tests/test_backend_quant.py::test_ledoit_wolf_and_factor_cov_are_psd` |
| Walk-forward covariance comparison | Fit on pre-year data, form long-only min-variance weights, measure realised test-year volatility/Frobenius error | Train/test split is causal; no test-year re-estimation | Tests whether covariance estimators survive out of sample, not just in-sample fit | One split and a small eight-name panel limit generality | Phase 2 notebook; `tests/test_phase6_advanced.py` covariance tests |
| Rolling factor betas | Rolling OLS on trailing window (for example `252` days) | Regressors are aligned on common dates and available causally | Tracks changing factor exposure over time | Window choice changes sensitivity; OLS is not causal proof | Phase 2 notebook; `tests/test_backend_advanced.py` |
| HHI and effective N | `HHI = sum w_i^2`; `N_eff = 1/HHI` | Weights are portfolio weights (long-only or absolute-value convention stated) | Higher HHI / lower effective N means more concentrated | Ignores covariance; two names can be highly correlated | `backend/app/analytics.py::concentration`; `tests/test_backend_analytics.py::test_concentration_matches_hand_calculation` |
| ETF overlap and holdings proxy | Top-10 holdings overlap and sector attribution; documented fallback when holdings are missing | Holdings excerpts are current and top-10, not full holdings | Shows hidden look-through concentration and incremental overlap | Top-10 is incomplete; fallback is a proxy, not the full fund | Phase 2 notebook; `research/data/etf_holdings/`; `tests/test_backend_analytics.py` |

---

## Phase 3 — Risk, tails and stress

| Method | Formula | Assumptions | Interpretation | Limitations | Source and test |
|---|---|---|---|---|---|
| Sample / EWMA volatility | Sample std or `sigma_t^2 = lambda sigma_{t-1}^2 + (1-lambda) r_{t-1}^2`; annualise with period count | Returns are simple; EWMA lambda is fixed in config | Recent-risk tracker vs full-sample average; EWMA reacts faster | EWMA has no long-memory volatility mean reversion; lambda choice matters | Phase 3 notebook; `backend/app/risk.py::ewma_volatility`; `tests/test_rf.py`; `tests/test_phase6_advanced.py` |
| Beta, alpha, R² | OLS of excess returns on benchmark excess returns | Linear single-factor relation; aligned dates; rf series is causal | Beta = market sensitivity; alpha = average unexplained excess return | Omitted factors, estimation error and time-varying beta; alpha is not proof of skill | Phase 3 notebook; `risk.py::beta_alpha`; `tests/test_backend_risk.py::test_beta_alpha_is_exact_for_two_times_benchmark` |
| Historical VaR / ES | Empirical quantile of loss; ES = mean loss beyond VaR quantile | History is representative of future tail; observations are comparable | Distribution-free tail estimate for the stated window | Small tail samples, regime changes, serial dependence and overlapping windows | Phase 3 notebook; `risk.py::historical_var_es`; `tests/test_backend_risk.py::test_historical_var_es_hand_checked` |
| Normal / Student-t VaR / ES | Closed-form quantile/ES using mean, vol and (for t) tail parameter | Gaussian or Student-t iid returns | Fast parametric benchmark; normal understates fat tails | Normality is false for many portfolios; t still assumes a stationary shape | Phase 3 notebook; `risk.py::normal_var_es`; `tests/test_backend_risk.py::test_normal_var_matches_closed_form` |
| GARCH(1,1)-t FHS | Fit GARCH variance and t innovations; filter historical standardized residuals for VaR/ES | Volatility clustering; conditional distribution has a t tail | Combines time-varying variance with empirical tail shape | Parameter instability, model risk and no jumps unless present in history | Phase 3 notebook; `tests/test_phase6_advanced.py::test_garch_walkforward_and_dcc_shapes_and_causality` |
| POT / GPD | `P(L > x) = (N_u/N) (1 + xi (x-u)/beta)^(-1/xi)` for exceedances above threshold `u` | Exceedances follow a GPD; threshold high enough; tail is roughly stationary | Models the extreme tail beyond the threshold | Threshold sensitivity; few exceedances make shape/tail unstable | Phase 3 notebook; `tests/test_backend_quant.py::test_gpd_mom_recovers_shape_on_simulated_exceedances`, `test_pot_var_es_ordering` |
| Cornish–Fisher | Adjust normal quantile using skewness and excess kurtosis; reject when `abs(z_CF) > 4` | Moments exist and expansion is accurate only for modest non-normality | Flags when the expansion is invalid instead of reporting a misleading quantile | Can fail for heavy tails; rejection is a feature, not a missing value to hide | Phase 3 notebook; `risk.py::cornish_fisher_var`; `tests/test_backend_risk.py::test_cornish_fisher_reduces_to_normal_without_skew_and_kurtosis` |
| 21-day Cornish–Fisher scaling | i.i.d.-scaled moments (`skew/sqrt(21)`, `excess kurtosis/21`) plus direct overlapping returns | Scaling assumes iid; direct overlapping windows are dependent | Shows horizon scaling and why overlapping samples inflate apparent precision | Do not treat overlapping windows as independent observations | Phase 3 notebook; audit finding in `docs/history/AUDIT_RESOLUTION.md` |
| VaR backtests | Kupiec unconditional coverage, Christoffersen independence/conditional coverage on rolling VaR exceptions | Exceptions are Bernoulli; rolling window is causal | Tests frequency and clustering of breaches, not just one VaR number | Power is low in short samples; multiple testing and model recalibration matter | Phase 3 notebook cell; risk model card `phase3_risk_engine_2026-12-19.md` |
| Stress scenarios | Historical replays and hypothetical shocks applied to current exposures/factors | Scenario shocks represent plausible transmission; factor mapping is stable | Translates a scenario into P&L impact and identifies concentration | Historical scenario may not repeat; linear factor pass-through misses nonlinearity | Phase 3 notebook; `tests/test_backend_quant.py` stress smoke tests |
| Liquidity-adjusted VaR | Half-spread plus square-root impact `coef * daily_vol * sqrt(days_to_liquidate)` conditioned on participation/ADV | ADV/spread fallbacks are reasonable; liquidation horizon specified | Adds execution/liquidation cost to tail risk | Snapshot liquidity is not point-in-time and can change sharply in stress | Phase 3 notebook; `research/config/risk_liquidity_config.json`; risk model card |
| Tail dependence / copula | Empirical joint exceedance vs Gaussian/t-copula baseline | Tail events are jointly distributed; copula fit is adequate for the sample | Checks whether diversification fails in the tail | Small tail samples; copula choice and dependence assumptions dominate results | Phase 3 notebook; `features_status.yaml` row `k4_copula_tail` |
| Component / marginal VaR and factor risk | Euler decomposition of portfolio risk into component contributions; factors via exposures | Risk measure is homogeneous and differentiable in the chosen approximation | Identifies which positions/factors drive risk, not just total VaR | Component risk depends on covariance estimate and can mislead under non-elliptical tails | Phase 3 notebook; `features_status.yaml` risk decomposition rows; `tests/test_backend_risk_book.py` |

---

## Phase 4 — Fundamentals

| Method | Formula | Assumptions | Interpretation | Limitations | Source and test |
|---|---|---|---|---|---|
| NOPAT, invested capital, ROIC | `NOPAT = EBIT * (1 - tax)`; ROIC `= NOPAT / invested capital`; ROE/ROTCE as reported or derived | Accounting statements are consistent and tax rate is available/fallback | Profitability relative to capital invested; higher is better only with quality and sustainability context | Accounting distortions, one-off items and industry differences (especially banks) | Phase 4 notebook; `backend/app/fundamentals.py`; `tests/test_backend_fundamentals.py` |
| Margins, FCF, growth, leverage, coverage, dilution | Ratios from revenue, EBIT, net income, cash flow, debt, shares | Statement period alignment; sign conventions | Describes profitability, cash conversion, balance-sheet risk and dilution | Statement lag, seasonality, accounting policy and missing fields | Phase 4 notebook; `tests/test_backend_fundamentals.py::test_sec_bronze_metrics_and_explicit_na` |
| Split audit | Compare statement share change around a split with split ratio | Split dates and ratios are correct; statements may already be split-adjusted | Validates whether per-share history is comparable across the split | Missing splits or mixed adjusted/unadjusted statements break per-share comparisons | Phase 4 notebook cell; `research/config/fundamentals_config.json`; acceptance checks |
| Financial/bank template masking | Suppress non-meaningful industrial metrics for banks/financials with explicit reason codes | Sector/industry classification is correct | Avoids scoring banks on metrics that do not apply | Template rules are coarse; classification errors propagate | Phase 4 notebook; `fundamentals.py`; `tests/test_backend_fundamentals.py` |
| P/E vendor divergence | Flag when computed and vendor P/E differ by more than the configured relative threshold (`25%`) | Both numerator/denominator refer to the same period and share basis | Surfaces data-quality/definition differences instead of silently trusting one source | Different vendors may intentionally use adjusted/diluted definitions | Phase 4 notebook; `research_config.yaml` phase4 threshold |
| Reverse DCF | Option A: levered FCF at cost of equity vs market cap; Option B: unlevered FCF at WACC vs enterprise value; solve implied growth from price | FCF is representative, discount rate is defensible, terminal assumptions stated | Shows growth expectations embedded in price, not a price target | Highly sensitive to FCF, WACC/cost of equity and terminal growth; not a forecast | Phase 4 notebook cells; `fundamentals.py`; `tests/test_backend_fundamentals.py::test_reverse_dcf_unavailable_without_inputs` |
| Quality/valuation score | Weighted cross-sector score with explicit valuation weight sensitivity | Metrics are comparable after template masking; weights are policy choices | Ranks businesses for research triage, not a buy list | Weight sensitivity and current-vintage data; no claim of alpha | Phase 4 notebook; scoring tables in results JSON; model card |

---

## Phase 5 — Portfolio construction

| Method | Formula | Assumptions | Interpretation | Limitations | Source and test |
|---|---|---|---|---|---|
| Black–Litterman prior | `pi = delta * Sigma * w_mkt` using snapshot market-cap weights | Market-cap weights and covariance are reasonable equilibrium proxies | Starting expected excess returns implied by market equilibrium | Snapshot market caps are current-vintage; delta and Sigma are choices | Phase 5 notebook cells; `src/optimizers.py::black_litterman_score_weights`; `tests/test_cross_implementations.py::test_cross_black_litterman_agrees` |
| Black–Litterman posterior | `mu_BL = [(tau Sigma)^-1 + P^T Omega^-1 P]^-1 [(tau Sigma)^-1 Pi + P^T Omega^-1 Q]` | Views `P,Q`, confidence/Omega and tau are specified causally | Blends equilibrium prior with views; confidence shrinks the view impact | Posterior is only as good as the views/Omega; sensitive to tau and confidence | Phase 5 notebook cell; `tests/test_optimizers.py::test_black_litterman_omega_and_posterior_match_hand_computed_two_asset` |
| Mean-variance / efficient frontier | Maximise `w^T mu - (gamma/2) w^T Sigma w` (or target-return frontier) subject to constraints | Expected returns and covariance are known/estimated; constraints are convex as implemented | Trade-off between expected return and variance; frontier points are in-sample | Expected-return estimates dominate; constrained frontier can concentrate in few names | `src/optimizers.py`; `tests/test_optimizers.py::test_every_optimizer_satisfies_its_constraints`; `tests/test_backend_quant.py::test_sample_frontier_envelope_is_pareto_and_caps_respected` |
| Minimum variance | Minimise `w^T Sigma w` subject to full-investment/long-only/cap constraints | Covariance is a usable risk model | Lowest forecast volatility among feasible portfolios | Ignores expected return; can be unstable and concentrated without caps | `src/optimizers.py`; `src/portfolio_engine.py`; `tests/test_optimizers.py::test_toy_min_variance_matches_brute_force_grid` |
| Risk parity | Choose weights so each asset's risk contribution is equal (CCD/ERC), or documented diagonal closed form | Covariance is positive definite; risk contributions defined | Balances risk rather than capital; often more diversified than cap-weighted | Sensitive to covariance; can use leverage when unconstrained; inverse-vol is not general risk parity | `backend/app/optimizer.py`; `src/optimizers.py`; `tests/test_optimizers.py::test_toy_risk_parity_has_equal_risk_contributions`; `tests/test_backend_optimizer.py::test_risk_parity_equalises_risk_contributions` |
| HRP / HCP / min correlation / max diversification | Hierarchical clustering and recursive bisection (HRP/HCP); optimise correlation or diversification ratio for the alternatives | Correlation/covariance is meaningful and clustering distance is chosen deliberately | Hierarchical allocations avoid inverting an ill-conditioned covariance and diversify across clusters | Tree/linkage and leaf-order choices matter; HRP variants can differ materially | `src/optimizers.py`; `tests/test_optimizers.py::test_toy_hrp_tree_and_ward_sum_one_and_are_nonnegative`; `tests/test_cross_implementations.py::test_cross_hrp_variants_differ_by_bisection_and_leaf_order` |
| Fractional Kelly | Maximise historical log-growth with cash, weight/leverage caps and borrow spread; scale by fraction | Historical return distribution is representative; borrow/lending rates are modelled | Growth-optimal sizing under constraints, shrunk for estimation error by the fraction | Highly sensitive to estimated means; leverage and fat tails make full Kelly dangerous | `src/optimizers.py::fractional_kelly_weights`; Phase 5 notebook; model card |
| CVaR LP (Rockafellar–Uryasev) | Minimise `alpha + (1/((1-c) N)) sum max(0, -r_it w - alpha)` over weights and alpha | Empirical tail scenarios are representative; c is the tail level | Directly controls average loss beyond VaR rather than variance | Tail sample size and scenario dependence; LP optimum can concentrate | `src/optimizers.py::empirical_cvar_weights`; `tests/test_optimizers.py::test_toy_cvar_lp_sums_to_one_and_reports_tail_count` |
| Cardinality constraints | `sum y_i = k`, `0 <= w_i <= w_max y_i`, `y_i in {0,1}`; exact enumeration fallback when MIP solver is unavailable | k is small enough or solver supports MIP | Limits the number of holdings while respecting caps | Combinatorial search can be expensive; enumeration fallback is exact only for the enumerated subset | `src/optimizers.py`; `tests/test_optimizers.py::test_cardinality_mip_formulation_and_enumeration_fallback` |
| Causal backtest | Trailing/expanding lookback; drift between rebalances; monthly or drift-band trades; spread/impact costs charged on entry and rebalance; cash earns historical rf | Signals, covariance and BL views use only data available at decision time; cost model is explicit | Compares implementable strategies net of modelled turnover costs | Costs omit taxes/commissions/slippage beyond the model; current-vintage universe; sample-specific winners | `src/optimizers.py::run_backtest`; `backend/app/quant.py`; `tests/test_phase5_causal.py::test_future_data_does_not_change_weights_on_rebalance_date`; `tests/test_phase3_audit.py::test_walk_forward_trailing_views_are_causal_and_costs_charge_entry` |
| Block bootstrap Sharpe difference | Resample blocks to preserve serial dependence; compute Sharpe difference CI and p-values; Holm-adjust across comparisons | Block size captures dependence; comparison universe is explicit | Tests whether an active return/Sharpe difference is plausibly noise | P-values depend on block size, sample and multiple comparisons; current-book universe is selection-biased | Phase 5 notebook; `backend/app/quant.py`; `tests/test_phase3_audit.py::test_wf_stats_sharpe_uses_historical_rf_and_holm_is_monotone` |

---

## Phase 6 — Advanced research

| Method | Formula | Assumptions | Interpretation | Limitations | Source and test |
|---|---|---|---|---|---|
| PCA statistical factors | Eigen-decompose covariance/correlation; align loading signs by inner product | Linear low-rank structure; sample covariance is meaningful | Extracts common variance factors and shows explained-variance concentration | Linear/Gaussian; PCA is rotationally unstable without sign/loading checks; small cross-section | Phase 6 notebook; `tests/test_backend_advanced.py::test_pca_variance_explained_sums_to_one` |
| Factor contemporaneous vs predictive tests | Fit factor regressions contemporaneously; forecast out of sample with lagged information; DM test vs naive | Train/test split is causal; lag/embargo prevents leakage | Separates “explains same-day returns” from “predicts future returns” | Lag choice, regime changes, ETF proxies and multiple testing | Phase 6 notebook; `tests/test_phase6_advanced.py::test_factor_tests_separate_contemporaneous_and_lagged_predictive` |
| Gaussian HMM regimes | Baum–Welch EM; causal filtering at decision time; order states by conditional volatility | Hidden Markov dynamics; Gaussian emissions; state count selected causally | Describes regime persistence/volatility states and stress conditions | Gaussian HMM is an approximation; label switching handled by ordering; regime shifts may not persist | Phase 6 notebook; `tests/test_phase6_advanced.py::test_hmm_filter_is_causal_prefix_invariant_and_seed_stable`; `tests/test_phase3_audit.py::test_hmm_state_selection_does_not_use_test_data` |
| Regime-conditioned covariance | Estimate covariance per inferred regime and compare with unconditional via daily loss/DM/Frobenius | Regime labels are causal; enough observations per regime | Tests whether regime conditioning improves risk forecasts | Short regime histories and estimation noise can make regime covariance worse (as documented) | Phase 6 notebook; `tests/test_phase6_advanced.py::test_regime_covariance_forecast_and_volatility_loss_helpers` |
| Empirical-Bayes sector means | Sector-pooled posterior mean with positive-part between-sector variance `tau2`; shrinkage weight from sampling variance | Stock means are exchangeable within sector; sampling variance is known/estimated | Pulls noisy individual means toward sector priors, reducing estimation error | Sector pooling can hide genuine cross-sectional differences | `src/estimators.py`; `tests/test_phase6_advanced.py::test_empirical_bayes_positive_part_tau2_and_sector_pooling_rule` |
| Shrinkage covariance alternatives | Compare Bayesian/structured shrinkage covariance with Ledoit–Wolf on daily MV and Frobenius loss | OOS split is causal; loss function is stated | Measures risk-forecast accuracy rather than in-sample fit | Loss is sensitive to scaling and portfolio construction rules | `src/estimators.py`; `tests/test_phase6_advanced.py::test_covariance_estimators_are_psd_and_oos_summary_has_daily_losses` |
| Time-series / ML / neural forecasts | Causal walk-forward ARIMA/VAR/RF/XGB/LGBM and small neural models; scale using train data; early stopping and seed averaging | Features are lagged; embargo; model selection inside training | Tests whether forecasts beat naive baselines out of sample | Small sample, hyperparameter search, nonstationarity; neural models are under-trained relative to production | Phase 6 notebook; `tests/test_phase6_advanced.py::test_walk_forward_embargo_and_refit_cadence_are_causal`, `test_forecast_model_wrappers_and_dm_metric_shapes`, `test_torch_mlp_and_seed_average_fit_with_epoch_curves` |
| GARCH/GJR/EGARCH and DCC | Univariate conditional variance variants; DCC dynamic correlations; compare to EWMA/naive with OOS loss/DM | Conditional volatility dynamics; DCC constraint `alpha + beta < 1` and optimizer succeeds | Tests whether dynamic volatility/correlation forecasts improve risk forecasts | DCC can fail to converge; multivariate noise; no guarantee of OOS superiority | Phase 6 notebook; `tests/test_phase6_advanced.py::test_garch_walkforward_and_dcc_shapes_and_causality` |
| Autoencoder vs PCA | Reconstruction error with bottleneck; compare test MSE and DM vs PCA | Neural autoencoder is identifiable enough; train/test split; seed chosen | Tests whether nonlinear compression adds information beyond PCA | Small data, training instability; autoencoder can underperform PCA (documented) | Phase 6 notebook; `tests/test_phase6_advanced.py::test_autoencoder_pca_comparison_and_anomaly_and_clustering` |
| Anomaly detection | Isolation Forest, Mahalanobis distance, autoencoder reconstruction error; stress separation via ROC AUC/Mann–Whitney | Stress labels are meaningful; contamination/thresholds chosen without test leakage | Ranks observations by unusualness and tests separation of known stress days | Label quality and threshold choice; anomalies are not automatically bad returns | Phase 6 notebook; `tests/test_phase6_advanced.py::test_autoencoder_pca_comparison_and_anomaly_and_clustering` |
| Clustering / regime detection | K-means/DBSCAN/spectral/hierarchical/GMM; gap/silhouette selection; rolling ARI stability | Distance metric and features are scaled sensibly; k range is explicit | Groups similar assets/regimes and tests whether clusters persist | Cluster labels can be unstable; small sample; DBSCAN is not part of every evaluated choice | Phase 6 notebook; `tests/test_phase6_advanced.py` clustering tests; `tests/test_backend_advanced.py::test_single_linkage_clusters_groups_correlated_blocks` |
| Scorecard | Pass a rule such as beat baseline, DM p below threshold and enough subperiod wins | Baselines and test window are fixed before evaluation | Summarises which experiments survive OOS checks instead of cherry-picking one metric | Rule thresholds are choices; one split and multiple experiments still raise false-discovery risk | Phase 6 notebook; `research/results/phase6_advanced_metrics.json`; `tests/test_build_docs.py::test_phase6_includes_all_scorecard_rows_and_all_volatility_models` |

---

## Dashboard backend (`backend/app`) — separate implementation

| Method | Formula / rule | Assumptions | Interpretation | Limitations | Source and test |
|---|---|---|---|---|---|
| Dashboard TWR | Flow-adjusted daily/snapshot chaining; flows assumed at end of date; chain across missing days | Snapshot NAV and flows are correct; account has enough history | Time-weighted performance track for the user's book | Sparse snapshots approximate true TWR; FX not converted | `performance.py::_twr_index`, `book_index`; `tests/test_backend_performance.py` |
| Dashboard MWR | XIRR by bisection; annualised only if window is at least one year and external flows exist; otherwise cumulative period MWR; no flows means unavailable | Dated external flows; terminal NAV | Dollar-weighted investor experience with honest labels | Short windows and missing flows are explicit rather than fabricated | `performance.py::_xirr`, `_mwr`, `build_performance` (`MWR_MIN_DAYS`); `tests/test_backend_performance.py` |
| Periodic returns | Last index value per period; first partial bucket skipped; current partial bucket flagged | Snapshot dates fall in calendar periods | Monthly/annual table consistent with TWR index | Calendar effects and partial periods | `performance.py::_periodic`; `tests/test_backend_performance.py::test_periodic_returns_skip_the_first_bucket_and_flag_partial` |
| Annualisation | `(V_T/V_0)^(1/years) - 1`; volatility `sigma * sqrt(n_returns/years)` using elapsed calendar years | Snapshot interval frequency is representative | Avoids treating irregular snapshots as if they were daily observations | Small sample / short history remains noisy; returns are period returns | `risk.py::build_risk`; `tests/test_backend_annualization.py` |
| Dashboard historical/normal/Cornish–Fisher VaR/ES | Same definitions as research; reject CF when `abs(z_CF) > 4` | Per snapshot interval, not automatically one day; stated confidence | Tail diagnostics for the book | Not a forward-looking risk limit; short books are rejected with explicit minimum observations | `risk.py::historical_var_es`, `normal_var_es`, `cornish_fisher_var`; `tests/test_backend_risk.py` |
| Dashboard EWMA volatility | `lambda = 0.94`; recursive variance on aligned returns | Stated lambda; local price histories | Recent volatility estimate | Fixed lambda; no regime model | `risk.py::ewma_volatility`; `tests/test_backend_risk_book.py` |
| Canonical risk-free and Sharpe | Aligned historical `^IRX`/`^TNX` with documented fallback and clamp; arithmetic daily excess mean/std times `sqrt(252)` | Causal rate series; trading-period annualisation | Research/dashboard walk-forward Sharpe convention | `risk.py` exposes `sharpe_rf0` separately for the rf = 0 dashboard display | `portfolio_engine.py::sharpe_from_returns`, `risk_free_daily`; `quant.py::_wf_stats`, `_rf_history`; `tests/test_rf.py`; `tests/test_phase3_audit.py` |
| Dashboard walk-forward | Explicit or current-book universe; drift and costs; cash earns historical rf; paired circular-block bootstrap two-sided p-values Holm-adjusted across comparisons | Causal rf/views; universe explicitly disclosed | Tests an allocation rule out of sample with uncertainty | Current-book universe is selection-biased; short window; model/cost assumptions | `quant.py::build_walkforward`; `tests/test_phase3_audit.py::test_build_walkforward_exposes_holm_current_book_and_cash_rf`; `tests/test_phase5_causal.py` |
| Price alignment and benchmark return | Align returns on common price dates; benchmark return measured over the portfolio's own intervals | Common dates; no splicing position marks into adjusted price history | Prevents date-mismatch correlations and benchmark excess errors | Missing prices reduce overlap and can create coverage warnings | `analytics.py::aligned_returns`, `benchmark_return_on_dates`; `tests/test_backend_alignment.py` |
| Dashboard optimizer comparisons | OAS shrinkage, capped simplex projection, min variance PGD, risk parity CCD, HRP over covered symbols | Covered symbols have local price history; weights renormalised over covered subset | Construction comparison for the current book | Coverage excludes symbols without history; optimizers are not guaranteed global for all constraints | `optimizer.py`; `tests/test_backend_optimizer.py`; `tests/test_cross_implementations.py` |

---

## Test map and commands

The tests are the executable specification. Key cross-checks:

- `tests/test_cross_implementations.py` — agreement/differences between research
  and backend min variance, risk parity, HRP, OAS/Ledoit–Wolf, Black–Litterman
  and max Sharpe.
- `tests/test_optimizers.py` — toy-case optimizer constraints, BL hand-computed
  posterior, CVaR LP and cardinality fallback.
- `tests/test_backend_risk.py`, `tests/test_backend_risk_book.py` — VaR/ES,
  drawdown, beta/alpha, book index and risk contributions.
- `tests/test_backend_performance.py`, `tests/test_backend_annualization.py`,
  `tests/test_rf.py` — TWR/MWR, period labels, calendar annualisation and
  risk-free alignment.
- `tests/test_phase6_advanced.py`, `tests/test_phase5_causal.py`,
  `tests/test_phase3_audit.py` — causality, embargo, HMM, GARCH/DCC, neural
  seeds and walk-forward guarantees.
- `tests/test_build_docs.py` — generated companions and README consistency.

Run:

```bash
python -m pytest -q
make check-ci
make smoke
```
