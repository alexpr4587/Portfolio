# Methods — formulas implemented and where

This file maps every implemented formula to its location: `file`, `function/class`, and notebook cell. Notebook cell numbers refer to `research/notebooks/Phases/<notebook.ipynb>` as executed by `scripts/run_all.py`.

## Phase 1 — Accounting & Attribution
| Formula | Location |
|---|---|
| Flow-adjusted return `r_t = (NAV_t - F_t) / NAV_{t-1} - 1` | `phase_utils.py`, notebook cell 2 |
| TWR index `I_t = ∏(1 + r_t)` | Phase 1 notebook cell 3 |
| MWR/XIRR: `∑ C_t / (1 + r)^{(d_t - d_0)/365.25} = 0` solved by Brent | Phase 1 notebook cell 4 |
| NAV = holdings + cash assertion | Phase 1 notebook cell 5 |
| Asset/cash daily contributions sum to flow-adjusted return | Phase 1 notebook cell 6 |
| Carino log smoothing `k_t = ln(1+R_t)/R_t`, `K = ln(1+R)/R`, contribution `= ∑ c_{i,t} k_t / K` | Phase 1 notebook cell 7 |
| Brinson–Fachler allocation/selection/interaction | Phase 1 notebook cell 8 |
| Factor-proxy regression attribution | Phase 1 notebook cell 9 |

## Phase 2 — Exposures & Covariance
| Formula | Location |
|---|---|
| Winsorisation at 5th/95th percentiles before z-scoring | `02_analytics_lab.ipynb` cell 3; `src/factors.py` |
| Within-universe and broad-market z-score exposures | `02_analytics_lab.ipynb` cell 4 |
| Sample covariance `S = (1/(T-1)) X^T X` | `src/estimators.py` `estimate_covariance` |
| Ledoit–Wolf/OAS shrinkage `Σ̂ = (1-δ)S + δμI` | `sklearn.covariance.LedoitWolf`, `OAS`; `02_analytics_lab.ipynb` cell 5 |
| Factor-implied covariance `Σ_factor = βΣ_Fβᵀ + Ψ` | `02_analytics_lab.ipynb` cell 6 |
| Walk-forward OOS covariance: fit pre-year, long-only min variance, realised test-year vol | `02_analytics_lab.ipynb` cell 7 |
| Rolling 252-day OLS factor betas | `02_analytics_lab.ipynb` cell 8 |
| HHI `= ∑w_i²`, effective N `= 1/HHI` | `02_analytics_lab.ipynb` cell 9 |

## Phase 3 — Risk & Stress
| Formula | Location |
|---|---|
| Sample/EWMA/21d realised volatility | `03_risk_lab.ipynb` cell 2 |
| Drawdown `wealth_t / cummax(wealth_t) - 1` | `03_risk_lab.ipynb` cell 2 |
| Beta/alpha from OLS on excess returns vs SPY | `03_risk_lab.ipynb` cell 2 |
| Historical/normal/Student-t VaR/ES | `03_risk_lab.ipynb` cell 3 |
| GARCH(1,1)-t FHS | `03_risk_lab.ipynb` cell 3 |
| POT GPD tail above 90% threshold | `03_risk_lab.ipynb` cell 4 |
| Cornish-Fisher `z_cf` validity rule `|z_cf| > 4.0` | `03_risk_lab.ipynb` cell 3 |
| 21D i.i.d.-scaled CF: skew/√21, excess kurtosis/21; direct overlapping returns | `03_risk_lab.ipynb` cell 3 |
| Rolling 250-day VaR backtest: Kupiec, Christoffersen, conditional coverage | `03_risk_lab.ipynb` cell 5 |
| POT threshold sensitivity and conditional EVT | `03_risk_lab.ipynb` cells 6–7 |
| Regime-split rate betas; three-factor curve proxy; joint equity-rate scenario | `03_risk_lab.ipynb` cells 8–10 |
| Liquidity cost: half-spread fallback, square-root impact `coef * daily_vol * sqrt(days_to_liquidate)` | `research/config/risk_liquidity_config.json`; `03_risk_lab.ipynb` cell 11 |
| Tail dependence: empirical joint exceedance vs Gaussian/t-copula | `03_risk_lab.ipynb` cell 12 |
| Component/marginal VaR and factor attribution | `03_risk_lab.ipynb` cell 13 |
| Stress replays: GFC, COVID, 2022, taper tantrum, EM/China | `03_risk_lab.ipynb` cell 14 |

## Phase 4 — Fundamentals
| Formula | Location |
|---|---|
| NOPAT `= EBIT * (1 - tax)`; invested capital; ROIC/ROE/ROTCE | `04_fundamentals_lab.ipynb` cell 3 |
| Margins, FCF, growth, leverage, coverage, dilution, valuation ratios | `04_fundamentals_lab.ipynb` cell 3 |
| Split audit: post/pre share ratio vs split ratio; statement shares already adjusted | `04_fundamentals_lab.ipynb` cell 2 |
| Bank/financial template masking with reason codes | `04_fundamentals_lab.ipynb` cells 2–3 |
| P/E vendor divergence threshold 25% | `config/research_config.yaml` phase4 |
| Reverse-DCF option A: levered FCF at cost of equity vs market cap; option B: unlevered FCF at WACC vs EV | `04_fundamentals_lab.ipynb` cells 8–9 |
| Implied growth solves for g in DCF given price | `04_fundamentals_lab.ipynb` cell 9 |

## Phase 5 — Construction
| Formula | Location |
|---|---|
| BL prior `π = δΣw_mkt` with snapshot market-cap weights | `05_construction_lab.ipynb` cells 4–5; `src/optimizers.py` `black_litterman_score_weights` |
| BL posterior `μ_BL = [(τΣ)^{-1} + PᵀΩ^{-1}P]^{-1}[(τΣ)^{-1}Π + PᵀΩ^{-1}Q]` | `05_construction_lab.ipynb` cell 5; hand-computed test `tests/test_optimizers.py` `test_black_litterman_omega_and_posterior_match_hand_computed_two_asset` |
| Mean-variance, min variance, risk parity, HRP, HCP, max diversification, min correlation | `src/optimizers.py`; `05_construction_lab.ipynb` cells 2–3 |
| Fractional Kelly: maximize historical log-growth with cash, weight/leverage caps, borrow spread | `src/optimizers.py` `fractional_kelly_weights` |
| CVaR Rockafellar–Uryasev LP | `src/optimizers.py` `empirical_cvar_weights` |
| Cardinality `∑y = k`, `0 ≤ w_i ≤ w_max y_i`; exact enumeration fallback | `src/optimizers.py`; `tests/test_optimizers.py` `test_cardinality_mip_formulation_and_enumeration_fallback` |
| Causal backtest: trailing/expanding lookback, monthly/drift-band rebalancing, ticker spread/impact costs | `src/optimizers.py` `run_backtest`; `05_construction_lab.ipynb` cells 9–10 |
| Block bootstrap Sharpe difference tests | `05_construction_lab.ipynb` cell 10; `tests/test_optimizers.py` |

## Phase 6 — Advanced Research
| Formula | Location |
|---|---|
| PCA statistical factors; loading sign alignment by inner product | `06_advanced_lab.ipynb` cell 2 |
| Contemporaneous fit vs lagged predictive OOS R²; DM tests | `06_advanced_lab.ipynb` cells 3–4 |
| Gaussian HMM: Baum–Welch EM, causal filtering, states ordered by volatility | `06_advanced_lab.ipynb` cell 5 |
| Regime-conditioned covariance vs unconditional; DM/Frobenius loss | `06_advanced_lab.ipynb` cell 5 |
| Empirical-Bayes sector-pooled means with positive-part tau2 | `src/estimators.py`; `06_advanced_lab.ipynb` cell 6 |
| Shrinkage covariance vs Ledoit-Wolf; daily MV loss and Frobenius loss | `src/estimators.py`; `06_advanced_lab.ipynb` cell 6 |
| Causal walk-forward forecasts; ARIMA/VAR/RF/XGB/LGBM; DM vs naive | `06_advanced_lab.ipynb` cell 7 |
| Neural forecasts: scaling, mini-batch, early stopping, seed averaging | `06_advanced_lab.ipynb` cell 7 |
| GARCH/GJR/EGARCH; DCC-GARCH vs EWMA/naive | `06_advanced_lab.ipynb` cell 8 |
| Autoencoder vs 3-component PCA; DM vs PCA | `06_advanced_lab.ipynb` cell 9 |
| Isolation Forest/Mahalanobis/autoencoder anomaly detection; Mann–Whitney stress separation | `06_advanced_lab.ipynb` cell 10 |
| Hierarchical/spectral clustering; gap/silhouette K selection; rolling ARI stability | `06_advanced_lab.ipynb` cell 11 |

## Dashboard backend (`backend/app`) — separate from the research stack

| Formula | Location |
|---|---|
| TWR `r_t = (NAV_t - F_t) / NAV_{t-1} - 1`, `I_t = ∏(1+r_t)` | `performance.py` `_twr_index`, `book_index` |
| MWR/XIRR `∑ C_t (1+r)^{-Δt/365} = 0` by bisection; annualised MWR only when window ≥ 365 days and external flows exist, otherwise `mwr_period` cumulative | `performance.py` `_xirr`, `_mwr`, `build_performance` (`MWR_MIN_DAYS`) |
| Period returns from last index value per period; first bucket skipped, last flagged partial | `performance.py` `_periodic` |
| Annualisation from elapsed calendar time: `(V_T/V_0)^{1/years} - 1`, `σ·√(n_returns/years)` | `risk.py` `build_risk` |
| Historical VaR/ES, Gaussian VaR/ES, Cornish-Fisher with `|z_CF| > 4` rejection | `risk.py` `historical_var_es`, `normal_var_es`, `cornish_fisher_var` |
| EWMA variance, λ = 0.94 | `risk.py` `ewma_volatility` |
| Beta/R²/alpha on common dates | `risk.py` `beta_alpha` |
| Canonical Sharpe: arithmetic mean daily excess / std daily excess × √252; aligned historical rf (`^IRX` → `^TNX` → 3%, clamped 0–8%) | `portfolio_engine.py` `sharpe_from_returns`, `risk_free_daily`; `quant.py` `_wf_stats`, `_rf_history` |
| Dashboard risk `sharpe_rf0` is explicitly rf = 0: mean period return × frequency / annualised vol | `risk.py` `build_risk` |
| Walk-forward engine: simple-return covariance, trailing 63-day momentum BL views by default, drift between rebalances, 10 bps entry/rebalance cost, historical rf series | `portfolio_engine.py` `walk_forward_backtest` |
| Dashboard walk-forward: current-book or explicit universe, drift/cost, cash earns historical rf, paired circular-block bootstrap two-sided p-values Holm-adjusted across 3 comparisons | `quant.py` `build_walkforward`, `_two_sided_bootstrap_p`, `_holm_adjust` |
| HHI and effective N | `analytics.py` `concentration` |
| Price-first aligned returns over common dates | `analytics.py` `aligned_returns`, `live_return_matrix` |
| Benchmark return over the portfolio's own intervals | `analytics.py` `benchmark_return_on_dates` |
| OAS shrinkage, capped-simplex projection, min variance (PGD), risk parity (CCD), HRP | `optimizer.py` |

Reference checks for these are in `tests/test_backend_*.py` (VaR/ES vs NumPy, XIRR vs SciPy, min variance vs cvxpy, risk parity vs ERC, OAS vs sklearn).
