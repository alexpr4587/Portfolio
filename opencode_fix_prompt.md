# Task: fix the major problems in my Quant Research Stack

## Context
This is a RESEARCH AND LEARNING project, not a production or trading system. I am a beginner in quantitative finance. I want correct, honest, simple fixes. Do NOT add production engineering: no new services, frameworks, databases, data vendors, CI, or large refactors. Do not touch `backend/` or `frontend/`.

Layout (verify it before assuming anything):
- `research/notebooks/Phases/01..06_*_lab.ipynb` and their `*_lab.md` companions
- `research/notebooks/Quant-Research-Stack.ipynb` (master notebook)
- `src/`, `phase_utils.py`, `research/config/`
- `scripts/run_all.py`, `scripts/check_consistency.py`
- `docs/build_docs.py`, `docs/build_readme.py`
- Frozen data: `research/data/snapshots/2026-12-19/`
- Outputs: `research/results/`

## Rules (always apply)
1. Never invent, hand-type, or guess a result number. Every number must come from code you ran.
2. Never make a check pass by weakening or deleting an assert or test, lowering a threshold, catching and hiding an error, or adding a silent fallback.
3. Do not tune anything on the test period (2022 onwards). A model that still loses after a bug fix is a valid result. Report it.
4. No network calls. Use only the frozen snapshot. Do not rebuild or modify it.
5. Never print or `cat` a whole `.ipynb` (saved outputs will flood your context). Read cell sources with a small `nbformat` script, and only the cells you need. Edit notebooks with `nbformat`, keeping all other cells unchanged.
6. Do not edit generated `.md` files by hand. Fix the generator and regenerate.
7. One task at a time, in order. After each: run its acceptance check, show me the evidence, commit, then continue.
8. If something I describe below does not match the code, STOP that task, tell me what you found, and do not force a fix.
9. Long runs: Phase 3 takes about 12 minutes and Phase 6 about 33. Run them in the background with a log file (`nohup ... > logs/x.log 2>&1 &`) and check the log, so your command does not time out.

## Task 0: safety and baseline (no code changes)
- Run `git status`. If there are uncommitted changes, show them and ask me before committing.
- Create branch `fix/research-major-issues`.
- Copy `research/results/` to `research/results_before/` (do not commit the copy).
- Run the existing tests and record pass/fail.
- Read `scripts/run_all.py` and map which phase READS files that another phase WRITES. Show the dependency list.
- Write a short plan and wait for my "go".

## Task 1: Phase 3 ignores the Phase 6 regime covariance
Problem: Phase 3 looks for `research/results/phase6_regime_covariance.json`, but the Phase 6 notebook writes `phase6_regime_cov.parquet`. Phase 3 therefore falls back to a hard-coded 0.75 correlation.
Fix:
- Inspect the parquet schema first (columns, regimes, annualised or daily, ticker order).
- Load the `high_vol` regime for the 8 sample tickers, using its CORRELATION structure with Phase 3's current volatilities (the scenario is a correlation spike).
- Remove the 0.75 fallback. Raise a clear error if the file, regime, or a ticker is missing.
Accept when: the Phase 3 output names the Phase 6 file as its source, the 8x8 matrix is symmetric with ones on the diagonal and no negative eigenvalues, and you show the stress VaR before and after.

## Task 2: run order
Fix `scripts/run_all.py` so every producer runs before its consumers. Phase 6 must run before Phases 3 and 5. Keep any other dependency you found in Task 0 (for example Phase 1 books and Phase 4 scores). If there is a circular dependency, stop and explain it.
Accept when: you show the old order, the new order, and why.

## Task 3: look-ahead bias in the Phase 5 backtest
Problem: the walk-forward `StrategyContext` receives today's market-cap weights and today's Phase 4 scores, then uses them to trade from 2019. The Black-Litterman backtest result is therefore invalid.
Fix (keep it simple):
- Remove Black-Litterman from the walk-forward strategy list and every backtest comparison.
- Keep the static Black-Litterman section, clearly labelled "as of snapshot date, not backtested".
- Do NOT invent historical market caps or scores.
- Then audit every other input of `StrategyContext` for future information, including `risk_free_annual` (today's rate) and `score_z`. If an optimiser uses today's rate on past dates, pass it the rate known at each rebalance date.
- Add a test: changing all data AFTER a rebalance date must not change the weights chosen on that date, for every backtested strategy.
- Update hard-coded strategy and configuration counts in text so they are computed from the lists.
- Phase 5 calls HRP the "reference model". Reword it to say the choice is for lower volatility, and show its Sharpe next to equal weight's.
Accept when: the new test passes and you show the before/after primary table (252d, monthly).

## Task 4: neural networks in Phase 6 fail a sanity check
Problem: MLP, GRU and LSTM have training error far larger than simply predicting zero. This suggests a bug, not evidence about deep learning.
Fix:
- First DIAGNOSE and tell me the cause, with numbers: target scale, feature scaling, inverse transform, loss units, shapes and alignment, learning rate.
- Then make the smallest fix. Fit any scaler on training data only, and invert predictions before scoring.
- Add a check: on training data, each model's MSE must be at most 1.05 times the MSE of predicting zero, in the same units.
- Run a one-asset, one-seed smoke test before the full run.
Accept when: you show training MSE, test RMSE and naive RMSE before and after. Do not keep changing settings to beat the naive baseline.

## Task 5: the companion documents drop results
Fix the generator (`docs/build_docs.py`), not the `.md` files:
- All six titles say "Phase 1". Use the right phase number.
- Phase 6: include ALL scorecard rows (survived and failed) and all volatility models. The survivors are currently missing.
- Fill the empty or "None" tables: Phase 1 universe, Phase 2 walk-forward and interpretation, Phase 3 component VaR and factor betas, Phase 4 tickers, Phase 5 weights and Black-Litterman.
- Show discount and growth grids with one decimal (2.5%, not 2%).
- Make the generator FAIL when an expected key is missing, instead of writing blanks or dashes. Real "not applicable" values (bank metrics) should say "n/a".
- In `docs/build_readme.py`, the README reports NVDA's latest weight as 12% (the target). Use the actual latest buy-and-hold weight.
- `SUMMARY.md` mentions DBSCAN results. Check whether DBSCAN exists; if not, remove the claim.
Accept when: a test confirms no blank tables or "None" tickers, and the Phase 6 row count equals the JSON scorecard length.

## Task 6: final clean run
- Run all tests, then `scripts/run_all.py` in the fixed order, then `docs/build_docs.py`, `docs/build_docs.py --check`, `docs/build_readme.py` and `scripts/check_consistency.py`.
- Commit code and regenerated outputs that the repo already tracks.
- Write `research/FIX_REPORT.md` for a beginner: for each task, what was wrong, what changed, before/after numbers, what it means in plain words, and anything still unresolved.
- Include these limits that you did NOT fix: the 8 stocks were picked with hindsight, the data is not point-in-time, and there is only one train/test split.

Start with Task 0 only.
