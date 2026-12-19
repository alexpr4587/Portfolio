# Phase 6 notebook explained — Advanced Research

- **Notebook:** [`06_advanced_lab.ipynb`](06_advanced_lab.ipynb)
- **Phase / module:** Phase 6, Advanced Research
- **Core question:** *Do statistical factors, regimes, Bayesian estimators, and forecasts survive out of sample?*
- **Production target:** `backend/app/research.py`
- **Research data:** frozen yfinance snapshot `research/data/snapshots/2026-12-19/` with prices, yield curve, and ETF factor proxies; no network access during execution

---

## 1. The idea

Phase 6 is deliberately skeptical. It explores methods that are often oversold:

1. PCA statistical factors,
2. CAPM and Fama-French-style factor regressions,
3. Gaussian hidden Markov regime detection,
4. Bayesian mean and covariance estimation,
5. GARCH volatility forecasting,
6. ARIMA/state-space return forecasting.

Every experiment gets a train/test split, a baseline, and a written verdict. The standard is not "did it fit?" but "did it beat a simple baseline on data it did not see, and is it stable enough to use?"

---

## 2. Inputs and assumptions

- Universe: `AAPL, MSFT, NVDA, JPM, XOM, JNJ, PG, HD`
- Factor proxies: `SPY` (market), `IWM` (size), `IWD`/`IWF` (value/growth), `QUAL` (quality), `USMV` (low-vol/conservative)
- Risk-free rate: frozen-snapshot yield curve (`^IRX` 13-week T-bill preferred, `^TNX` 10-year fallback where `^IRX` is missing), converted to a daily exact-compounded rate
- Train: 2015-01-05 to 2021-12-31 (1,762 days)
- Test: 2022-01-03 to 2026-12-18 (1,246 days)
- Daily returns for PCA/factors/HMM/forecasting; monthly returns for the Bayesian illustration
- ETF proxies are **not** official Fama-French factors
- Eight stocks is far too small for stable statistical inference; everything is illustrative

---

## 3. Step-by-step process

### 3.1 PCA

Standardise each stock's daily returns using **training-period** means and standard deviations:

```text
X_train = (r_train - mean_train) / std_train
```

Fit PCA on `X_train`, report explained variance ratios and loadings. Apply the same training scaler to the test period, fit a separate test PCA, and compare:

- variance explained by PC1–PC5,
- PC1 loadings after aligning the arbitrary sign,
- correlation of PC1 loadings between periods.

Standardising prevents NVDA's higher variance from mechanically dominating PC1.

### 3.2 Factor models

Build ETF-proxy factors:

```text
MKT = SPY - RF
SMB = IWM - SPY
HML = IWD - IWF
RMW = QUAL - SPY
CMA = USMV - SPY
```

For each stock, fit time-series regressions on the training period:

- CAPM: `excess_return ~ MKT`
- FF3 proxy: `~ MKT + SMB + HML`
- FF5 proxy: `~ MKT + SMB + HML + RMW + CMA`

Evaluate on the test period with:

```text
OOS R2 = 1 - SSE / SST
```

where SST is around the test-period mean. A negative OOS R² means the model predicts worse than the mean. Coefficients and in-sample R² describe contemporaneous co-movement; they are not a tradable forecast.

### 3.3 Gaussian HMM regimes

Features: SPY daily return and 20-day realised volatility, standardised with training-period moments.

```text
hmm = GaussianHMM(n_components=2, covariance_type="full", random_state=42)
hmm.fit(X_train)
test_states = hmm.predict(X_test)
```

States are labelled low-vol/high-vol by their training-period mean volatility. The notebook reports test-state counts, mean return, mean volatility, transition matrix, and a stability check: refit the HMM on the test period and compare the volatility ordering.

### 3.4 Bayesian estimation

On monthly training returns:

- **Hierarchical normal mean:** sector means are partially pooled toward the grand mean (`k = 2` pseudo-stocks), then each stock mean is shrunk toward its sector prior with weight `tau² / (tau² + se²)`.
- **Inverse-Wishart covariance:** a conjugate prior centred on the diagonal sample covariance with `prior_strength = 24` pseudo-months. The posterior mean covariance is:

```text
Sigma_post = (prior_strength * diag(Sigma_sample) + T * Sigma_sample) / (prior_strength + T)
```

This is a transparent Bayesian analogue of shrinkage: off-diagonal correlations are pulled toward zero. The notebook verifies the convex-combination identity with an assertion.

### 3.5 Volatility forecasting

Fit GARCH(1,1)-t on training SPY returns (in percent). Produce true one-step-ahead variance forecasts by recursively updating:

```text
var_t = omega + alpha * residual_{t-1}^2 + beta * var_{t-1}
```

with fixed training parameters and realised test residuals. Compare with:

- naive lagged 21-day sample variance,
- lagged EWMA variance (`lambda = 0.94`).

Metrics: variance MSE, volatility MAE, average annualised forecast volatility.

### 3.6 Return forecasting

Fit ARIMA(1,0,0) and a local-level state-space model on the training SPY returns. Forecast the full test period statically and compare RMSE/MAE with:

- a naive training-mean forecast,
- a random-walk-zero forecast.

The models are intentionally not tuned to look good.

### 3.7 Scorecard

Each experiment is recorded with train/test windows, baseline, result, a computed verdict, and the explicit decision rule. The verdicts cover six experiments: PCA, factor models, HMM regimes, Bayesian estimators, GARCH volatility, and ARIMA/state-space returns. Descriptive experiments receive descriptive-only verdicts; only forecasting tests use survived/failed against a baseline.

---

## 4. Output of this run

### PCA

| Component | Train variance explained | Test variance explained |
|---|---:|---:|
| PC1 | **52.25%** | **35.74%** |
| PC2 | 12.64% | 20.30% |
| PC3 | 10.50% | 11.61% |
| PC4 | 6.11% | 7.99% |
| PC5 | 5.66% | 7.23% |

PC1 loading correlation train vs test (sign-aligned): **0.503**.

PC1 loadings are all positive and similar in magnitude (about 0.32–0.40), which is the classic "market mode" of an equity correlation matrix. The variance share drops from 52% to 36% out of sample, so the factor is real but not stable in size.

### Factor models

| Model | Average train R² | Average OOS R² | Average absolute alpha (ann.) |
|---|---:|---:|---:|
| CAPM | 0.482 | 0.197 | 12.84% |
| FF3 proxy | 0.591 | 0.299 | 9.88% |
| FF5 proxy | **0.621** | **0.350** | **9.79%** |

CAPM market betas range from 0.63 (PG) to 1.54 (NVDA). Adding SMB/HML/RMW/CMA improves explanatory power, but the OOS R² is a contemporaneous fit statistic, not evidence of a profitable forecast.

### HMM regimes (test period)

| State | Days | Mean daily return | Mean 20d vol |
|---|---:|---:|---:|
| high_vol | 525 | 0.0043% | **1.41%** |
| low_vol | 721 | 0.0758% | **0.70%** |

Transition matrix (low/high ordered):

```text
low  -> low 0.99, high 0.01
high -> low 0.02, high 0.98
```

Test-period refit state mean vol20: `{0: 0.73%, 1: 1.49%}`. Train-fit labels on the test sample: low 0.70%, high 1.41%. The volatility ordering is stable, though exact levels differ.

### Bayesian estimates

| Ticker | Sector | Sample mean (ann.) | Sector prior (ann.) | Shrink weight | Posterior mean (ann.) |
|---|---|---:|---:|---:|---:|
| AAPL | Technology | 32.37% | 36.85% | 0.79 | 33.32% |
| MSFT | Technology | 32.60% | 36.85% | 0.86 | 33.19% |
| NVDA | Technology | **68.62%** | 36.85% | 0.62 | **56.57%** |
| JPM | Financial Services | 18.84% | 23.16% | 0.84 | 19.53% |
| XOM | Energy | **2.21%** | 17.62% | 0.81 | **5.16%** |
| JNJ | Healthcare | 11.02% | 20.56% | 0.92 | 11.78% |
| PG | Consumer Defensive | 12.62% | 21.09% | 0.93 | 13.25% |
| HD | Consumer Cyclical | 24.30% | 24.98% | 0.88 | 24.38% |

Covariance: average absolute off-diagonal correlation **0.349 → 0.271**; max correlation change **0.137**. Annualised posterior volatilities are unchanged to two decimals because the prior is weak relative to 144 monthly observations, but the correlation shrinkage is visible.

### GARCH and return forecasts

| Model | Variance MSE | Vol MAE (pct pts) | Avg annualised vol |
|---|---:|---:|---:|
| GARCH(1,1)-t | 15.79 | 0.611 | **16.3%** |
| Naive 21d | 16.19 | 0.603 | 15.9% |
| EWMA 0.94 | **15.45** | **0.603** | 16.1% |

| Return model | RMSE | MAE |
|---|---:|---:|
| ARIMA(1,0,0) | **0.01110** | 0.00779 |
| Local level | 0.01111 | 0.00779 |
| Naive train mean | **0.01110** | 0.00779 |
| Random walk (0) | 0.01111 | 0.00781 |

GARCH beats the naive 21-day variance baseline but **not** EWMA on MSE. ARIMA and the state-space model are indistinguishable from the naive mean/random walk. There is no evidence of exploitable return predictability here.

---

## 5. How to read the output

- PCA finds a dominant common factor, but its explained-variance share falls sharply out of sample and PC1 loading correlation is only 0.50. The factors are descriptive, not stable enough to treat as fixed risk budgets.
- The factor regressions have decent in-sample R² and even positive average OOS R², but that is contemporaneous explanatory power: the test-period factors are observed at the same time as returns. It is not a forecast. Alphas are large because annualising a small daily intercept is noisy.
- The HMM clearly separates calm and turbulent days, and the high-vol state is persistent (98% diagonal). But regime labels can permute across refits and the state means are not economic constants. Use regimes as diagnostics, not allocation signals without further validation.
- Hierarchical shrinkage pulls NVDA's spectacular sample mean down (68.62% → 56.57%) and XOM's terrible mean up (2.21% → 5.16%). That is the intended behavior: borrow strength across related names and avoid overreacting to a short sample. The prior is a modeling choice, not truth.
- The Bayesian covariance shrinks correlations toward zero, which is conservative for diversification estimates. It does not change individual volatilities much because the diagonal is preserved by the prior.
- Volatility is somewhat forecastable; returns are not. GARCH's edge over naive variance is modest and EWMA is competitive. ARIMA/state-space return forecasts fail to beat trivial baselines.

---

## 6. Limitations and production notes

- Eight stocks is far too small for stable PCA, factor, or HMM inference.
- ETF proxies are not official Fama-French factors; definitions are approximate.
- yfinance data is current-vintage and survivorship-biased, with no point-in-time membership.
- HMM labels can permute across refits; a production regime model needs multiple seeds, periods, and stability diagnostics.
- GARCH parameters are estimated once on the training period; rolling re-estimation could improve or destabilise forecasts.
- ARIMA/state-space forecasts are static multi-step; a rolling one-step comparison would be fairer, but returns remain close to unpredictable.
- The Bayesian prior strength (`24`) and sector pooling (`k = 2`) are research choices; they should be validated by held-out likelihood or portfolio performance.
- OOS R² for factor models is a contemporaneous fit, not a trading strategy; transaction costs and factor timing are not modeled.

## 7. Exercises

1. Repeat PCA/factor/HMM on a 50–100 stock universe and check which conclusions survive.
2. Add a third HMM state and compare BIC / held-out log-likelihood; test label stability across seeds.
3. Replace ETF proxies with official Ken French factors and compare loadings and R².
4. Evaluate GARCH on 20 assets with a model confidence set (MSE/QLIKE) and Diebold-Mariano tests.
5. Build a Bayesian hierarchical covariance with sector priors and test it in the Phase 5 optimizer out of sample.

---

---

## 8. Extensions from the quant stack

The Phase 6 notebook now adds ICA/NMF, a rate factor, regime-conditioned covariance, clustering/GMM, anomaly detection, and additional forecasting models.

- **ICA/NMF:** FastICA IC1 has absolute loading correlation 0.138 with PC1, so it finds a different decomposition rather than a stable substitute for PCA. NMF on non-negative returns puts AAPL/MSFT on NF1, NVDA on NF2, and JPM/XOM on NF3, which is economically interpretable but sensitive to the non-negativity assumption.
- **Rate factor:** adding daily `^TNX` changes gives average train R² 0.623 and OOS R² 0.345 across the eight names; rate loadings are small for most names and larger negative for NVDA (-0.014) and XOM (-0.028), positive for JPM (0.040). This is one macro proxy, not a full macro model.
- **Regime covariance:** the low-vol HMM state has 1,201 train days, average annualised volatility 19.71%, average absolute correlation 0.195, and condition number 14.3. The high-vol state has 542 days, 39.21% volatility, 0.587 average absolute correlation, and condition number 39.9. The high-minus-low average volatility gap is 19.50 percentage points.
- **Clustering:** K-means groups {AAPL, MSFT, NVDA, HD}, {JNJ, PG}, and {JPM, XOM} on the first three PCA loadings; spectral clustering produces the same three groups with different numeric labels; DBSCAN isolates {JNJ, PG} and labels the other six names as one group.
- **GMM regimes:** the two-component GMM test-period labels have 189 high-vol days with mean return -0.2605% and mean 20-day vol 1.83%, and 1,057 low-vol days with mean return 0.1005% and mean 20-day vol 0.85%.
- **Anomaly detection:** Isolation Forest flags 80 test days and Mahalanobis flags 70 days at a chi-square 99.9% threshold of 5.11. Average daily return on flagged days is 0.0414% for Isolation Forest and 0.3405% for Mahalanobis, so flags are not simply crash days; top reconstruction-error dates include 2026-11-23, 2025-04-09, and 2023-05-25.
- **Forecasting:** Random Forest RMSE 0.01118, XGBoost 0.01170, and LightGBM 0.01185 all fail to beat naive train mean 0.01110 or random walk 0.01111. VAR(5) static SPY forecast RMSE is 0.01110 (MAE 0.00779), a GRU(16) on 20-day return windows gets RMSE 0.01509 (MAE 0.01204), and the MLP volatility model prints near-zero variance MSE alongside a similar naive baseline. None of these earns an allocation edge on this sample.
- **Scorecard verdicts:** PCA fails the loading-correlation stability threshold (0.503 < 0.70); factor models are a descriptive contemporaneous fit; HMM regimes are a descriptive separation; Bayesian estimators pass an estimator sanity check; GARCH fails to beat EWMA; ARIMA/state-space fails to beat the better naive baseline by more than 1%.

The clustering and regime labels are descriptive diagnostics; the anomaly detectors disagree on borderline dates, and the forecasting models need purged walk-forward validation and a larger universe before any construction use.

---

## 9. My quant stack connection

I track the full research stack in [`Quant-Research-Stack.ipynb`](../Quant-Research-Stack.ipynb). This phase is my **factor, regime, Bayesian, and forecasting research foundation**: I test whether advanced methods add stable information before letting them influence construction. A method that fails the out-of-sample scorecard stays out of [`05_construction_lab.md`](05_construction_lab.md) until I can explain why it failed.

### Built in this phase

- PCA statistical factors with train/test explained variance and loading stability.
- ICA and NMF alternative statistical factor decompositions.
- CAPM, ETF-proxy Fama-French 3/5, and rate-augmented Fama-French 5 factor regressions.
- A two-state Gaussian HMM with train/test state stability checks, regime-conditioned covariance matrices, and a Gaussian mixture regime comparison.
- K-means, DBSCAN, and spectral clustering on asset factor loadings.
- Isolation Forest, Mahalanobis distance, and autoencoder reconstruction-error anomaly detection.
- Hierarchical Bayesian means and inverse-Wishart covariance.
- GARCH(1,1)-t volatility, ARIMA(1,0,0)/local-level returns, VAR(5), Random Forest, XGBoost, LightGBM, an MLP volatility model, and a simple GRU sequence forecast.
- A computed verdict scorecard covering six experiments (PCA, factor models, HMM regimes, Bayesian estimators, GARCH volatility, ARIMA/state-space returns) with explicit decision rules and baseline comparisons.

These cover **statistical factors**, **linear/macro factor models**, **HMM/GMM regimes**, **regime-conditioned covariance**, **clustering**, **anomaly detection**, **Bayesian estimation**, **GARCH volatility**, and **transparent forecasting baselines** in the master stack.

### Partial or planned from the stack map

- Eight names is far too small for stable PCA, factor, HMM, or clustering inference; **partial**, and the next step is a 50–100 stock universe.
- ETF proxies are approximate, not official Fama-French factors; Carhart, Q-factor, and broader macro factors (credit, inflation, commodities) are **planned**.
- The Bayesian posterior and regime-conditioned covariance are not yet passed into the Phase 5 optimizer; **planned**.
- Return forecasts do not beat naive baselines; purged walk-forward validation, Prophet (unavailable here), LSTM/Temporal CNN/Transformer models, and full deep volatility comparisons (MSE and QLIKE) are **planned**.
- Genetic/PSO/Bayesian hyperparameter search and RL allocation agents are **planned**.

### My next experiments from the stack map

1. Repeat PCA, factor, HMM, clustering, and anomaly work on a 50–100 stock universe with official factor data.
2. Add purged walk-forward validation and seed stability for the ML and sequence models before trying LSTM/Transformer architectures.
3. Pass the regime-conditioned covariance and Bayesian posterior into Phase 5 and compare out of sample.
4. Add Prophet-style decomposition when the package/data are available and compare with VAR on macro variables.
