| Field | Value |
|---|---|
| Model | Phase 6 advanced research methods |
| Phase | Phase 6 — Advanced Research |
| Purpose | Test factors, regimes, Bayesian estimators, forecasts, volatility, autoencoders, anomaly detection, and clustering out of sample against simple baselines. |
| Inputs | Frozen snapshot `2026-12-19`; sample 8 names + SPY; supplementary 50-name universe; train ends 2021-12-31, test starts 2022-01-01 (1,762 train, 1,246 test days); ETF factor proxies. |
| Outputs | PCA/loading stability; factor contemporaneous/predictive OOS R²; HMM k=3 selection, train/test ARI; empirical-Bayes means vs sample (DM p in `phase6_advanced_metrics.json`); GARCH/GJR/EGARCH/DCC; autoencoder MSE 0.379 vs PCA MSE 0.363 (DM p 0.0024, 0/3 subperiod wins); Isolation Forest ROC AUC 0.958 (p 3e-10, 3/3 wins); clustering gap/silhouette k=3; scorecard with 28 experiment rows and verdicts. |
| Formula | PCA sign alignment; HMM Baum–Welch/causal filtering; Bayesian sector-pooled means; DCC/FHS; autoencoder reconstruction MSE; Isolation Forest/Mahalanobis stress separation. |
| Location | `research/notebooks/Phases/06_advanced_lab.ipynb`; `src/advanced.py`; `src/estimators.py` |
| Notebook cells | 1–11 |
| Tests | `tests/test_phase6_advanced.py` (factor tests, walk-forward, forecasters, neural seed average, HMM, regime covariance, GARCH/DCC, autoencoder/anomaly/clustering) |
| Data vintage | 2026-12-19 frozen snapshot |
| Status | Built (diagnostics); survivors only enter construction after scorecard verdict. |
| Limitations | Eight-name cross-section; ETF proxies not official factors; single train/test split; neural models small. |
| Graduation decision | Descriptive diagnostics; no method is graduated to allocation without scorecard survival and model card. |
