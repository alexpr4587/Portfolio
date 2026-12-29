# Audit resolution table

Status values: `Fixed`, `Mitigated`, `Not fixed (reason)`. Every row has evidence.

| # | Audit item | Status | Resolution | Evidence |
|---|---|---|---|---|
| 1 | Flat 2% rf in SUMMARY/markdown | Fixed | Removed all flat 2% rf claims; documented `^IRX`/`^TNX` dynamic rf per phase. | `scripts/check_consistency.py` `check_risk_free_usage`; `SUMMARY.md` §3; `research/notebooks/Phases/*_lab.md` |
| 2 | Dynamic rf not applied in Phases 4–6 | Fixed | Documented per-phase rf usage; Phase 5/6 use dynamic rf where rf enters Sharpe/factor math. | `SUMMARY.md` §3; `research/notebooks/Phases/05_construction_lab.ipynb`; `06_advanced_lab.ipynb` |
| 3 | Arithmetic contributions sum to cumulative return | Fixed | Arithmetic daily sums labeled “NOT cumulative”; Carino contributions compound to TWR. | `01_portfolio_overview_lab.md` §3.8/Table 9; `SUMMARY.md` §4; `research/results/phase1_overview_metrics.json` |
| 4 | Clustering description wrong | Fixed | Phase 6 hierarchical/spectral K selection reports k=3; no DBSCAN result is produced by the current Phase 6 code/results. | `06_advanced_lab.md`; `research/results/phase6_advanced_metrics.json` clustering |
| 5 | BL prior described as market-cap but equal weights used | Fixed | Phase 5 uses snapshot market-cap weights `π = δΣw_mkt`; equal-weight illustration removed. | `05_construction_lab.ipynb` cells 4–5; `research/results/phase5_construction_metrics.json` `bl_compare` |
| 6 | Scorecard hard-coded Sharpe strings | Fixed | Phase 5 companion and scorecard reference computed results JSON; no hard-coded verdict strings. | `05_construction_lab.md`; `research/results/phase5_construction_metrics.json` |
| 7 | Phase 5 window text mismatch | Fixed | Text matches code: backtest starts 2019-01-01, trailing 252d primary lookback, monthly mode; expanding is alternative. | `05_construction_lab.md`; `config/research_config.yaml` phase5 |
| 8 | Phase 4 valuation table live-data drift | Fixed | Companion 04 regenerated from frozen `phase4_fundamentals_metrics.json`; stale numbers removed. | `docs/build_docs.py --check`; `research/results/phase4_fundamentals_metrics.json` |
| 9 | No unified scorecard verdicts | Fixed | Phase 6 scorecard carries computed verdicts: baseline, value, improvement, p-value, verdict. | `research/results/phase6_advanced_metrics.json` scorecard; `06_advanced_lab.md` |
| 10 | Master “live verification” was static audit | Fixed | Master notebook reads `run_manifest.json` from `scripts/run_all.py`; asserts phase statuses and zero errors. | `scripts/run_all.py`; `research/results/run_manifest.json`; `Quant-Research-Stack.ipynb` cell 4 |
| 11 | Phase 2 winsorisation/market-cap mix wrong | Fixed | Winsorisation audited at 5th/95th; weights are latest drifted canonical weights; Technology dominance reported. | `02_analytics_lab.md` Tables 2–3; `research/results/phase2_analytics_metrics.json` |
| 12 | Stale Partial/Planned cells | Fixed | Removed from companions; `features_status.yaml` and `docs/features_status_generated.md` carry built/partial/planned. | `features_status.yaml`; `scripts/check_consistency.py` `check_features_status` |
| 13 | Kelly “Built” but was mean-variance utility | Fixed | `src/optimizers.py` implements true log-growth fractional Kelly; validated by optimizer tests. | `src/optimizers.py` `fractional_kelly_weights`; `tests/test_optimizers.py` `test_every_optimizer_satisfies_its_constraints` |
| 14 | BL market-cap prior wording | Fixed | Phase 5 uses market-cap prior; `Portfolio-Research.ipynb` is unaudited and not cited as evidence. | `SUMMARY.md` §7 item 14; `05_construction_lab.md` |
| 15 | Phase 6 plot labeled annualised vol proxy | Fixed | Phase 6 volatility plots/tables labeled daily standard deviation; annualized conversions stated separately. | `06_advanced_lab.ipynb`; `06_advanced_lab.md` |
