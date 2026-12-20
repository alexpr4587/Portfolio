# Phase 2 notebook explained — Portfolio Analytics

- **Notebook:** [`02_analytics_lab.ipynb`](02_analytics_lab.ipynb)
- **Phase / module:** Phase 2, Portfolio Analytics
- **Core question:** *What am I actually exposed to?*
- **Production target:** `backend/app/analytics.py`
- **Research data:** frozen yfinance snapshot `research/data/snapshots/2026-12-19/` (prices and metadata), loaded by `phase_utils.py` with no network calls

> Numeric tables in §4 are regenerated from `research/results/phase2_analytics_metrics.json` with `python docs/build_numbers_phase2.py`; `--check` verifies the companion is not stale.

---

## 1. The idea

A portfolio is not described by its ticker list. Two books with the same number of names can have completely different risk because of sector concentration, market-cap concentration, factor tilts, overlapping ETFs, and correlated holdings. Phase 2 builds the exposure and risk-input picture:

1. asset / instrument allocation,
2. sector, industry, and geographic exposure,
3. market-cap exposure,
4. factor exposure proxies against two reference sets,
5. correlation estimation, shrinkage, and factor-implied covariance,
6. walk-forward out-of-sample covariance tests,
7. rolling factor betas for the time-varying book,
8. ETF overlap and concentration (HHI and top weights).

The notebook uses a fixed eight-stock research book and documents where a production system needs richer data (point-in-time metadata, complete dated ETF holdings, revenue geography).

---

## 2. Inputs and assumptions

- Universe: `AAPL, MSFT, NVDA, JPM, XOM, JNJ, PG, HD`
- Weights: latest drifted canonical `buy_and_hold` export, renormalised over the eight tickers. These are the *hand-set initial weights after price drift*, not the initial target mix.
- Price window: 2019-01-03 to 2026-12-18.
- Metadata: frozen snapshot `info` for sector, industry, country, market cap, trailing P/E, price-to-book, ROE, operating margin, revenue growth, and earnings growth; metadata is current-vintage rather than point-in-time.
- Broad factor benchmark: static 50-name large-cap config `research/config/benchmark_factor_universe.csv` with provenance metadata; used only as a cross-sectional reference for factor scores.
- Factor factor-return proxies and factor-implied covariance: `SPY, IWM, IWD, IWF, QUAL, USMV`.
- ETF overlap: dated top-10 files `research/data/etf_holdings/QQQ_2026-12-19.csv` and `SPY_2026-12-19.csv`, with `TEMPLATE.csv` documenting the required schema. If a holdings file is missing, the loader raises a clear error and any illustrative fallback is printed with a large `ILLUSTRATIVE` warning.
- Revenue geography: **not available in the frozen snapshot**; the notebook prints a clearly labelled not-available cell and does not fabricate a substitute.

---

## 3. Step-by-step process

### 3.1 Prices, returns, metadata, weights

The notebook loads adjusted prices from the frozen snapshot, computes daily simple returns, aligns the metadata table, and asserts that the weights sum to one. The metadata table is displayed so every later exposure number can be traced to a ticker-level input. The latest drifted `buy_and_hold` weights come from the Phase 1 export and are used throughout.

### 3.2 Allocation, industry, geography, and market cap

- **Asset class:** every holding is an equity, so equity is 100%.
- **Sector:** weights are summed by yfinance sector.
- **Industry:** weights are summed by snapshot `metadata["industry"]` when the field exists.
- **Country / domicile:** the `country` field is a domicile proxy, not revenue geography.
- **Revenue geography:** the snapshot has no revenue-by-country field, so the notebook explicitly prints `COUNTRY-OF-REVENUE EXPOSURE — NOT AVAILABLE IN SNAPSHOT`.
- **Market cap:** each company is bucketed by current market cap: mega `>= $200B`, large `$10B–$200B`, mid `$2B–$10B`, small `$300M–$2B`, micro `< $300M`.

### 3.3 Factor proxies with actual winsorisation

For each stock the notebook builds transparent raw inputs:

- value: earnings yield (`1/P/E`) and book-to-price (`1/P/B`),
- quality: ROE and operating margin,
- growth: revenue growth and earnings growth,
- momentum: 12-month return skipping the last month (`P_{-21}/P_{-252} - 1`),
- size: log market cap.

The cross-sectional scoring does what it claims: each input is winsorised at the 5th and 95th percentiles (`clip(lower=q05, upper=q95)`) before standardisation, missing values are filled with the reference median, and the clipped/missing counts are audited. The notebook reports two versions of the weighted book exposure:

1. **Within-universe z-score:** relative only to the eight held names.
2. **Vs broad-market z-score:** relative to the documented 50-name large-cap benchmark config.

The distinction matters because eight names can rank a portfolio as “high quality” or “negative size” without saying much about the wider market. The broad-market reference is still a current-vintage static large-cap config, not a point-in-time full-market benchmark. Negative size means a larger-cap tilt relative to the stated reference.

### 3.4 Covariance estimators, conditioning, and factor-implied covariance

The notebook estimates and compares four covariance matrices:

- sample covariance,
- Ledoit-Wolf shrunk covariance,
- Oracle Approximating Shrinkage (OAS),
- factor-implied covariance from ETF factor regressions.

It reports shrinkage intensity, maximum absolute correlation difference, condition numbers, average absolute correlations, per-name volatility changes, and factor-model $R^2$. Factor-implied covariance imposes a low-dimensional factor structure; it is not automatically better out of sample, which is why the next step tests it.

### 3.5 Walk-forward out-of-sample covariance test

For each test year $Y$ from 2021 through the latest available year, the notebook:

1. fits Sample, Ledoit-Wolf, OAS, and factor-implied covariance using data strictly before year $Y$;
2. solves long-only minimum-variance weights (weights sum to one, no shorting) from each estimate;
3. applies those weights to year-$Y$ returns and reports realised annualised volatility;
4. computes Frobenius error against the realised year-$Y$ covariance matrix.

No test-year observation enters any estimate or weight. The final year (2026) is partial through 2026-12-18 and is labelled accordingly. Tables and a plot make clear whether better in-sample conditioning survives out of sample.

### 3.6 Rolling 252-day factor betas for the book

The notebook forms the time-varying book return from Phase 1 `buy_and_hold` weights, then rolls a 252-day OLS regression of the book excess return on the ETF factor proxies (`MKT, SMB, HML, RMW, CMA`). It reports latest, mean, minimum, and maximum rolling betas and plots the trajectories. These are rolling in-sample regressions against ETF proxies, not official Fama-French loadings.

### 3.7 ETF holdings, missing-file fallback, and hidden overlap

The loader reads `research/data/etf_holdings/<ETF>_<date>.csv` with columns `ticker,weight,as_of,source`. A missing or malformed file fails loudly with a clear path/schema message. The notebook can only continue with a fallback fixture if a large `ILLUSTRATIVE FIXTURE FALLBACK` warning is printed; the executed run uses the dated files and reports `fallback_used = none`.

The overlap analysis reports:

```text
minimum shared overlap = sum_i min(w_ETF_A,i, w_ETF_B,i)
```

and the sample book's hidden overlap with the QQQ top-10 sleeve. Because the raw QQQ overlap equals the Technology sector weight (`AAPL + MSFT + NVDA`), the notebook reports both the raw overlap and the **incremental overlap excluding the Technology-sector component**. That prevents the ETF overlap chart from merely double-counting the sector concentration chart.

### 3.8 Concentration

For a weight vector:

```text
HHI = sum(w_i^2)
effective N = 1 / HHI
top-k = sum of the k largest weights
```

The notebook computes company, sector, and industry concentration, then runs the toy acceptance test `[0.5, 0.3, 0.2] → HHI = 0.38`, `top-1 = 0.5`, `effective N = 1/0.38`.

---

## 4. Output of this run

<!-- AUTO_NUMBERS_START -->

### Table 1 — Snapshot, book weights, and exposures

Frozen snapshot: **2026-12-19**; universe: AAPL, MSFT, NVDA, JPM, XOM, JNJ, PG, HD. Weights are the latest drifted canonical `buy_and_hold` export, renormalised over the eight tickers.

| Ticker | Weight |
| --- | --- |
| AAPL | 17.87% |
| MSFT | 9.73% |
| NVDA | 54.96% |
| JPM | 5.31% |
| XOM | 3.87% |
| JNJ | 2.88% |
| PG | 2.69% |
| HD | 2.69% |

| Dimension | Latest book |
| --- | --- |
| Asset class | Equity 100.00% |
| Sector | Technology 82.56%, Financial Services 5.31%, Energy 3.87%, Healthcare 2.88%, Consumer Cyclical 2.69%, Consumer Defensive 2.69% |
| Country / domicile | United States 100.00% |
| Market-cap bucket | Mega (>= $200B) 100.00% |
| Industry | Semiconductors 54.96%, Consumer Electronics 17.87%, Software - Infrastructure 9.73%, Banks - Diversified 5.31%, Oil & Gas Integrated 3.87%, Drug Manufacturers - General 2.88%, Home Improvement Retail 2.69%, Household & Personal Products 2.69% |
| Revenue geography | NOT AVAILABLE IN SNAPSHOT |

### Table 2 — Weighted factor exposure proxies

Broad benchmark cross-section: **50 names** from `research/config/benchmark_factor_universe.csv`, as-of 2026-12-19; source: yfinance Ticker.info retrieval 2026-12-20 (current-vintage). Every input is cross-sectionally winsorised at the 5th/95th percentiles before z-scoring; missing inputs are filled with the reference cross-sectional median.

| Factor proxy | Within-universe z | Vs broad-market z | Interpretation |
| --- | --- | --- | --- |
| Value | -0.015 | -0.151 | Higher = cheaper (higher earnings yield / book-to-price) |
| Quality | +0.911 | +1.583 | Higher = more profitable (ROE / operating margin) |
| Growth | +0.986 | +1.094 | Higher = faster revenue / earnings growth |
| Momentum | -0.691 | -0.330 | Higher = stronger 12-1 momentum |
| Size | -0.890 | -1.717 | Negative = larger-cap tilt relative to reference |

### Table 3 — Winsorisation audit

Lower clip = 5% percentile and upper clip = 95% percentile of the 50-name broad benchmark cross-section. `n_clipped_target` counts the eight book names clipped by those bounds before scoring.

| Input | Clip low | Clip high | Missing in reference | Clipped in reference | Clipped in target |
| --- | --- | --- | --- | --- | --- |
| earnings_yield | +0.0142 | +0.0906 | 1 | 6 | 0 |
| book_to_price | +0.0168 | +0.6717 | 0 | 6 | 0 |
| roe | +0.0473 | +1.1156 | 3 | 6 | 2 |
| operating_margin | +0.0389 | +0.6338 | 0 | 6 | 1 |
| revenue_growth | -0.0144 | +0.7330 | 0 | 6 | 1 |
| earnings_growth | -0.5460 | +2.2574 | 2 | 6 | 1 |
| momentum_12_1 | -0.3773 | +0.6026 | 0 | 6 | 0 |
| log_market_cap | +25.3009 | +28.8474 | 0 | 6 | 2 |

### Table 4 — Covariance conditioning

Ledoit-Wolf shrinkage intensity: **0.0156**; max absolute sample-vs-shrunk correlation difference: **0.0203**.

| Estimator | Condition number | Average abs correlation | Shrinkage |
| --- | --- | --- | --- |
| Factor-implied | 18.9 | 0.359 | — |
| Ledoit-Wolf | 21.2 | 0.346 | 0.0156 |
| OAS | 22.6 | 0.352 | 0.0035 |
| Sample | 23.0 | 0.353 | — |

### Table 5 — Per-name volatility and factor-model fit

| Ticker | Sample vol | OAS vol | Factor-implied vol | Factor R² |
| --- | --- | --- | --- | --- |
| AAPL | 30.48% | 30.47% | 30.48% | 0.589 |
| MSFT | 29.36% | 29.36% | 29.36% | 0.667 |
| NVDA | 52.07% | 52.00% | 52.07% | 0.684 |
| JPM | 29.14% | 29.14% | 29.14% | 0.684 |
| XOM | 30.82% | 30.81% | 30.82% | 0.441 |
| JNJ | 19.56% | 19.61% | 19.56% | 0.426 |
| PG | 20.15% | 20.20% | 20.15% | 0.483 |
| HD | 26.86% | 26.87% | 26.86% | 0.512 |

### Table 6 — Walk-forward out-of-sample covariance test

Estimates use only observations strictly before each test year; long-only minimum-variance weights are fit on the training window and realised in the test year. Volatility is annualised.

**Realised annualised volatility in test year**

| Year | Train / test obs | Sample | Ledoit-Wolf | OAS | Factor-implied |
| --- | --- | --- | --- | --- | --- |
| 2021 | 504 / 252 | 12.03% | 11.86% | 11.99% | 12.44% |
| 2022 | 756 / 251 | 16.39% | 16.46% | 16.40% | 16.66% |
| 2023 | 1007 / 250 | 12.14% | 12.02% | 12.11% | 12.31% |
| 2024 | 1257 / 252 | 10.65% | 10.50% | 10.61% | 10.81% |
| 2025 | 1509 / 250 | 14.08% | 13.99% | 14.09% | 14.45% |
| 2026 (partial) | 1759 / 243 | 14.37% | 14.27% | 14.35% | 14.76% |

**Frobenius error vs realised test-year covariance**

| Year | Train / test obs | Sample | Ledoit-Wolf | OAS | Factor-implied |
| --- | --- | --- | --- | --- | --- |
| 2021 | 504 / 252 | 1.98e-03 | 1.87e-03 | 1.96e-03 | 2.01e-03 |
| 2022 | 756 / 251 | 1.05e-03 | 1.08e-03 | 1.06e-03 | 1.07e-03 |
| 2023 | 1007 / 250 | 1.42e-03 | 1.38e-03 | 1.41e-03 | 1.45e-03 |
| 2024 | 1257 / 252 | 1.33e-03 | 1.31e-03 | 1.33e-03 | 1.37e-03 |
| 2025 | 1509 / 250 | 7.34e-04 | 7.17e-04 | 7.30e-04 | 7.71e-04 |
| 2026 (partial) | 1759 / 243 | 1.05e-03 | 1.03e-03 | 1.04e-03 | 1.09e-03 |

### Table 7 — Rolling 252-day factor betas for the book

| Factor | Latest | Rolling mean | Rolling min | Rolling max |
| --- | --- | --- | --- | --- |
| MKT | 1.175 | 0.985 | 0.701 | 1.175 |
| SMB | -0.171 | -0.125 | -0.348 | 0.040 |
| HML | -0.611 | -0.515 | -1.144 | -0.145 |
| RMW | 0.250 | 0.480 | -0.455 | 2.670 |
| CMA | -0.026 | -0.616 | -1.697 | -0.019 |

### Table 8 — ETF holdings overlap

| Metric | Value |
| --- | --- |
| Holdings as-of | 2026-12-19 |
| Fallback files used | none |
| QQQ top-10 share of ETF NAV | 45.78% |
| SPY top-10 share of ETF NAV | 36.85% |
| Common top-10 names | AAPL, AMZN, GOOGL, META, MSFT, NVDA, TSLA |
| Minimum shared QQQ/SPY top-10 weight | 30.47% |
| Raw sample weight in QQQ top-10 names | 82.56% |
| Technology sector weight | 82.56% |
| Part explained by Technology sector | 82.56% |
| Incremental overlap EXCLUDING Technology | 0.00% |

### Table 9 — Concentration

| Dimension | HHI | Effective N | Top 1 | Top 3 | Top 5 | Top 10 |
| --- | --- | --- | --- | --- | --- | --- |
| Company | 0.350 | 2.86 | 54.96% | 82.56% | 91.74% | 100.00% |
| Sector | 0.688 | 1.45 | 82.56% | 91.74% | 97.31% | 100.00% |
| Industry | 0.350 | 2.86 | 54.96% | 82.56% | 91.74% | 100.00% |

<!-- AUTO_NUMBERS_END -->

---

## 5. How to read the output

- **Concentration is the first-order risk.** The latest drifted book has a very high company-level HHI and top-5 weight; sector concentration is even higher because the Technology sleeve combines NVDA, AAPL, and MSFT. The industry table shows that the Technology exposure is concentrated in semiconductors plus consumer electronics and software infrastructure, not evenly spread across technology.
- **Factor labels need their reference.** Within-universe z-scores mostly compare NVDA/AAPL/MSFT with each other. The broad-market 50-name benchmark gives a more meaningful quality, growth, value, momentum, and size reading; the two columns can differ substantially. Negative size is a larger-cap tilt relative to the stated reference.
- **Winsorisation is real and audited.** The bounds, clipped counts in the reference and target cross-sections, and missing counts are shown, so the scoring pipeline can be checked rather than trusted as a label.
- **In-sample conditioning is not out-of-sample accuracy.** Factor-implied covariance has the lowest condition number in-sample, but the walk-forward test shows Ledoit-Wolf and OAS are generally the more accurate covariance inputs out of sample. Ledoit-Wolf has the lowest realised volatility and Frobenius error in 2021 and 2023–2026; in 2022 sample covariance is marginally best on both (Ledoit-Wolf has the largest Frobenius error that year). Factor-implied has the highest realised volatility every year and the highest Frobenius error in every year except 2022. The factor model's low-dimensional structure improves conditioning here without reliably improving realised risk forecasts.
- **The rolling beta plot is a stability check.** Betas move materially over 252-day windows; the latest values are not permanent characteristics of the book. Use the plot alongside the latest and range table.
- **ETF overlap is top-10, not full look-through.** The QQQ/SPY files are dated top-10 excerpts. The incremental overlap excluding Technology is the relevant diagnostic: if raw overlap is entirely the Technology sector weight, the ETF chart adds no independent concentration information beyond the sector chart.
- **Revenue geography is explicitly absent.** Domicile country is 100% United States, but that is not revenue exposure. The not-available cell is intentional and should remain until a real feed exists.

---

## 6. Limitations and production notes

- yfinance metadata and the 50-name benchmark config are current-vintage, not point-in-time; historical exposure analysis needs vintage-aware `instrument_meta`.
- The broad benchmark config is a static 50-name large-cap list, not a full-market, small-cap, or international cross-section.
- ETF holdings are top-10 excerpts from yfinance `funds_data.top_holdings` (current, undated retrieval), not complete holdings; production needs a maintained full holdings source.
- The fallback fixture path is for resilience only and must stay loudly labelled `ILLUSTRATIVE`; it is not a substitute for dated holdings.
- Revenue-by-country data is not in the frozen snapshot, so the country-of-revenue exposure is not computed and must not be approximated with domicile country.
- Factor proxies are winsorised cross-sectional inputs, not estimated factor loadings; rolling betas use ETF-proxy regressions.
- Eight names give unstable covariance and minimum-variance weights; OOS results are a diagnostic, not a production risk model.
- Exposure weights are the latest drifted buy_and_hold export; sector/industry/cap labels can change over time, and the initial hand-set weights are not the current book.
- Long-only minimum-variance portfolios can sit on boundary weights (some zero weights, high maximum weights), so small covariance changes can move portfolio weights substantially.

---

## 7. Exercises

1. Replace the static 50-name benchmark config with a point-in-time broad-market fundamentals dataset and repeat both factor-score references.
2. Replace the dated top-10 ETF excerpts with complete dated holdings and compute full look-through overlap, repeat the incremental-overlap calculation, and test fallback handling with a deliberately missing file.
3. Add revenue-by-country exposure once a reliable feed exists; keep the explicit not-available cell until then.
4. Repeat the walk-forward covariance test across regimes and with additional long-only constraints, turnover limits, and weight caps.
5. Link the rolling factor betas and covariance diagnostics to Phase 3 risk attribution and Phase 5 portfolio construction, and compare weight stability across estimators.

---

## 8. Extensions from the quant stack

Oracle Approximating Shrinkage (OAS), factor-implied covariance, walk-forward OOS covariance tests, rolling 252-day factor betas, industry exposure, and dated ETF holdings files are now built in the notebook. The remaining gaps are data and production-engineering gaps rather than notebook placeholders:

- point-in-time metadata and a point-in-time broad-market benchmark;
- complete ETF holdings rather than top-10 excerpts;
- revenue-geography data;
- linking these diagnostics into Phase 3 attribution and Phase 5 construction constraints.

---

## 9. My quant stack connection

I track the full research stack in [`Quant-Research-Stack.ipynb`](../Quant-Research-Stack.ipynb). This phase is my **exposure and covariance foundation**: it tells me what the book actually owns and how noisy its risk inputs are before I optimize or model risk. It feeds factor risk attribution in Phase 3 and covariance inputs in Phase 5.

### Built in this phase

- Asset, sector, industry, domicile-country, and market-cap exposures on the latest drifted canonical book.
- Cross-sectional factor proxies with real 5th/95th percentile winsorisation, missing-value handling, and both within-universe and 50-name broad-market reference scores.
- Sample, Ledoit-Wolf, OAS, and factor-implied covariance estimates with conditioning, correlation, volatility, and factor-fit comparisons.
- Walk-forward out-of-sample covariance comparison using long-only minimum-variance portfolios and Frobenius error.
- Rolling 252-day factor betas for the time-varying book.
- Dated ETF holdings loading with clear missing-file errors, loud illustrative-fallback warning, and incremental overlap excluding the Technology sector component.
- Company, sector, and industry concentration metrics (HHI, effective N, top weights).

### Remaining gaps from the stack map

- Metadata and the broad benchmark config are current-vintage, not point-in-time.
- ETF holdings are top-10 excerpts, not complete holdings.
- Revenue-geography exposure is unavailable in the frozen snapshot and explicitly marked unavailable.
- Eight names make covariance, minimum-variance weights, and factor estimates fragile; official factor data and a larger investable universe remain future extensions.

### My next experiments from the stack map

1. Wire the dual-reference factor proxies and OOS covariance diagnostics into the production analytics panel with as-of metadata.
2. Link the rolling factor betas and covariance diagnostics to Phase 3 risk attribution and Phase 5 construction constraints.
3. Use complete ETF holdings and revenue-geography data once those feeds are available.
4. Add point-in-time benchmarks, a larger cross-section, and turnover/weight constraints before treating the diagnostics as production weights.
