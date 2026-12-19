# Phase 4 notebook explained — Quality Compounder Research

- **Notebook:** [`04_fundamentals_lab.ipynb`](04_fundamentals_lab.ipynb)
- **Phase / module:** Phase 4, Quality Compounder Research
- **Core question:** *Is this a good business at a sensible price?*
- **Production target:** `backend/app/fundamentals.py`
- **Research data:** frozen yfinance snapshot `research/data/snapshots/2026-12-19/` (financial statements, metadata, and market caps), loaded with no network calls

---

## 1. The idea

A compounder is a business that can reinvest at high returns for a long time. Phase 4 turns that idea into a repeatable checklist:

1. point-in-time fundamentals,
2. ROIC,
3. ROE and DuPont-style drivers,
4. margins,
5. free cash flow and conversion,
6. growth,
7. leverage and interest coverage,
8. dilution and capital allocation,
9. valuation,
10. a transparent score,
11. a written thesis.

The notebook is a **research screen**, not a buy list. It computes the metrics from raw statement lines, validates one metric against the raw facts, and then ranks the sample with published weights. The production version would use point-in-time SEC facts from DATABANK.

---

## 2. Inputs and assumptions

- Universe: `AAPL, MSFT, NVDA, JPM, XOM, JNJ, PG, HD`
- Statement sources: frozen snapshot copies of `Ticker.financials`, `Ticker.balance_sheet`, `Ticker.cashflow`, and `Ticker.info`
- Latest fiscal periods in this run range from 2025-12-31 to 2026-09-30, with 4–5 annual periods per company
- yfinance statements are a current snapshot and may be restated; they do **not** carry SEC `filed` dates or accession numbers
- Financials (JPM) need a different template: ROIC, FCF, EV/EBITDA, and interest coverage are not meaningful in the same way as for non-financials
- EPS is a proxy: `net_income / year-end shares`, not diluted weighted-average EPS

---

## 3. Step-by-step process

### 3.1 Fetch and align statements

For each ticker the notebook pulls income statement, balance sheet, cash-flow statement, and `info`. yfinance columns are fiscal period ends; they are sorted oldest-to-newest and aligned to common period columns across the three statements.

Raw data is kept in a dictionary so every metric can be traced back to statement lines. The coverage table shows the latest/earliest period, sector, and number of income-statement rows.

### 3.2 Compute the metrics

Key formulas:

```text
NOPAT           = EBIT * (1 - tax_rate)
invested capital = reported Invested Capital, else total_debt + equity - cash
ROIC            = NOPAT / invested capital
ROE             = net_income / average equity
gross margin    = gross_profit / revenue
operating margin = operating_income / revenue
net margin      = net_income / revenue
FCF             = reported Free Cash Flow, else CFO + capex (capex negative)
FCF margin      = FCF / revenue
FCF conversion  = FCF / net_income
revenue CAGR    = (revenue_t / revenue_{t-k})^(1/k) - 1
EPS proxy CAGR  = same on net_income / shares
Debt/EBITDA     = total_debt / EBITDA
Net debt/EBITDA = (total_debt - cash) / EBITDA
Interest cover  = EBIT / interest_expense
Dilution        = shares_t / shares_{t-k} - 1
P/E             = current market cap / latest fiscal-year net income
EV              = market cap + total debt - cash
EV/EBITDA       = EV / EBITDA
EV/FCF          = EV / FCF
FCF yield       = FCF / market cap
```

Aliases handle yfinance's inconsistent row labels. Missing values propagate as `NaN` instead of being silently replaced.

### 3.3 Acceptance check

For AAPL's latest period the notebook recomputes ROIC directly from the raw statement rows and asserts it equals the table value:

```text
EBIT = 158,063,000,000
tax  = 17.00%
invested capital = 192,204,000,000
ROIC = EBIT * (1 - tax) / invested capital = 68.2568%
```

Result: **PASS**. This is the graduation-style requirement that a metric is reproducible from raw facts.

### 3.4 Transparent score

Each metric is converted to a cross-sectional percentile rank. Leverage, dilution, and multiples are inverted so higher is always better. Missing values get a neutral 0.5 and a missing flag. The published weights are:

| Pillar | Metric | Weight |
|---|---|---:|
| Quality | ROIC | 15% |
| Quality | ROE | 10% |
| Quality | Operating margin | 10% |
| Quality | FCF margin | 5% |
| Growth | Revenue CAGR 3y | 10% |
| Growth | EPS-proxy CAGR 3y | 10% |
| Balance sheet | Net debt / EBITDA | 10% |
| Balance sheet | Interest coverage | 10% |
| Capital allocation | 3y share-count change | 5% |
| Capital allocation | FCF conversion | 5% |
| Valuation | FCF yield | 5% |
| Valuation | EV / EBITDA | 5% |

The score is a rank **within this sample**, not an absolute grade. It is unstable with eight names and should not be compared across sectors without adjustment. JPM is flagged `bank_template=True`; bank-sensitive score metrics (plus non-comparable EV/FCF fields) are masked to missing instead of being scored as industrial values.

### 3.5 Valuation and capital allocation

Valuation multiples combine the current market cap with the latest statement values. Capital-allocation ratios divide absolute cash outflows by CFO:

```text
capex ratio, buyback ratio, dividend ratio, acquisition ratio
```

They answer "how did the latest CFO get deployed?" Ratios can exceed 100% when the company also uses the balance sheet or when CFO is low.

---

## 4. Output of this run

### Coverage

| Ticker | Periods | Latest period | Sector |
|---|---:|---|---|
| AAPL | 5 | 2026-09-30 | Technology |
| MSFT | 4 | 2026-06-30 | Technology |
| NVDA | 5 | 2026-01-31 | Technology |
| JPM | 4 | 2025-12-31 | Financial Services |
| XOM | 4 | 2025-12-31 | Energy |
| JNJ | 4 | 2025-12-31 | Healthcare |
| PG | 4 | 2026-06-30 | Consumer Defensive |
| HD | 5 | 2026-01-31 | Consumer Cyclical |

### Selected metrics

| Ticker | ROIC | ROE | Op margin | FCF margin | Rev CAGR 3y | EPS proxy CAGR 3y | Net debt/EBITDA | Interest cover | P/E | EV/EBITDA | FCF yield |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| AAPL | **68.3%** | 142.3% | 33.0% | 28.4% | 8% | 13% | 0.26 | 40.2 | 37.1 | 28.9 | 2.77% |
| MSFT | 28.2% | 34.0% | 46.8% | 20.2% | 16% | 23% | 0.18 | 55.4 | 25.1 | 16.8 | 1.99% |
| NVDA | **72.6%** | 101.5% | **60.4%** | 44.8% | **100%** | **203%** | 0.00 | **547.1** | 28.2 | 23.4 | 2.85% |
| JPM | 6.8% | 15.7% | — | **-81.3%** | 12% | 19% | — | 0.74 | 14.5 | — | **-18.29%** |
| XOM | 9.7% | 11.0% | 10.5% | 7.3% | -7% | -20% | 0.48 | 69.4 | 21.8 | 9.8 | 3.75% |
| JNJ | 21.3% | 35.0% | 27.2% | 20.5% | 6% | 17% | 0.80 | 34.6 | 22.8 | 18.2 | 3.16% |
| PG | 19.3% | 29.7% | 22.7% | 17.4% | 2% | 4% | **1.03** | 24.2 | 25.6 | 17.6 | 3.75% |
| HD | 23.3% | **145.5%** | 12.7% | 7.7% | 2% | -5% | **2.54** | 8.7 | 23.4 | 15.7 | 3.81% |

### Score

| Rank | Ticker | Score | Missing metrics |
|---:|---|---:|---:|
| 1 | NVDA | **82.3** | 0 |
| 2 | AAPL | 65.3 | 0 |
| 3 | MSFT | 63.8 | 0 |
| 4 | JPM | 54.4 | **8** |
| 5 | JNJ | 49.8 | 0 |
| 6 | HD | 43.9 | 0 |
| 7 | PG | 38.1 | 0 |
| 8 | XOM | 32.3 | 0 |

### Capital allocation (latest, % of CFO)

| Ticker | Capex | Buybacks | Dividends | Acquisitions |
|---|---:|---:|---:|---:|
| AAPL | 6.2% | **59.5%** | 10.8% | — |
| MSFT | **63.4%** | 12.2% | 14.5% | 1.0% |
| NVDA | 5.9% | 39.0% | 0.9% | 14.2% |
| JPM | — | — | — | — |
| XOM | 54.6% | 39.0% | 33.2% | — |
| JNJ | 21.3% | 24.3% | 50.5% | **71.5%** |
| PG | 22.5% | 25.7% | 52.3% | 0.4% |
| HD | 22.5% | -0.0% | **56.1%** | 33.1% |

---

## 5. How to read the output

- NVDA ranks first on growth, margins, and effective FCF; AAPL and MSFT follow on quality and FCF conversion. XOM ranks last on the cross-sector score because of weak margins/growth and a higher leverage profile, not because it is a bad business.
- ROE is distorted by buybacks and small equity bases: AAPL 142% and HD 145% are not directly comparable to MSFT 34%. The same applies to JPM and other banks. Use ROIC and sector-specific metrics for those comparisons.
- JPM's FCF, FCF yield, and EV/EBITDA are not meaningful in this template; it is flagged `bank_template=True` with 8 missing metrics. A bank needs net interest margin, efficiency ratio, CET1, P/TBV, and credit-cost analysis.
- Valuation is a screen, not a margin of safety: NVDA's high growth and 28.2 P/E can both be true, but the P/E uses latest fiscal-year net income that may not persist. P/E is computed as current market cap / latest fiscal-year net income, not the mixed-vintage yfinance trailing P/E.
- The score is a rank within eight names; a one-notch change in a metric can reorder companies. Use it to structure the thesis, not to replace judgment.

---

## 6. Limitations and production notes

- yfinance statements are current snapshots with 4–5 years of history, not point-in-time data. Backtesting on them introduces look-ahead and restatement bias.
- No SEC accession numbers or `filed` dates. Production Phase 4 should use DATABANK SEC facts and `filed` dates.
- EPS is a proxy; diluted weighted-average shares are not available here.
- Banks, insurers, and REITs need sector-specific templates.
- The score is cross-sectional within a small, mega-cap-heavy sample.
- No qualitative moat, management, or industry analysis; that belongs in `research/theses/<TICKER>.md` using `_TEMPLATE.md`.
- Market cap and multiples are current, while statement values are fiscal-period values; mismatched vintages are a real source of error.

## 7. Exercises

1. Write a one-page thesis for one company using `research/theses/_TEMPLATE.md`.
2. Add a reverse-DCF sanity check: what growth/margin assumptions justify the current market cap?
3. Replace yfinance with point-in-time SEC facts and add accession-number traceability.
4. Build a sector-neutral score (rank within sector) and compare with the cross-sector score.
5. Add a bank template for JPM using net interest margin, efficiency ratio, CET1, and P/TBV.

---

---

## 8. Extensions from the quant stack

The Phase 4 notebook now builds a cross-sectional fundamental factor feature table and a reverse-DCF implied growth table.

| Ticker | Profitability | Quality | Value | Investment | Size | Composite |
|---|---:|---:|---:|---:|---:|---:|
| NVDA | 1.81 | 1.76 | -0.66 | 0.72 | 1.01 | 0.93 |
| AAPL | 0.74 | 0.71 | -1.50 | 0.00 | 1.36 | 0.26 |
| MSFT | 0.21 | 0.62 | -0.47 | -0.41 | 1.00 | 0.19 |
| PG | -0.47 | -0.95 | 0.38 | 0.58 | -1.00 | -0.29 |
| JNJ | -0.27 | -0.24 | 0.29 | -0.73 | -0.61 | -0.31 |
| XOM | -1.14 | -1.31 | 1.23 | 0.00 | -0.58 | -0.36 |
| HD | -0.89 | -0.60 | 0.73 | -0.04 | -1.19 | -0.40 |
| JPM | NaN | NaN | NaN | NaN | NaN | NaN |

JPM is excluded from the cross-sectional z-score universe because bank fundamentals are not comparable; its feature row remains `NaN` and the exported artifact stays shape `(8, 12)`.

The table is saved to `research/data/fundamental_features_latest.parquet` for later factor work.

The reverse DCF derives its discount rate from the frozen-snapshot yield curve: latest as-of `rf = 4.290%` (`^IRX`), WACC = `rf + 5% ERP = 9.29%`, terminal growth = `min(rf, WACC - 1%) = 4.290%`, explicit forecast = 5 years. Implied 5-year FCF growth: MSFT 25.9%, AAPL 17.4%, NVDA 16.7%, JNJ 14.2%, PG 10.0%, XOM 10.0%, HD 9.6%; JPM is NaN because reported FCF is negative (-$147.8B). These are expectations embedded in current prices, not forecasts.

---

## 9. My quant stack connection

I track the full research stack in [`Quant-Research-Stack.ipynb`](../Quant-Research-Stack.ipynb). This phase is my **fundamental-data and quality/valuation foundation**: it supplies the business-quality, growth, leverage, valuation, and reverse-DCF inputs that feed factor models, portfolio views, and constraints. It connects to factor work in [`06_advanced_lab.md`](06_advanced_lab.md) and portfolio construction in [`05_construction_lab.md`](05_construction_lab.md).

### Built in this phase

- Statement-based ROIC, ROE, margins, FCF, growth, leverage, dilution, valuation multiples, and capital allocation.
- A transparent 0–100 quality score with missing-metric flags.
- The AAPL ROIC recomputation acceptance check and explicit JPM bank incompatibility flag.
- Cross-sectional fundamental factor features (profitability, quality, value, investment, size, composite) exported to Parquet.
- Reverse-DCF implied 5-year FCF growth with explicit WACC, terminal growth, and forecast assumptions.

These cover **quality and valuation factor inputs**, **fundamental factor features**, **reverse DCF**, and **data-quality checks** in the master stack.

### Partial or planned from the stack map

- yfinance statements are current snapshots without SEC `filed` dates or accession numbers; **partial** for point-in-time factor research.
- The composite score and feature table are cross-sectional within eight names and assume the same current-vintage statements; **partial**.
- Sector-neutral features, a bank template for JPM, and point-in-time DATABANK SEC facts with accession traceability are **planned**.
- The quality score and factor features are not yet wired into Phase 5 as views or constraints; **planned**.

### My next experiments from the stack map

1. Replace yfinance statements with point-in-time DATABANK SEC facts and accession-number traceability.
2. Build a sector-neutral score and a bank template for JPM, then compare with the cross-sector score.
3. Feed the fundamental factor features into Phase 5 as views or constraints and test weights and turnover.
4. Write a model card and thesis note for the graduating fundamental model.
