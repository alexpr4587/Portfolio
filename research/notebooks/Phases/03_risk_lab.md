# Phase 3 notebook explained — Risk Management

- **Notebook:** [`03_risk_lab.ipynb`](03_risk_lab.ipynb)
- **Phase / module:** Phase 3, Risk Management
- **Core question:** *How much can I lose, where does the risk come from, and how stable are the answers?*
- **Production target:** `backend/app/risk.py`
- **Research data:** frozen yfinance snapshot `research/data/snapshots/2026-12-19/` for adjusted closes, `^IRX`/`^TNX` yields, and snapshot `info` liquidity fields; no network access during execution

> Numeric tables in §4 are regenerated from `research/results/phase3_risk_metrics.json` with `python docs/build_numbers_phase3.py`; `--check` verifies the companion is not stale.

---

## 1. The idea

Return is only half of the portfolio story. Phase 3 asks how the book can lose money, in what size, in what conditions, and which positions drive the loss. It also asks a harder question: **how much should we trust each risk number?**

The notebook covers:

1. the canonical constant-weight hindsight risk book,
2. volatility, drawdowns, beta, and downside deviation,
3. historical, normal, Student-t, Cornish-Fisher, GARCH-t FHS, and POT VaR/ES,
4. Cornish-Fisher validity and 21-day horizon handling,
5. rolling VaR backtests with Kupiec and Christoffersen tests,
6. POT threshold sensitivity, mean-excess, GPD QQ, and conditional EVT,
7. regime-split rate betas, a three-factor curve proxy, and a joint equity-rate scenario,
8. position-level liquidity cost,
9. empirical tail dependence and a fitted Student-t copula,
10. component/marginal VaR and factor attribution,
11. EWMA correlation and volatility/correlation stress scenarios,
12. historical replay stress tests.

The central lesson is that tail risk is **method-dependent and model-dependent**. A single VaR number hides model uncertainty; a range of methods, a backtest, and explicit failure flags are more honest.

---

## 2. Inputs and assumptions

- Target sample weights: AAPL 18%, MSFT 18%, NVDA 12%, JPM 12%, XOM 10%, JNJ 10%, PG 10%, HD 10%.
- Benchmark: `SPY`.
- Risk window: 2005-01-04 to 2026-12-18 (5,525 daily returns).
- The return/vol/drawdown and VaR analysis uses the canonical `rebalanced_daily` export from `research/data/book_nav.parquet`. This is a **constant-weight hindsight book**: target weights are reset every close with no flows and no trading costs. It is a diagnostic, not an investable strategy.
- Daily simple returns from adjusted close. The risk-free series comes from `rf_daily_series` and is used for excess-return beta and factor alpha.
- VaR/ES confidence levels: 95% and 99%.
- 1-day and 21-day horizons. Historical, Student-t, and POT 21-day models use overlapping 21-day returns; the normal model uses 21-day mean and volatility; Cornish-Fisher is shown both i.i.d.-scaled and directly fitted to overlapping 21-day returns.
- Rate factors: `^IRX` (3-month) and `^TNX` (10-year). All rate changes are in percentage points.
- Factor proxies: `MKT = SPY - rf`, `SMB = IWM - SPY`, `HML = IWD - IWF`, `QUALITY_PROXY = QUAL - SPY`, `LOW_VOL_PROXY = USMV - SPY`. These are transparent ETF proxies, not official Fama-French risk factors.
- Liquidity inputs: `research/config/risk_liquidity_config.json` plus snapshot `info.averageVolume`, `bid`, and `ask`. Assumed portfolio value is $10,000,000 and participation is 20% of ADV. Crossed or >100bp quotes fall back to config spreads.
- Tail-dependence pairs exclude any pair involving the portfolio and one of its own components. The remaining 36 pairs are asset/asset or asset/SPY.

---

## 3. Step-by-step process

### 3.1 Returns, volatility, drawdown, and beta

The notebook loads prices and the `rebalanced_daily` book, aligns them on common dates, and asserts that the latest book weights equal the target weights and that there are no external flows.

For each asset:

```text
simple return: r_t = P_t / P_{t-1} - 1
log return:    log(1 + r_t)
```

Volatility:

```text
sample vol:  std(r) * sqrt(252)
EWMA vol:    RiskMetrics recursion with lambda = 0.94
realised 21-day vol: rolling std(r, 21) * sqrt(252)
```

Drawdown:

```text
wealth_t = product(1 + r_t)
drawdown_t = wealth_t / cummax(wealth_t) - 1
max drawdown = min(drawdown_t)
```

The notebook also reports peak, trough, recovery date, peak-to-trough days, and trough-to-recovery days. Beta and alpha come from an OLS regression of portfolio excess returns on SPY excess returns; downside deviation uses MAR = 0.

### 3.2 VaR, ES, and Cornish-Fisher validity

For confidence `alpha`, losses are reported as positive numbers:

- historical VaR: `-quantile(r, 1 - alpha)`
- historical ES: `-mean(r | r <= quantile)`
- normal VaR: `-(mu + z_{1-alpha} * sigma)`
- normal ES: `-mu + sigma * phi(z) / (1 - alpha)`
- Student-t: fit `nu`, `loc`, and `scale` by MLE; ES uses the t tail expectation
- GARCH(1,1)-t FHS: fit a GARCH(1,1) with Student-t innovations, take standardised residuals, and apply their empirical distribution to the next-day conditional mean and volatility
- POT: generalized Pareto tail above a 90% loss threshold

Cornish-Fisher adjusts the normal quantile:

```text
z_cf = z + (z^2 - 1)S/6 + (z^3 - 3z)K/24 - (2z^3 - 5z)S^2/36
VaR_cf = -(mu + z_cf * sigma)
```

A CF estimate is rejected when the adjusted lower-tail quantile is non-monotone or when `|z_cf| > 4.0`. The 1-day 99% case is deliberately checked as an invalid example: high excess kurtosis pushes the expansion outside a credible range. The notebook prints **CF invalid** instead of a VaR number.

For 21 days, the notebook reports two CF estimates:

- **i.i.d.-scaled:** daily skew divided by `sqrt(21)` and daily excess kurtosis divided by `21`, then scaled by the horizon;
- **direct overlapping:** compute overlapping 21-day returns, estimate their own skew and kurtosis, and apply CF at horizon 1.

The two are not interchangeable. Overlapping windows also overstate the effective sample size.

### 3.3 Rolling VaR backtests

Each day from the 251st observation onward, every method is estimated on the previous 250 returns only and tested against that day's realised return. An exception is a day with loss greater than VaR.

- **Kupiec POF** tests whether the exception rate equals the nominal rate.
- **Christoffersen independence** tests whether exceptions cluster.
- **Conditional coverage** combines both.

The table reports counts, exception rates, and p-values for historical, normal, Student-t, GARCH-t FHS, and POT at 95% and 99%. The plot shows cumulative exceptions against the expected path. A method that produces the right average number of exceptions can still fail independence if the exceptions cluster.

### 3.4 POT sensitivity and conditional EVT

The threshold sweep uses loss quantiles from 85% to 97%. For each threshold it reports the GPD shape `xi`, scale `beta`, number of exceedances, and 99% VaR/ES. The mean-excess plot and GPD QQ plot check whether the tail model is plausible at the chosen 90% threshold.

Conditional EVT fits POT to **GARCH-standardised residual losses**, then maps the standardized tail back through the next-day conditional mean and volatility. This separates tail shape from current volatility clustering, but it still inherits the GARCH model risk.

### 3.5 Rate shocks: regimes, curve proxy, and joint equity-rate regression

A single full-sample rate beta is not stable enough. The notebook reports:

1. **Regime-split rate betas** for 2005–2015, 2016–2021, and 2022 onward, plus the weighted portfolio +200bp shock in each regime.
2. A **three-factor curve proxy** using changes in the long rate (level), the 10Y–3M slope, and a nonlinear curvature proxy `diff((TNX - IRX)^2)`. With only two tenors, curvature is not identified; the third factor is a diagnostic proxy, not a true butterfly factor.
3. A **joint equity-rate regression** per stock: return on SPY return and the 10Y yield change together. The combined scenario is equity −20% and rates +200bp in one linear model, rather than adding two separately estimated responses.

These are linear approximations, not duration or curve-valuation models.

### 3.6 Position-level liquidity cost

The flat “bps to VaR” overlay is kept only as a labelled sensitivity. The main liquidity model uses position-level inputs:

- ADV shares from snapshot `info.averageVolume` when present; otherwise the config fallback.
- Bid/ask from snapshot `info` when valid; otherwise a config fallback spread. Crossed or >100bp quotes are treated as stale and fall back.
- `days_to_liquidate = position_value / (ADV_dollars * participation_rate)`, with participation 20% of ADV and a configurable assumed portfolio value.
- `spread_cost = position_value * 0.5 * spread_bps / 10,000`.
- `impact_cost = position_value * impact_coefficient * daily_vol * sqrt(days_to_liquidate)` — a square-root impact proxy.
- Total exit cost is added to the base historical 99% VaR/ES. The flat overlay is reported separately and is not the position-level answer.

### 3.7 Tail dependence and a Student-t copula

Pairs involving the portfolio and one of its own components are excluded: a portfolio-vs-asset pair is mechanically dependent and is not a diversification diagnostic. For the remaining asset/benchmark pairs the notebook reports empirical lower-tail dependence coefficients at the 1%, 2.5%, 5%, and 10% quantiles:

```text
lambda_L(q) = P(U <= q, V <= q) / q
```

It also fits a Student-t copula by maximum likelihood on pseudo-observations (estimate `rho` and `nu`) and compares joint lower-tail probabilities with a Gaussian copula and the fitted t copula. The Gaussian and t copulas are models, not truth; the empirical coefficients are the benchmark.

### 3.8 Component/marginal VaR and factor attribution

For a parametric normal model with zero-mean risk:

```text
marginal_VaR_i = z (Sigma w)_i / sigma_p
component_VaR_i = w_i * marginal_VaR_i
z = Phi^{-1}(alpha) > 0
```

Component VaRs sum to the zero-mean parametric VaR, not the mean-inclusive normal VaR in the method table. For a historical-scenario version, the notebook bumps each weight and recomputes the historical VaR quantile with a central finite difference; closure error is reported.

Factor attribution uses ETF proxies with honest names:

- `MKT` = SPY excess return,
- `SMB` = IWM − SPY,
- `HML` = IWD − IWF,
- `QUALITY_PROXY` = QUAL − SPY,
- `LOW_VOL_PROXY` = USMV − SPY.

These are not official Fama-French profitability or investment factors. Portfolio alpha is estimated on **excess returns** using the snapshot risk-free series.

### 3.9 EWMA correlation and stress scenarios

A DCC-GARCH model would be heavier than this lab needs. As a transparent alternative, the notebook runs a RiskMetrics-style EWMA covariance recursion with `lambda = 0.94` and compares its average pairwise correlation with 60-day and 120-day rolling windows.

Hypothetical scenarios:

- **Volatility ×2:** double every asset volatility, keep the base correlation matrix.
- **Correlation spike:** keep base volatilities but move all pairwise correlations to a high-vol regime constant (0.75) when no Phase 6 regime-covariance artifact is available. The code checks `research/results/phase6_regime_covariance.json` and uses it if present.

Historical replays cover the Global Financial Crisis, COVID crash, 2022 rate/equity shock, taper tantrum, and the 2015 EM/China devaluation.

---

## 4. Output of this run

<!-- AUTO_NUMBERS_START -->

### Table 1 — Return, volatility, drawdown, and beta

Downside deviation (MAR=0): **14.19%**; excess-return beta vs SPY: **1.012**; R²: **0.854**; annualised alpha: **9.14%**.

| Metric | Research book | SPY |
| --- | --- | --- |
| Annualised return | 20.84% | 10.55% |
| Annualised volatility | 20.73% | 18.93% |
| Skew | +0.083 | -0.002 |
| Excess kurtosis | 11.52 | 15.17 |
| Sample volatility | 20.73% | 18.93% |
| EWMA volatility (lambda 0.94) | 25.02% | 26.08% |
| Latest 21-day realised volatility | 28.18% | 30.22% |
| Maximum drawdown | -48.36% | -55.19% |
| Drawdown peak | 2007-12-26 | 2007-10-09 |
| Drawdown trough | 2009-03-09 | 2009-03-09 |
| Drawdown recovery | 2009-12-23 | 2012-08-16 |
| Peak → trough days | 439 | 517 |
| Trough → recovery days | 289 | 1256 |

### Table 2 — Cornish-Fisher validity and horizon handling

The 1D 99% CF estimate is rejected because **|z_CF| = 4.957 > 4.0** with excess kurtosis **11.52**. The 21D i.i.d.-scaled estimate applies `skew / sqrt(21)` and `excess kurtosis / 21`; the direct estimate measures overlapping 21-day returns instead. The direct and scaled answers are not interchangeable.

| Horizon / estimator | VaR 99% | z_CF | Skew | Excess kurtosis | Monotone | Reason |
| --- | --- | --- | --- | --- | --- | --- |
| 1D 99% | CF invalid | -4.957 | +0.083 | 11.52 | yes | \|z_CF\|=4.957 exceeds 4.0 |
| 21D 99% i.i.d.-scaled | 12.85% | -2.441 | +0.018 | 0.55 | yes | valid |
| 21D 99% direct overlapping | 15.15% | -3.282 | -0.596 | 2.79 | yes | valid |

### Table 3 — One-day VaR/ES across methods

Student-t MLE: **nu = 2.76**, location **0.00114**, scale **0.00762**. GARCH(1,1)-t: mu **0.1297**, omega **0.02708**, alpha **0.1170**, beta **0.8691**, nu **6.04**. POT 90% threshold: xi **0.126**, beta **0.00923**, **553** exceedances.

| Method | Confidence | VaR | ES | Status |
| --- | --- | --- | --- | --- |
| Historical | 95% | 1.94% | 3.06% | valid |
| Parametric normal | 95% | 2.06% | 2.61% | valid |
| Student-t | 95% | 1.75% | 3.06% | valid |
| GARCH(1,1)-t FHS | 95% | 2.84% | 3.98% | valid |
| POT (90% threshold) | 95% | 1.92% | 3.07% | valid |
| Cornish-Fisher (1D) | 95% | 1.73% | — | valid |
| Historical | 99% | 3.59% | 5.13% | valid |
| Parametric normal | 99% | 2.95% | 3.40% | valid |
| Student-t | 99% | 3.60% | 5.86% | valid |
| GARCH(1,1)-t FHS | 99% | 4.58% | 5.95% | valid |
| POT (90% threshold) | 99% | 3.71% | 5.13% | valid |
| Cornish-Fisher (1D) | 99% | CF invalid | CF invalid | CF invalid |

### Table 4 — 21-day VaR/ES across methods

Historical, Student-t, and POT are fitted directly to overlapping 21-day returns; the normal model uses 21-day mean and volatility; CF is shown in both i.i.d.-scaled and direct forms.

| Method | Confidence | VaR | ES | Status |
| --- | --- | --- | --- | --- |
| Historical | 95% | 7.32% | 10.80% | valid |
| Parametric normal | 95% | 8.09% | 10.59% | valid |
| Student-t (21D fit) | 95% | 6.08% | 9.34% | valid |
| POT (21D losses) | 95% | 7.23% | 10.87% | valid |
| CF iid-scaled 21D | 95% | 7.99% | — | valid |
| CF direct overlapping 21D | 95% | 7.28% | — | valid |
| Historical | 99% | 12.12% | 16.99% | valid |
| Parametric normal | 99% | 12.16% | 14.19% | valid |
| Student-t (21D fit) | 99% | 11.16% | 14.98% | valid |
| POT (21D losses) | 99% | 13.02% | 16.99% | valid |
| CF iid-scaled 21D | 99% | 12.85% | — | valid |
| CF direct overlapping 21D | 99% | 15.15% | — | valid |

### Table 5 — Rolling 250-day VaR backtests

Backtest observations: **5,275**; fit fallbacks: **Historical: 0, Normal: 0, Student-t: 0, GARCH-t FHS: 0, POT: 0**. P-values below 0.05 reject the null of correct exception frequency (Kupiec), exception independence (Christoffersen), or both (conditional coverage).

| Method | Confidence | Obs | Exceptions | Exception rate | Expected rate | Kupiec p | Christoffersen p | Conditional coverage p |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Historical | 95% | 5275 | 311 | 5.90% | 5.00% | 0.0037 | 8.32e-05 | 6.36e-06 |
| Historical | 99% | 5275 | 89 | 1.69% | 1.00% | 4.94e-06 | 0.0044 | 5.15e-07 |
| Normal | 95% | 5275 | 310 | 5.88% | 5.00% | 0.0044 | 1.81e-06 | 1.97e-07 |
| Normal | 99% | 5275 | 132 | 2.50% | 1.00% | 3.20e-20 | 0.0005 | 9.18e-22 |
| Student-t | 95% | 5275 | 345 | 6.54% | 5.00% | 9.06e-07 | 9.51e-07 | 3.51e-11 |
| Student-t | 99% | 5275 | 92 | 1.74% | 1.00% | 8.95e-07 | 0.0063 | 1.37e-07 |
| GARCH-t FHS | 95% | 5275 | 305 | 5.78% | 5.00% | 0.0109 | 0.8711 | 0.0387 |
| GARCH-t FHS | 99% | 5275 | 88 | 1.67% | 1.00% | 8.55e-06 | 0.2582 | 2.63e-05 |
| POT | 95% | 5275 | 295 | 5.59% | 5.00% | 0.0525 | 7.56e-06 | 6.77e-06 |
| POT | 99% | 5275 | 83 | 1.57% | 1.00% | 0.0001 | 0.0116 | 2.37e-05 |

### Table 6 — POT threshold sensitivity

The 85%–97% loss-quantile sweep checks whether the GPD shape, scale, and 99% tail estimates are stable enough to report. The 90% row is the headline POT model.

| Threshold q | Threshold loss | Exceedances | xi | beta | VaR 99% | ES 99% |
| --- | --- | --- | --- | --- | --- | --- |
| 85% | 0.90% | 829 | 0.139 | 0.00852 | 3.70% | 5.15% |
| 86% | 0.96% | 774 | 0.140 | 0.00859 | 3.70% | 5.15% |
| 87% | 1.02% | 719 | 0.139 | 0.00869 | 3.70% | 5.15% |
| 88% | 1.09% | 663 | 0.137 | 0.00883 | 3.71% | 5.14% |
| 89% | 1.16% | 608 | 0.127 | 0.00910 | 3.71% | 5.13% |
| 90% | 1.25% | 553 | 0.126 | 0.00923 | 3.71% | 5.13% |
| 91% | 1.35% | 498 | 0.129 | 0.00930 | 3.71% | 5.13% |
| 92% | 1.46% | 442 | 0.129 | 0.00945 | 3.71% | 5.13% |
| 93% | 1.61% | 387 | 0.163 | 0.00901 | 3.68% | 5.16% |
| 94% | 1.74% | 332 | 0.149 | 0.00946 | 3.69% | 5.14% |
| 95% | 1.94% | 277 | 0.182 | 0.00915 | 3.66% | 5.16% |
| 96% | 2.17% | 221 | 0.208 | 0.00913 | 3.63% | 5.17% |
| 97% | 2.44% | 166 | 0.214 | 0.00960 | 3.63% | 5.17% |

### Table 7 — Conditional EVT on GARCH-standardised residuals

The POT tail is fitted to standardised residual losses, then mapped back through the next-day conditional mean and volatility.

| Confidence | Standardised VaR | Standardised ES | Conditional VaR | Conditional ES | Next-day sigma |
| --- | --- | --- | --- | --- | --- |
| 95% | 1.737 | 2.417 | 2.84% | 4.00% | 1.71% |
| 99% | 2.835 | 3.496 | 4.72% | 5.85% | 1.71% |

### Table 8 — Regime-split rate betas and +200bp portfolio shocks

Betas are per 1 percentage-point change in the 10-year yield; the portfolio rows are weighted linear shocks. The sign flip after 2021 is the central warning against a single full-sample rate beta.

| Ticker | 2005–2015 | 2016–2021 | 2022+ |
| --- | --- | --- | --- |
| AAPL | +0.082 | +0.088 | -0.014 |
| MSFT | +0.073 | +0.076 | -0.003 |
| NVDA | +0.121 | +0.101 | +0.008 |
| JPM | +0.140 | +0.207 | +0.024 |
| XOM | +0.078 | +0.134 | +0.041 |
| JNJ | +0.039 | +0.057 | -0.023 |
| PG | +0.038 | +0.031 | -0.032 |
| HD | +0.077 | +0.072 | -0.076 |
| Portfolio +200bp shock | 16.48% | 19.16% | -1.65% |

### Table 9 — Three-factor curve-proxy betas

Portfolio curve shocks: level +200bp **15.56%**, slope +100bp **-3.36%**, curvature proxy +1 **0.39%**. With only `^IRX` and `^TNX`, the curvature proxy is `diff((TNX - IRX)^2)` and is diagnostic, not a true butterfly factor; its +1 unit is a change in squared yield spread, not 1bp.

| Ticker | Level | Slope | Curvature proxy |
| --- | --- | --- | --- |
| AAPL | +0.083 | -0.048 | +0.0053 |
| MSFT | +0.064 | -0.019 | +0.0018 |
| NVDA | +0.105 | -0.040 | +0.0060 |
| JPM | +0.153 | -0.054 | +0.0042 |
| XOM | +0.099 | -0.025 | -0.0006 |
| JNJ | +0.031 | -0.017 | +0.0033 |
| PG | +0.023 | -0.018 | +0.0037 |
| HD | +0.050 | -0.043 | +0.0077 |

### Table 10 — Joint equity-rate regression scenario

Combined scenario return: **-19.64%** for equity −20% and rates +200bp in the same per-stock regression. This replaces the old additive combination of two separately estimated responses.

| Ticker | Weight | SPY beta | Rate beta | Equity −20% | Rates +200bp | Combined | Weighted |
| --- | --- | --- | --- | --- | --- | --- | --- |
| AAPL | 18.00% | 1.068 | -0.004 | -21.35% | -0.77% | -22.12% | -3.98% |
| MSFT | 18.00% | 1.043 | -0.006 | -20.87% | -1.18% | -22.05% | -3.97% |
| NVDA | 12.00% | 1.601 | -0.004 | -32.01% | -0.70% | -32.72% | -3.93% |
| JPM | 12.00% | 1.274 | 0.047 | -25.48% | 9.41% | -16.07% | -1.93% |
| XOM | 10.00% | 0.827 | 0.031 | -16.54% | 6.12% | -10.41% | -1.04% |
| JNJ | 10.00% | 0.503 | -0.004 | -10.06% | -0.72% | -10.79% | -1.08% |
| PG | 10.00% | 0.538 | -0.013 | -10.76% | -2.63% | -13.39% | -1.34% |
| HD | 10.00% | 0.972 | -0.022 | -19.43% | -4.34% | -23.77% | -2.38% |
| Portfolio | 100% | — | — | — | — | — | -19.64% |

### Table 11 — Position-level liquidity cost

Assumed portfolio value **$10,000,000**; participation **20%** of ADV. Total exit cost **$7,273** (**0.073%** of portfolio); liquidity-adjusted 99% VaR/ES **3.66% / 5.21%**. Crossed or >100bp quotes fall back to config spreads.

| Ticker | Weight | Price | ADV shares | ADV source | Spread bp | Quote source | Position value | Days to liquidate | Spread cost | Impact cost | Cost % portfolio |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AAPL | 18.00% | 337.76 | 44,311,185 | snapshot info.averageVolume | 5.0 | config fallback (quote 102.6bp too wide) | 1,800,000 | 0.0006 | 450 | 89 | 0.005% |
| MSFT | 18.00% | 452.15 | 26,306,145 | snapshot info.averageVolume | 5.0 | config fallback (missing/crossed quote) | 1,800,000 | 0.0008 | 450 | 86 | 0.005% |
| NVDA | 12.00% | 141.22 | 224,278,453 | snapshot info.averageVolume | 5.0 | config fallback (quote 392.4bp too wide) | 1,200,000 | 0.0002 | 300 | 51 | 0.004% |
| JPM | 12.00% | 304.23 | 7,774,339 | snapshot info.averageVolume | 16.1 | snapshot info bid/ask | 1,200,000 | 0.0025 | 965 | 135 | 0.011% |
| XOM | 10.00% | 154.31 | 13,785,562 | snapshot info.averageVolume | 11.7 | snapshot info bid/ask | 1,000,000 | 0.0024 | 584 | 81 | 0.007% |
| JNJ | 10.00% | 254.11 | 7,903,228 | snapshot info.averageVolume | 5.0 | config fallback (missing/crossed quote) | 1,000,000 | 0.0025 | 250 | 55 | 0.003% |
| PG | 10.00% | 174.28 | 9,520,339 | snapshot info.averageVolume | 2.3 | snapshot info bid/ask | 1,000,000 | 0.0030 | 115 | 63 | 0.002% |
| HD | 10.00% | 332.20 | 5,084,771 | snapshot info.averageVolume | 70.2 | snapshot info bid/ask | 1,000,000 | 0.0030 | 3,511 | 89 | 0.036% |

### Table 12 — Tail dependence and t-copula comparison (top 15 by 5% coefficient)

All **36** asset/benchmark pairs exclude portfolio-vs-component pairs. `lambda_L(q) = P(U <= q, V <= q) / q`; joint 5% probabilities compare the Gaussian and fitted Student-t copulas with the empirical co-exceedance rate. The full 36-pair table is in the JSON.

| Pair | Corr | lambda 1% | lambda 2.5% | lambda 5% | lambda 10% | t rho | t nu | Gaussian joint 5% | t joint 5% | Empirical joint 5% |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| JPM-SPY | 0.71 | 52.5% | 47.8% | 56.1% | 59.9% | 0.71 | 3.3 | 2.01% | 2.51% | 2.81% |
| MSFT-SPY | 0.71 | 45.2% | 53.6% | 55.4% | 60.8% | 0.71 | 3.2 | 1.97% | 2.51% | 2.77% |
| NVDA-SPY | 0.62 | 41.6% | 42.7% | 47.1% | 54.3% | 0.63 | 4.4 | 1.64% | 2.08% | 2.35% |
| HD-SPY | 0.69 | 54.3% | 52.1% | 45.6% | 51.2% | 0.64 | 3.5 | 1.72% | 2.20% | 2.28% |
| AAPL-SPY | 0.63 | 36.2% | 39.8% | 43.8% | 50.9% | 0.62 | 3.7 | 1.60% | 2.09% | 2.19% |
| MSFT-NVDA | 0.50 | 29.0% | 37.6% | 43.4% | 48.0% | 0.53 | 4.4 | 1.28% | 1.74% | 2.17% |
| XOM-SPY | 0.62 | 47.1% | 42.0% | 42.0% | 46.7% | 0.55 | 3.0 | 1.39% | 1.97% | 2.10% |
| AAPL-MSFT | 0.51 | 32.6% | 35.5% | 40.2% | 46.2% | 0.53 | 3.7 | 1.26% | 1.82% | 2.01% |
| JPM-HD | 0.52 | 39.8% | 40.5% | 39.5% | 40.9% | 0.48 | 3.8 | 1.19% | 1.65% | 1.97% |
| JNJ-SPY | 0.54 | 45.2% | 35.5% | 39.5% | 42.2% | 0.49 | 3.3 | 1.17% | 1.75% | 1.97% |
| JNJ-PG | 0.55 | 38.0% | 35.5% | 37.6% | 40.9% | 0.52 | 4.0 | 1.28% | 1.76% | 1.88% |
| MSFT-HD | 0.47 | 45.2% | 35.5% | 37.3% | 40.4% | 0.43 | 3.7 | 1.03% | 1.53% | 1.86% |
| AAPL-NVDA | 0.45 | 29.0% | 29.7% | 36.6% | 42.4% | 0.47 | 4.5 | 1.10% | 1.55% | 1.83% |
| MSFT-JPM | 0.43 | 32.6% | 29.0% | 35.5% | 41.3% | 0.42 | 3.3 | 0.99% | 1.58% | 1.77% |
| PG-SPY | 0.54 | 36.2% | 34.0% | 35.1% | 39.1% | 0.48 | 3.6 | 1.17% | 1.68% | 1.76% |

### Table 13 — Component and marginal VaR at 99%

Parametric component VaRs sum to **3.04%**, the zero-mean parametric VaR. Historical component VaRs sum to **3.59%**; the finite-difference closure error is reported per row. Parametric marginal VaR is positive because the loss quantile uses `z = Phi^{-1}(alpha) > 0`.

| Ticker | Weight | Marginal VaR parametric | Component VaR parametric | Marginal VaR historical | Component VaR historical | Closure error |
| --- | --- | --- | --- | --- | --- | --- |
| AAPL | 18.00% | 0.0354 | 0.64% | 0.0509 | 0.92% | 7.29e-16 |
| MSFT | 18.00% | 0.0314 | 0.57% | 0.0391 | 0.70% | 7.29e-16 |
| NVDA | 12.00% | 0.0516 | 0.62% | 0.0670 | 0.80% | 7.29e-16 |
| JPM | 12.00% | 0.0366 | 0.44% | 0.0290 | 0.35% | 7.29e-16 |
| XOM | 10.00% | 0.0229 | 0.23% | 0.0211 | 0.21% | 7.29e-16 |
| JNJ | 10.00% | 0.0136 | 0.14% | 0.0078 | 0.08% | 7.29e-16 |
| PG | 10.00% | 0.0147 | 0.15% | 0.0241 | 0.24% | 7.29e-16 |
| HD | 10.00% | 0.0265 | 0.26% | 0.0283 | 0.28% | 7.29e-16 |

### Table 14 — Factor attribution with honest ETF proxies

Annualised alpha on excess returns: **8.41%**; factor volatility **17.54%**, specific volatility **6.92%**, total model volatility **18.86%**. `QUALITY_PROXY = QUAL - SPY` and `LOW_VOL_PROXY = USMV - SPY`; these are not official Fama-French profitability or investment factors.

| Factor | Portfolio exposure | Variance contribution | Share of factor variance | Share of total variance |
| --- | --- | --- | --- | --- |
| MKT | 1.036 | 1.22e-04 | 100.1% | 86.6% |
| HML | -0.027 | 8.18e-07 | 0.7% | 0.6% |
| LOW_VOL_PROXY | 0.002 | -5.45e-08 | -0.0% | -0.0% |
| QUALITY_PROXY | 0.329 | -2.11e-07 | -0.2% | -0.1% |
| SMB | -0.119 | -6.55e-07 | -0.5% | -0.5% |

### Table 15 — EWMA correlation and volatility/correlation scenarios

Latest average pairwise correlation: EWMA **0.365**, 60-day **0.263**, 120-day **0.167**. The correlation-spike scenario uses the Phase 6 high-vol covariance if present; otherwise it uses the documented constant 0.75 correlation matrix.

| Scenario | Annualised volatility | Normal VaR 99% (1D) |
| --- | --- | --- |
| Base | 20.73% | 3.04% |
| Volatility x2 | 41.46% | 6.08% |
| Correlation spike — documented constant 0.75 (Phase 6 regime covariance not available) | 26.29% | 3.85% |

### Table 16 — Historical replay stress tests

| Scenario | Days | Research book return | Research book max drawdown | SPY return |
| --- | --- | --- | --- | --- |
| Global financial crisis (2008-09 to 2009-03) | 146 | -22.21% | -37.37% | -36.95% |
| COVID crash (2020-02 to 2020-03) | 24 | -31.28% | -32.16% | -33.40% |
| 2022 rate/equity shock (2022 full year) | 251 | -13.36% | -24.10% | -18.18% |
| Taper tantrum (2013-05-22 to 2013-06-24) | 23 | -4.88% | -5.62% | -5.55% |
| EM/China devaluation (2015-08-10 to 2015-08-26) | 13 | -5.25% | -11.82% | -6.49% |

<!-- AUTO_NUMBERS_END -->

---

## 5. How to read the output

- The book has higher return and slightly higher volatility than SPY over this sample, with beta near 1. It recovered from the 2008 drawdown much faster than SPY in this survivorship-biased universe, but its maximum drawdown was still nearly −50%.
- The 1-day 99% Cornish-Fisher estimate is **invalid**, not merely high. The excess kurtosis is so large that `|z_cf|` exceeds 4.0; the notebook reports `CF invalid` rather than pretending the expansion is reliable. At 21 days, the i.i.d.-scaled and direct overlapping estimates differ materially, which is a warning about horizon scaling.
- GARCH-t FHS gives the highest 1-day 99% VaR/ES in this run, reflecting the latest conditional volatility. Student-t and POT sit closer to historical. The range across methods is the useful risk statement.
- The rolling backtests are uncomfortable: all methods produce too many exceptions at 99%, and most also fail independence. GARCH-t FHS has the least exception clustering at 99% but still over-exceeds. POT at 95% is close on Kupiec frequency but fails independence. This is evidence against treating any single VaR model as production-ready without recalibration.
- The rate-shock sign flips across regimes. The 2005–2015 and 2016–2021 linear shocks are positive, while 2022+ is negative. The three-factor curve proxy is underidentified with only two tenors, and the joint equity-rate regression gives a combined −20% equity/+200bp scenario instead of adding two separate responses.
- Position-level liquidity cost is small for this large-cap book at the assumed $10M portfolio value, but the model is transparent: ADV, spread, participation, and square-root impact are explicit. The flat overlay is only a sensitivity.
- Tail dependence is strong and asymmetric. JPM-SPY, MSFT-SPY, and NVDA-SPY have the highest empirical 5% lower-tail coefficients. The fitted t copula gets closer to the empirical joint 5% probability than the Gaussian copula, but still understates it in several pairs. Static full-sample dependence is not a regime-conditional risk model.
- Component VaR shows that capital weight and risk contribution are not the same. The parametric and historical versions answer different questions: the parametric version is a zero-mean covariance decomposition, while the historical version is a scenario-based finite-difference decomposition.
- Factor alpha is positive on excess returns, but the factor proxies are ETFs, not official Fama-French factors. Market risk dominates the factor variance; quality and low-vol proxies are small and can have negative variance contributions through covariance.
- EWMA correlation is higher than the 60-day and 120-day rolling averages, consistent with recent co-movement. The volatility ×2 and correlation-spike scenarios show how much normal VaR rises under simple stress assumptions.
- Historical replays are real joint scenarios, but the current portfolio did not exist in 2008 and the universe is survivorship-biased.

---

## 6. Limitations and production notes

- The `rebalanced_daily` book is a constant-weight hindsight book with daily costless rebalancing. It is not a live strategy and ignores transaction costs, taxes, and flows.
- Historical replay uses current constituents (survivorship bias) and assumes no hedging.
- Cornish-Fisher is a moderate-tail approximation; invalid cases are flagged, not repaired. Overlapping 21-day windows overstate effective sample size.
- FHS uses a GARCH(1,1)-t filter and empirical standardized residuals; it inherits model risk and does not model jumps explicitly.
- POT threshold selection is subjective; conditional EVT is still conditional on the GARCH specification.
- The three-factor rate model is underidentified with only two tenors; the curvature proxy is diagnostic, not a true curve factor.
- Liquidity inputs are snapshot/current-vintage; bid/ask quotes can be stale, so crossed or very wide quotes fall back to config assumptions. The square-root impact coefficient is an assumption.
- The t-copula MLE is a static full-sample fit; tail dependence can be regime-dependent.
- The parametric component VaR is a zero-mean covariance decomposition and therefore does not reconcile to the mean-inclusive normal VaR in the method table. The historical component VaR reconciles to the historical VaR up to finite-difference error.
- Factor proxies are transparent ETF spreads, not official Fama-French risk factors. Alpha is an ETF-proxy regression, not a structural performance attribution.
- The 2026 snapshot is frozen and current-vintage; production risk monitoring needs point-in-time metadata and as-of liquidity data.

---

## 7. Exercises

1. Repeat the VaR backtests on the buy-and-hold and monthly-rebalanced books.
2. Add a GARCH-EVT model with a rolling threshold and compare conditional EVT to FHS.
3. Replace the static t-copula with a dynamic copula or a vine copula.
4. Replace the two-tenor curve proxy with a full Treasury curve and a duration/convexity model.
5. Add intraday liquidity data and calibrate the square-root impact coefficient empirically.
6. Test component VaR and marginal VaR under stressed covariance regimes.
7. Add a formal model-confidence-set or score-based VaR comparison instead of relying only on p-values.
8. Build a point-in-time liquidity and metadata pipeline for production monitoring.

---

## 8. My quant stack connection

I keep the full map in [`Quant-Research-Stack.ipynb`](../Quant-Research-Stack.ipynb). This phase is my **risk engineering and stress-testing foundation**: it measures how much I can lose, where the risk sits, how tail models behave out of sample, and how rate/liquidity shocks change the picture.

### Built in this phase

- Constant-weight hindsight book risk: historical/normal/Student-t/Cornish-Fisher/GARCH-t FHS/POT VaR and ES.
- CF validity checks, i.i.d.-scaled versus direct overlapping 21-day CF, and explicit `CF invalid` handling.
- Rolling VaR backtests with Kupiec, Christoffersen, and conditional-coverage tests.
- POT threshold sensitivity, mean-excess and GPD QQ plots, and conditional EVT.
- Regime-split rate betas, a three-factor curve proxy, and a joint equity-rate scenario.
- Position-level liquidity cost with snapshot ADV/bid-ask and config fallbacks.
- Empirical/t-copula tail dependence and component/marginal VaR.
- EWMA correlation, volatility ×2 and correlation-spike scenarios, and historical replay stress tests.

### Remaining gaps

- The rate model is still linear and the curve proxy is underidentified.
- ETF factor proxies are not official Fama-French factors.
- Liquidity and metadata are current-vintage; the book is a constant-weight hindsight diagnostic.
- t-copula and GARCH models are static/full-sample fits for parts of the analysis.
- The backtests show model failure; production needs recalibration, monitoring, and model-risk governance.

### My next experiments from the stack map

1. Wire the backtest table and liquidity model into a production risk monitor with as-of metadata.
2. Link conditional EVT and component VaR to Phase 5 construction constraints.
3. Add a full curve/duration model and a dynamic copula.
4. Test whether regime-conditioned covariance improves out-of-sample VaR.
