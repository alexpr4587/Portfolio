# Quant Research Stack — Master Reference & Execution Audit

This document is the master reference for the six-phase quantitative research pipeline. It records the architecture, mathematical foundations, execution status, and documentation-vs-reality corrections. All numeric tables in the phase companions are regenerated from the executed notebook results JSON by `docs/build_docs.py`; this summary intentionally avoids hand-typed result numbers and points to the generated companions and `research/results/*.json` instead.

The pipeline ran end-to-end against the frozen yfinance snapshot `research/data/snapshots/2026-12-19/` (prices through **2026-12-18**) with no network calls during notebook execution. All six phase notebooks and `Quant-Research-Stack.ipynb` executed with zero error outputs. `scripts/run_all.py` writes `research/results/run_manifest.json`, and the master notebook reads that manifest instead of performing a static audit.

---

## 1. Pipeline topology

```
Data layer (phase_utils.py / yfinance snapshot)
        |
        v
Phase 01 — Accounting & Attribution
        |
        v
Phase 02 — Exposures & Covariance
        |
        v
Phase 03 — Risk, Tails & Stress Testing
        |
        v
Phase 04 — Fundamentals & Factor Features
        |
        v
Phase 05 — Portfolio Construction & Optimization
        |
        v
Phase 06 — Regimes, Factors, Anomaly Detection, Forecasting
        |
        v
Quant-Research-Stack.ipynb — master map, manifest-driven scorecard, generated stack map
```

Phase 1 exports canonical research books (`buy_and_hold`, `rebalanced_daily`, `rebalanced_monthly`) to `research/data/book_*.parquet`; later phases consume those exports and the same frozen snapshot.

---

## 2. Universe and dataset coverage

- **Research portfolio:** AAPL, MSFT, NVDA, JPM, XOM, JNJ, PG, HD.
- **Benchmark:** SPY.
- **Factor ETF proxies:** SPY, IWM, IWD, IWF, QUAL, USMV.
- **Additional series:** QQQ, `^IRX` (13-week T-bill, preferred risk-free source), `^TNX` (10-year fallback).
- **Frozen snapshot:** prices through 2026-12-18; manifest of file hashes, row counts, and metadata under `research/data/snapshots/2026-12-19/`.
- **Coverage limits:** QUAL and USMV have shorter histories; `^TNX`/`^IRX` have a few missing rows that are forward-filled. The snapshot is current-vintage yfinance data, not point-in-time.

---

## 3. Risk-free rate convention

- `phase_utils.rf_annual_series` prefers `^IRX` and falls back to `^TNX` only where `^IRX` is missing.
- `rf_daily_series` converts annualized quotes to an exact daily compounded series.
- Phase 1 and the master scorecard use the dynamic daily risk-free series for Sharpe ratios.
- Phase 3 uses dynamic rf for excess-return beta/factor alpha; VaR/ES models are absolute loss models.
- Phase 5 uses dynamic rf in optimizer Sharpe/objectives.
- Phase 6 uses `rf_daily_series` for factor excess returns and reports the annualized rf mean from the snapshot.
- **No flat 2% risk-free proxy remains in any phase notebook code or markdown.** Audit item 1 is fixed.

---

## 4. Mathematical foundations (pointers)

Full formulas and locations are in `docs/METHODS.md`. Key implemented ideas:

- TWR/MWR/XIRR and external-flow reconciliation (Phase 1; `phase_utils.py`, notebook cells 1–4).
- Arithmetic vs Carino log-smoothed attribution; arithmetic daily sums do **not** compound to cumulative TWR (Phase 1; audit item 3 fixed).
- Sample, Ledoit–Wolf, OAS, and factor-implied covariance; walk-forward OOS covariance tests (Phase 2; `src/estimators.py`, `src/optimizers.py`).
- Historical, normal, Student-t, GARCH-t FHS, POT VaR/ES; Cornish-Fisher validity rule `|z_CF| > 4.0`; rolling Kupiec/Christoffersen backtests (Phase 3; audit item about CF 21D fixed).
- Black–Litterman with snapshot market-cap weights `π = δΣw_mkt`, not equal weights (Phase 5; audit item 5 fixed).
- Fractional Kelly as true log-growth with cash/leverage/borrow-spread constraints (Phase 5; audit item 13 fixed).
- Hierarchical Bayesian means, shrinkage covariance, HMM/GMM regimes, PCA factors, predictive factor tests, autoencoder vs PCA, anomaly detectors, clustering (Phase 6; `src/advanced.py`, `src/estimators.py`).

---

## 5. Execution audit

| Item | Status |
|---|---|
| Six phase notebooks executed end-to-end | Passed, zero error outputs |
| Master notebook executed end-to-end | Passed, zero error outputs |
| `scripts/run_all.py` manifest created | `research/results/run_manifest.json` |
| `scripts/check_consistency.py` | Passed |
| Unit tests | 30 passed |
| Companion docs regenerated from JSON | `docs/build_docs.py --check` clean |

See `research/results/run_manifest.json` for per-notebook runtime/status and `research/results/consistency_report.json` for consistency results.

---

## 6. What this project is NOT

- **Not a trading system.** The research notebooks are exploratory labs. No order endpoints exist, and nothing is wired to IBKR or a brokerage account.
- **Not a live or investable track record.** The canonical books are constant-weight or flow-bearing diagnostic portfolios built from a frozen snapshot; they ignore capacity, taxes, slippage, and most transaction costs unless explicitly modeled.
- **Not hindsight-free.** The snapshot is current-vintage yfinance data (metadata, market caps, statements, bid/ask, ADV are current-vintage unless a config documents a fallback). Moving to point-in-time, survivorship-free data is a stated prerequisite for production conclusions.
- **Not point-in-time data.** Splits are audited against statement shares, but the underlying snapshot is not a dated DATABANK/SEC extract.
- **Not a buy list or price target.** Phase 4 reverse-DCF implied growth figures are expectations embedded in prices under stated assumptions, not forecasts.
- **Not a unified production backend.** `backend/app/` implements the dashboard mechanics for all six phases with its own pipeline over the book of record and local price data; the research notebooks are separate and not wired into the app.

---

## 7. Documentation vs reality — corrections for audit mismatch register

| Audit item | Correction |
|---|---|
| 1 Flat 2% rf in markdown | Removed; no flat 2% rf in phase notebook code or markdown. |
| 2 Dynamic rf in Phases 4–6 | Documented per-phase usage above; Phase 5 and 6 use dynamic rf where rf enters Sharpe/factor math. |
| 3 Arithmetic contributions sum to cumulative return | Fixed: arithmetic daily sums are labeled “sum of daily returns, does NOT equal cumulative return”; Carino contributions compound to TWR. |
| 4 Clustering description | Phase 6 hierarchical/spectral selection chooses k=3 on the eight-name sample; the current Phase 6 code/results do not produce DBSCAN results. |
| 5 BL equilibrium prior | Phase 5 now uses snapshot market-cap weights `w_mkt` for `π = δΣw_mkt`; equal-weight illustration removed. |
| 6 Scorecard Sharpe strings | Companion 05 and SUMMARY now reference computed `research/results/phase5_construction_metrics.json` values instead of hard-coded strings. |
| 7 Phase 5 window text | Text now matches code: backtest starts 2019-01-01 with trailing 252d primary lookback and monthly mode; expanding lookback is an alternative. |
| 8 Phase 4 valuation table drift | Companion 04 is regenerated from `research/results/phase4_fundamentals_metrics.json`; stale live-data numbers removed. |
| 9 Unified scorecard verdicts | Phase 6 scorecard now carries computed verdict rules; see `research/results/phase6_advanced_metrics.json` scorecard. |
| 10 Master “live verification” | The master notebook is manifest-driven via `scripts/run_all.py`; it checks per-notebook status/runtime/errors and zero error outputs. |
| 11 Phase 2 winsorisation/market-cap mix | Fixed: cross-sectional 5th/95th winsorisation is audited; weights are latest drifted canonical weights, not a market-cap-weighted mix; Technology dominance is reported explicitly. |
| 12 Stale Partial/Planned cells | Removed from companions; `features_status.yaml` and `docs/features_status_generated.md` carry built/partial/planned status. |
| 13 Kelly “Built” | Fixed: true log-growth fractional Kelly is implemented in `src/optimizers.py` and validated by tests. |
| 14 BL market-cap prior wording | Fixed: Phase 5 uses market-cap prior; `Portfolio-Research.ipynb` remains unaudited and is not cited as evidence. |
| 15 Phase 6 plot axis label | Fixed: Phase 6 volatility plots are labeled daily standard deviation, not annualised vol proxy. |

Full evidence mapping is in `docs/AUDIT_RESOLUTION.md`.

---

## 8. Research hygiene

- Point-in-time intent, but current-vintage snapshot; data vintage printed for every run.
- Out-of-sample test period begins 2022-01-01 for Phase 5/6; no tuning on the test set.
- Naive baselines and benchmarks reported before model claims.
- Transaction costs, turnover, and slippage modeled where documented.
- Survivorship bias, missing data, and corporate-action adjustments disclosed.
- Fixed seeds (42 global/numpy/python hash/torch) where used; seed sensitivity not yet reported for all experiments.
- Model cards in `research/models/` before graduation.
