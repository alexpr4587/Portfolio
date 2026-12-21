# Changelog

Changes are listed by stage with the audit item number resolved, where applicable.

## Stage 7 (prior, completed)
- Phase 5 consumes Phase 6 hierarchical-Bayes artifacts and records `phase6_integration` in metrics JSON (resolves audit item 9 partially).
- Provenance checks pass: Bayesian means/covariance reproduce Phase 6 exports; max difference `0.00e+00`.
- Regime stress diagnostics added; causal HMM regime covariance forecast loses to unconditional (`p = 5e-10`).
- `05_construction_lab.md`, `phase5_construction_2026-12-19.md` updated; HRP reference weights unchanged.
- All 23 unit tests pass.

## Stage 8 (prior, completed)
- Added `scripts/run_all.py`: manifest-driven runner for phase notebooks plus master notebook; writes `research/results/run_manifest.json` with git commit, snapshot id, package versions, seeds, per-notebook runtime/status/errors.
- Added `scripts/check_consistency.py`: snapshot, book-mode, dynamic rf, no flat 2% rf, doc-number reconciliation, and `features_status.yaml` validation.
- Added `scripts/render_features.py` and `features_status.yaml` (95 items; built/partial/planned).
- Rewrote master notebook cell 1 (data vintage), cell 4 (manifest audit), cell 5 (all canonical books scorecard), cells 10–15 (generated stack map from YAML).
- Added Makefile targets `setup`, `snapshot`, `run`, `smoke`, `test`, `docs`, `check`, `check-ci`, `verify`.
- Added `.github/workflows/research.yml` for pytest, consistency checker, and runner smoke test.

## Stage 9 (this stage)
- Moved hard-coded research parameters into `config/research_config.yaml`; `phase_utils.py` exposes `RESEARCH_CONFIG`.
- Added `docs/build_docs.py` and `docs/templates/phaseN.md.tmpl` to regenerate all six companion `.md` files from results JSON; `--check` verifies no drift.
- Added `docs/build_readme.py` to fill README cheat-sheet numbers from executed results JSON.
- Added `docs/build_docs.py --assumptions` generating `docs/ASSUMPTIONS.md` from `config/research_config.yaml`.
- Added `docs/METHODS.md`, `docs/LIMITATIONS.md`, `docs/GLOSSARY.md`, `docs/CHANGELOG.md`, `docs/AUDIT_RESOLUTION.md`.
- Rewrote `SUMMARY.md` and `README.md`; fixed audit mismatch register items 1–15.
- Added model-card template and cards for Phase 1, 3, 5, 6.
- Verification: `pytest -q` 23 passed; `run_all.py` overall passed; `check_consistency.py` passed; `build_docs.py --check` clean.

## Stage 10 — Final QA / baseline diff

`baseline_before.json` (Stage 0 extraction) vs regenerated `research/results/*.json`:

- Phase 1: TWR 739.57% → 790.67%; MWR/XIRR 30.63% → 31.60%; annualised return 30.71% → 31.67%; vol 29.60% → 29.78%; Sharpe 0.961 → 0.982; MDD −35.69% → −35.54%. Cause: regenerated from re-executed notebooks with the final code path; regenerated values are authoritative and now embedded in results JSON + regenerated companions.
- Phase 3: Cornish-Fisher 21D 99% VaR 27.92% (methodology artefact) removed/replaced; 1D 99% CF now invalid (`|z_CF|=4.96`); 21D reported as i.i.d.-scaled 12.85% and direct-overlapping 15.15%, not the 27.92% headline. VaR/ES table otherwise stable (historical 99% VaR 3.59% both).
- Phase 5: backtest table expanded from 4 hard-coded rows to 69 computed rows (all strategies × lookbacks × modes × cost grid). Equal-weight monthly Sharpe 1.04 → 1.09; turnover 2.34 → 3.34 (initial allocation now charged); MDD stable −0.3274. Reference model = Ledoit-Wolf HRP (was previously unstated).
- Phase 6: scorecard expanded from 6 truncated experiments to 28 computed rows with baseline/value/improvement/p-value/verdict; PCA/loading stability, factor predictive OOS, HMM, Bayes means, GARCH/DCC, autoencoder vs PCA, anomaly detectors, clustering all now computed verdicts.
- Execution: all 7 notebooks zero error outputs (baseline already 0 errors; now also manifest-recorded with runtimes and git commit).

