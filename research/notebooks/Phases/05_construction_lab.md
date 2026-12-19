# Phase 5 notebook explained — Portfolio Construction

- **Notebook:** [`05_construction_lab.ipynb`](05_construction_lab.ipynb)
- **Phase / module:** Phase 5, Portfolio Construction
- **Core question:** *How should I weight the book?*
- **Production target:** `backend/app/optimizer.py`
- **Research data:** frozen yfinance snapshot `research/data/snapshots/2026-12-19/` with prices through 2026-12-18; no network access during execution

---

## 1. The idea

Construction is where estimation error becomes portfolio weights. The notebook makes four points:

1. The covariance estimator matters: sample, EWMA, and Ledoit-Wolf shrinkage can produce very different optima.
2. Different objectives answer different questions: equal weight is robust; min variance cares only about risk; risk parity equalises risk contributions; HRP diversifies across correlation clusters; mean-variance chases expected returns.
3. Mean-variance is extremely sensitive to `mu`. A small change in the expected-return assumption can radically change the portfolio.
4. A weight vector is not a strategy until you simulate rebalancing, turnover, and costs.

The notebook also includes the plan's toy acceptance tests and a monthly backtest with drift bands.

---

## 2. Inputs and assumptions

- Universe: `AAPL, MSFT, NVDA, JPM, XOM, JNJ, PG, HD`
- Price window: 2015-01-05 to 2026-12-18 (3,008 daily returns)
- Backtest start: 2019-01-01, with a 252-day trailing estimation window
- Covariance annualisation: `* 252`
- Ledoit-Wolf shrinkage used for most optimizers
- EWMA `lambda = 0.94`
- Max single weight: 40% for the capped optimizers; 22% in the constrained cvxpy example
- Transaction cost: 10 bps per unit of one-way turnover in the backtest, including the initial 100% turnover cost
- Risk-free rate: frozen-snapshot yield curve (`^IRX` preferred, `^TNX` fallback where missing), latest 4.290% annualised; applied as a daily exact-compounded excess-rate series
- No shorts, fully invested

---

## 3. Step-by-step process

### 3.1 Covariance estimators

Three annualised covariance matrices:

```text
sample:      Cov(r) * 252
EWMA:        exponentially weighted with lambda = 0.94
Ledoit-Wolf: shrinkage estimator toward a scaled identity
```

The notebook reports per-asset annualised volatility and condition numbers. Ill-conditioning matters because optimisers effectively invert the covariance matrix; small estimation errors become large weight changes.

### 3.2 Weighting schemes

- **Equal weight:** `w_i = 1/N`
- **Minimum variance:**

```text
min_w w^T Sigma w
s.t. sum(w) = 1, w >= 0
```

Solved with `cvxpy`; a capped version adds `w <= 0.40`.

- **Risk parity:** equal risk contributions,

```text
w_i (Sigma w)_i / (w^T Sigma w) = 1/N
```

Solved with SLSQP by minimising the squared deviations of risk contributions.

- **HRP:** correlation distance `sqrt(0.5 * (1 - corr))`, hierarchical single-linkage clustering, quasi-diagonalisation, then recursive bisection with inverse-variance cluster allocations.
- **Max Sharpe:** maximise `(w^T mu - rf) / sqrt(w^T Sigma w)` with long-only, fully invested, 40% cap constraints via SLSQP.

### 3.3 Toy acceptance tests

Three-asset covariance:

```text
Sigma = [[0.04, 0.01, 0.00],
         [0.01, 0.09, 0.02],
         [0.00, 0.02, 0.16]]
```

- Min variance is compared with a brute-force grid over the simplex (step 0.005).
- Risk parity checks all risk contributions equal 1/3.
- HRP checks non-negativity and weights summing to one.

### 3.4 Mean-variance sensitivity

The same covariance is combined with three expected-return assumptions:

- full sample mean,
- half sample mean,
- 50/50 shrinkage toward the cross-sectional average.

Weights, expected return, volatility, and Sharpe are compared.

### 3.5 Constrained cvxpy problem

A minimum-variance problem with:

- fully invested, long-only,
- max single weight 22%,
- Technology sector cap 30%,
- one-way turnover vs the latest drifted buy-and-hold book <= 25%,
- expected return floor 20%.

The solver status is printed explicitly. Because the drifted book is 82.56% Technology, the 25% turnover limit is infeasible against the 30% sector cap (minimum one-way turnover 52.56%). The notebook reports that infeasibility and re-solves with the turnover limit explicitly relaxed to 60%.

### 3.6 Rebalancing simulation

For each strategy:

- at each rebalance, estimate weights from a trailing 252-day window ending strictly before the rebalance day,
- charge `turnover * 10 bps`, including the initial 100% one-way turnover to move from cash to the first portfolio,
- apply the day's asset returns,
- let weights drift between rebalances.

Four strategies are compared:

- equal weight, monthly,
- equal weight, 5 percentage-point drift band,
- min variance, monthly,
- risk parity, monthly.

Metrics: CAGR, volatility, Sharpe, max drawdown, total one-way turnover, number of rebalances.

---

## 4. Output of this run

### Covariance condition numbers

| Estimator | Condition number | Shrinkage |
|---|---:|---:|
| Sample | 21.63 | — |
| EWMA | **119.15** | — |
| Ledoit-Wolf | 20.53 | 0.01 |

EWMA is the most ill-conditioned, reflecting recent volatility differences and less effective averaging.

### Weights (Ledoit-Wolf covariance)

| Ticker | Equal | MinVar | MinVar cap 40% | Risk parity | HRP | Max Sharpe cap 40% |
|---|---:|---:|---:|---:|---:|---:|
| AAPL | 12.50% | 1.36% | 1.36% | 10.08% | 7.64% | **17.94%** |
| MSFT | 12.50% | 7.46% | 7.46% | 10.48% | 8.13% | 0.00% |
| NVDA | 12.50% | 0.83% | 0.83% | 7.15% | 3.23% | **40.00%** |
| JPM | 12.50% | 2.41% | 2.41% | 10.99% | 11.31% | **9.69%** |
| XOM | 12.50% | 13.28% | 13.28% | 13.19% | 10.79% | 0.00% |
| JNJ | 12.50% | **34.45%** | **34.45%** | **18.32%** | **23.20%** | **32.36%** |
| PG | 12.50% | **33.23%** | **33.23%** | **17.85%** | **22.77%** | 0.00% |
| HD | 12.50% | 6.99% | 6.99% | 11.94% | 12.93% | 0.00% |

All weight vectors sum to 1.

### Toy tests

```text
Grid min-variance weights: [0.645, 0.205, 0.150]
cvxpy weights:             [0.6462, 0.2051, 0.1487]
variance:                   0.027897
Risk-parity contributions:  [0.333333, 0.333333, 0.333333]
HRP weight sum:             1.0
```

### Mean-variance sensitivity

| Scenario | Expected return | Volatility | Sharpe |
|---|---:|---:|---:|
| Full sample mean | **34.29%** | **25.52%** | **1.18** |
| Half sample mean | **17.75%** | **26.63%** | **0.51** |
| 50/50 shrunk to equal | **22.26%** | **17.38%** | **1.03** |

The weights move substantially across return assumptions; the "optimal" portfolio is largely a return-forecast artifact.

### Constrained solution

- Current weights source: drifted `buy_and_hold` export as-of 2026-12-18.
- Solver status at turnover <= 25%: **infeasible**, because Technology is 82.56% vs the 30% cap and required one-way turnover is at least 52.56%.
- Re-solved with turnover limit relaxed to **60%**: optimal.
- Turnover vs current drifted book: **54.63%**; vs initial target: **27.13%**.
- Technology weight: **27.94%** (under the 30% cap).
- Expected return: **20.00%** (binding floor).
- Volatility: **16.72%**.

| Ticker | Current drifted | Initial target | Constrained | Delta vs current |
|---|---:|---:|---:|---:|
| AAPL | 17.87% | 18.00% | 8.48% | -9.39% |
| MSFT | 9.73% | 18.00% | 8.09% | -1.65% |
| NVDA | 54.96% | 12.00% | 11.37% | -43.59% |
| JPM | 5.31% | 12.00% | 7.83% | +2.52% |
| XOM | 3.87% | 10.00% | 13.13% | +9.27% |
| JNJ | 2.88% | 10.00% | 22.00% | +19.12% |
| PG | 2.69% | 10.00% | 22.00% | +19.31% |
| HD | 2.69% | 10.00% | 7.10% | +4.41% |

### Rebalancing backtest (2019 onward, trailing 252-day window, initial turnover charged)

| Strategy | CAGR | Vol | Sharpe | Max DD | Total one-way turnover | Rebalances |
|---|---:|---:|---:|---:|---:|---:|
| Equal weight — monthly | 25.06% | 19.76% | 1.09 | -32.74% | 333.53% | 97 |
| Equal weight — 5pp band | **25.73%** | 19.84% | **1.11** | -32.59% | **187.91%** | **12** |
| Min variance — monthly | 12.70% | **15.98%** | 0.66 | **-30.84%** | 555.08% | 97 |
| Risk parity — monthly | 20.52% | 17.71% | 0.99 | -31.78% | 340.37% | 97 |
| Phase 1 `rebalanced_daily` reference | 26.83% | 20.84% | 1.12 | -32.16% | — | — |

---

## 5. How to read the output

- Min variance concentrates in the lowest-vol names (JNJ, PG) and away from NVDA. That is mathematically correct but may be economically undesirable if the low-vol names are not cheap.
- Risk parity and HRP are more diversified than min variance. HRP's cluster-based allocation gives more to JNJ/PG but does not collapse everything into them.
- Max Sharpe puts 40% in NVDA and 32% in JNJ under the full-sample mean. Under a different `mu` assumption the weights are completely different. This is the clearest evidence that mean-variance is a sensitivity tool, not a truth machine.
- The equal-weight 5pp band had the best CAGR/Sharpe and less than half the turnover (187.91% vs 333.53%) with only 12 rebalances. In this sample, trading less helped after costs. Min variance had the lowest volatility and best drawdown but materially lower return.
- The 25% turnover constraint against the drifted book is infeasible: Technology is already 82.56% and NVDA alone is 54.96%. The notebook reports the infeasibility and then solves a relaxed 60% turnover problem; the binding constraints make the result a policy choice as much as an optimum.
- Toy tests passed, so the optimizer implementations are at least internally consistent on a known case. The backtest now uses trailing 252-day estimation and charges the initial 100% one-way turnover, so its Sharpe/CAGR figures are more conservative than an uncosted warm-up.

---

## 6. Limitations and production notes

- Small, survivorship-biased universe; no taxes, market impact, borrow, or intraday execution.
- Ledoit-Wolf shrinks toward identity, not a factor/sector target.
- Risk parity is solved numerically and can be sensitive to covariance conditioning.
- Expected returns are sample means; Black-Litterman and resampled alternatives are built in this notebook's extensions section, along with the constrained frontier and CVaR LP.
- The backtest rebalances on daily closes and applies cost proportional to one-way turnover.
- Weight functions are re-estimated from trailing data, but the covariance window and rebalance schedule are research choices.
- The constrained problem's 20% return floor and 25% turnover limit are arbitrary policy inputs, not discovered optima; the 60% relaxation is reported only because the original problem is infeasible after drift.

## 7. Exercises

1. Add Black-Litterman or shrink `mu` toward market-implied returns and compare max-Sharpe weights.
2. Plot the constrained efficient frontier for target returns.
3. Add a sector-neutral risk-parity version and a turnover penalty inside the objective.
4. Save the chosen weights and model card under `research/models/` with a date/version.
5. Move the toy acceptance checks into `backend/tests/` before graduating to `optimizer.py`.

---

---

## 8. Extensions from the quant stack

The Phase 5 notebook now adds a constrained efficient frontier, OAS comparison, Black-Litterman and alternative portfolios, exact cardinality enumeration, turnover penalties, and cost/slippage sensitivity.

- **Covariance conditioning:** Ledoit-Wolf 20.5, OAS 21.4, sample 21.6, EWMA 119.2. OAS shrinkage is 0.002, so it is very close to sample here.
- **Constrained frontier:** feasible target returns run from 13.25% to 39.18% with the 40% weight cap, and annualised volatility from 15.09% to 31.00%. Effective N falls from about 3.9 to 2.8 at the top of the frontier.
- **Black–Litterman:** the posterior shrinks NVDA's sample mean from 59.63% to 20.36% and produces more balanced weights (AAPL/MSFT/NVDA around 12.9% each) using an equal-weight prior, not a market-cap prior. The summary table gives expected return/volatility of 22.58%/18.55% for BL, 30.74%/23.11% for resampled max-Sharpe, 18.10%/16.74% for HCP, 25.20%/19.71% for min correlation, 19.39%/16.57% for max diversification, 35.14%/26.28% for fractional Kelly, and 12.14%/15.39% for empirical CVaR 99%. Resampled max-Sharpe weights have an average cross-asset standard deviation of 11.97%.
- **Cardinality:** exact 4-of-8 minimum-variance enumeration picks MSFT, XOM, JNJ, and PG at 15.20% volatility.
- **Turnover penalty:** moving from zero to 0.5% penalty cuts one-way turnover from 75.8% to 64.1% vs current weights while volatility rises only from 15.09% to 15.24%; NVDA is driven below 1%.
- **Cost/slippage sensitivity:** equal-weight monthly rebalancing has 25.06% CAGR at 10 bps all-in cost vs 24.59% at 100 bps; the 5pp band has 25.73% vs 25.46%. Turnover is 333.5% vs 187.9%, with 97 vs 12 rebalances.

The frontier and alternative weights are in-sample diagnostics on a small universe; the cost grid is an assumption sensitivity, not an impact model or out-of-sample proof.

---

## 9. My quant stack connection

I track the full research stack in [`Quant-Research-Stack.ipynb`](../Quant-Research-Stack.ipynb). This phase is my **portfolio-construction foundation**: it turns return and covariance estimates into weights and tests how those weights survive constraints, costs, and rebalancing. It consumes covariance from [`02_analytics_lab.md`](02_analytics_lab.md), risk budgets from [`03_risk_lab.md`](03_risk_lab.md), quality inputs from [`04_fundamentals_lab.md`](04_fundamentals_lab.md), and advanced estimates from [`06_advanced_lab.md`](06_advanced_lab.md).

### Built in this phase

- Sample, EWMA, Ledoit-Wolf, and OAS covariance estimators with condition-number comparison.
- Equal weight, minimum variance, risk parity, HRP, and max Sharpe with expected-return sensitivity.
- A constrained cvxpy problem with max weight, Technology sector cap, turnover limit, and no-short constraints.
- A constrained target-return efficient frontier and plot with a 40% weight cap.
- Black-Litterman posterior with three explicit views and an equal-weight prior, resampled max-Sharpe (100 bootstrap draws), HCP, minimum-correlation, maximum-diversification, fractional-Kelly (mean-variance utility at γ = 4, not log-growth Kelly), and empirical Rockafellar-Uryasev CVaR 99% portfolios.
- Exact 4-of-8 cardinality-constrained minimum-variance enumeration.
- Turnover-penalized minimum-variance grid and all-in cost/slippage sensitivity grid for monthly vs 5pp drift-band rebalancing.
- Toy acceptance tests for the optimizers.

These cover **classical optimization**, **efficient frontier construction**, **Black-Litterman**, **robust/resampled optimization**, **alternative weighting schemes**, **CVaR optimization**, **cardinality constraints**, **turnover penalties**, and **cost sensitivity** in the master stack.

### Partial or planned from the stack map

- Bayesian MVO with the Phase 6 posterior and worst-case uncertainty sets are **planned**.
- The efficient frontier, BL inputs, and alternative weights are in-sample diagnostics; full walk-forward evaluation and model cards are **planned**.
- Cardinality is exact enumeration on 8 assets, not a mixed-integer solver for a larger universe; **partial**.
- Costs are a flat all-in bps grid with no ticker-level spread, market impact, or taxes; **partial**.
- Explicit leverage/margin, ESG, stochastic programming, and RL allocation policies are **planned**.

### My next experiments from the stack map

1. Add a walk-forward evaluation of the frontier, BL, resampled, HCP, CVaR, and turnover-penalized portfolios.
2. Implement a mixed-integer cardinality formulation and sector-neutral risk-parity variants for a larger universe.
3. Add ticker-level spread/impact assumptions and a worst-case uncertainty-set optimizer.
4. Pass the Phase 6 Bayesian posterior and regime covariance into the optimizer and compare out of sample.
