# Research stack fix report

This report explains, in beginner language, what was broken in the research stack,
what changed, and what the before/after numbers mean. Every number below comes
from the executed notebooks and JSON results in `research/results/`.

The work was done in dependency order on branch `fix/research-major-issues`.
The final clean run passed all tests and all seven notebooks.

## Task 0: safety and baseline

**What was wrong:** Before changing anything, the repository needed a clean
baseline and a map of which notebook produces data used by another notebook.

**What changed:** No code changes. I created branch `fix/research-major-issues`,
copied results to `research/results_before/` (not committed), and recorded the
baseline. The existing test suite had **23 passing tests**.

**What it means:** The baseline copy lets us compare “before” and “after”
numbers. The dependency order is: Phase 1 and Phase 2 produce book/risk inputs;
Phase 4 produces scores used by Phase 5; Phase 6 produces regime covariance used
by Phase 3 and Phase 5 integration data. The master notebook reads all phases.

## Task 1: Phase 3 used a hard-coded correlation guess

**What was wrong:** Phase 3 looked for `phase6_regime_covariance.json`, but
Phase 6 writes `phase6_regime_cov.parquet`. Because the file was never found,
Phase 3 silently used a hard-coded 0.75 correlation for its “correlation spike”
stress test. That guess was not the model’s actual high-volatility regime.

**What changed:** Phase 3 now reads the `high_vol` regime covariance from
`research/results/phase6_regime_cov.parquet`, converts it to a correlation
matrix, keeps Phase 3’s current volatilities, and raises a clear error if the
file, regime, or ticker is missing. The 0.75 fallback was removed.

The resulting 8x8 stress matrix was checked to be symmetric, have ones on the
diagonal, and have a positive smallest eigenvalue (`0.004476`).

**Before/after for the correlation-spike scenario:**

| Scenario | Before annualised volatility | Before 1-day 99% VaR | After annualised volatility | After 1-day 99% VaR |
| --- | ---: | ---: | ---: | ---: |
| Correlation spike | 26.29% | 3.85% | 26.62% | 3.90% |

**What it means:** A correlation spike is the case where diversification stops
working because assets fall together. Using a made-up 0.75 correlation made the
stress loss look smaller than the model’s own high-volatility regime implied.
The after numbers are slightly higher and come from the actual Phase 6 artifact.

**Still unresolved:** This is still a hypothetical stress scenario, not a
forecast. It also uses the current-vintage high-volatility regime, not a
point-in-time historical regime estimate.

## Task 2: notebooks ran in the wrong order

**What was wrong:** The runner executed the notebooks in numeric order
(`01 → 02 → 03 → 04 → 05 → 06 → master`). That meant Phase 3 ran before Phase 6
had written the regime covariance, and Phase 5 ran before Phase 6 integration
outputs existed. Consumers could therefore use stale files from an older run or
fall back to a default.

**What changed:** `scripts/run_all.py` now uses the dependency order:

```text
01 → 02 → 04 → 06 → 03 → 05 → master
```

Phase 1 runs before notebooks that read its book exports. Phase 4 runs before
Phase 5, which uses its scores. Phase 6 runs before Phase 3 (regime covariance)
and before Phase 5 (Phase 6 integration). Phase 2 runs before later phases that
use its analytics.

**What it means:** Every producer now runs before its consumers. A fresh run
does not depend on leftover files from an earlier run.

**Still unresolved:** Correct ordering does not make the data point-in-time. It
only removes the stale-file/fallback problem.

## Task 3: Phase 5 backtest had look-ahead bias

**What was wrong:** The walk-forward backtest gave the strategy today’s
market-cap weights and today’s Phase 4 scores, then used them to trade from
2019. Black-Litterman therefore “knew the future”. The backtest also passed
today’s flat risk-free rate into past rebalances.

**What changed:** Black-Litterman was removed from the walk-forward strategy
list and from every backtest comparison. The static Black-Litterman section
remains, clearly labelled “as of snapshot date, not backtested”. The risk-free
rate is now looked up from the rate known at each rebalance date, not passed as
today’s constant. A new test changes all data after a rebalance date and checks
that the chosen weights on that date do not change.

The backtest table went from **18 strategies / 69 rows** to **17 strategies /
65 rows** because the four Black-Litterman configurations were removed.

**Before/after selected rows, 252-day lookback, monthly mode:**

| Strategy | Before CAGR | Before Sharpe | After CAGR | After Sharpe | What changed |
| --- | ---: | ---: | ---: | ---: | --- |
| Equal weight | 25.04% | 1.09 | 25.04% | 1.09 | unchanged |
| HRP | 16.32% | 0.85 | 16.32% | 0.85 | unchanged |
| Min variance | 12.04% | 0.62 | 12.04% | 0.62 | unchanged |
| Max Sharpe (JS) | 21.22% | 0.889 | 19.88% | 0.853 | lower after using the known-at-date risk-free rate |
| Mean-variance utility | 13.32% | 0.587 | 13.88% | 0.608 | slightly higher after the rate fix |
| Resampled MS | 22.68% | 0.999 | 22.14% | 0.989 | lower after the rate fix |
| Black-Litterman | 36.22% | 1.162 | removed | removed | was invalid because it used future information |

The full 65-row table is in the Phase 5 companion document.

**What it means:** A backtest is only honest if each decision uses information
available on that date. Black-Litterman’s very high before Sharpe was produced
by giving it future market caps and scores, so it should not be presented as a
backtest result. The static BL portfolio can still be shown as a current
snapshot, but not as historical performance.

**Still unresolved:** The static Black-Litterman section still uses the current
snapshot’s market caps and Phase 4 scores. It is labelled as such and is not
backtested.

## Task 4: neural-network forecasts were badly scaled

**What was wrong:** Before the fix, the target was not scaled. Raw-return
targets and randomly initialized output heads produced very large initial
predictions; with the fixed epoch budget, optimization made too little
progress, so training MSE was far above the zero-prediction baseline. This was
not a bug in the inverse transform.

**What changed:** After the fix, the target is standardized with a
StandardScaler fit on the training rows only. Predictions are
inverse-transformed before scoring, and the output heads start at zero. A new
sanity check requires training MSE to be no more than 1.05 times the MSE of
predicting zero. The Phase 6 notebook was rerun in full, and the zero-init
option is now configurable for the diagnostic ablation.

**Before/after training and test errors:**

| Model | Before final-train MSE (bps²) | After full-train MSE (bps²) | Zero-prediction MSE (bps²) | After ratio to zero | Before test RMSE | After test RMSE | Naive RMSE |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| MLP | 137748.91 | 11886.12 | 12609.88 | 0.943 | 0.057120 | 0.016948 | 0.016921 |
| GRU | 269043.91 | 12479.62 | 12609.88 | 0.990 | 0.038063 | 0.016943 | 0.016921 |
| LSTM | 58193.83 | 12472.33 | 12609.88 | 0.989 | 0.142267 | 0.016942 | 0.016921 |

The “before” column is the final-epoch training MSE recorded by the old run.
The “after” column is the full-training MSE used by the new sanity check.

**Prediction spread and MSE versus always predicting the training mean:**

The metrics are averaged across the nine sample assets. The training-mean
baseline uses each asset’s mean return through the initial training end; for
test rows it is the same constant baseline. MSE values are in bps².

| Neural model | Sample | std(pred)/std(actual) | Model MSE (bps²) | Training-mean MSE (bps²) | MSE / training-mean MSE |
| --- | --- | ---: | ---: | ---: | ---: |
| MLP | train | 0.0591 | 29613.63 | 30390.69 | 0.9744 |
| MLP | test | 0.0501 | 33114.64 | 33007.37 | 1.0032 |
| GRU | train | 0.0287 | 30244.15 | 30390.69 | 0.9952 |
| GRU | test | 0.0479 | 33089.28 | 33007.37 | 1.0025 |
| LSTM | train | 0.0250 | 30243.27 | 30390.69 | 0.9951 |
| LSTM | test | 0.0468 | 33086.08 | 33007.37 | 1.0024 |

Neural predictions are nearly constant: across training and test, the
prediction-to-actual standard-deviation ratio is at most 0.0591 and at least
0.0250; they explain only a small share of actual return variability, and the
neural MSE is close to the MSE of always predicting the training mean.

**Zero-init vs no-zero-init ablation (initial SPY training window only):**

Using the same chronological training/validation split and five seeds, the
table records `best_epoch` and the best-state train/validation MSE for each
seed. The no-zero-init diagnostic runs bypass the training-MSE sanity
assertion.

| Model | Seed | Zero-init best epoch | No-zero-init best epoch | Zero-init train MSE (bps²) | No-zero-init train MSE (bps²) | Zero-init val MSE (bps²) | No-zero-init val MSE (bps²) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| GRU | 11 | 60 | 60 | 13514.98 | 13523.91 | 6571.89 | 6638.29 |
| GRU | 23 | 60 | 12 | 13522.31 | 13593.48 | 6572.96 | 6549.71 |
| GRU | 37 | 54 | 60 | 13531.22 | 13576.16 | 6567.91 | 6537.95 |
| GRU | 53 | 59 | 59 | 13542.53 | 13540.09 | 6566.84 | 6565.27 |
| GRU | 71 | 60 | 60 | 13508.02 | 13454.35 | 6574.17 | 6587.19 |
| LSTM | 11 | 60 | 60 | 13521.37 | 13566.98 | 6566.30 | 6665.03 |
| LSTM | 23 | 60 | 32 | 13535.01 | 13590.88 | 6582.35 | 6579.12 |
| LSTM | 37 | 54 | 37 | 13496.03 | 13662.84 | 6588.90 | 6594.44 |
| LSTM | 53 | 59 | 43 | 13511.78 | 13571.46 | 6577.07 | 6555.90 |
| LSTM | 71 | 59 | 51 | 13505.48 | 13575.04 | 6600.84 | 6564.20 |
| MLP | 11 | 2 | 20 | 13621.14 | 13139.28 | 6619.46 | 6542.19 |
| MLP | 23 | 1 | 60 | 13621.53 | 10980.44 | 6615.90 | 7046.89 |
| MLP | 37 | 35 | 42 | 12128.61 | 11648.88 | 6562.88 | 6484.27 |
| MLP | 53 | 44 | 48 | 11970.92 | 11919.27 | 6476.20 | 6560.46 |
| MLP | 71 | 1 | 8 | 13621.41 | 13480.44 | 6616.19 | 6687.60 |

**What it means:** The neural models now learn the target at the right scale.
Their test RMSE is close to the naive random-walk baseline, but still slightly
worse. That is the honest result: the bug is fixed, but the neural models do not
beat the simple baseline.

**Still unresolved:** The neural models still do not beat naive. The
predictions are nearly constant, so the models add little information over
always predicting the training mean. The project still uses one train/test
split and one initialization variant, so this is not evidence about all
periods or all seeds.

## Task 5: generated companion documents dropped results

**What was wrong:** The generator wrote all six companion titles as “Phase 1”,
left several tables empty or filled with `None`, and omitted most Phase 6
scorecard and volatility rows. It could also silently write blanks when a JSON
key was missing. The README reported NVDA’s target weight (12%) instead of its
actual latest buy-and-hold weight. `SUMMARY.md` also claimed DBSCAN results that
do not exist.

**What changed:** `docs/build_docs.py` now fails with `MissingKeyError` when an
expected key is missing, refuses empty tables, rejects blank/`None` cells, and
renders every result row. The generated documents now include:

- Phase 6: all **28** scorecard rows (**9** survives, **19** failed), all **5**
  volatility models, and all **45** asset/model volatility rows.
- Phase 3: all **16** component-VaR rows (8 assets x 2 confidence levels) and
  all **5** factor-attribution rows.
- Phase 5: all **65** backtest rows and all **8** Black-Litterman weight rows.
- Phase 4: all **10** scored tickers.
- Phase 1: all **8** universe tickers.

Discount and growth grids now show one decimal, such as `7.0%` and `2.5%`.
Real “not applicable” bank metrics show `n/a`, not a fake number. The README now
reports NVDA’s actual latest weight of **54.96%**, not the 12.00% target.
The false DBSCAN claim was removed from `SUMMARY.md`, `docs/AUDIT_RESOLUTION.md`,
and `docs/FINAL_REPORT.md`.

**What it means:** The companion documents are generated from executed JSON.
They no longer hide missing results, and a missing key causes a visible failure
instead of a blank table. The README now describes the portfolio that actually
exists.

**Still unresolved:** The documents are only as accurate as the JSON results
they read. They are not independent evidence.

## Task 6: final clean run

**What was run:**

```text
/usr/bin/python3 -m pytest -q
/usr/bin/python3 scripts/run_all.py --timeout 2400
/usr/bin/python3 docs/build_docs.py
/usr/bin/python3 docs/build_docs.py --check
/usr/bin/python3 docs/build_readme.py
/usr/bin/python3 scripts/check_consistency.py --write-report research/results/consistency_report.json
```

**Results:**

- Tests: **31 passed** in 8.84s.
- Full notebook run: **all 7 notebooks passed**, with zero error outputs and the
  frozen `2026-12-19` snapshot.
- Runtimes: Phase 1 14.52s, Phase 2 9.21s, Phase 4 8.13s, Phase 6 1867.01s,
  Phase 3 703.15s, Phase 5 95.83s, master 6.25s.
- `docs/build_docs.py --check`: **ALL COMPANIONS MATCH**.
- `docs/build_readme.py`: **Wrote README.md**.
- `scripts/check_consistency.py`: **PASSED (0 errors)**.

**What it means:** The stack now runs from a clean start in the correct order,
regenerates its documents from the new results, and passes its tests and
consistency checks.

## Limits I did not fix

These are project design limits, not bugs that were hidden by the fixes:

1. **The eight stocks were picked with hindsight.** The sample is AAPL, HD, JNJ,
   JPM, MSFT, NVDA, PG, and XOM. They were chosen knowing how they performed,
   so the results are illustrative rather than a realistic ex-ante universe.
2. **The data is not point-in-time.** The frozen snapshot is current-vintage
   data. Historical fundamentals, market caps, and metadata are not reconstructed
   as they were known on each historical date.
3. **There is only one train/test split.** Phase 5 and Phase 6 use a single
   out-of-sample period starting in 2022. There is no multiple-split or
   walk-forward model-selection evidence.

Other honest caveats remain visible in the results: Black-Litterman is a static
snapshot rather than a backtest, factor data use proxies rather than official
Fama-French quality/investment series, and most Phase 6 scorecard experiments
fail their out-of-sample tests.

## Commits

| Task | Commit | Summary |
| --- | --- | --- |
| 1 | `31b711d` | Phase 3 reads Phase 6 high-vol regime covariance |
| 2 | `a3c4eab` | Run research notebooks in dependency order |
| 3 | `1842f55` | Remove look-ahead bias from Phase 5 walk-forward backtest |
| 4 | `1c3c4a6` | Fix Phase 6 neural target scaling and training sanity check |
| 4 follow-up | `8108e2d` | Configurable zero-init output and training-MSE check for Phase 6 neural models |
| 5 | `7c3c7ab` | Fix generated phase companions and README results |
| 5 follow-up | `f5f172a` | Align generated companion number formatting with consistency checks |
| 6 | `4081d1e` | Final clean run of research notebook stack |
