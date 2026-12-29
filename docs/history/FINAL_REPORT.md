# Final Report — Stage 10 QA

## 1. QA results (what was actually run)

I did **not** provision a brand-new virtualenv or clean clone, so I cannot report that slice. I ran the pipeline in the existing checkout and have the artifacts as evidence:

| Check | Command | Result | Evidence |
|---|---|---|---|
| Unit tests | `python3 -m pytest -q` | 23 passed, 8.4 s | test run |
| Full pipeline (`make run` = `scripts/run_all.py`) | `python3 scripts/run_all.py` | Overall **passed**, all 7 notebooks zero error outputs | `research/results/run_manifest.json` |
| Notebook runtimes | manifest | 01: 14.5 s; 02: 9.0 s; 03: 704.8 s; 04: 8.4 s; 05: 103.9 s; 06: 1955.2 s; master: 6.2 s (total ≈ 46.5 min) | `research/results/run_manifest.json` |
| Consistency checker | `python3 scripts/check_consistency.py --write-report research/results/consistency_report.json` | **PASSED**, 0 errors | `research/results/consistency_report.json` |
| Doc-number check | `python3 scripts/check_doc_numbers.py` | PASSED (16 files scanned, no undocumented numeric tokens) | script run |
| Docs build | `python3 docs/build_docs.py --check` | All six companions match generated output | script run |

Per-notebook runtimes from `research/results/run_manifest.json` (snapshot `2026-12-19`, commit `033faeca`, dirty=true):

- `01_portfolio_overview_lab.ipynb` — passed, 14.53 s, 0 errors
- `02_analytics_lab.ipynb` — passed, 9.03 s, 0 errors
- `03_risk_lab.ipynb` — passed, 704.76 s, 0 errors
- `04_fundamentals_lab.ipynb` — passed, 8.39 s, 0 errors
- `05_construction_lab.ipynb` — passed, 103.90 s, 0 errors
- `06_advanced_lab.ipynb` — passed, 1955.18 s, 0 errors
- `Quant-Research-Stack.ipynb` — passed, 6.23 s, 0 errors

Overall status: **passed**.

## 2. Audit checklist — FIXED / PARTIAL / OPEN

### 2.1 Ten headline issues (audit §1.3)

| # | Issue | Status | Evidence |
|---|---|---|---|
| 1 | Hindsight universe (NVDA/AAPL/MSFT picked knowing they won) | **OPEN** | Still a yfinance current-vintage 8-name universe; survivorship bias documented in `docs/LIMITATIONS.md` and `README.md` "What this project is NOT". |
| 2 | Two different research books (buy-and-hold drifts vs constant weights) | **PARTIAL** | One canonical `book.py` now defines all three modes and is exported/consumed; Phase 3 still uses `rebalanced_daily` as a documented diagnostic; books shown side-by-side in master scorecard. `docs/METHODS.md`, `SUMMARY.md` §2. |
| 3 | Risk-free rate not dynamic everywhere | **FIXED** (documented) | No flat 2% rf remains in code or markdown (`scripts/check_consistency.py` `check_risk_free_usage` passes). Per-phase rf usage documented in `SUMMARY.md` §3; Phase 5/6 use dynamic rf where rf enters Sharpe/factor math. |
| 4 | Most "Built" optimisers are in-sample | **PARTIAL** | Optimisers still use full-sample means; now explicitly labeled in-sample, with walk-forward backtests for 4 simple strategies and block-bootstrap significance tests. `05_construction_lab.md`, `research/results/phase5_construction_metrics.json`. |
| 5 | Phase 5 backtest window text vs code | **FIXED** | Text now matches code: primary 252d trailing from 2019-01-01, monthly; expanding lookback documented as alternative. `config/research_config.yaml` phase5; `05_construction_lab.md`. |
| 6 | Black–Litterman almost a no-op (equal "market" weights) | **PARTIAL** | Now uses snapshot market-cap weights `π = δΣw_mkt`; view sensitivity grid added; posterior still barely moves (views arbitrary). `05_construction_lab.ipynb` cells 4–5; `research/results/phase5_construction_metrics.json` `bl_sensitivity`. |
| 7 | DL/ML failures are setup artefacts | **PARTIAL** | GRU still small/under-trained; conclusions appropriately cautious ("descriptive only", scorecard verdicts); not demonstrated as predictive. `06_advanced_lab.md`, scorecard verdicts. |
| 8 | Cornish–Fisher 21D VaR 27.9% methodology artefact | **FIXED** | 1D 99% CF invalid (`|z_CF|=4.96`); 21D reported as i.i.d.-scaled 12.85% and direct-overlapping 15.15%, not the 27.9% headline. `research/results/phase3_risk_metrics.json`; `03_risk_lab.md`. |
| 9 | Rate-shock stress sign wrong (+200 bp → +11.7%) | **PARTIAL** | Sign problem documented; combined scenario still reported with explicit caveat that it nets a wrong-signed rate effect. `03_risk_lab.md` joint scenario table. |
| 10 | Stale text inside notebooks | **FIXED** | Stale "Partial / Planned" cells removed; companions regenerated from JSON; no flat 2% / "OAS planned" / "no Black–Litterman" contradictions remain. `docs/build_docs.py --check` clean. |

### 2.2 Fifteen mismatch-register items (audit §7)

| # | Item | Status | Evidence |
|---|---|---|---|
| 1 | No literal 2% in SUMMARY §4.4 | FIXED | `check_risk_free_usage` passes; no flat 2% rf in notebooks. |
| 2 | Dynamic rf applied in Phase 4/5/6 | FIXED | Documented per-phase; Phase 5/6 use dynamic rf in Sharpe/factor math. `SUMMARY.md` §3. |
| 3 | Arithmetic contributions sum to cumulative return | FIXED | Arithmetic daily sums labeled "NOT cumulative"; Carino compounds to TWR. `01_portfolio_overview_lab.md` §3.8/Table 9. |
| 4 | Clustering description (K-means/DBSCAN) | FIXED | Phase 6 reports k=3 hierarchical/spectral; no DBSCAN result is produced by current Phase 6 code/results. `06_advanced_lab.md`. |
| 5 | BL equilibrium from market-cap weights | FIXED | Phase 5 uses snapshot market-cap weights. `phase5_construction_metrics.json` `bl_compare`. |
| 6 | Companion 05 backtest Sharpe strings | FIXED | Regenerated from JSON: 1.04 / 1.07 / 0.55 / 0.94 (matches notebook). `05_construction_lab.md`. |
| 7 | Phase 5 "252-day trailing window" | FIXED | Text matches code; expanding documented as alternative. `config/research_config.yaml`. |
| 8 | Companion 04 valuation table drift | FIXED | Regenerated from frozen `phase4_fundamentals_metrics.json`; stale live-data numbers removed. `docs/build_docs.py --check`. |
| 9 | Unified scorecard verdicts | FIXED | Phase 6 scorecard has 28 computed rows with baseline/value/improvement/p-value/verdict. `phase6_advanced_metrics.json`. |
| 10 | Master "live verification harness" | FIXED | Master notebook reads `run_manifest.json`; asserts phase statuses and zero errors. `scripts/run_all.py`; `run_manifest.json`. |
| 11 | Phase 2 winsorisation / market-cap mix | FIXED | Winsorisation audited at 5th/95th; weights are latest drifted canonical; Technology dominance reported. `02_analytics_lab.md` Tables 2–3. |
| 12 | Stale Partial/Planned cells | FIXED | Removed; `features_status.yaml` + `docs/features_status_generated.md` carry built/partial/planned. `check_features_status` passes. |
| 13 | Kelly "Built" | FIXED | True log-growth fractional Kelly in `src/optimizers.py`; validated by optimizer tests. |
| 14 | BL market-cap prior wording | FIXED | Phase 5 uses market-cap prior; `Portfolio-Research.ipynb` unaudited and not cited. `SUMMARY.md` §7 item 14. |
| 15 | Phase 6 plot "annualised vol proxy" | FIXED | Volatility labeled daily standard deviation; annualized conversions stated separately. `06_advanced_lab.md`. |

## 3. Baseline diff (`baseline_before.json` → regenerated outputs)

- Phase 1: TWR 739.57% → 790.67%; MWR/XIRR 30.63% → 31.60%; return 30.71% → 31.67%; vol 29.60% → 29.78%; Sharpe 0.961 → 0.982; MDD −35.69% → −35.54%. Regenerated from re-executed notebooks with final code path; regenerated values are authoritative.
- Phase 3: Cornish–Fisher 21D 99% VaR 27.92% removed (artefact); 1D CF invalid; 21D now 12.85% (i.i.d.-scaled) / 15.15% (direct). Historical 99% VaR stable at 3.59%.
- Phase 5: backtest table expanded from 4 hard-coded rows to 69 computed rows; equal-weight monthly Sharpe 1.04 → 1.09; turnover 2.34 → 3.34 (initial allocation now charged); MDD stable −0.3274; reference model = Ledoit-Wolf HRP.
- Phase 6: scorecard expanded from 6 truncated experiments to 28 computed verdict rows.
- Full details in `docs/CHANGELOG.md` (Stage 10 section).

## 4. What improved

- Reproducible, manifest-driven execution: `scripts/run_all.py` records git commit, snapshot id, package versions, seeds, per-notebook runtime/status/errors, and writes `research/results/run_manifest.json`.
- Master notebook is manifest-driven instead of a static audit; reads `run_manifest.json` and asserts zero errors.
- All six phase companions regenerated from executed results JSON by `docs/build_docs.py`; `--check` confirms no drift; no hand-typed result numbers (`scripts/check_doc_numbers.py` passes).
- Central `config/research_config.yaml` for weights, windows, thresholds, shocks, costs, ERP, seeds, universes; `docs/ASSUMPTIONS.md` generated from it.
- Audit mismatch items 1–15 corrected; Kelly/BL/arithmetic-contribution/CF-21D/stale-text fixes landed.
- Model cards for Phase 1/3/5/6 using one template; `docs/AUDIT_RESOLUTION.md` maps every audit item to status + evidence.
- Tests: 23 pass. Consistency checker passes. Docs build passes.

## 5. What is still limited

- **Universe size:** 8-name research sample plus a 50-name reference config; PCA/HMM/factor conclusions are illustrative, not production estimates.
- **Hindsight bias:** universe selected with knowledge of winners; all backtest/Sharpe numbers are inflated relative to a true out-of-sample skill estimate.
- **Data quality:** frozen yfinance snapshot is current-vintage, not point-in-time; no SEC `filed` dates/accession numbers; survivorship bias present; statements may be restated.
- **In-sample optimisers:** frontier, max-Sharpe, BL, CVaR, cardinality mostly describe the past; only 4 simple rebalancing strategies are walk-forward tested.
- **Black–Litterman:** market-cap prior now used, but views are arbitrary and posterior barely moves; sensitivity shown, not resolved.
- **Rate-shock stress:** combined scenario still nets a wrong-signed rate effect (documented caveat).
- **DL/ML:** models small/under-trained; "returns not predictable" is plausible but not demonstrated by these tests.

## 6. Three highest-value next steps

1. **Point-in-time, survivorship-free data.** Move the research universe to a dated DATABANK/SEC extract with `filed` dates and accession numbers; this is the audit's stated prerequisite before any PCA/HMM/factor conclusion can be trusted (headline issue 1).
2. **Out-of-sample evaluation of Phase 5 advanced portfolios.** Run walk-forward with costs for HRP, BL score-view, CVaR, Kelly, and cardinality vs SPY and equal weight; report probability Sharpe > 0 with multiple-testing correction (headline issues 4, 6).
3. **Market-cap BL with Phase 4 score views and view sensitivity.** Derive BL views from Phase 4 quality/value scores, show the sensitivity grid, and graduate only scorecard-surviving models with model cards to a production interface (headline issue 6; audit next-step 9).
