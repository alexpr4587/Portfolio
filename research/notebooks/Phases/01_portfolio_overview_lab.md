# Phase 1 notebook explained — Portfolio Overview

- **Notebook:** [`01_portfolio_overview_lab.ipynb`](01_portfolio_overview_lab.ipynb)
- **Phase / module:** Phase 1, Portfolio Overview
- **Core question:** *What do I own and how is it doing?*
- **Production target:** `backend/app/performance.py` (the live dashboard implements this against IBKR snapshots and the SQLite book)
- **Research data:** frozen yfinance snapshot under `research/data/snapshots/`; no network access during execution

---

## 1. The idea

Phase 1 is the tracking layer: positions, values, external cash flows, time-weighted return (TWR), money-weighted return (MWR/XIRR), benchmark comparison, benchmark-relative metrics, attribution, and drawdown. The notebook deliberately does **not** read the broker or `data/portfolio.db`. It builds canonical research books from the frozen snapshot so the accounting mechanics are visible and hand-checkable.

Two return concepts answer different questions:

- **TWR** removes the effect of deposit/withdrawal timing. It measures how well the invested capital performed and is the right series to compare with `SPY`.
- **MWR / XIRR** is dollar-weighted: it reflects when the investor actually put money in and took it out. It can differ materially from TWR when flows are large or badly timed.

The notebook also demonstrates a simple rule: a performance number is not trustworthy until it reconciles to the underlying NAV, flow series, contribution tables, benchmark attribution, and factor regression.

---

## 2. Inputs and assumptions

- Universe: `AAPL, MSFT, NVDA, JPM, XOM, JNJ, PG, HD`.
- Primary benchmark: `SPY`.
- Canonical books: `buy_and_hold` (flow-bearing reporting book), `rebalanced_daily`, and `rebalanced_monthly`, all built through the shared `book.py` simulator.
- Cash earns the dynamic risk-free rate from the frozen snapshot's `^IRX` curve, with `^TNX` fallback only where `^IRX` is missing.
- Deposits are invested at the next trading close in the canonical book; the notebook also builds an explicit alternative where deposits stay in interest-bearing cash.
- Return convention: yfinance `auto_adjust=True`, so adjusted close is a dividend-reinvested total-return proxy.
- All numerical inputs, snapshot dates, flow amounts, and weights in this run are generated into Tables 1–2 from the notebook results JSON.

This is an illustrative book, not the user's account. The production dashboard uses dated snapshots and explicit cash-flow rows rather than synthetic daily marks.

---

## 3. Step-by-step process

### 3.1 Frozen prices and canonical books

`phase_utils.load_prices()` loads the frozen research snapshot with no network calls. The notebook slices from the first trading day of 2019 and drops rows with missing prices so every holding has a valid mark on every day.

The canonical `buy_and_hold` book starts with `100,000` invested at target weights. It holds shares and a cash balance; each day the cash balance earns the dynamic risk-free rate, external deposits are added to cash, and with `invest_flows=True` deposits are invested at the next close according to target weights. Withdrawals reduce cash first and sell assets pro-rata if cash is insufficient.

The notebook also shows the deposit-policy option with `invest_flows=False`: deposits stay in interest-bearing cash rather than being invested. The canonical book is still exported; the cash-retained book is shown side by side for comparison.

Two additional canonical reference books start earlier with no external flows: `rebalanced_daily` resets target weights every close, and `rebalanced_monthly` resets at each month-end close. All three canonical books are exported to `research/data/book_*.parquet` for later phases.

### 3.2 Toy TWR check

The notebook reproduces the `PLAN.md` toy example and checks it with an assertion. For each interval:

```text
period_return = (NAV_t - flow_t) / NAV_{t-1} - 1
TWR           = product(1 + period_return) - 1
```

### 3.3 Real book TWR and MWR

The real book uses daily flow-adjusted returns:

```text
r_t = (NAV_t - F_t) / NAV_{t-1} - 1
TWR_index = product(1 + r_t)
```

MWR solves for the annualised rate that makes the present value of investor cash flows zero:

```text
NPV(rate) = sum(C_t / (1 + rate)^(years from first flow)) = 0
```

Investor cash flows use the opposite sign from the portfolio: contributions are negative, withdrawals and the final value are positive. The notebook solves with `scipy.optimize.brentq`.

### 3.4 Allocation, benchmark, and drawdown

The latest position table marks shares at the final price. The growth chart compares the flow-adjusted TWR index with a `SPY` total-return index. The summary table reports annualised return, annualised volatility, Sharpe using the dynamic daily risk-free series, and maximum drawdown for the book and `SPY`. The underwater chart shows drawdown through time.

### 3.5 Benchmark-relative metrics

Using monthly flow-adjusted book returns and monthly `SPY` returns, the notebook computes tracking error and information ratio (annualised by $\sqrt{12}$), beta, up/down capture ratios, and hit rate. Up/down capture compares average book return in months when `SPY` was up/down with average `SPY` return in those months; hit rate is the fraction of months in which the book beat `SPY`.

### 3.6 Canonical book comparison and start-date sensitivity

The notebook compares the canonical buy-and-hold book with the `rebalanced_daily` and `rebalanced_monthly` books over common and full histories. It also reruns cumulative TWR and dynamic-rf Sharpe for five start dates (first trading day of each year from 2019 through 2023), using returns strictly after each selected start-date close.

### 3.7 Reconciliation checks

The notebook asserts:

- target weights sum to one and latest share holdings are positive;
- NAV equals holdings plus cash on every date;
- daily asset plus cash contributions sum to the flow-adjusted daily return;
- the flow-adjusted TWR index uses the same external flows that enter the XIRR cash-flow list;
- the toy TWR matches the hand calculation;
- the deposit-policy alternative keeps the same flows and cash earns the dynamic risk-free rate;
- all canonical book exports load back from `research/data/`;
- Carino asset and sector contributions each sum to cumulative TWR within `1e-10`;
- monthly Brinson–Fachler allocation + selection + interaction equals monthly active return;
- the factor-proxy regression contributions plus alpha and residual equal portfolio excess return.

### 3.8 Return attribution: arithmetic daily sums vs Carino log-smoothing

The notebook decomposes the daily flow-adjusted return into asset and cash contributions. The arithmetic table is clearly separated and labelled **“sum of daily returns, does NOT equal cumulative return”**: daily contributions add up to the sum of daily returns, not to the compounded TWR.

To obtain additive multi-period contributions that sum to cumulative TWR, the notebook implements Carino log-smoothing. For each period $t$ with portfolio return $R_t$ and cumulative return $R$, define:

```text
k_t = ln(1 + R_t) / R_t          (limit 1 when R_t is 0)
K   = ln(1 + R) / R              (limit 1 when R is 0)
Carino contribution_i = sum_t c_{i,t} * k_t / K
```

This is applied at both asset and sector level, with assertions that each set of contributions sums to cumulative TWR within `1e-10`.

### 3.9 Brinson–Fachler benchmark-relative attribution

The benchmark is a documented **same-sector proxy** because the frozen snapshot has no sector ETF prices. It uses approximate `SPY` sector weights (`Technology`, `Financial Services`, `Healthcare`, `Consumer Cyclical`, `Consumer Defensive`, `Energy`) renormalised across the six sectors represented in the eight-name universe, with an equal-weight basket of same-sector sample names inside each sector. The other S&P sectors are omitted; this is not actual `SPY` holdings or sector ETF returns.

For each calendar month, portfolio sector weights are the average daily weights over the month (including cash). Portfolio sector return is the month's Carino-linked sector contribution divided by its average weight, which makes the monthly portfolio return tie to the actual flow-adjusted book even in months with external flows. Brinson–Fachler effects are:

```text
Allocation_s  = (w^p_s - w^b_s) * (R^b_s - R^b)
Selection_s   = w^b_s * (R^p_s - R^b_s)
Interaction_s = (w^p_s - w^b_s) * (R^p_s - R^b_s)
```

The notebook asserts that allocation + selection + interaction equals monthly active return for every month and that the summed effects equal the sum of monthly active returns.

### 3.10 Drawdown episodes and decomposition

The notebook identifies contiguous underwater drawdown episodes from the flow-adjusted TWR wealth index. For each episode it records peak, trough, recovery, depth, duration, and status. Episodes still underwater at the end of the sample are flagged **open** and use the last observation date for duration. It lists the five deepest episodes and decomposes the worst one by position and sector using daily simple contributions and log-loss shares.

### 3.11 Factor-return attribution with Phase 6 ETF proxies

This is a **proxy** regression, not official Fama–French attribution. Using the same investable ETF proxies as Phase 6 — market `SPY - rf`, size `IWM - SPY`, value `IWD - IWF`, quality `QUAL - SPY`, and conservative/low-vol `USMV - SPY` — the notebook fits:

```text
r^p_t - r^f_t = alpha + sum_k beta_k * F_{k,t} + residual_t
```

The table reports betas, t-statistics, annualised factor-mean contributions, annualised alpha, residual, regression $R^2$, and a reconciliation assertion. The regression is in-sample and descriptive; ETF proxies are not official factors and do not imply causality.

---

## 4. Output of this run

<!-- AUTO_NUMBERS_START -->

### Table 1 — Inputs and snapshot

| Item | Value |
| --- | --- |
| Frozen snapshot | 2026-12-19 |
| Price window | 2019-01-02 -> 2026-12-18 |
| Trading days | 2,003 |
| Latest risk-free rate (as-of) | 4.290% on 2026-12-18 |
| Initial capital | 100,000 |
| External flows | 2021-01-04: +10,000, 2023-01-03: +5,000, 2024-06-03: -8,000 |
| Canonical deposit policy | invest deposits at next close |

### Table 2 — Sample weights

| Ticker | Weight |
| --- | --- |
| AAPL | 18.00% |
| HD | 10.00% |
| JNJ | 10.00% |
| JPM | 12.00% |
| MSFT | 18.00% |
| NVDA | 12.00% |
| PG | 10.00% |
| XOM | 10.00% |

### Table 3 — Main performance (canonical buy-and-hold book vs SPY)

| Metric | Buy-and-hold book | SPY |
| --- | --- | --- |
| Final NAV | 939,657.95 | — |
| Net external flows | 7,000.00 | — |
| TWR | 790.67% | — |
| MWR / XIRR | 31.60% | — |
| Annualised return | 31.67% | 16.07% |
| Annualised volatility | 29.78% | 19.36% |
| Sharpe (dynamic rf) | 0.98 | 0.73 |
| Maximum drawdown | -35.54% | -33.72% |

### Table 4 — Deposit-policy option

`Invest deposits at next close` is the canonical `buy_and_hold` book; `Retain deposits in cash` is the same book with positive deposits kept in interest-bearing cash.

| Policy | Ending NAV | Annualised return | Volatility | Sharpe | Max drawdown | Max cash weight |
| --- | --- | --- | --- | --- | --- | --- |
| Invest deposits at next close | 939,658 | 31.67% | 29.78% | 0.98 | -35.54% | 4.45% |
| Retain deposits in cash | 911,004 | 31.16% | 29.58% | 0.97 | -35.62% | 5.89% |

### Table 5 — Latest allocation

| Ticker | Shares | Price | Market value | Weight |
| --- | --- | --- | --- | --- |
| NVDA | 3,657.26 | 141.22 | 516,478 | 54.96% |
| AAPL | 497.02 | 337.76 | 167,872 | 17.87% |
| MSFT | 202.29 | 452.15 | 91,467 | 9.73% |
| JPM | 163.85 | 304.23 | 49,850 | 5.31% |
| XOM | 235.49 | 154.31 | 36,339 | 3.87% |
| JNJ | 106.65 | 254.11 | 27,100 | 2.88% |
| HD | 76.09 | 332.20 | 25,278 | 2.69% |
| PG | 145.02 | 174.28 | 25,274 | 2.69% |

### Table 6 — Canonical book comparison

| Book / window | Annualised return | Annualised volatility | Sharpe (dynamic rf) | Maximum drawdown |
| --- | --- | --- | --- | --- |
| Buy & hold (2019+, flows) | 31.67% | 29.78% | 0.98 | -35.54% |
| Rebalanced daily (2019+) | 26.83% | 20.84% | 1.12 | -32.16% |
| Rebalanced daily (2005+ full history) | 20.83% | 20.73% | 0.93 | -48.36% |
| Rebalanced monthly (2005+ full history) | 20.53% | 20.61% | 0.92 | -49.54% |

### Table 7 — Benchmark-relative metrics (monthly vs SPY)

| Metric | Value |
| --- | --- |
| Tracking error (annualised) | 14.88% |
| Information ratio (annualised) | 0.97 |
| Beta | 1.24 |
| Up capture | 152.30% |
| Down capture | 113.35% |
| Hit rate | 62.50% |
| Monthly observations | 96 |

### Table 8 — Carino additive attribution to cumulative TWR

Carino asset sum: **790.67%**; cumulative TWR: **790.67%**; maximum reconciliation error: **1.42e-14**.

| Asset | Carino contribution |
| --- | --- |
| NVDA | 431.32% |
| AAPL | 149.99% |
| MSFT | 103.38% |
| JPM | 30.75% |
| HD | 25.97% |
| PG | 20.31% |
| XOM | 16.61% |
| JNJ | 12.34% |
| CASH | 0.00% |

| Sector | Carino contribution |
| --- | --- |
| Technology | 684.69% |
| Financial Services | 30.75% |
| Consumer Cyclical | 25.97% |
| Consumer Defensive | 20.31% |
| Energy | 16.61% |
| Healthcare | 12.34% |
| Cash | 0.00% |

### Table 9 — Arithmetic daily-sum attribution

**sum of daily returns, does NOT equal cumulative return** — daily-sum total **253.90%** vs cumulative TWR **790.67%**.

| Asset | Sum of daily returns (NOT cumulative) |
| --- | --- |
| NVDA | 140.78% |
| AAPL | 46.92% |
| MSFT | 32.83% |
| JPM | 9.77% |
| HD | 8.39% |
| PG | 6.23% |
| XOM | 5.14% |
| JNJ | 3.84% |
| CASH | 0.00% |

| Sector | Sum of daily returns (NOT cumulative) |
| --- | --- |
| Technology | 220.52% |
| Financial Services | 9.77% |
| Consumer Cyclical | 8.39% |
| Consumer Defensive | 6.23% |
| Energy | 5.14% |
| Healthcare | 3.84% |
| Cash | 0.00% |

### Table 10 — Brinson–Fachler benchmark proxy and summary

**Proxy documented in the notebook:** SPY sector weights proxy (33/14/11/10/6/3 for Technology/Financials/Healthcare/Consumer Cyclical/Consumer Defensive/Energy, renormalised) applied to equal-weight same-sector stock baskets; not actual SPY holdings or sector ETFs.

| Sector | Benchmark weight proxy |
| --- | --- |
| Consumer Cyclical | 12.99% |
| Consumer Defensive | 7.79% |
| Energy | 3.90% |
| Financial Services | 18.18% |
| Healthcare | 14.29% |
| Technology | 42.86% |

| Summary item | Value |
| --- | --- |
| Allocation total (sum of months) | 42.04% |
| Selection total (sum of months) | -5.72% |
| Interaction total (sum of months) | 9.11% |
| Sum of monthly active returns | 45.44% |
| Max monthly reconciliation error | 2.84e-10 |
| Portfolio cumulative return | 790.67% |
| Benchmark cumulative return | 540.76% |

### Table 11 — Monthly Brinson–Fachler attribution

| Month | Portfolio | Benchmark | Active | Allocation | Selection | Interaction | Reconciliation error |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2019-01 | 5.06% | 5.09% | -0.03% | 0.02% | -0.04% | -0.01% | 1.46e-16 |
| 2019-02 | 4.72% | 4.07% | 0.65% | 0.74% | -0.07% | -0.03% | -3.17e-16 |
| 2019-03 | 5.83% | 5.36% | 0.47% | 0.92% | -0.39% | -0.06% | 3.43e-16 |
| 2019-04 | 5.68% | 6.43% | -0.76% | -0.88% | 0.02% | 0.10% | 3.80e-16 |
| 2019-05 | -10.11% | -10.14% | 0.03% | -0.56% | 0.52% | 0.07% | 5.69e-16 |
| 2019-06 | 10.06% | 10.15% | -0.09% | 0.60% | -0.56% | -0.12% | -6.14e-17 |
| 2019-07 | 2.85% | 2.51% | 0.34% | 0.36% | -0.04% | 0.02% | 7.71e-16 |
| 2019-08 | -0.49% | -0.42% | -0.07% | -0.03% | -0.06% | 0.02% | 1.21e-16 |
| 2019-09 | 3.77% | 3.84% | -0.06% | -0.03% | -0.05% | 0.02% | 1.31e-16 |
| 2019-10 | 5.46% | 5.84% | -0.38% | 0.15% | -0.43% | -0.09% | 6.64e-17 |
| 2019-11 | 4.12% | 3.92% | 0.20% | 0.35% | -0.13% | -0.01% | 2.86e-16 |
| 2019-12 | 5.63% | 5.39% | 0.24% | 0.26% | -0.03% | 0.00% | -2.13e-17 |
| 2020-01 | 2.10% | 1.64% | 0.46% | 0.33% | 0.08% | 0.04% | 3.89e-16 |
| 2020-02 | -5.91% | -5.70% | -0.21% | 1.26% | -1.15% | -0.32% | 6.23e-16 |
| 2020-03 | -7.85% | -9.18% | 1.33% | 1.85% | -0.80% | 0.28% | -3.57e-16 |
| 2020-04 | 13.30% | 12.93% | 0.37% | 0.30% | 0.05% | 0.03% | 1.95e-16 |
| 2020-05 | 7.27% | 6.47% | 0.80% | 1.50% | -0.56% | -0.14% | 5.10e-16 |
| 2020-06 | 6.68% | 3.67% | 3.01% | 3.01% | 0.06% | -0.06% | 3.16e-16 |
| 2020-07 | 8.14% | 6.70% | 1.44% | 1.31% | 0.08% | 0.05% | -7.63e-17 |
| 2020-08 | 14.65% | 11.05% | 3.59% | 3.60% | 0.10% | -0.11% | 4.58e-16 |
| 2020-09 | -4.88% | -4.17% | -0.71% | -0.41% | -0.23% | -0.07% | -2.36e-16 |
| 2020-10 | -4.87% | -3.84% | -1.03% | -0.90% | -0.10% | -0.03% | 5.64e-16 |
| 2020-11 | 7.91% | 9.17% | -1.26% | -1.27% | -0.28% | 0.28% | 7.46e-16 |
| 2020-12 | 4.23% | 4.35% | -0.11% | -0.35% | 0.07% | 0.16% | 9.08e-16 |
| 2021-01 | 0.75% | 1.37% | -0.62% | -0.31% | -0.23% | -0.08% | -2.78e-17 |
| 2021-02 | 0.25% | 2.03% | -1.79% | -1.06% | -0.72% | -0.01% | 6.59e-16 |
| 2021-03 | 2.57% | 4.40% | -1.83% | -1.67% | -0.21% | 0.05% | -2.36e-16 |
| 2021-04 | 6.45% | 4.83% | 1.61% | 1.79% | -0.10% | -0.07% | 1.28e-16 |
| 2021-05 | 1.32% | 2.27% | -0.95% | -0.74% | -0.19% | -0.02% | -1.34e-16 |
| 2021-06 | 9.09% | 4.98% | 4.11% | 4.18% | -0.17% | 0.09% | -6.80e-16 |
| 2021-07 | 2.16% | 2.13% | 0.03% | 0.33% | -0.21% | -0.08% | -1.65e-16 |
| 2021-08 | 6.24% | 4.52% | 1.71% | 1.63% | 0.06% | 0.03% | -3.61e-16 |
| 2021-09 | -4.87% | -3.20% | -1.67% | -1.58% | -0.10% | 0.01% | 3.33e-16 |
| 2021-10 | 12.87% | 9.95% | 2.92% | 2.89% | 0.05% | -0.03% | -2.74e-16 |
| 2021-11 | 10.10% | 4.62% | 5.49% | 4.43% | 0.59% | 0.48% | 1.04e-16 |
| 2021-12 | 0.06% | 2.85% | -2.79% | -1.53% | -0.90% | -0.36% | 3.05e-16 |
| 2022-01 | -7.26% | -5.28% | -1.98% | -1.09% | -0.62% | -0.28% | 9.37e-17 |
| 2022-02 | -3.65% | -4.61% | 0.96% | 0.93% | -0.08% | 0.11% | -1.04e-17 |
| 2022-03 | 5.30% | 2.82% | 2.48% | 2.11% | 0.26% | 0.11% | 5.83e-16 |
| 2022-04 | -13.82% | -8.66% | -5.16% | -3.44% | -1.16% | -0.56% | -5.41e-16 |
| 2022-05 | -0.66% | 1.06% | -1.73% | -1.43% | -0.20% | -0.09% | 7.29e-16 |
| 2022-06 | -10.10% | -9.28% | -0.82% | -0.54% | -0.23% | -0.06% | 1.47e-16 |
| 2022-07 | 12.37% | 8.78% | 3.59% | 3.47% | 0.08% | 0.04% | 2.78e-17 |
| 2022-08 | -6.74% | -5.59% | -1.15% | -1.30% | 0.06% | 0.09% | 1.84e-16 |
| 2022-09 | -11.37% | -8.94% | -2.43% | -2.42% | 0.03% | -0.03% | -1.46e-16 |
| 2022-10 | 9.92% | 10.54% | -0.62% | -0.71% | 0.02% | 0.07% | 4.71e-16 |
| 2022-11 | 8.01% | 9.02% | -1.00% | 0.36% | -0.91% | -0.45% | 6.25e-17 |
| 2022-12 | -7.52% | -5.44% | -2.09% | -1.74% | -0.20% | -0.15% | 2.43e-16 |
| 2023-01 | 10.16% | 6.85% | 3.31% | 3.49% | -0.16% | -0.02% | -9.71e-17 |
| 2023-02 | 3.94% | 1.25% | 2.69% | 2.42% | 0.12% | 0.15% | 1.35e-16 |
| 2023-03 | 10.71% | 5.89% | 4.82% | 5.00% | -0.36% | 0.17% | -2.01e-16 |
| 2023-04 | 3.42% | 4.40% | -0.98% | -0.50% | -0.35% | -0.13% | 3.43e-16 |
| 2023-05 | 10.85% | 4.04% | 6.81% | 5.67% | 0.52% | 0.62% | 1.94e-16 |
| 2023-06 | 8.71% | 7.78% | 0.94% | 0.21% | 0.44% | 0.29% | -4.65e-16 |
| 2023-07 | 5.03% | 4.61% | 0.41% | -0.88% | 0.68% | 0.61% | 5.10e-16 |
| 2023-08 | 0.56% | -1.83% | 2.39% | 1.28% | 0.58% | 0.53% | -2.50e-16 |
| 2023-09 | -7.78% | -5.48% | -2.30% | -1.17% | -0.65% | -0.48% | 4.16e-16 |
| 2023-10 | -2.51% | -2.08% | -0.42% | 1.18% | -0.97% | -0.63% | -6.16e-16 |
| 2023-11 | 11.34% | 9.94% | 1.40% | 1.22% | 0.12% | 0.06% | -1.39e-17 |
| 2023-12 | 3.14% | 3.66% | -0.52% | -1.23% | 0.27% | 0.44% | 2.47e-16 |
| 2024-01 | 10.44% | 5.41% | 5.03% | 2.00% | 1.73% | 1.30% | 2.08e-16 |
| 2024-02 | 14.02% | 7.18% | 6.83% | 1.94% | 2.73% | 2.16% | -8.19e-16 |
| 2024-03 | 7.49% | 3.43% | 4.06% | 0.37% | 1.97% | 1.73% | -4.58e-16 |
| 2024-04 | -4.29% | -5.20% | 0.91% | 1.04% | -0.07% | -0.05% | 4.22e-16 |
| 2024-05 | 17.45% | 8.21% | 9.25% | 4.90% | 2.43% | 1.92% | 1.94e-16 |
| 2024-06 | 9.53% | 4.50% | 5.03% | 3.96% | 0.45% | 0.62% | -2.84e-10 |
| 2024-07 | -2.47% | 2.17% | -4.64% | -3.24% | -0.91% | -0.49% | -4.02e-16 |
| 2024-08 | 2.23% | 3.22% | -0.99% | -1.17% | -0.04% | 0.22% | -1.91e-17 |
| 2024-09 | 1.62% | 0.84% | 0.78% | 1.05% | -0.31% | 0.04% | 4.53e-16 |
| 2024-10 | 4.26% | 0.28% | 3.98% | -0.09% | 2.07% | 2.00% | 2.43e-16 |
| 2024-11 | 4.79% | 5.89% | -1.11% | -0.89% | -0.26% | 0.05% | -1.13e-16 |
| 2024-12 | -2.11% | -3.44% | 1.33% | 2.99% | -0.99% | -0.67% | 3.05e-16 |
| 2025-01 | -6.49% | 1.10% | -7.59% | -5.25% | -1.44% | -0.90% | 8.33e-17 |
| 2025-02 | 2.52% | 1.59% | 0.94% | -0.61% | 0.83% | 0.71% | -1.18e-16 |
| 2025-03 | -9.88% | -5.89% | -3.99% | -1.92% | -1.19% | -0.88% | -1.04e-16 |
| 2025-04 | -0.56% | -1.51% | 0.95% | 1.21% | -0.26% | -0.00% | -3.47e-16 |
| 2025-05 | 15.14% | 7.06% | 8.08% | 3.33% | 2.49% | 2.25% | 6.25e-16 |
| 2025-06 | 11.85% | 5.18% | 6.67% | 2.93% | 1.84% | 1.90% | 6.11e-16 |
| 2025-07 | 9.12% | 4.40% | 4.72% | 1.85% | 1.46% | 1.41% | -2.08e-17 |
| 2025-08 | 0.05% | 4.08% | -4.03% | -1.93% | -1.20% | -0.90% | -5.13e-16 |
| 2025-09 | 6.12% | 4.03% | 2.09% | 1.63% | 0.24% | 0.22% | 1.46e-16 |
| 2025-10 | 6.04% | 1.32% | 4.72% | 2.74% | 0.91% | 1.07% | -3.47e-17 |
| 2025-11 | -8.27% | -1.25% | -7.02% | -2.73% | -2.20% | -2.10% | 3.33e-16 |
| 2025-12 | 2.97% | 0.21% | 2.76% | 0.23% | 1.23% | 1.30% | 2.05e-16 |
| 2026-01 | 0.77% | 1.04% | -0.26% | -3.93% | 1.65% | 2.02% | 8.50e-17 |
| 2026-02 | -4.58% | 0.43% | -5.01% | -3.67% | -0.81% | -0.53% | 3.12e-16 |
| 2026-03 | -2.38% | -4.52% | 2.15% | 1.01% | 0.42% | 0.72% | -5.86e-16 |
| 2026-04 | 10.75% | 4.77% | 5.98% | 4.15% | 0.88% | 0.95% | 5.00e-16 |
| 2026-05 | 5.94% | 2.65% | 3.30% | 6.01% | -1.51% | -1.21% | -4.30e-16 |
| 2026-06 | -4.92% | 0.80% | -5.72% | -8.46% | 1.02% | 1.72% | 3.19e-16 |
| 2026-07 | 3.40% | 5.82% | -2.41% | 3.90% | -3.29% | -3.02% | -8.74e-16 |
| 2026-08 | 7.77% | 4.00% | 3.77% | 2.57% | 0.64% | 0.56% | 9.16e-16 |
| 2026-09 | 2.51% | -1.53% | 4.04% | 3.82% | -0.03% | 0.25% | -5.20e-16 |
| 2026-10 | -5.16% | 3.71% | -8.87% | -4.03% | -2.70% | -2.14% | -4.72e-16 |
| 2026-11 | -16.41% | -3.94% | -12.47% | -4.53% | -4.41% | -3.52% | 1.39e-17 |
| 2026-12 | -6.33% | -5.51% | -0.83% | -0.51% | -0.26% | -0.05% | -2.57e-16 |

### Table 12 — Top five drawdown episodes

| Peak | Trough | Recovery | Depth | Duration | Status |
| --- | --- | --- | --- | --- | --- |
| 2026-10-06 | 2026-12-15 | open | -35.54% | 73 days | open |
| 2021-12-27 | 2022-10-12 | 2023-05-25 | -34.44% | 514 days | recovered |
| 2020-02-19 | 2020-03-23 | 2020-06-05 | -31.51% | 107 days | recovered |
| 2025-01-06 | 2025-04-08 | 2025-06-25 | -28.70% | 170 days | recovered |
| 2024-07-10 | 2024-08-07 | 2024-10-14 | -18.95% | 96 days | recovered |

### Table 13 — Worst drawdown decomposition

Worst episode: **2026-10-06 -> 2026-12-15**, depth **-35.54%**, status **open**, total log decomposition **-35.54%**.

| Position | Simple contribution | Log contribution | Share of log loss |
| --- | --- | --- | --- |
| NVDA | -37.75% | -40.27% | 91.7% |
| MSFT | -2.19% | -2.26% | 5.1% |
| JPM | -0.73% | -0.77% | 1.7% |
| AAPL | -0.55% | -0.62% | 1.4% |
| XOM | -0.48% | -0.48% | 1.1% |
| JNJ | -0.04% | -0.04% | 0.1% |
| CASH | 0.00% | 0.00% | -0.0% |
| HD | 0.24% | 0.23% | -0.5% |
| PG | 0.28% | 0.29% | -0.7% |

| Sector | Simple contribution | Log contribution | Share of log loss |
| --- | --- | --- | --- |
| Technology | -40.49% | -43.14% | 98.2% |
| Financial Services | -0.73% | -0.77% | 1.7% |
| Energy | -0.48% | -0.48% | 1.1% |
| Healthcare | -0.04% | -0.04% | 0.1% |
| Cash | 0.00% | 0.00% | -0.0% |
| Consumer Cyclical | 0.24% | 0.23% | -0.5% |
| Consumer Defensive | 0.28% | 0.29% | -0.7% |

### Table 14 — Start-date sensitivity

| Start date | End date | Trading days | Cumulative TWR | Annualised return | Annualised volatility | Sharpe |
| --- | --- | --- | --- | --- | --- | --- |
| 2019-01-02 | 2026-12-18 | 2,002 | 790.67% | 31.69% | 29.79% | 0.98 |
| 2020-01-02 | 2026-12-18 | 1,750 | 486.13% | 29.00% | 31.27% | 0.88 |
| 2021-01-04 | 2026-12-18 | 1,497 | 315.15% | 27.08% | 29.60% | 0.85 |
| 2022-01-03 | 2026-12-18 | 1,245 | 158.55% | 21.20% | 31.19% | 0.65 |
| 2023-01-03 | 2026-12-18 | 994 | 260.39% | 38.41% | 30.76% | 1.07 |

### Table 15 — ETF-proxy factor-return attribution

**Proxy model:** daily excess return = alpha + sum(beta_k * ETF factor proxy_k) + residual. ETF proxies from Phase 6: MKT=SPY-rf, SMB=IWM-SPY, HML=IWD-IWF, RMW=QUAL-SPY, CMA=USMV-SPY; in-sample descriptive, not official Fama-French.

| Factor | Beta | t-stat | p-value | Annualised factor mean | Annualised contribution |
| --- | --- | --- | --- | --- | --- |
| MKT | 1.037 | 58.72 | 0.00e+00 | 14.08% | 14.61% |
| SMB | -0.151 | -6.16 | 8.77e-10 | -3.79% | 0.57% |
| HML | -0.523 | -20.29 | 2.14e-83 | -4.94% | 2.59% |
| RMW | 0.292 | 3.92 | 9.32e-05 | -0.60% | -0.18% |
| CMA | -0.498 | -10.78 | 2.22e-26 | -5.57% | 2.77% |

| Summary item | Value |
| --- | --- |
| Alpha (annualised) | 8.87% |
| Sum of factor contributions (annualised) | 20.36% |
| Residual (annualised) | -0.00% |
| Portfolio excess return (annualised) | 29.23% |
| Regression R² | 0.840 |
| Observations | 2,003 |
| Reconciliation error | 0.00e+00 |

<!-- AUTO_NUMBERS_END -->

---

## 5. How to read the output

- The ending NAV is much larger than the starting capital because the book held a concentrated, strongly performing growth/tech mix and because net deposits were added. Do not compare ending NAV with starting capital and call it return.
- TWR is the cumulative compounded return on invested capital; MWR/XIRR is the annualised dollar-and-timing return. They answer different questions.
- The latest weights show how price drift moved the book far from its target weights; that is exactly what a tracker must expose before someone mistakes the current portfolio for the intended portfolio.
- The deposit-policy table isolates the choice between investing deposits at the next close and leaving them in interest-bearing cash.
- Benchmark-relative metrics and Brinson–Fachler effects are descriptive vs the stated proxy; the benchmark proxy and ETF factor proxies are not official index or Fama–French data.
- The Carino table is the additive cumulative-TWR attribution. The arithmetic daily-sum table is shown separately and does **not** equal cumulative return.
- The top-five drawdown table includes open drawdowns; the worst-episode decomposition is an accounting decomposition, not a causal risk model.
- Start-date sensitivity shows how dependent the headline result is on the chosen start date.

---

## 6. Limitations and production notes

- The book is synthetic and uses frozen snapshot adjusted-close prices; production uses dated snapshots, explicit cash flows, and the book of record.
- The frozen snapshot is current-vintage and survivorship-biased; it is not point-in-time index membership.
- The Brinson–Fachler benchmark uses a static `SPY` sector-weight proxy renormalised over represented sectors and equal-weight same-sector stock baskets; it is not actual `SPY` holdings or sector ETF returns.
- Flow-robust monthly Brinson–Fachler portfolio sector returns use Carino-linked monthly contributions divided by average monthly sector weights; this is an attribution convention, not a single-period buy-and-hold holding return.
- The factor model uses investable ETF proxies from Phase 6 rather than official Fama–French factors; it is in-sample, descriptive, and not causal or a forecast.
- Adjusted close is a convenient total-return proxy, but production uses dated snapshots and explicit cash flows.
- The Sharpe ratio uses the historical daily yield-curve series from the frozen snapshot, with `^TNX` fallback where `^IRX` is missing; the latest as-of rate is a label, not a forecast.
- MWR is sensitive to flow timing and assumes the XIRR convention (actual/365.25).
- No taxes, fees, FX, or intraday execution effects are modeled.
- Drawdown decomposition is an accounting decomposition over the peak-to-trough window, not a causal risk model.

---

## 7. Exercises

1. Replace the synthetic book with the point-in-time book from `01_portfolio_data.ipynb` or the book of record and compare TWR/MWR and attribution.
2. Add actual sector ETF prices and compare the SPY-sector-weight proxy benchmark with the ETF benchmark.
3. Replace ETF proxies with official Fama–French factors and run rolling, out-of-sample factor attribution.
4. Add rolling start-date and rolling-window sensitivity beyond the five fixed start dates.
5. Add tax-aware and flow-timing sensitivity analysis to drawdown and attribution.

---

## 8. Extensions from the quant stack

The Phase 1 notebook now includes:

- canonical Phase 1 books with an explicit deposit-policy option and dynamic risk-free cash;
- benchmark-relative tracking error, information ratio, beta, up/down capture, and hit rate;
- arithmetic daily-sum attribution clearly separated from Carino log-smoothed additive attribution;
- monthly Brinson–Fachler allocation/selection/interaction against a documented same-sector `SPY`-weight proxy benchmark;
- top-five drawdown episodes including open drawdowns, plus worst-episode decomposition by position and sector;
- five-start-date sensitivity;
- ETF-proxy factor-return regression attribution;
- reconciliation asserts and structured results JSON used by `docs/build_numbers.py` to generate the tables above.

---

## 9. My quant stack connection

I track the full research stack — return and risk modeling, factor models, optimization, stress testing, machine learning, and infrastructure — in [`Quant-Research-Stack.ipynb`](../Quant-Research-Stack.ipynb). This phase is my **accounting, return-attribution, and drawdown foundation**: every later lab depends on getting TWR, MWR, external flows, attribution, and the drawdown path right.

### Built in this phase

- Canonical `book.py` buy-and-hold and rebalanced books with historical risk-free cash and an explicit deposit-investment option.
- TWR and MWR/XIRR with external flows.
- Allocation, `SPY` benchmark comparison, maximum drawdown, and the underwater path.
- Benchmark-relative metrics: tracking error, information ratio, beta, up/down capture, and hit rate.
- Arithmetic daily-return attribution clearly separated from Carino additive cumulative-TWR attribution by asset and sector.
- Monthly Brinson–Fachler allocation/selection/interaction against a documented same-sector proxy benchmark.
- Top-five drawdown episodes with recovery and open status, and worst-episode decomposition by position and sector.
- Five-start-date sensitivity table.
- In-sample ETF-proxy factor-return regression attribution.
- Reconciliation checks and structured results JSON; companion tables generated by `docs/build_numbers.py`.

### Open gaps

- The synthetic frozen-snapshot book is not the point-in-time book of record.
- The Brinson benchmark and factor model use proxies rather than official sector ETFs or Fama–French data.
- Taxes, fees, FX, and intraday execution are not modeled.

### My next experiments from the stack map

1. Replace the synthetic book with the book of record and compare TWR/MWR and attribution.
2. Add sector ETFs and official factor data for benchmark and factor comparison.
3. Extend drawdown analysis to regime-conditioned and rolling-window diagnostics.
4. Wire the exported canonical books and structured results into production performance endpoints.
