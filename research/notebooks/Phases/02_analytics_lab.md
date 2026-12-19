# Phase 2 notebook explained — Portfolio Analytics

- **Notebook:** [`02_analytics_lab.ipynb`](02_analytics_lab.ipynb)
- **Phase / module:** Phase 2, Portfolio Analytics
- **Core question:** *What am I actually exposed to?*
- **Production target:** `backend/app/analytics.py`
- **Research data:** yfinance prices plus current `Ticker.info` metadata, cached by `phase_utils.py`

---

## 1. The idea

A portfolio is not described by its ticker list. Two books with the same number of names can have completely different risk because of sector concentration, market-cap concentration, factor tilts, overlapping ETFs, and correlated holdings. Phase 2 builds the exposure picture:

1. asset / instrument allocation,
2. sector allocation,
3. geographic exposure,
4. market-cap exposure,
5. factor exposure proxies,
6. correlation estimation and shrinkage,
7. ETF overlap,
8. concentration (HHI and top weights).

The notebook uses a fixed 8-stock research book and documents where a production system needs richer data (point-in-time metadata, ETF holdings, revenue geography).

---

## 2. Inputs and assumptions

- Universe: `AAPL, MSFT, NVDA, JPM, XOM, JNJ, PG, HD`
- Weights: AAPL 18%, MSFT 18%, NVDA 12%, JPM 12%, XOM 10%, JNJ 10%, PG 10%, HD 10%
- Price window: 2019-01-03 to 2026-12-17 (2,001 daily returns)
- Metadata: yfinance `info` snapshots for sector, industry, country, market cap, trailing P/E, price-to-book, ROE, operating margin, revenue growth, earnings growth
- Benchmark / ETF-overlap illustration: `SPY`, `QQQ`
- ETF overlap uses a **curated top-10 holdings fixture**, not live holdings.

Research-only caveats: metadata is current-vintage, not point-in-time; sector classifications can change; ETF overlap is illustrative; factor exposures are proxies rather than estimated betas.

---

## 3. Step-by-step process

### 3.1 Prices, returns, metadata, weights

The notebook loads adjusted prices, computes daily simple returns, aligns the metadata table, and asserts that the weights sum to one. The metadata table is displayed so every later exposure number can be traced to a ticker-level input.

### 3.2 Allocation and exposures

- **Asset class:** every holding is an equity, so equity is 100%. A production book would separate equity, futures notional, cash, and other instruments.
- **Sector:** weights are summed by yfinance sector.
- **Geography:** the `country` field is a domicile/listing proxy, not revenue geography.
- **Market cap:** each company is bucketed by current market cap:
  - mega `>= $200B`
  - large `$10B–$200B`
  - mid `$2B–$10B`
  - small `$300M–$2B`
  - micro `< $300M`

### 3.3 Factor proxies

For each stock the notebook builds simple, transparent inputs:

- value: earnings yield (`1/P/E`) and book-to-price (`1/P/B`),
- quality: ROE and operating margin,
- growth: revenue growth and earnings growth,
- momentum: 12-month return skipping the last month (`P_{-21}/P_{-252} - 1`),
- size: log market cap.

Each input is converted to a cross-sectional z-score (missing values filled with the cross-sectional median first). The portfolio factor exposure is the weighted average of the stock z-scores. These are **proxies** designed to be auditable, not Fama-French betas.

### 3.4 Correlation and Ledoit-Wolf shrinkage

The sample correlation matrix is compared with the correlation implied by a Ledoit-Wolf shrunk covariance matrix. Shrinkage pulls the sample covariance toward a scaled identity, reducing estimation noise. The notebook reports:

- shrinkage intensity,
- maximum absolute correlation difference,
- condition number of the sample and shrunk covariance matrices,
- side-by-side heatmaps.

### 3.5 ETF overlap

Because yfinance does not provide complete ETF holdings through `info`, the notebook uses curated top-10 weights for QQQ and SPY. Two metrics are shown:

```text
minimum shared overlap = sum_i min(w_ETF_A,i, w_ETF_B,i)
```

and the sample book's hidden overlap with the QQQ top-10 sleeve:

```text
sample weight in QQQ top-10 names
minimum overlap = sum_i min(w_sample,i, w_QQQ,i)
```

The first answers "how much do the ETFs share?"; the second answers "how much of my book is concentrated in names that already dominate this ETF?".

### 3.6 Concentration

For a weight vector:

```text
HHI = sum(w_i^2)
effective N = 1 / HHI
top-k = sum of the k largest weights
```

The notebook computes company and sector concentration, then runs the toy acceptance test `[0.5, 0.3, 0.2] → HHI = 0.38`, `top-1 = 0.5`, `effective N = 1/0.38`.

---

## 4. Output of this run

### Allocation

| Dimension | Result |
|---|---|
| Asset class | Equity 100% |
| Technology | **48%** |
| Financial Services | 12% |
| Consumer Defensive / Cyclical / Energy / Healthcare | 10% each |
| Country | United States 100% |
| Market-cap bucket | Mega (>= $200B) 100% |

### Factor exposure of the weighted book

| Factor proxy | Exposure |
|---|---:|
| Value | **-0.072** |
| Quality | **+0.109** |
| Growth | **+0.011** |
| Momentum | **-0.005** |
| Size | **-0.224** |

The negative size exposure means a mega-cap tilt. Value, growth, and momentum are close to neutral; quality is modestly positive.

### Correlation shrinkage

- Ledoit-Wolf shrinkage intensity: **0.0156**
- Max sample-vs-shrunk correlation difference: **0.0204**
- Condition number: **23.0 → 21.2**

With only eight names the shrinkage is small, as expected. It matters much more for large universes.

### ETF overlap

- QQQ top-10 sleeve: **54.00%** of ETF NAV
- SPY top-10 sleeve: **35.10%**
- Common names: AAPL, AMZN, AVGO, GOOGL, META, MSFT, NVDA
- Minimum shared top-10 overlap: **30.50%** of NAV
- Sample portfolio in QQQ top-10 names: **48.00%**
- Minimum overlap with QQQ top-10: **26.00%**

### Concentration

| Metric | Company | Sector |
|---|---:|---:|
| HHI | **0.13** | **0.28** |
| Effective N | **7.49** | **3.51** |
| Top 1 | 18% | **48%** |
| Top 3 | 48% | 70% |
| Top 5 | **70%** | 90% |
| Top 10 | 100% | 100% |

---

## 5. How to read the output

- The book looks diversified by ticker count (8 names, effective N ≈ 7.5 at company level) but is much less diversified by sector (effective N ≈ 3.5, with Technology at 48%).
- All eight holdings are US-domiciled mega-caps. That is a strong common factor, regardless of industry labels.
- The QQQ overlap is the hidden-concentration warning: 48% of the book sits in names that are already in QQQ's top-10 sleeve, and 26% is the minimum shared weight. A simple sector chart understates this because several "different sectors" can still be in the same ETF.
- The low size proxy (-0.224) and positive quality proxy (+0.109) are intuitive for this set of mega-cap compounders, but they are only cross-sectional ranks within this tiny universe.
- Shrinkage barely changes the correlation matrix here. That is not evidence that shrinkage is unnecessary; it is evidence that eight large-cap names over a long window are a relatively easy estimation problem.

---

## 6. Limitations and production notes

- yfinance metadata is current, not point-in-time; historical exposure analysis needs vintage-aware `instrument_meta`.
- `country` is domicile, not revenue geography.
- ETF overlap uses a curated top-10 fixture; production needs complete holdings from IBKR, DATABANK, or a vendor.
- Factor proxies are not factor-model loadings; Phase 6 estimates regression betas against ETF factor proxies.
- Sample weights are fixed and do not drift; the latest allocation in Phase 1 shows how much a real book drifts.
- Eight names give unstable correlation estimates; Ledoit-Wolf helps but cannot manufacture information.
- Sector classification for conglomerates is inherently lossy.

## 7. Exercises

1. Replace the curated ETF fixture with a holdings CSV you maintain and recompute look-through overlap.
2. Compare domicile exposure with revenue-geography data.
3. Estimate rolling 252-day factor betas against the Phase 6 ETF proxies.
4. Repeat the sector/cap/HHI analysis for a market-cap-weighted version of the same universe.
5. Add a drift calculation by marking the original shares to today's prices.

---

---

## 8. Extensions from the quant stack

The Phase 2 notebook now adds Oracle Approximating Shrinkage (OAS) and a factor-implied covariance matrix built from ETF-proxy Fama-French factors.

| Estimator | Condition number | Average absolute correlation | Shrinkage |
|---|---:|---:|---:|
| Factor-implied | 18.9 | 0.359 | — |
| Ledoit-Wolf | 21.2 | 0.346 | 0.016 |
| OAS | 22.6 | 0.351 | 0.003 |
| Sample | 23.0 | 0.353 | — |

The factor model has per-name R² from 0.43 (JNJ) to 0.68 (NVDA/JPM); annualised volatility estimates are almost unchanged for most names (NVDA sample 52.07% vs OAS 52.00% vs factor-implied 52.07%). The useful result is conditioning and interpretability, not a dramatic vol revision: factor-implied covariance is the best-conditioned matrix here because it imposes a low-dimensional factor structure, while OAS shrinkage is very light on eight large-cap names over a long sample.

---

## 9. My quant stack connection

I track the full research stack in [`Quant-Research-Stack.ipynb`](../Quant-Research-Stack.ipynb). This phase is my **exposure and covariance foundation**: it tells me what the book actually owns and how noisy its risk inputs are before I optimize or model risk. It feeds factor risk attribution in Phase 3 and covariance inputs in Phase 5.

### Built in this phase

- Asset, sector, geography, and market-cap exposures.
- Cross-sectional factor proxies for value, quality, growth, momentum, and size.
- Sample, Ledoit-Wolf, OAS, and factor-implied covariance estimates with condition-number and volatility comparisons.
- ETF look-through overlap and concentration metrics (HHI, effective N, top weights).

These cover **exposure analysis**, **shrinkage covariance**, and **factor-implied covariance** in the master stack.

### Partial or planned from the stack map

- Factor exposures are static full-sample regressions/proxies rather than rolling factor betas; **partial** vs the master stack.
- Metadata is current-vintage, not point-in-time; **partial** for the data foundation.
- ETF overlap uses a curated top-10 fixture, not complete holdings; **partial**.
- Regime-conditioned covariance is built in Phase 6, but linking it back into Phase 2 exposures is **planned**.
- Eight names make shrinkage intensities and factor loadings fragile; this is a small-universe diagnostic.

### My next experiments from the stack map

1. Replace the curated ETF fixture with a maintained holdings file and add point-in-time metadata.
2. Estimate rolling 252-day factor betas and factor-implied covariance and test stability across windows.
3. Compare Ledoit-Wolf, OAS, and factor-implied covariance on Phase 5 weight stability and out-of-sample risk.
4. Add a factor risk attribution table that links these exposures to portfolio risk.
