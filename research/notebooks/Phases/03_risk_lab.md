# Phase 3 notebook explained — Risk Management

- **Notebook:** [`03_risk_lab.ipynb`](03_risk_lab.ipynb)
- **Phase / module:** Phase 3, Risk Management
- **Core question:** *How much can I lose, and where does risk come from?*
- **Production target:** `backend/app/risk.py`
- **Research data:** frozen yfinance snapshot `research/data/snapshots/2026-12-19/` for adjusted closes and `^IRX`/`^TNX` yields; no network access during execution

---

## 1. The idea

Return is only half of the portfolio story. Phase 3 asks how the book can lose money, in what size, in what conditions, and which positions drive the loss. The notebook covers:

1. returns and return conventions,
2. volatility (sample, EWMA, realised),
3. maximum drawdown and recovery,
4. VaR/CVaR by historical, parametric normal, and Cornish-Fisher methods,
5. downside deviation,
6. beta and R²,
7. risk contribution,
8. rolling correlations,
9. historical stress replays and hypothetical shocks.

The central lesson is that tail risk is **method-dependent**. Reporting one VaR number hides the model uncertainty; reporting a range and the assumptions is more honest.

---

## 2. Inputs and assumptions

- Target sample weights: AAPL 18%, MSFT 18%, NVDA 12%, JPM 12%, XOM 10%, JNJ 10%, PG 10%, HD 10%
- Benchmark: `SPY`
- Risk window: 2005-01-04 to 2026-12-18 (5,525 daily returns)
- Return/vol/drawdown summary uses the canonical `rebalanced_daily` book export from `research/data/book_nav.parquet`; holdings risk contributions and stress shocks use the target sample weights
- Daily simple returns from adjusted close
- VaR/CVaR confidence levels: 95%, 99%
- Horizons: 1 day and 21 days
- 21-day historical VaR uses overlapping 21-day cumulative returns; parametric and Cornish-Fisher 21-day numbers scale the conditional moments by `sqrt(21)` for skew and `21` for excess kurtosis rather than assuming i.i.d. daily skew/kurtosis

---

## 3. Step-by-step process

### 3.1 Returns

For each asset:

```text
simple return: r_t = P_t / P_{t-1} - 1
log return:    log(1 + r_t)
```

Simple returns aggregate linearly across holdings, so portfolio P&L is `sum(w_i * r_i)`. Log returns are kept for diagnostics and models that prefer additive returns.

### 3.2 Volatility and drawdown

- sample: `std(r) * sqrt(252)`
- EWMA: RiskMetrics recursion with `lambda = 0.94`
- realised 21-day: rolling standard deviation scaled by `sqrt(252)`

Drawdown:

```text
wealth_t = product(1 + r_t)
drawdown_t = wealth_t / cummax(wealth_t) - 1
max drawdown = min(drawdown_t)
```

The notebook also finds the peak, trough, recovery date, peak-to-trough days, and trough-to-recovery days. An unrecovered drawdown is reported as open.

### 3.3 VaR and CVaR

For confidence `alpha`:

- historical VaR: `-quantile(r, 1 - alpha)`
- historical CVaR: `-mean(r | r <= quantile)`
- parametric normal VaR: `-(mu + z_{1-alpha} * sigma)`
- parametric normal CVaR: `-mu + sigma * phi(z) / (1 - alpha)`
- Cornish-Fisher VaR: adjust `z` for skew `S` and excess kurtosis `K`:

```text
z_cf = z + (z^2 - 1)S/6 + (z^3 - 3z)K/24 - (2z^3 - 5z)S^2/36
VaR_cf = -(mu + z_cf * sigma)
```

Losses are reported as positive numbers.

### 3.4 Downside deviation, beta, risk contribution

Downside deviation with MAR = 0:

```text
sqrt(mean(min(r - MAR, 0)^2)) * sqrt(252)
```

Beta and R² come from an OLS regression of portfolio returns on SPY returns. Annualised alpha is the intercept times 252.

Risk contribution with annualised covariance `Sigma`:

```text
RC_i = w_i (Sigma w)_i / (w^T Sigma w)
sum_i RC_i = 1
```

This is the key hidden-concentration diagnostic: a 12% position can contribute 20% of risk.

### 3.5 Rolling correlations

For 60-day and 120-day windows the notebook computes the average pairwise correlation:

```text
average corr = (sum of off-diagonal correlations) / (N(N-1))
```

It also plots the AAPL-MSFT pair to show that the average hides pair-specific behaviour.

### 3.6 Stress tests

Historical replays apply the actual daily returns from:

- Global financial crisis: 2008-09-01 to 2009-03-31
- COVID crash: 2020-02-19 to 2020-03-23
- 2022 rate/equity shock: 2022 full year

Hypothetical shocks:

- **Equity −20%:** each stock moves by its SPY beta times −20%.
- **Rates +200bp:** regress each stock's daily return on daily changes in the 10-year yield (`^TNX`, percentage points — part of the `^IRX`/`^TNX` yield curve), then multiply the slope by +2.0.

The rate shock is intentionally crude. Its sign is not guaranteed to be economically sensible; see the interpretation below. A combined additive rate+equity scenario is intentionally not reported because adding the two linear responses implies an arbitrary interaction.

---

## 4. Output of this run

### Return and distribution summary (2005–2026, rebalanced_daily book)

| Metric | Research book | SPY |
|---|---:|---:|
| Annualised return | **20.8%** | 10.5% |
| Annualised volatility | **20.73%** | 18.93% |
| Skew | 0.083 | -0.002 |
| Excess kurtosis | 11.52 | 15.17 |

### Volatility

| Metric | Research book | SPY |
|---|---:|---:|
| Sample vol | 20.73% | 18.93% |
| EWMA vol (lambda 0.94) | 25.02% | 26.08% |
| Latest 21-day realised vol | 28.18% | 30.22% |

### Drawdown

| Metric | Research book | SPY |
|---|---:|---:|
| Max drawdown | **-48.36%** | **-55.19%** |
| Peak | 2007-12-26 | 2007-10-09 |
| Trough | 2009-03-09 | 2009-03-09 |
| Recovery | 2009-12-23 | 2012-08-16 |
| Peak → trough | 439 days | 517 days |
| Trough → recovery | 289 days | 1,256 days |

### VaR / CVaR highlights

| Method | Horizon | Confidence | VaR | CVaR |
|---|---|---:|---:|---:|
| Historical | 1D | 95% | 1.94% | 3.06% |
| Parametric normal | 1D | 95% | 2.06% | 2.61% |
| Cornish-Fisher | 1D | 95% | 1.73% | — |
| Historical | 1D | 99% | 3.59% | 5.13% |
| Parametric normal | 1D | 99% | 2.95% | 3.40% |
| Cornish-Fisher | 1D | 99% | 6.39% | — |
| Historical | 21D | 95% | 7.32% | 10.80% |
| Parametric normal | 21D | 95% | 8.09% | 10.59% |
| Cornish-Fisher | 21D | 95% | 7.99% | — |
| Historical | 21D | 99% | 12.12% | **16.99%** |
| Parametric normal | 21D | 99% | 12.16% | 14.19% |
| Cornish-Fisher | 21D | 99% | **12.85%** | — |

### Other risk metrics

- Downside deviation (MAR = 0): **14.19%**
- Beta vs SPY: **1.012**
- R²: **0.854**
- Annualised alpha: **9.11%**

Risk contributions (target weights):

| Ticker | Capital weight | Risk contribution |
|---|---:|---:|
| AAPL | 18% | **20.99%** |
| NVDA | 12% | **20.37%** |
| MSFT | 18% | 18.61% |
| JPM | 12% | 14.45% |
| HD | 10% | 8.72% |
| XOM | 10% | 7.54% |
| PG | 10% | 4.84% |
| JNJ | 10% | 4.49% |

### Rolling correlations (latest)

- 60-day average pairwise: **0.263**
- 120-day average pairwise: **0.167**
- 60-day AAPL-MSFT: **0.579**

### Stress tests

| Scenario | Book return | Book max DD | SPY return |
|---|---:|---:|---:|
| Global financial crisis | **-22.21%** | -37.37% | -36.95% |
| COVID crash | **-31.28%** | -32.16% | -33.40% |
| 2022 full year | **-13.36%** | -24.10% | -18.18% |
| Taper tantrum | -4.88% | -5.62% | -5.55% |
| EM/China devaluation | -5.25% | -11.82% | -6.49% |

Hypothetical linear shocks:

| Shock | Portfolio return |
|---|---:|
| Equity −20% | **-20.24%** |
| Rates +200bp | **+11.75%** |
| Technology −30% | **-14.40%** |
| Equity −10% via beta | **-10.12%** |
| 300 bps liquidity freeze | **-3.00%** |

---

## 5. How to read the output

- The book has higher return and slightly higher volatility than SPY over this sample, with beta near 1. It recovered from the 2008 drawdown much faster than SPY in this survivorship-biased universe, but its maximum drawdown was still nearly -50%.
- VaR still disagrees across methods at 21-day 99%: historical CVaR is 16.99%, parametric CVaR is 14.19%, and the horizon-scaled Cornish-Fisher VaR is 12.85% (down from an inflated 27.92% when daily skew/kurtosis were incorrectly carried to a 21-day horizon). Cornish-Fisher remains sensitive to estimated higher moments; it is a model comparison, not a precise limit.
- Risk contribution differs from capital weight. NVDA is 12% of capital but 20.37% of risk; JNJ is 10% of capital but only 4.49% of risk. Position sizing by capital alone hides this.
- The rate-shock result is a useful caution, not a forecast. The full-sample linear rate beta is positive for most stocks, so a +200bp shock mechanically produces a positive predicted return. That sign is unstable across regimes (2022 had rising yields and falling equities). A production rate model needs conditional betas, curve factors, or a valuation/duration framework. The notebook states this limitation explicitly.
- Historical replays are real joint scenarios but the current portfolio did not exist in 2008 and the universe is survivorship-biased.

---

## 6. Limitations and production notes

- The summary return/vol/drawdown uses the canonical `rebalanced_daily` book; holdings-level risk decompositions and stress shocks use fixed target weights and are diagnostics, not investable portfolios.
- Historical replay uses today's constituents and ignores trading, hedging, and liquidity.
- Parametric and Cornish-Fisher scaling assumes i.i.d. returns; volatility clustering violates this.
- Overlapping 21-day windows overstate the effective sample size.
- EWMA volatility uses zero-mean squared returns, a RiskMetrics convention.
- Rate sensitivity is a full-sample linear regression; the positive sign is regime-dependent and should not be interpreted causally.
- CVaR is not reported for Cornish-Fisher because the adjusted quantile does not define a coherent tail expectation without further assumptions.

## 7. Exercises

1. Replace fixed weights with a rolling-rebalanced portfolio and recompute risk contributions through time.
2. Add 99.9% expected shortfall and compare Cornish-Fisher with a Student-t parametric fit.
3. Compute component VaR and marginal VaR in addition to risk contribution.
4. Add a tech-specific shock (-30% Technology, 0% elsewhere) and compare with the beta-based equity shock.
5. Block-bootstrap the historical VaR/CVaR estimates to get confidence intervals.

---

---

## 8. Extensions from the quant stack

The Phase 3 notebook now adds explicit risk decomposition, EVT/POT tails, bootstrap tail intervals, tail co-exceedance, and additional stress/liquidity scenarios.

- **MCTR and component volatility:** AAPL contributes 4.35% volatility (20.99% share) and NVDA 4.22% (20.37%) despite very different capital weights: NVDA is 12% of capital but 20.37% of risk. Portfolio beta from target asset betas matches direct regression beta at 1.012.
- **Factor risk attribution:** the ETF-proxy factor model gives annualised factor volatility of 17.54%, specific volatility of 6.92%, and total model volatility of 18.86%. Market contributes 86.6% of total variance; HML adds 0.6%, while SMB, RMW, and CMA are slightly negative contributors.
- **EVT/POT:** at the 90% threshold there are 553 exceedances with GPD shape xi = 0.126. At 99%, POT VaR is 3.71% vs historical 3.59%, and POT CVaR is 5.13%, close to historical CVaR.
- **Bootstrap 99% tail intervals:** historical VaR 3.25%–4.22% (median 3.56%) and CVaR 4.29%–6.00% (median 5.07%) using a 20-day moving-block bootstrap with 500 draws.
- **Tail co-exceedance:** MSFT-NVDA has 43.4% empirical conditional 5% co-exceedance vs a 24.7% Gaussian-copula benchmark (18.8 pp excess); JPM-SPY is 56.1% vs 40.2%.
- **Additional stress scenarios:** taper tantrum -4.88% (SPY -5.55%), EM/China devaluation -5.25% with -11.82% max drawdown (SPY -6.49%), Technology -30% -14.40%, equity -10% via beta -10.12%, and liquidity-freeze 300 bps exit cost -3.00%. The liquidity-adjusted 99% VaR/CVaR table rises from 3.59%/5.13% at 0 bps to 5.59%/7.13% at 200 bps.

These extensions are diagnostics over fixed weights, not investable backtests; the empirical tail dependence is a benchmark against a Gaussian copula, not a full t-copula or vine-copula fit.

---

## 9. My quant stack connection

I track the full research stack in [`Quant-Research-Stack.ipynb`](../Quant-Research-Stack.ipynb). This phase is my **risk engineering and stress-testing foundation**: it measures how much I can lose, where the risk sits, and how correlated losses behave under shocks. Its risk budgets and stress results feed Phase 5 optimization and portfolio limits.

### Built in this phase

- Historical and EWMA volatility and drawdown analysis.
- Historical, parametric-normal, and Cornish-Fisher VaR/CVaR at 1-day and 21-day horizons.
- Marginal contribution to risk (MCTR), component volatility, beta decomposition, and ETF-proxy factor risk attribution.
- EVT/POT generalized Pareto tails and moving-block bootstrap confidence intervals for historical VaR/CVaR.
- Empirical lower-tail co-exceedance compared with a Gaussian-copula benchmark.
- Historical stress replays (GFC, COVID, 2022, taper tantrum, EM/China devaluation) and hypothetical equity, rate, technology, and liquidity-freeze shocks, plus a liquidity-adjusted VaR/CVaR sensitivity table.

These cover **risk decomposition**, **tail risk**, **EVT/POT**, **tail dependence diagnostics**, **stress testing**, and **liquidity sensitivity** in the master stack.

### Partial or planned from the stack map

- Tail dependence is empirical co-exceedance against a Gaussian benchmark, not a fitted t-copula or vine copula; **partial**.
- Liquidity-adjusted VaR uses an assumed exit-cost overlay, not position-level ADTV and spread data; **partial**.
- Cornish-Fisher CVaR is not reported because the adjusted quantile does not define a coherent tail expectation without further assumptions; **partial**.
- The rate shock is a linear full-sample regression; **partial** and regime-unstable.
- Multivariate GARCH and regime-conditioned risk budgets are **planned** links to Phase 6.

### My next experiments from the stack map

1. Fit a t-copula/vine copula and compare joint tail probabilities with the empirical co-exceedance table.
2. Add position-level liquidity data and a market-impact model to replace the exit-cost overlay.
3. Pass the Phase 6 regime-conditioned covariance into risk budgeting and test risk limits across regimes.
4. Extend stress scenarios to volatility spikes, nonlinear second-order effects, and historical intraday paths.
