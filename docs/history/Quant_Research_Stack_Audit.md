# Quant Research Stack — What Was Built, What Wasn't, and What to Distrust

*An interpretive audit of the six phase notebooks, the master map notebook, the six companion write-ups, `README` and `SUMMARY`.*

---

## 0. Scope and method

**What I reviewed (all uploaded files):** `01`–`06` lab notebooks, `Quant-Research-Stack.ipynb`, the six companion `.md` files, `README`, `SUMMARY`. I read the code of every cell and compared it against (a) the saved cell outputs and (b) what the companion docs and `SUMMARY` claim. I did **not** re-execute anything; "output" below means what is saved inside the notebooks.

**What I could not see (so could not verify):**
`phase_utils.py` (risk-free functions, `SAMPLE_WEIGHTS`, `SECTOR_MAP`, `FACTOR_ETFS`), `src/portfolio_engine.py` (the Black-Litterman implementation), `Portfolio-Research.ipynb` (the master map credits it with Monte Carlo, bootstrap, walk-forward and a VaR exception test), `00_databank_tour`, `01_portfolio_data`, `ibkr_connect`, `_template_model`, `backend/app/*`, `PLAN.md`, `research/models/*`, `research/theses/*`. Every claim that depends on those is marked **unverified**.

**Reading guide.** Each notebook section has the same layout: *What it is for → What it actually does → What the results mean → Hard-coded / assumed → Weak or not best practice → Missing → Doc-vs-code mismatches.*

---

## 1. Executive summary

### 1.1 What this project is
A six-phase **learning and prototyping lab** for portfolio analytics on a tiny, fixed universe of 8 US mega-cap stocks (AAPL, MSFT, NVDA, JPM, XOM, JNJ, PG, HD) with SPY as benchmark, all built from free `yfinance` data. It is *not* connected to a real book, a point-in-time database, or an execution layer. The six notebooks form a pipeline in concept (accounting → exposures → risk → fundamentals → construction → advanced research), but in practice **they do not pass data to each other** (the only hand-off is one parquet file from Phase 4 that nothing reads).

### 1.2 Mechanically sound (good news)
- All 7 notebooks are fully executed with **zero error outputs** (verified from the saved JSON).
- Most formulas are textbook-correct and several have genuine acceptance tests: toy TWR (−3.95%), toy HHI, toy risk contribution, toy min-variance vs brute-force grid, risk parity equal contributions, a reproducible ROIC recomputation, and an inverse-Wishart identity check.
- The research hygiene is better than typical: train/test split in Phase 6, naive baselines, honest "this fails" conclusions on return forecasting, explicit limitation sections.

### 1.3 The ten things that matter most
| # | Issue | Why it matters |
|---|---|---|
| 1 | **Hindsight universe.** NVDA/AAPL/MSFT were picked knowing they won. | Every return, Sharpe, backtest and "max-Sharpe" number is inflated. Not a skill estimate. |
| 2 | **Two different "research books".** Phase 1 is buy-and-hold that drifts to NVDA 55.7%; Phases 3 and master use *constant* weights (implicit daily rebalancing). | The same label gives 30.7% / 29.6% vol (Phase 1) vs 26.4% / 20.8% vol (master scorecard) vs 20.7% (Phase 3, different window). Numbers are not comparable across phases. |
| 3 | **Risk-free rate is not "dynamic" everywhere.** Real time series only in Phase 1 and the master scorecard; Phases 4 and 5 use one scalar (4.28%) for all dates; Phase 6 uses the **10-year** yield ÷ 252 as "risk-free"; Phases 2–3 use none. | `SUMMARY` says it is dynamic "everywhere". It is not. Sharpe ratios over 2019–2026 (when bills were ~0%) are understated in Phase 5. |
| 4 | **Most "Built" optimisers are in-sample.** Frontier, max-Sharpe, BL, resampled, Kelly, CVaR LP, cardinality all use the same 2015–2026 sample means (NVDA = 59.4%/yr). | They describe the past, not what would have worked. Only 4 simple rebalancing strategies are tested through time. |
| 5 | **Phase 5 backtest uses an expanding window, not the "252-day trailing window" the text states.** | Doc/code contradiction; changes the interpretation of the min-variance and risk-parity results. |
| 6 | **Black-Litterman is almost a no-op.** "Market weights" passed in are equal weights, views are arbitrary, and the posterior barely differs from the prior (AAPL 14.25% → 14.16%). | The BL portfolio (≈ 12.9% ×3 tech names) is essentially "equal-weight prior + 40% cap". |
| 7 | **Several deep-learning / ML "failures" are artefacts of the setup.** The GRU is trained for 12 full-batch steps; ARIMA/VAR/state-space multi-step forecasts collapse to the mean by construction; the MLP volatility MSE isn't on the same scale as GARCH's. | The conclusion "returns aren't predictable" is plausible but *not demonstrated* by these tests. |
| 8 | **Cornish-Fisher 21-day VaR (27.9%) is a methodology artefact.** Daily skew/kurtosis were reused at a 21-day horizon. | It is shown as a headline number in the write-up; it should not be. |
| 9 | **Rate-shock stress is economically wrong in sign** (+200 bp → **+11.7%** for equities), and the "combined" scenario (−8.5%) nets that wrong-signed effect against the equity shock. | The write-up flags the sign problem but still reports the combined number. |
| 10 | **Stale text inside the notebooks.** Original "My quant stack connection" / limitations cells still say things like "flat 2% risk-free", "OAS: planned", "no efficient frontier", "no Black-Litterman" — contradicting the extension cells in the same notebook. | A reader of the notebook alone gets contradictory status information. |

### 1.4 Overall verdict
Treat the code as a **well-organised teaching and prototyping scaffold** with correct mechanics and honest intentions. Do **not** treat any number in it as evidence about expected performance. The docs (`SUMMARY`, companions) are *more confident* than the code in several places (Section 7 lists every mismatch I found).

---

## 2. Shared foundations (apply to every phase)

### 2.1 Universe, weights, benchmark
| Item | Value | Notes |
|---|---|---|
| Holdings | AAPL, MSFT, NVDA, JPM, XOM, JNJ, PG, HD | Current survivors, hand-picked, all US mega-caps |
| Sample weights | 18 / 18 / 12 / 12 / 10 / 10 / 10 / 10 % | Arbitrary; **not** market-cap weights, not optimised |
| Benchmark | SPY | Total-return proxy via `auto_adjust=True` |
| Factor proxies | SPY, IWM, IWD, IWF, QUAL, USMV | ETF stand-ins, not Fama-French factors |
| Other series | QQQ, ^IRX (13-wk bill), ^TNX (10-yr) | |
| Price cache | 5,525 rows × 17 symbols, 2005-01-03 → 2026-12-17 | QUAL starts 2013-07, USMV 2011-10; 5 missing yield rows each, forward-filled |

### 2.2 Time windows used per phase
| Phase | Window | Why it matters |
|---|---|---|
| 1 | 2019-01-02 → 2026-12-17 (2,002 days) | Mostly a bull market for these names |
| 2 | 2019-01-03 → 2026-12-17 | |
| 3 | 2005-01-04 → 2026-12-17 (5,524 days) | Includes GFC; **but constant weights + hindsight names** |
| 4 | Latest annual statement per company (4–5 periods) | Periods differ by company (2025-12 … 2026-09) |
| 5 | Estimation 2015+, backtest 2019+ | |
| 6 | 2015+, train ≤ 2021-12-31 (1,762 d), test 2022-01 → 2026-12 (1,245 d) | One single split |

### 2.3 Risk-free rate: what each phase *really* does
| Phase / cell | Source | Dynamic? |
|---|---|---|
| 1 (Sharpe) | `risk_free_daily_series` (time series, ^IRX preferred) | **Yes** |
| 2 | none | n/a |
| 3 | none (alpha regressed on raw, not excess, returns) | n/a |
| 4 (reverse DCF) | latest scalar 4.28% (+5% ERP → WACC 9.28%) | **No** — scalar |
| 5 (max-Sharpe, BL, Kelly, backtest Sharpe) | latest scalar 4.28% | **No** — scalar for the whole 2019-26 backtest |
| 6 (factor excess returns) | `^TNX / 100 / 252` (10-yr yield, simple division) | **No** — different series, maturity mismatch, not compounded |
| Master scorecard | time series via `risk_free_annual_series` | **Yes** |

> `SUMMARY` §4.4 states that the dynamic rate is applied "in Phase 1 Sharpe, Phase 4 reverse-DCF, Phase 5 max-Sharpe/BL/Kelly/rebalancing Sharpe, Phase 6 factor excess returns". Only the first and the master scorecard are time-varying; the others use a single latest value or a different series.

### 2.4 What is *not* shared
No phase reads another phase's outputs. Weights, covariances, factor scores and regime states are each re-derived locally. The "pipeline" is conceptual. The one artefact written to disk (`fundamental_features_latest.parquet`) is only read by the master notebook's existence check.

---

## 3. Notebook-by-notebook

---

### 3.1 Phase 1 — Portfolio Overview (`01_portfolio_overview_lab`)
**Question:** *What do I own and how is it doing?*

#### What it does
1. Builds a **synthetic book**: invests 100,000 on 2019-01-02 at the fixed sample weights (buy-and-hold shares), keeps a cash account.
2. Injects three **external cash flows**: +10,000 (2021-01-04), +5,000 (2023-01-03), −8,000 (2024-06-03). They go into **cash**, not into stocks.
3. Computes **TWR** by chaining daily flow-adjusted returns `r_t = (NAV_t − F_t)/NAV_{t−1} − 1`, and **MWR/XIRR** with Brent root-finding (actual/365.25).
4. Compares against SPY: annualised return/vol, Sharpe (time-series rf), max drawdown, underwater chart.
5. **Attribution** by asset and sector: arithmetic, proportional-log and "geometric" contributions; **drawdown decomposition** over the peak-to-trough episode.
6. **Reconciliation asserts** (weights sum, NAV = holdings + cash, TWR identity, toy TWR −3.9507%).

#### What the results mean
- TWR 739.6% (30.7%/yr), XIRR 30.6%/yr — near-identical because flows are tiny relative to NAV (net +7,000).
- Vol 29.6% vs SPY 19.4%; Sharpe 0.96 vs 0.72; max drawdown −35.7% (2026-10-06 → 2026-12-15) vs SPY −33.7%.
- **NVDA drifted from 12% to 55.7% of the book** purely through price. NVDA is 92% of the log loss in the worst drawdown. The "diversified 8-stock book" became a one-stock bet — the key lesson of the notebook.

#### Hard-coded / assumed
Start date, 100,000 capital, the three flows and their dates, the 8 weights, no rebalancing, no fees/taxes/FX, adjusted close = total return, XIRR bracket (−0.9999, 10).

#### Weak / not best practice
- **Idle cash.** Deposits sit at 0% for years (no cash yield, never invested). Small in dollars but it is a modelling choice that depresses TWR slightly and contradicts the "rf is live" narrative.
- **"Geometric contribution" is not additive.** `expm1` of each asset's log contribution gives NVDA 220.9%, AAPL 50.3%, MSFT 32.0%… these do **not** sum to the 739.6% TWR; they compound. The standard solution for additive multi-period attribution is a smoothing scheme (Carino / Menchero / GRAP). Not implemented.
- **`SUMMARY` says "arithmetic contributions sum linearly to cumulative simple return".** They sum to **247.5%**, which is the *sum of daily returns*, not the cumulative return (739.6%). Misleading statement.
- Attribution is by asset and sector only — **not** by factor, and no Brinson (allocation/selection/interaction) vs the benchmark.
- Sharpe is computed from the first day with `fillna(0)` on the first return (negligible).
- One sample date (2019-01-02) means results depend heavily on start date; no sensitivity.

#### Missing
Real book of record (IBKR / `portfolio.db`); factor attribution; Brinson; rebalancing; fees; tax lots; multi-currency; benchmark-relative metrics (tracking error, information ratio, up/down capture); open-drawdown handling beyond the one episode.

#### Doc-vs-code mismatches
The notebook's own markdown cells still say "a fixed 2% rate" (cell 7), "A flat 2% risk-free rate is a research simplification" (cell 15) and list live-rf as *Partial* (cell 16). The **code** uses the real series. Companion `.md` is correct.

---

### 3.2 Phase 2 — Portfolio Analytics (`02_analytics_lab`)
**Question:** *What am I actually exposed to?*

#### What it does
1. Pulls current `yfinance` metadata (sector, country, market cap, P/E, P/B, ROE, margins, growth).
2. **Exposure tables:** asset class (100% equity), sector, country, market-cap bucket (hard-coded cut-offs).
3. **Factor "proxies":** z-scores of value (1/PE, 1/PB), quality (ROE, op. margin), growth, 12-1 momentum, size (−log market cap); portfolio exposure = weighted average z-score.
4. **Covariance estimators:** sample, Ledoit-Wolf, OAS, and a **factor-implied covariance** (`BΣ_FBᵀ + Ψ`) from ETF-proxy regressions; compared by condition number and average |correlation|.
5. **ETF overlap** from a **hand-typed top-10 fixture** for QQQ and SPY.
6. **Concentration:** HHI, effective N, top-k, with a toy test (HHI = 0.38).

#### What the results mean
- Technology 48%; sector effective N = 3.5 vs company effective N = 7.5 → "8 names, 3.5 bets".
- Shrinkage intensity 0.0156 (LW) / 0.003 (OAS); condition numbers 23.0 → 21.2 / 22.6 / 18.9. With 8 assets and ~2,000 observations, **shrinkage is irrelevant** — the notebook says so correctly.
- Factor-implied covariance R² per stock 0.43 (JNJ) – 0.68 (NVDA/JPM): a market factor explains most of it.
- "48% of the book is in QQQ's top-10" — see caveat below.

#### Hard-coded / assumed
Weights; market-cap buckets (200B/10B/2B/300M); QQQ and SPY top-10 weights (illustrative, include TSLA, COST, NFLX, BRK-B, LLY etc.); momentum = `P[-21]/P[-252] − 1`; missing values → cross-sectional median; z-scores use `ddof=0`; factor-implied covariance fitted on the full sample.

#### Weak / not best practice
- **Factor proxies are relative to 8 mega-caps only.** "Size = −0.224" or "Value = −0.07" means "vs. these 8 stocks", not vs. the market. Since all 8 are > $200B, the size factor is meaningless in absolute terms.
- **The text claims winsorisation; the code does not winsorise.** Only standardisation.
- **QQQ "hidden overlap" adds no information.** The 48% equals AAPL + MSFT + NVDA — i.e. the Technology weight again. The 26% "minimum overlap" is the sum of three `min()` terms from invented ETF weights.
- The ETF fixture is not real data and will age immediately.
- Factor-implied covariance is estimated and evaluated **in-sample**; it is declared "best conditioned" but never tested out of sample (e.g. realised min-variance volatility, or forecast error vs sample).
- Country = domicile (always "United States"); sector labels are current and lossy.
- Metadata is a current snapshot; "exposures" are not point-in-time.

#### Missing
Rolling factor betas; real ETF holdings; revenue-geography exposure; industry-level concentration; currency/commodity/rate exposures; linking exposures to Phase 3 risk (planned).

#### Doc-vs-code mismatches
Finding text says "Technology and **Consumer Cyclical** dominating" — Consumer Cyclical is 10%. The hypothesis refers to "a **market-cap-weighted** mix" — weights are hand-set. The in-notebook "Planned: OAS, factor-implied covariance" is stale (both built in the same notebook).

---

### 3.3 Phase 3 — Risk Management (`03_risk_lab`)
**Question:** *How much can I lose, and where does it come from?*

#### What it does
1. Return/vol summary; **sample, EWMA (λ = 0.94, zero-mean) and 21-day realised volatility**.
2. **Drawdown** with peak/trough/recovery dates.
3. **VaR/CVaR** at 95/99%, 1-day and 21-day, by: historical, parametric normal, Cornish-Fisher (VaR only).
4. Downside deviation (MAR = 0), beta/R²/alpha vs SPY.
5. **Risk contribution** (RC, MCTR, component vol), beta decomposition, ETF-proxy **factor risk attribution**.
6. Rolling 60/120-day average pairwise correlation.
7. **Stress tests:** historical replays (GFC, COVID, 2022, taper tantrum, EM/China 2015) and hypothetical shocks (equity −20% / −10% via beta, rates +200 bp, Technology −30%, 300 bp liquidity freeze).
8. **EVT / POT** (GPD at 90% threshold), **moving-block bootstrap** CIs (block 20, 500 draws), **empirical tail co-exceedance** vs a Gaussian-copula benchmark, a liquidity-cost overlay table.

#### What the results mean
- Book 20.7%/yr, vol 20.7%, beta 1.01, R² 0.85, max drawdown −48.4% (2007-12 → 2009-03).
- **Fat tails:** excess kurtosis 11.5. 1-day 99% VaR: historical 3.59%, **POT 3.71%**, normal only **2.95%**. The normal model under-states tail risk by ~18–20% — the useful lesson.
- Bootstrap interval for 99% VaR 3.27%–4.23% — **the point estimate is uncertain by ±0.5 pp**.
- Risk concentration: NVDA is 12% of capital but 20.4% of risk; AAPL 18% → 21%; JNJ 10% → 4.5%.
- Market factor explains 86.6% of model variance; specific vol 6.9% vs factor vol 17.5%.
- Tail dependence: MSFT-NVDA conditional co-exceedance at the 5% tail is 43% vs 25% under a Gaussian benchmark.

#### Hard-coded / assumed
Weights; **constant weights over 21 years (implicitly rebalanced every day)**; confidence levels; 21-day horizon; stress windows' start/end dates; −20%/−10%/−30%/+200 bp shock sizes; liquidity freeze = −3.00% flat; liquidity table = flat 0/25/50/100/200 bps added to VaR; POT threshold fixed at the 90th percentile; block length 20; 500 draws; seed 42; Gaussian copula benchmark; 5% quantile for co-exceedance.

#### Weak / not best practice
- **Hindsight universe + constant weights from 2005.** An investor in 2005 would not have held NVDA at 12%. The "recovery faster than SPY" and 20.7% return are survivorship artefacts (the doc acknowledges survivorship but still interprets them).
- **Cornish-Fisher is mis-scaled at 21 days.** The code multiplies mean by 21 and σ by √21 but keeps the **daily** skew/kurtosis. For a sum of 21 i.i.d. days, skew shrinks by √21 and excess kurtosis by 21×. The result (27.9%) is not a risk estimate. Even the 1-day 99% CF VaR (6.39%) is outside the range where the expansion is monotone (kurtosis 11.5 is far above what CF handles).
- **Rate stress has the wrong sign** (+11.7% for +200 bp) because a full-sample daily-change regression on the 10-year yield picks up the 2009–2021 positive correlation of equities and yields. The combined −8.5% therefore **offsets** the equity shock with a spurious gain. Needs duration/curve factors or regime-conditioned betas.
- **"Liquidity-adjusted VaR"** is just `VaR + constant`. No position sizes, ADV, spreads or time-to-liquidate.
- **Stress "hypothetical" shocks are one-factor linear** (beta × shock); no second-order effects, correlation spikes or volatility shocks.
- **POT** assumes i.i.d. exceedances; volatility clustering is not filtered (a GARCH-filtered or "FHS" version is the usual fix). No threshold sensitivity (mean-excess plot / stability across 85–97%).
- **Tail dependence** includes pairs such as `Portfolio–NVDA` and `SPY–JPM` (mechanical dependence because one is a component of the other), and the 5% quantile is not really the tail. Gaussian benchmark only; no t-copula fit.
- **Factor risk attribution** uses `USMV − SPY` as "CMA" (a low-vol factor, not an investment-style factor) and `QUAL − SPY` as RMW. Labels overstate what they are. Regression is in-sample, full-sample, static.
- Alpha/beta regression is on raw (not excess) returns — fine for β≈1, but "alpha 9.10%" is not a proper Jensen's alpha.
- **No VaR backtest** (Kupiec / Christoffersen exceptions) in this notebook, no filtered historical simulation, no GARCH/DCC, no component VaR.

#### Missing
VaR backtesting; conditional (GARCH-filtered) tails; multivariate GARCH/DCC; t-copula/vine copula; component/marginal VaR; real liquidity model; non-linear/option risk; vol-spike scenario; multi-period stress paths; intraday data.

#### Doc-vs-code mismatches
The notebook's original "Partial/Planned" cell still lists EVT/POT, bootstrap CIs, taper tantrum, liquidity as *planned* — they exist (cells 18 and 20). `SUMMARY` labels bootstrap output as "VaR 99% = 3.27/3.56/4.23" — correct.

---

### 3.4 Phase 4 — Quality Compounder Research (`04_fundamentals_lab`)
**Question:** *Is this a good business at a sensible price?*

#### What it does
1. Pulls income statement, balance sheet, cash flow and `info` for each ticker from `yfinance` (live every run).
2. Computes ~35 metrics per company for the **latest annual period**: ROIC, ROE (average equity), margins, FCF, FCF conversion, 3y/5y CAGR, leverage, interest cover, dilution, buyback/dividend/capex/M&A as % of CFO, P/E, EV/EBITDA, EV/FCF, FCF yield.
3. **Acceptance check:** recomputes AAPL ROIC from raw lines (68.26%).
4. A **0–100 quality score** (percentile ranks with published weights; missing → neutral 0.5).
5. **Fundamental factor features** (profitability, quality, value, investment, size, composite) saved to parquet.
6. **Reverse DCF:** the 5-year FCF growth implied by market cap at WACC = rf + 5% and terminal growth = min(rf, WACC − 1%).

#### What the results mean
- Ranking: NVDA 83.0, AAPL 66.6, MSFT 66.1, JNJ 52.5, HD 46.4, PG 41.0, JPM 39.4, XOM 35.0.
- Reverse DCF: MSFT needs ~25.9%/yr FCF growth for 5 years to justify its price, AAPL 17.4%, NVDA 16.7%, JNJ 14.2%, PG/XOM 10%, HD 9.6%. These are *expectations embedded in prices under these assumptions*, not forecasts.
- JPM is correctly flagged as unsuitable for this template (negative reported "FCF" of −147.8B, EV/EBITDA missing).

#### Hard-coded / assumed
Score weights (15/10/10/5/10/10/10/10/5/5/5/5); neutral 0.5 for missing; ERP 5%; terminal growth rule; 5-year horizon; growth search bracket [−50%, +100%]; tax fallback 21% and clip [0, 50%]; row-name alias lists (including `Pretax Income` as an EBIT fallback); 3-year CAGR window; factor composite = equal-weighted average of 5 features.

#### Weak / not best practice
- **The acceptance test is nearly circular.** It uses the same row aliases and the same formula as the main code, so it passes by construction. It checks arithmetic, not data correctness.
- **Single-year snapshot, no persistence.** A "compounder" is defined by *durable* high returns on capital; the notebook has 4–5 annual periods but scores only the latest year (the 5-year CAGR fields are computed but are always NaN because 4–5 periods are not enough).
- **P/E column mixes definitions and is internally inconsistent.** It prefers `info["trailingPE"]` over market cap / net income. Saved output: NVDA 15.2 vs market cap/NI ≈ 28; JNJ 38.6 vs ≈ 22.8; XOM 15.9 vs ≈ 21.8. The "value" factor uses `1/PE`, so these errors propagate.
- **JPM is scored and z-scored despite "not meaningful" metrics.** Only 3 metrics are flagged missing; JPM's ROIC, FCF margin (−81%), FCF yield (−18%) and interest cover (0.74) still enter the rank/z-score, penalising JPM and **distorting the cross-section mean/std used for every other company** (FCF yield z-scores).
- **Reverse DCF is conceptually mixed.** It discounts *levered* free cash flow (CFO − capex, after interest) at a *WACC* and compares with *equity* market cap; uses the **13-week T-bill + 5%** as the discount rate (short rate used as long-term base), beta = 1 for everyone, terminal growth tied to the T-bill rate (4.28% — high, and volatile). No sensitivity table over WACC/g.
- **Composite factor features have inconsistent signs:** the `size` feature here is **+z(log market cap)** (big = positive), whereas Phase 2 uses **−z(log market cap)**. The composite averages "bigger is better" in with quality and value.
- **Quality feature double-counts:** it is a z-score of the composite score, which already contains ROIC/margins that also feed "profitability".
- Valuation is only 10% of the score (FCF yield 5% + EV/EBITDA 5%) while the question is "good business **at a sensible price**".
- Score is a **rank within 8 names** across 6 sectors; one metric change reorders companies. No sector-neutral version.
- **EPS proxy = net income / year-end shares**; if historical share counts in `yfinance` are not split-adjusted (NVDA split 2024), the 3-year EPS CAGR (203%) and dilution are distorted. *Not verified; worth checking.*
- Period mismatch risk: interest expense uses `latest_valid` while EBIT uses the latest period.
- **Not reproducible:** statements and market caps are pulled live. The companion's tables already differ from the notebook's saved output (e.g. NVDA EV/EBITDA 22.8 vs 23.45; AAPL P/E 36.6 vs 37.61; JPM FCF yield −18.52% vs −18.29%).

#### Missing
Point-in-time SEC facts (`filed` dates / accession numbers); sector templates (bank: NIM, efficiency ratio, CET1, P/TBV); multi-year ROIC/margin trend & stability; sector-neutral scoring; moat/management/thesis work (`research/theses/*`); linkage of scores into Phase 5; model card.

---

### 3.5 Phase 5 — Portfolio Construction (`05_construction_lab`)
**Question:** *How should I weight the book?*

#### What it does
1. **Covariance estimators:** sample, EWMA (λ = 0.94, full history), Ledoit-Wolf, OAS; condition numbers.
2. **Weighting schemes** on LW covariance: equal weight, min-variance (cvxpy), risk parity (SLSQP), HRP (single linkage, quasi-diagonalisation, recursive bisection), max-Sharpe (SLSQP, 40% cap).
3. **Toy acceptance tests** on a 3-asset covariance (grid search vs cvxpy; equal risk contributions; HRP sums to 1).
4. **Mean-variance sensitivity:** max-Sharpe under 3 different μ assumptions.
5. **Constrained min-variance (cvxpy):** 22% max weight, Technology ≤ 30%, one-way turnover ≤ 25% vs the sample book, return ≥ 20%.
6. **Rebalancing simulation (2019+):** equal-weight monthly, equal-weight 5pp drift band, min-variance monthly, risk-parity monthly, 10 bps one-way cost.
7. **Extensions:** constrained efficient frontier (25 points); Black-Litterman (3 views); Michaud-style resampled max-Sharpe (100 bootstrap draws); HCP; min-correlation; max-diversification; "fractional Kelly"; empirical Rockafellar-Uryasev CVaR-99 LP; exact 4-of-8 cardinality by enumeration; turnover-penalised min-variance; cost/slippage grid (10–100 bps).

#### What the results mean
- Min-variance parks 34% JNJ + 33% PG; HRP and risk parity are more spread; max-Sharpe hits the NVDA 40% cap.
- **Mean-variance is a return-forecast artefact:** full-sample μ → Sharpe 1.17, half μ → 0.50, shrunk μ → 1.03, with completely different weights. The notebook's headline lesson is right.
- Backtest (saved output): equal-weight monthly CAGR 24.77% / Sharpe 1.04; equal-weight **5pp band 25.44% / 1.07 with 87.9% turnover vs 233.5%**; min-variance 13.19% / 0.55; risk parity 21.20% / 0.94.
- Cost grid: even 100 bps all-in costs only trims equal-weight CAGR from 24.77% → 24.44%, because turnover is low.

#### Hard-coded / assumed
Max weight 40% (22% in constrained example); Tech cap 30%; turnover 25%; return floor 20%; cost 10 bps; drift band 5pp; backtest start 2019 and warm-up 252; EWMA λ; **BL: equal "market" weights, risk aversion 2.5, τ = 0.05, views Q = 12% / 8% / 6%, confidences 60/50/50%**; Kelly γ = 4; HCP `n_clusters = 3`; resampling = 100 i.i.d. bootstrap draws; CVaR α = 99%; penalty grid; cardinality = 4; number of frontier points = 25.

#### Weak / not best practice
- **Expanding-window estimation, not trailing 252 days.** `weight_fn(returns_df.iloc[:i])` fits on *all* prior data since 2015, while the text says "252-day trailing window". Also the initial purchase is not charged transaction cost.
- **The Sharpe column uses a single 4.28% rf over 2019–26** (bill yields were near 0% in 2020-21). The companion doc's Sharpe values (1.15 / 1.18 / 0.69 / 1.07) are from an *older* 2% run; the notebook now shows 1.04 / 1.07 / 0.55 / 0.94. **The companion table is stale.**
- **BL is not Black-Litterman in spirit.** `market_weights = 1/N`, so the "equilibrium prior" is an equal-weight prior. Views are arbitrary and not derived from Phase 4. Result: posterior ≈ prior (AAPL 14.25% → 14.16%, NVDA 20.41% → 20.34%). The BL portfolio ≈ 12.9% in each tech name (a cap and equal-prior artefact). The master map claims the prior comes from market weights — true in `Portfolio-Research.ipynb` (unverified) but not here.
- **"Fractional Kelly" is a mean-variance utility at γ = 4**, not Kelly (no log-growth objective; cash allowed but the solver ends 100% invested, NVDA at the 40% cap).
- **Everything beyond the 4-strategy backtest is in-sample:** frontier, BL, resampled, HCP, min-corr, max-div, Kelly, CVaR LP (≈ 30 tail observations at 99%), cardinality, penalty grid. Their "expected return/vol" are measured on the same data used to estimate them.
- **Turnover constraint is measured vs the *initial* sample weights**, not the drifted weights of Phase 1 (NVDA 55.7%).
- **HRP mixes estimators:** LW covariance with *sample* correlation for the tree.
- **EWMA covariance is reported but never used in any optimiser** (and conditioning 129 isn't explored).
- "MinVar" and "MinVar cap 40%" are identical (cap never binds) — redundant column.
- Risk-parity via SLSQP on a squared-deviation objective, no convex formulation (e.g. log-barrier), no budgets other than equal.
- Frontier effective-N text differs slightly across docs (4.4 vs 4.5).
- No benchmark (SPY) in the backtest, no out-of-sample *evaluation* of BL/resampled/CVaR etc., no walk-forward significance testing.

#### Missing
Out-of-sample evaluation of the advanced portfolios; Bayesian/robust (worst-case) MVO; shrinking μ toward market-implied or factor-implied returns using Phase 4/6; leverage/margin constraints; ESG; stochastic programming; mixed-integer cardinality for larger universes; spread/impact cost models; sector-neutral risk parity; model card.

#### Doc-vs-code mismatches
The notebook's own limitation cell still says "no Black-Litterman or factor priors here" and the "Partial" cell says "no full target-return efficient frontier" — both are built. `SUMMARY` says the dynamic rf is "applied dynamically" in Phase 5 — it is a scalar. Companion Sharpe table is stale (see above).

---

### 3.6 Phase 6 — Advanced Research (`06_advanced_lab`)
**Question:** *Do statistical factors, regimes, Bayesian estimators and forecasts survive out of sample?*

#### What it does (single split: train ≤ 2021-12-31, test 2022+)
1. **PCA** on standardised returns (train scaler) with train vs test explained variance and PC1 loading stability; **ICA** and **NMF** variants.
2. **Factor regressions:** CAPM, FF3-proxy, FF5-proxy, FF5 + a rate-change factor; "OOS R²" on the test period.
3. **2-state Gaussian HMM** on SPY (return, 20-day vol); state stats, transition matrix, test-window refit; **GMM** comparison; **regime-conditioned covariance**.
4. **Bayesian estimators** on monthly returns: hierarchical (sector-pooled) means and an inverse-Wishart covariance with prior strength 24.
5. **Clustering** (K-means, DBSCAN, spectral) of stocks on their first 3 PCA loadings.
6. **Anomaly detection:** Isolation Forest, Mahalanobis (LW covariance, χ² 99.9%), MLP "autoencoder".
7. **Forecasting:** GARCH(1,1)-t vs naive-21d vs EWMA for SPY variance; ARIMA(1,0,0) and local-level for SPY returns; Random Forest, XGBoost, LightGBM, VAR(5), MLP volatility, GRU on SPY.
8. A **scorecard** of verdicts.

#### What the results mean
- PC1 ("market mode") explains 52.3% in train but 35.7% in test; PC1 loading correlation across periods only 0.50 → *common-factor strength is not stable*.
- Factor models: avg OOS R² 0.20 (CAPM) → 0.35 (FF5-proxy). Contemporaneous fit — **not** a forecast.
- HMM separates calm (0.70% daily vol20, 721 days) from turbulent (1.41%, 524 days); persistence 0.99/0.98. Regime covariance: high-vol state average |corr| 0.587 vs 0.195 in the calm state (*correlations rise in stress*), vol 39.2% vs 19.7%. This is the most useful practical output of the lab.
- Volatility is forecastable only modestly: variance MSE EWMA 15.43 < GARCH 15.78 < naive 16.18.
- Return forecasts: every model sits at ≈ 0.01109 RMSE, the naive mean/random-walk baseline.

#### Hard-coded / assumed
Split date; 2 HMM states; seeds (42); `prior_strength = 24`; `sector_k = 2`; K = 3 for K-means/spectral/ICA/NMF; DBSCAN `eps = 0.55`; Mahalanobis threshold χ²(0.999); Isolation Forest default contamination; GARCH(1,1)-t fixed after training; ML hyper-parameters (depth 4/3, 200 trees); GRU 16 units, window 20; AE (6,3,6); 12 training steps for the GRU.

#### Weak / not best practice
- **Factor "OOS R²" uses realised test-period factor returns** — it measures contemporaneous explanatory power; the notebook says so, but the scorecard's headline "average OOS R² 0.28" invites misreading.
- **HMM test states come from `predict()` (Viterbi) over the whole test sequence**, which uses future observations. For allocation use you need filtered (forward-only) probabilities. Regime labels, model selection (2 vs 3 states) and seed-stability are untested.
- **Regime covariance** is estimated from *train* states only; its out-of-sample usefulness is not tested.
- **Hierarchical Bayesian means are nearly trivial:** five of six sectors contain a single stock, so "sector mean" = the stock's own mean (pooled only toward the grand mean with k = 2). τ² is the cross-sectional variance of 8 sample means. The "inverse-Wishart posterior" is just a convex combination of the diagonal and the sample covariance — a shrinkage estimator, not a full Bayesian analysis.
- **Return-forecasting tests are structurally weak.**
  - ARIMA(1,0,0), local-level and VAR multi-step static forecasts *converge to the mean*, so "ARIMA ≈ naive mean" is expected before seeing data.
  - Only SPY is forecast; no cross-sectional stock forecasting, no information coefficient, no directional accuracy, no trading-rule evaluation. RMSE is dominated by noise.
  - Single split, no walk-forward / purging, no Diebold-Mariano test.
- **The GRU is under-trained** (12 full-batch Adam steps, lr 1e-3, no scaling). RMSE 0.0151 is a symptom of non-convergence, not evidence on deep learning.
- **MLP volatility model** is trained on raw squared returns (~1e-4 scale, unscaled) and its MSE is reported on a different scale from GARCH's percent² MSE → not comparable; the comparison with "naive" inside its own cell is the only valid one.
- **The "autoencoder" is a plain `MLPRegressor`** with a 3-unit hidden layer on unscaled data — a reasonable toy, but not an autoencoder framework (no regularisation, no scaling).
- **Anomaly detection has no ground truth or evaluation.** Detectors disagree; flagged days include positive-return days (Mahalanobis flags have +0.34% mean return). With a different volatility regime in test vs train, many flags are regime shift rather than "anomalies".
- **Clustering on 8 points** with K/ε chosen by hand has no statistical meaning.
- **Scorecard verdicts are hard-coded text strings**, not computed. It covers only 6 of ~15 experiments (PCA, factor, HMM, Bayesian, GARCH, ARIMA) — ICA/NMF, rate factor, regime covariance, clustering, GMM, anomaly, VAR, RF/XGB/LGBM, MLP, GRU are absent. The "HMM vs constant-vol baseline" row has no baseline comparison.
- **Rf is the 10-year yield / 252** — inconsistent with every other phase.
- Plot label says "Annualised vol proxy (%)" but `vol20` is a *daily* standard deviation.
- ETF "CMA" and "RMW" are not those factors (see Phase 3).

#### Missing
Official Ken French / AQR factors; Carhart and Q-factor; credit/inflation/commodity macro factors; rolling re-estimation (GARCH, factor betas); walk-forward with purging and embargo; seed stability; LSTM/TCN/Transformer; Prophet; QLIKE for volatility; multivariate GARCH; cross-sectional return prediction; passing the Bayesian posterior and regime covariance to Phase 5; bigger universe (50–100 names) — which the notebook itself identifies as necessary.

#### Doc-vs-code mismatches
**`SUMMARY` §3.7 clustering description is wrong** — it says K-Means/Spectral separate JPM/XOM/JNJ/PG from AAPL/MSFT/NVDA/HD and that DBSCAN labels all 8 as one cluster. Saved output: K-means = {AAPL, MSFT, NVDA, HD}, {JNJ, PG}, {JPM, XOM}; spectral gives the same 3 groups; DBSCAN isolates {JNJ, PG} and puts the other six in one group. The companion `.md` is correct. The README/companion also describe a "unified scorecard with a survived/failed verdict for each experiment" — see above.

---

### 3.7 Master map (`Quant-Research-Stack.ipynb`)
**Purpose:** a living map of the whole target "quant stack" with status labels (Built / Partial / Planned / Platform), a prioritised backlog, and a few "live verification" cells.

#### What the code actually does (5 code cells)
1. Finds the project root, imports `phase_utils`.
2. Loads the price cache and reports per-symbol coverage and the latest risk-free rate.
3. **"Execution audit":** reads the six notebook JSON files and counts code/markdown cells, outputs, error outputs and whether every code cell has an `execution_count`; asserts zero errors.
4. Recomputes a **constant-weight** scorecard (2019+) for the book vs SPY with the time-series rf: 26.45% / 20.84% / Sharpe 1.10 / MDD −32.16%.
5. Prints the sample covariance condition number (23.0), checks the Phase 4 parquet exists, plots the rf curve and growth of 1.

#### What it means / limits
- The "verification" is **static**: it never executes the notebooks, and it doesn't compare any number across notebooks. It certifies "was run, no errors", nothing about *correctness* or *consistency*.
- Its "Research book" (26.4%, vol 20.8%) is **not the same book as Phase 1** (30.7%, vol 29.6%) — see Section 5.
- The remaining ~85% of the notebook is markdown: a good, honest roadmap (explicit "Planned" items, hygiene rules, prioritised next steps), but status labels are generous in places (Section 6).

---

## 4. Cross-cutting issues

### 4.1 Data
- **yfinance only.** Current-vintage prices/metadata; no point-in-time sector, market cap or constituents; restated financials; no `filed` dates.
- **Survivorship and selection bias** in the universe (current mega-cap winners).
- **Live fetches break reproducibility.** Phase 4 re-downloads statements and market caps every run; Phase 2 caches metadata in a JSON. Companion tables already drift from notebook outputs. The price cache is the only frozen input.
- **Adjusted close for everything**, including the "factor" ETFs; no corporate-action audit.
- QUAL/USMV start in 2013/2011, so any long factor analysis is truncated (Phase 6 starts 2015, fine; Phase 3 doesn't use them before 2013 anyway because the factor regression is on the common index).

### 4.2 Portfolio definition inconsistency
| Where | Portfolio | Annual return | Vol |
|---|---|---|---|
| Phase 1 | Buy-and-hold from 2019 with flows; drifts to NVDA 55.7% | 30.7% | 29.6% |
| Master scorecard | Constant weights, 2019+ | 26.4% | 20.8% |
| Phase 3 | Constant weights, 2005+ | 20.7% | 20.7% |
| Phase 5 | Equal weight etc. (2019+ backtest) | 24.8% (EW monthly) | 19.8% |

All are called "the research book" in places. Phase 2, 3 and 5 constrain against the **initial** weights; Phase 1 shows these no longer describe the book.

### 4.3 In-sample vs out-of-sample
| Component | OOS? |
|---|---|
| Phase 5 rebalancing backtest (4 strategies) | Pseudo-OOS (expanding window), not tuned; hindsight universe |
| Phase 5 frontier / BL / resampled / Kelly / CVaR / cardinality | **In-sample** |
| Phase 6 PCA, factor, HMM, GARCH, forecasts | Train/test split (single split) |
| Phase 2 factor-implied covariance | In-sample |
| Phase 3 everything | Descriptive (full sample) |
| Phase 4 | No time dimension tested |

### 4.4 Hard-coded outputs and narrative
- Scorecard verdict strings (Phase 6), liquidity overlay numbers (Phase 3), ETF fixtures (Phase 2), BL views (Phase 5) are typed values, not derived.
- Each notebook contains **two layers of narrative**: the original (pre-extension) "Findings / Limitations / My quant stack connection" cells and the extension cells. The original cells were not fully updated and now contradict the code (Section 7).

### 4.5 Testing & governance
- Toy checks exist in Phases 1, 2, 3, 4 (partially), 5, 6 (identity), **but as notebook asserts, not as a test suite**; no CI; no model cards; no seeds sensitivity reported; nothing "graduated" to `backend/app/` (consistent with the master map's own rules).
- No notebook compares itself to the production module it is meant to feed.

---

## 5. What is actually implemented vs. what the master map claims

My re-grading of selected "Built" items (only notebooks I could read; items depending on `Portfolio-Research.ipynb` are *unverified*):

| Master-map item | Map says | My assessment | Why |
|---|---|---|---|
| Return decomposition (arith./geom.) | Partial | **Partial** | Asset/sector only; no factor/Brinson; geometric terms not additive |
| Volatility modelling | Partial | **Partial** | Sample/EWMA/GARCH(1,1)-t on SPY only; no multivariate GARCH |
| Shrinkage covariance (LW, OAS) | Built | **Built** (small value here) | Correct; negligible effect with 8 assets |
| Factor-implied covariance | Built | **Built, in-sample only** | Not validated out of sample |
| PCA / ICA / NMF | Built | **Built (descriptive)** | Unstable loadings; ICA/NMF unscored |
| Risk decomposition (MCTR, RC, beta) | Built | **Built** | Fixed weights |
| Factor risk attribution | Built | **Built with proxy caveats** | USMV as "CMA", QUAL as "RMW" |
| Drawdown decomposition | Built | **Built** | One episode; log shares |
| Mean-variance, frontier, tangency | Built | **Built, in-sample** | NVDA 59% μ drives results |
| Resampled (Michaud) | Built | **Built (simplified)** | i.i.d. bootstrap, 100 draws, in-sample |
| Black-Litterman | Built | **Built mechanically; effectively inactive here** | Equal "market" weights, ad-hoc views |
| Risk parity, HRP, HCP, min-corr, max-div | Built | **Built** | HCP clusters fixed at 3; HRP corr/cov mismatch |
| Kelly criterion | Built | **Not really Kelly** | MV utility with γ = 4 |
| CVaR optimisation | Built | **Built, in-sample** | ~30 tail points at 99% |
| Turnover constraints | Built | **Built** | Measured vs initial (not drifted) weights |
| Cardinality constraints | Partial | **Partial** | Enumeration on 8 assets only |
| Sector caps | Built | **Built** | One sector cap |
| Transaction costs / slippage | Partial | **Partial (flat bps)** | |
| EVT / POT | Built | **Built, unconditional** | No threshold sensitivity / vol filtering |
| Cornish-Fisher | Built | **Built; 21D version incorrect** | Scaling error |
| Copula tail dependence | Partial | **Partial / weak** | Co-exceedance only; self-pairs included |
| Historical & hypothetical stress | Built | **Built; rate shock unreliable** | Sign issue; linear |
| Liquidity-adjusted VaR | Partial | **Placeholder** | Adds flat bps |
| HMM / GMM / regime covariance | Built / Partial | **Built, non-causal decoding** | Viterbi on test set |
| Hierarchical Bayesian / inverse-Wishart | Partial | **Partial / trivial** | Mostly single-stock sectors |
| Autoencoder anomaly detection | Built | **Weak** | `MLPRegressor` on unscaled data, no evaluation |
| Deep learning (GRU) | Partial | **Placeholder** | 12 training steps |
| ML regressors | Partial | **Built, minimal** | One split, no tuning, SPY only |
| Reverse DCF | (Phase 4) | **Built; conceptually mixed** | Levered FCF, WACC, T-bill base |
| Monte Carlo, bootstrap, walk-forward, VaR exception test | Built | **Unverified** | In `Portfolio-Research.ipynb` (not provided) |
| Data engineering (DATABANK, IBKR) | Partial | **Unverified** | Notebooks not provided |

---

## 6. Everything that is *not* implemented (consolidated backlog)

**Data and infrastructure**
- Point-in-time prices, constituents, metadata and fundamentals; survivorship-free universe; corporate-action ledger; tick-to-bar; streaming; orchestration; distributed/GPU compute; REST APIs; dashboards; CI/CD; model monitoring; model cards; unit-test suite.

**Return, risk, factor modelling**
- Factor-level return attribution; Brinson; Carino-type additive multi-period attribution.
- Multivariate GARCH (DCC/BEKK), factor GARCH, rolling re-fits.
- Official Fama-French / Carhart / Q-factor data; rolling factor betas; credit/inflation/commodity macro factors; yield-curve factors (Nelson-Siegel/Svensson).
- t-copula / vine copula; VaR backtesting; filtered historical simulation; component VaR.
- Real liquidity model (ADV, spreads, impact); vol-spike and non-linear stress scenarios; portfolio Greeks.

**Optimisation**
- Bayesian MVO using Phase 6 posterior; worst-case/uncertainty-set optimisation; entropy pooling; multi-period/dynamic optimisation; stochastic programming; risk budgeting with non-linear constraints; volatility targeting; leverage/margin; ESG; mixed-integer cardinality for larger universes; genetic / PSO / Bayesian hyper-parameter search; RL.

**Fundamental research**
- Bank/insurer/REIT templates; sector-neutral scoring; multi-year quality persistence; SEC point-in-time facts; written theses; wiring Phase 4 outputs into Phase 5.

**Machine learning**
- Purged walk-forward validation; seed/label stability; LSTM, TCN, Transformer; Prophet; deep-vol vs GARCH/EWMA on QLIKE; cross-sectional prediction; economic (cost-aware) evaluation of any signal.

**Backtesting**
- Event-driven engine; spread/slippage/impact/borrow; tax; benchmark-relative evaluation of Phase 5 strategies; out-of-sample evaluation of BL/resampled/HCP/CVaR portfolios.

---

## 7. Documentation vs reality — mismatch register

| # | Where | Claim | Reality |
|---|---|---|---|
| 1 | `SUMMARY` §4.4 | "No literal 2% … remains in any phase notebook" | True for **code**; false for several **markdown cells** (Phase 1 cells 7, 15, 16) |
| 2 | `SUMMARY` §4.4 | Dynamic rf applied in Phase 4/5/6 | Scalar (4, 5) or 10-yr yield/252 (6); only Phase 1 and the master scorecard use the time series |
| 3 | `SUMMARY` §2.1 | "Arithmetic contributions sum linearly to cumulative simple return" | They sum to 247.5% (sum of daily returns), not the 739.6% cumulative return |
| 4 | `SUMMARY` §3.7 | K-means/spectral split JPM/XOM/JNJ/PG vs AAPL/MSFT/NVDA/HD; DBSCAN = one cluster | Three clusters {AAPL, MSFT, NVDA, HD}, {JNJ, PG}, {JPM, XOM}; DBSCAN isolates {JNJ, PG} |
| 5 | `SUMMARY` §2.4 | BL equilibrium from market-cap weights | Phase 5 passes equal weights |
| 6 | Companion 05 | Backtest Sharpe 1.15 / 1.18 / 0.69 / 1.07 | Notebook: 1.04 / 1.07 / 0.55 / 0.94 (rf 4.28% vs old 2%) |
| 7 | Phase 5 markdown | "252-day trailing window" for min-variance / risk parity | Code uses an expanding window from 2015 |
| 8 | Companion 04 | Valuation table (e.g. NVDA EV/EBITDA 22.8, JPM FCF yield −18.52%) | Saved notebook output: 23.45, −18.29% (live data drift) |
| 9 | README / companions | "Unified scorecard with survived/failed verdict for each experiment" | Six experiments, hard-coded strings |
| 10 | README / `SUMMARY` | Master notebook "live verification harness" | Static JSON audit; does not execute or cross-check numbers |
| 11 | Phase 2 markdown | Winsorised z-scores; "market-cap-weighted mix"; "Consumer Cyclical dominating" | No winsorisation; hand-set weights; Tech 48% dominates |
| 12 | Phase 1/2/3/5 notebooks | Original "Partial / Planned" cells | Describe items that now exist (OAS, EVT, frontier, BL, attribution) |
| 13 | Master map | Kelly "Built" | MV utility, not Kelly |
| 14 | Master map | BL "equilibrium prior implied from market weights" | True only in `Portfolio-Research` (unverified); equal weights here |
| 15 | Phase 6 plot | "Annualised vol proxy (%)" | Daily standard deviation |

---

## 8. Recommended next steps (ordered by impact per effort)

**A. Quick fixes (hours)**
1. Fix Cornish-Fisher 21D (scale skew by 1/√21, excess kurtosis by 1/21) or drop it; drop the "combined" rate+equity scenario.
2. Use the **time-series** rf in Phases 4–6 (`risk_free_daily_series`), or document and keep scalars deliberately; make Phase 6 use ^IRX.
3. Refresh all stale narrative cells and companion tables; regenerate numbers from a frozen data snapshot (cache statements and market caps with a date).
4. Make the Phase 5 backtest window match the text (or change the text); charge initial costs.
5. Correct the `SUMMARY` items in Section 7; replace the hard-coded scorecard strings with computed verdict rules.
6. Compute P/E from market cap / net income (or label the source) and exclude JPM from the cross-sectional z-scores.

**B. Medium effort (days)**
7. One **canonical research book** (positions + flows + weights) exported by Phase 1 and consumed by Phases 2, 3 and 5 so every phase talks about the same portfolio.
8. Out-of-sample evaluation of Phase 5 advanced portfolios (walk-forward with costs, vs SPY and equal weight).
9. BL with market-cap weights and views derived from Phase 4 scores; show view sensitivity.
10. Phase 6: causal (filtered) HMM probabilities; properly trained ML/GRU (scaling, early stopping, multiple seeds); rolling one-step ARIMA; QLIKE; Diebold-Mariano.
11. VaR backtesting (Kupiec/Christoffersen) and GARCH-filtered POT.
12. Phase 4: multi-year ROIC/margin persistence; a bank template; sector-neutral scoring; sensitivity grid for the reverse DCF.

**C. Structural (weeks)**
13. Point-in-time, survivorship-free data (DATABANK) and a 50–100 stock universe — the notebooks themselves state this is the prerequisite for PCA/HMM/factor conclusions.
14. Official factor data; rolling betas; proper macro factors.
15. Move toy checks into a real test suite, add model cards, and graduate only what survives (1)–(14).

---

## Appendix A — Hard-coded parameter register

| Parameter | Value | Location | Sensitivity / comment |
|---|---|---|---|
| Sample weights | 18/18/12/12/10/10/10/10 | `phase_utils` | Drives Phases 1–3, 5 baselines |
| Start capital & flows | 100,000; +10k/+5k/−8k | Phase 1 | Small effect on TWR |
| Cap buckets | 200B / 10B / 2B / 0.3B | Phase 2 | All holdings are "mega" |
| ETF fixtures | QQQ/SPY top-10 | Phase 2 | Invented; ages immediately |
| Momentum | `P[-21]/P[-252]` | Phase 2 | One date only |
| EWMA λ | 0.94 | Phases 3, 5, 6 | Zero-mean in 3, centred in 5 |
| VaR levels / horizons | 95/99%; 1D, 21D | Phase 3 | |
| Stress windows | GFC, COVID, 2022, 2013, 2015 | Phase 3 | Dates chosen by hand |
| Shocks | −20%/−10% equity; +200 bp; Tech −30%; liquidity −3% | Phase 3 | Linear, one-factor |
| POT threshold | 90th percentile | Phase 3 | No sensitivity |
| Bootstrap | block 20, 500 draws, seed 42 | Phase 3 | |
| Co-exceedance quantile | 5% | Phase 3 | Not a far tail |
| Liquidity table | 0/25/50/100/200 bps | Phase 3 | Added to VaR |
| Score weights | 15/10/10/5/10/10/10/10/5/5/5/5 | Phase 4 | Arbitrary |
| Neutral missing score | 0.5 | Phase 4 | Hides missing data |
| ERP, terminal growth | 5%; min(rf, WACC−1%) | Phase 4 | Large impact on implied growth |
| Tax fallback | 21%, clip 0–50% | Phase 4 | |
| Max weight | 40% (22% example) | Phase 5 | Binding for NVDA |
| Sector/turnover/return floor | 30% / 25% / 20% | Phase 5 | Policy inputs, not discoveries |
| Cost | 10 bps (grid 10–100) | Phase 5 | Flat, no impact |
| Drift band | 5 pp | Phase 5 | Best result may be luck |
| BL parameters | λ 2.5, τ 0.05, Q 12/8/6%, conf 60/50/50% | Phase 5 | Views barely move prior |
| Kelly γ | 4 | Phase 5 | |
| HCP clusters | 3 | Phase 5 | |
| Resamples | 100 | Phase 5 | |
| Cardinality | 4 | Phase 5 | |
| Train/test split | 2021-12-31 | Phase 6 | Single split |
| HMM states | 2 | Phase 6 | No BIC |
| Prior strength / sector k | 24 / 2 | Phase 6 | Weak priors |
| K / ε | 3 / 0.55 | Phase 6 | Hand-picked |
| GRU | 16 units, window 20, 12 steps | Phase 6 | Under-trained |
| Random seed | 42 | All | No seed-sensitivity reported |

---

## Appendix B — How to interpret the key numbers (cheat sheet)

| Number | Safe interpretation | Unsafe interpretation |
|---|---|---|
| Book return 30.7% (Phase 1) | Mechanics of TWR/XIRR work; NVDA drift dominates | "My portfolio earns 30%/yr" |
| NVDA 55.7% weight | Why drift tracking matters | — |
| 99% 1-day VaR 3.6–3.7% (historical/POT) | A reasonable range for this constant-weight book over 2005-26 | A forward-looking limit for today's book |
| Normal VaR 2.95% | Under-states the tail | A risk estimate |
| CF 21D VaR 27.9% | — | Anything (methodology artefact) |
| Rates +200 bp → +11.7% | A warning about regression-based rate shocks | A forecast or a hedge ratio |
| Market factor 86.6% of variance | Book is basically beta | — |
| Quality score NVDA 83 | Rank within these 8 names on one snapshot | "NVDA is the best business" |
| Reverse DCF MSFT 25.9% | Embedded expectations under *these* WACC/g | Fair value |
| Max-Sharpe Sharpe 1.17 | In-sample, driven by NVDA 59% mean | Achievable Sharpe |
| EW 5pp-band beats monthly | Fewer trades helps net of costs in this sample | "Bands are optimal" |
| PC1 52% → 36% | Common factor strength varies by period | A fixed risk budget |
| High-vol regime |corr| 0.59 vs 0.20 | Correlations rise in stress (robust qualitative fact) | A timing signal |
| Returns RMSE ≈ naive | Daily returns have little linear predictability | "ML can't work" |
