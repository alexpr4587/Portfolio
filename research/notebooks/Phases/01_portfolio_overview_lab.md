# Phase 1 notebook explained — Portfolio Overview

- **Notebook:** [`01_portfolio_overview_lab.ipynb`](01_portfolio_overview_lab.ipynb)
- **Phase / module:** Phase 1, Portfolio Overview
- **Core question:** *What do I own and how is it doing?*
- **Production target:** `backend/app/performance.py` (the live dashboard already implements this against IBKR snapshots and the SQLite book)
- **Research data:** yfinance adjusted close prices, cached by `phase_utils.py`

---

## 1. The idea

Phase 1 is the tracking layer: positions, values, external cash flows, time-weighted return (TWR), money-weighted return (MWR/XIRR), benchmark comparison, and drawdown. The notebook deliberately does **not** read the broker or `data/portfolio.db`. It builds a synthetic research book from yfinance so the accounting mechanics are visible and hand-checkable.

Two return concepts answer different questions:

- **TWR** removes the effect of deposit/withdrawal timing. It measures how well the invested capital performed and is the right series to compare with SPY.
- **MWR / XIRR** is dollar-weighted: it reflects when the investor actually put money in and took it out. It can differ materially from TWR when flows are large or badly timed.

The notebook also demonstrates a simple rule: a performance number is not trustworthy until it reconciles to the underlying NAV and flow series.

---

## 2. Inputs and assumptions

- Universe: `AAPL, MSFT, NVDA, JPM, XOM, JNJ, PG, HD`
- Benchmark: `SPY`
- Starting capital: `100,000` on the first trading day in 2019 (`2019-01-02`)
- Fixed sample weights: AAPL 18%, MSFT 18%, NVDA 12%, JPM 12%, XOM 10%, JNJ 10%, PG 10%, HD 10%
- External flows:
  - `+10,000` deposit on 2021-01-04
  - `+5,000` deposit on 2023-01-03
  - `-8,000` withdrawal on 2024-06-03
- Return convention: yfinance `auto_adjust=True`, so adjusted Close is a dividend-reinvested total-return proxy.
- Risk-free rate: pulled live from the yield curve via `phase_utils` (`^IRX` 13-week T-bill preferred, `^TNX` fallback); latest annual rate on 2026-12-17 was 4.28%, applied as a daily exact-compounded series to excess returns.

This is an illustrative book, not the user's account. The production dashboard uses dated snapshots and explicit cash-flow rows rather than synthetic daily marks.

---

## 3. Step-by-step process

### 3.1 Download and align prices

`load_prices()` downloads the shared research universe once and caches it in `research/data/phase_universe_prices.parquet`. The notebook slices from 2019 and drops rows with missing prices so every holding has a valid mark on every day.

### 3.2 Build shares and cash

At the start date:

```text
shares_i = initial_capital * weight_i / price_i
```

A cash balance absorbs external flows. Each day:

```text
holdings = sum(shares_i * price_i)
NAV      = holdings + cash
```

The final NAV is therefore not just the initial capital compounded: it includes the net `+7,000` of external flows.

### 3.3 Toy TWR check

The notebook reproduces the `PLAN.md` toy example:

- snapshots `100,000 → 102,000 → 101,000`
- a `5,000` deposit on 2026-11-15

For each interval:

```text
period_return = (NAV_t - flow_t) / NAV_{t-1} - 1
TWR           = product(1 + period_return) - 1
```

The result is `-3.9510%`, matching the expected approximately `-3.95%`. This is an assertion in the notebook, not just a printed number.

### 3.4 Real book TWR and MWR

The real book uses daily flow-adjusted returns:

```text
r_t = (NAV_t - F_t) / NAV_{t-1} - 1
TWR_index = product(1 + r_t)
```

MWR solves for the annualised rate that makes the present value of investor cash flows zero (XIRR returns an annual rate, while the TWR shown is cumulative):

```text
NPV(rate) = sum(C_t / (1 + rate)^(years from first flow)) = 0
```

Investor cash flows use the opposite sign from the portfolio: contributions are negative, withdrawals and the final value are positive. The notebook solves with `scipy.optimize.brentq`.

### 3.5 Allocation, benchmark, and drawdown

The latest position table marks shares at the final price. The growth chart compares the TWR index with a SPY total-return index. The summary table reports annualised return, annualised volatility, Sharpe using the dynamic daily risk-free series, and maximum drawdown for the book and SPY. The underwater chart shows drawdown through time.

### 3.6 Reconciliation checks

The final cell asserts:

- weights sum to one,
- shares are positive,
- NAV equals holdings plus cash on every date,
- the TWR index equals the reported TWR,
- the toy TWR matches the hand calculation,
- final NAV is positive.

If any of these fail, the later numbers should not be used.

---

## 4. Output of this run

| Metric | Research book | SPY |
|---|---:|---:|
| Final NAV | **885,626.54** | — |
| Net external flows | **7,000.00** | — |
| TWR | **739.57%** | — |
| MWR / XIRR | **30.63%** | — |
| Annualised return | **30.71%** | **15.81%** |
| Annualised volatility | **29.60%** | **19.35%** |
| Sharpe (dynamic rf = 4.28%) | **0.96** | **0.72** |
| Maximum drawdown | **-35.69%** | **-33.72%** |

Latest allocation (marked at 2026-12-17):

| Ticker | Weight |
|---|---:|
| NVDA | 55.72% |
| AAPL | 18.01% |
| MSFT | 9.62% |
| JPM | 5.13% |
| XOM | 3.47% |
| JNJ | 2.79% |
| HD | 2.64% |
| PG | 2.63% |

---

## 5. How to read the output

- The ending NAV is much larger than the starting capital because the book held a concentrated, strongly performing growth/tech mix and because 7,000 of net deposits were added. Do not compare ending NAV with starting NAV and call it return.
- TWR is shown as a cumulative `739.57%` (about `30.71%` annualised), while MWR/XIRR is an annualised `30.63%`. On a like-for-like annual basis they are close because the external flows were small relative to NAV. TWR measures the strategy; MWR measures the investor's actual dollar-and-timing experience.
- NVDA's weight grew from 12% to 55.72% purely through price appreciation. That is exactly the kind of drift a tracker must expose before someone mistakes the current portfolio for the intended portfolio.
- The book beat SPY on return and Sharpe in this sample, but it also had higher volatility and a slightly deeper drawdown. The comparison is descriptive, not proof of skill.

---

## 6. Limitations and production notes

- The book is synthetic and the weights are fixed at purchase; there is no rebalancing, taxes, fees, FX, or intraday execution.
- Adjusted close is a convenient total-return proxy, but production uses dated snapshots and explicit cash flows.
- The Sharpe ratio uses the live yield-curve rate (4.28% at the last observation), not a flat proxy.
- MWR is sensitive to flow timing and assumes the XIRR convention (actual/365.25).
- The yfinance universe is survivorship-biased: it contains companies that exist today.
- The live Phase 1 module remains the source of truth for the dashboard; this notebook is a learning and reconciliation aid.

## 7. Exercises

1. Replace the fixed weights with `research/data/positions_latest.parquet` from `01_portfolio_data.ipynb` and compare TWR with the dashboard.
2. Add a monthly contribution schedule and compare calendar-month chaining with daily chaining.
3. Compute drawdown duration and recovery dates, including open drawdowns.
4. Recompute MWR with a different flow-date convention and explain the sign of the change.
5. Export the synthetic snapshots and flows to `research/data/` and diff them against the Phase 1 book.

---

---

## 8. Extensions from the quant stack

The Phase 1 notebook now includes an arithmetic-versus-geometric attribution table and a peak-to-trough drawdown decomposition.

| Check | Result |
|---|---:|
| Arithmetic contribution sum | 247.54% |
| Geometric TWR | 739.57% |
| Reported TWR | 739.57% |
| NVDA geometric contribution | 220.87% |
| AAPL geometric contribution | 50.33% |
| MSFT geometric contribution | 32.01% |
| Technology geometric contribution | 536.74% |

The drawdown episode from 2026-10-06 to 2026-12-15 was -35.69%. NVDA drove -38.05% in simple contribution (-40.60% log contribution), or 92.0% of the episode's log loss. The notebook also asserts that daily contributions tie to the flow-adjusted return and geometric TWR, so the attribution is reconciled rather than illustrative.

---

## 9. My quant stack connection

I track the full research stack — return and risk modeling, factor models, optimization, stress testing, machine learning, and infrastructure — in [`Quant-Research-Stack.ipynb`](../Quant-Research-Stack.ipynb). This phase is my **accounting, return-attribution, and drawdown foundation**: every later lab depends on getting TWR, MWR, external flows, attribution, and the drawdown path right.

### Built in this phase

- TWR and MWR/XIRR with external flows.
- Allocation, SPY benchmark comparison, maximum drawdown, and the underwater path.
- Asset- and sector-level arithmetic, log, and geometric return attribution, reconciled to flow-adjusted returns and geometric TWR.
- Peak-to-trough drawdown decomposition by position and sector.
- Reconciliation checks that tie shares, cash, NAV, TWR, and the toy calculation together.

These cover **return decomposition**, **geometric attribution**, and **drawdown decomposition** in the master stack.

### Partial or planned from the stack map

- Factor-level return attribution is still **planned**: the current extension attributes by asset and sector, not by factor exposure.
- The Sharpe ratio uses the shared dynamic rate source (`phase_utils.risk_free_*`); keep it consistent with the master stack verification cells.
- Replacing the synthetic book with the point-in-time book from [`01_portfolio_data.ipynb`](../01_portfolio_data.ipynb) or IBKR positions is **planned**.
- The attribution ignores taxes, fees, and intraday execution.

### My next experiments from the stack map

1. Replace the synthetic book with the book of record and compare TWR/MWR and attribution.
2. Add factor return attribution using the Phase 6 factor proxies.
3. Export snapshots, flows, and attribution tables so Phases 2–6 use one consistent research book.
