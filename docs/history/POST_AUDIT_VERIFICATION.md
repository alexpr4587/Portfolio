# Portfolio OS — Post-Audit Independent Verification (2026-12-23)

Second audit: independent verification of the first remediation pass, remaining
mathematical inconsistencies, and a trust assessment per module.

No new features and no frontend redesign were made. The only code added beyond
verification helpers is the NAV reconciliation diagnostic (explicitly requested)
and the fixes listed in §2.

## Evidence legend

| Mark | Meaning |
|---|---|
| **I** | Implemented (code change exists) |
| **T** | Unit-tested (repo test suite) |
| **IV** | Independently verified outside the implementation's own tests (re-derived by hand or against NumPy/SciPy/sklearn/CVXPY) |
| **IT** | Integration-tested (through the FastAPI route, a real SQLite file, or a copy of the production database) |
| **RB** | Verified against real broker data (actual IBKR-synced records; **no live gateway session succeeded this round**) |

These are not interchangeable. In particular, a passing unit test is not evidence
that a metric is correct on the real book, and no module is called production-ready
on the strength of tests alone.

---

## 1. Verification results for every previous finding

| ID | Finding (first audit) | Status | Independent evidence |
|---|---|---|---|
| C-1 | Cash-flow direction/sign | I · T · IV | Fixture: withdrawal `+500 Type=Withdrawals`, `-250` in a Deposits row, debit interest `-7.25` → `withdrawal 500`, `withdrawal 250`, `interest -7.25`. **A gap remained**: `-250` was still booked as a deposit (text check preceded the sign). Fixed and re-verified in this round. |
| C-2 | Derivative identity (`con_id`) | I · T · IV · IT | Two AAPL options (con_id 111/222) now both persist. Migration on a copy of the production DB preserved all 21 position rows and rebuilt the unique index. |
| C-3 | Same-day position replacement | I · T · IV | Upsert {AAA,BBB} then {AAA} → only AAA remains. Statement-imported rows are preserved. |
| H-1 | Account selection / ambiguous import | I · T · IV | Two accounts with a newer paper snapshot → paper is selected. Import without account id and two accounts → `ValueError`; with `account_id` → succeeds. |
| H-2 | Sync error cause / last success | I · T · IV | Timeout against 127.0.0.1:4003 now reads `TimeoutError` instead of an empty string. `/api/status` exposes `last_successful_sync`; the Data view shows attempt/success/freshness. |
| H-3 | Annualisation / VaR horizon | I · T · IV · IT | 4 snapshots over 12 days: annualised return 341.5189% (= 1.05^(365.25/12)−1), frequency 91.3125, VaR horizon 4 days. See §3. |
| H-4 | Single-snapshot zeros | I · T · IV · IT | One snapshot → `current_drawdown=None`, `simple_return=None`, `monthly_returns=[]`, `annual_returns=[]`. |
| H-5 | Return alignment / PSD covariance | I · T · IV | Aligned matrix equals an independently built price-first reference exactly (max diff 0.0, no NaN); covariance min eigenvalue > 0. Pairwise-complete covariance can be indefinite (−3.304) while the aligned one is PD. |
| H-6 | Benchmark window / cache density | I · T · IV | Benchmark starting after the portfolio window → `benchmark_aligned=false`, `excess_return=None`, note added. Two-point cache is rejected as coverage. |
| H-7 | `capital_contributed` period scope | I · T | 1M window on a 3-snapshot book → 50, not 150. |
| H-8 | Multi-currency warnings | I · T · IV | EUR position in a USD account → explicit warnings in overview and analytics. No conversion is claimed. |
| H-9 | Migrations | I · T · IV · IT | Production copy: `user_version` 0→1, `journal_entries` created, row counts identical, `integrity_check=ok`. |
| H-10 | Wrong-account import | I · T · IV | Same as H-1. |
| M-1 | Commission in synced net amount | I · T · IV | BUY 10×100 with −1.5 → −1001.5; SELL → +1098.5. |
| M-2 | Multiplier cost basis / short return | I · T · IV | Option 2×5×100 → cost basis 1000, unrealised return 0.2; short return `(cost−price)/cost`. |
| M-3 | Infeasible weight cap | I · T | `max_weight=0.1` with 2 assets → note "infeasible" and `effective=1.0`. |
| M-4 | `ending cash` on NAV rows | I · T | Imported snapshots carry cash 5000/5500. |
| M-5 | Parenthesised negatives | I · T | `"(1,234.56)"` → −1234.56. |
| M-6 | Adjusted vs raw price splicing | I · T | A raw position mark no longer overrides adjusted closes in the same series. |
| M-7 | Duplicate transaction sources | Open | Sync exec ids and statement synthetic ids are separate namespaces. Not used in P&L. |
| M-8 | PCA crash on constant column | I · T · IV | Constant column (std 6.9e-18) → explicit reason. The first guard used `== 0` and did not trigger; tolerance fixed this round. |
| M-9 | `benchmark_prices` doubles as holdings cache | Open (documented) | It is also the intended backfill mechanism (§5). |
| M-10 | Static classifier / empty `instrument_meta` | Open | Production `instrument_meta` has 0 rows; sectors remain Unclassified. |
| M-11 | Journal thesis model / hosts Phase-6 | Open | Unchanged. |
| M-12 | NAV reconciliation | I · T · IV · IT | New `queries.reconcile_snapshot`, exposed in `/api/overview`. See §6. |
| M-13 | Flow timing assumption | Documented | In `/api/risk` notes and `docs/LIMITATIONS.md`. |
| M-14 | No auth on writes | Open | Deployment-dependent. |
| M-15 | Paper guard disabled in `.env` | Open | `REQUIRE_PAPER=false`, live gateway configured. |
| M-16 | OAS normalisation | I · T · IV | Now uses the ML covariance assumed by the OAS intensity; matches sklearn exactly (5 shapes, max cov diff 8.5e-22). |
| M-17 | No frontend/API tests | Partial | API route tests added (all read endpoints, journal CRUD, exports). Sync/upload routes and the frontend are untested. |
| L-1 | Overview warning on success | I | Uses the stored `ok` status. |
| L-2 | Portfolio "gross" total | I | Footer sums absolute market values. |
| L-3 | Stale Settings notice | I | Text updated. |
| L-4 | Hard-coded "1-day" VaR label | I | Horizon derived from the data. |
| L-5 | Stale `running` sync rows | I | Closed as `error` on startup. |
| L-6 – L-11 | Weekend dating, UTC labels, stale docstrings, month clamp, EWMA seed, zero-variance guards | Open / LOW | See §9. |

---

## 2. New findings from this verification round

| ID | Severity | Finding | Resolution |
|---|---|---|---|
| N-1 | **CRITICAL** | Cash-flow fix incomplete: a negative amount in a "Deposits" row stayed a deposit (direction text checked before sign). | Fixed: explicit withdrawal text → neg. amount → section text. Re-verified. |
| N-2 | MEDIUM | OAS used the unbiased (n−1) covariance with an intensity derived for the ML covariance; the estimate was inflated by n/(n−1). | Fixed (ddof=0) and verified against sklearn. |
| N-3 | MEDIUM | PCA guard failed on floating-point "constant" columns (std ≈ 7e-18 ≠ 0). | Fixed with a scale-relative tolerance; test added. |
| N-4 | LOW | Live account NAV identity leaves a small unexplained residual (redacted). | Reported, within tolerance. Likely asynchronous snapshot capture or rounding. |
| N-5 | MEDIUM | Complete-case alignment is correct but data-hungry: 35% missingness across 4 assets leaves 25 usable returns. | Documented limitation; EM/matrix completion is a future option. |
| N-6 | **HIGH (operational)** | The deployed service predates the remediation; it serves old code and the production DB has not been migrated. | See §8. Requires a restart (with approval). |
| N-7 | **HIGH (operational)** | Both IBKR gateways are unavailable; the live gateway is stuck in a 2FA timeout loop. | See §7. External, requires user action. |
| N-8 | LOW | The claimed "448%" annualisation does not follow from the stated formula. | §3: the correct value is 341.52%. |
| N-9 | LOW | `analytics.benchmark_returns` still returns unaligned per-symbol returns (now unused by the app). | Left with a documented warning in `return_histories`. |
| N-10 | LOW | Sortino is not implemented anywhere in the dashboard. | Only Sharpe (rf = 0) is reported. |
| N-11 | LOW | EWMA seeds from the first-window variance and then recurses over the same observations. | Convention-dependent; documented, not changed. |

---

## 3. The annualisation discrepancy (341% vs 448%)

Exact evaluation:

```
1.05 ** (365.25/12) = 1.05 ** 30.4375 = 4.415188912404
annualised          = 341.5189 %
```

The 448% figure would require an exponent of 34.8657, i.e. **10.4759 days**
instead of 12 (for reference, `1.05 ** (365/10.5) = 445.2%`). The formula as
written produces 341.52%; 448% appears to be an arithmetic slip in the exponent.

Established conventions in the implementation:

| Question | Answer |
|---|---|
| Calendar or trading days? | Calendar days. `elapsed_years = (last_date − first_date).days / 365.25`. |
| Geometric or arithmetic? | Geometric: `growth ** (1/elapsed_years) − 1`. Arithmetic only appears in Sharpe's numerator (mean return). |
| Irregular intervals? | Annualisation is independent of how many snapshots occurred; the frequency used for volatility is estimated as `n_returns / elapsed_years`, and the VaR horizon is the median calendar gap. Returns themselves are not resampled or weighted by interval length. |
| Volatility frequency? | `σ_period × √(n_returns/elapsed_years)`. Statistically appropriate as a first-order estimate, noisy for small samples; it converges to 252 for a year of daily trading data. |
| Sharpe / Sortino conventions? | Sharpe = `mean(returns) × frequency / annualised vol`, risk-free rate 0, same returns in numerator and denominator. **Sortino is not implemented.** |
| VaR/ES horizon labels? | `horizon_days` = median snapshot gap in calendar days. VaR/ES are per observation and are **not** scaled, so with irregular gaps they mix horizons. |

Deterministic reference tests were added in `tests/test_backend_annualization.py`
(regular daily, 5% over 12 days, irregular spacing, invariance to snapshot count,
degenerate inputs) plus an integration assertion in `tests/test_backend_risk_book.py`.
They were derived from the definitions, not from the implementation's output.

---

## 4. OAS and covariance consistency

| Check | Result |
|---|---|
| OAS vs `sklearn.covariance.OAS` (5 shapes incl. n<p) | Exact: max covariance difference `8.5e-22`; identical shrinkage |
| OAS eigenvalues | Positive in every case, including 4 observations × 10 assets |
| Sample covariance convention | `sample_covariance` default `ddof=1`; OAS explicitly uses `ddof=0` (matching the intensity's derivation) |
| Min-variance vs CVXPY (10 random PSD matrices, random feasible caps) | max &#124;Δw&#124; `6.3e-13`; worst constraint violation `2.2e-16` |
| Risk parity vs reference ERC (10 matrices) | Worst risk-contribution spread `5.6e-13`; weights sum to 1 |
| HRP (20 matrices) | 0 violations of long-only/normalisation |
| Capped-simplex projection vs CVXPY | `3.3e-16` |
| Pairwise-complete covariance vs aligned | Pairwise min eigenvalue **−3.304** (indefinite) on a gappy 4-asset example; aligned covariance min eigenvalue **+4.956** (PSD) |
| Invalid matrix reaching the optimiser | None observed: OAS output is PD in all tests; aligned matrix has no NaN |

Remaining inconsistency: the OAS implementation omits the `2/p` terms of
Chen et al. Eq. 23, following sklearn's large-p approximation. This is now
documented in the docstring (LOW).

---

## 5. Data and historical coverage (12 holdings)

Window 2024-01-01 → 2026-12-21. "Lake" = DATABANK daily bars (adjusted),
"Cache" = `benchmark_prices` (adjusted), "Book" = position marks (unadjusted).
Missing % is against weekday counts, so ~4% is exchange holidays, not gaps.

| Symbol | Class | Lake | Cache | Book | First | Last | N | Missing % | Max gap (d) | Convention | Correlation (≥21) | Optimiser (≥61) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ADBE | stock | 745 | 0 | 1 | 2024-01-02 | 2026-12-18 | 745 | 3.7 | 4 | adjusted | yes | yes |
| AMZN | stock | 745 | 0 | 1 | 2024-01-02 | 2026-12-21 | 745 | 3.9 | 4 | adjusted | yes | yes |
| META | stock | 745 | 0 | 1 | 2024-01-02 | 2026-12-21 | 745 | 3.9 | 4 | adjusted | yes | yes |
| GOOGL | stock | 745 | 0 | 1 | 2024-01-02 | 2026-12-21 | 745 | 3.9 | 4 | adjusted | yes | yes |
| ISRG | stock | 745 | 0 | 1 | 2024-01-02 | 2026-12-21 | 745 | 3.9 | 4 | adjusted | yes | yes |
| QQQ | etf | 0 | 2 | 1 | 2026-12-07 | 2026-12-08 | 2 | 0.0 | 1 | adjusted | no | no |
| SOXX | etf | 0 | 0 | 1 | – | – | 0 | 100 | – | none | no | no |
| SPMO | stock* | 0 | 0 | 1 | – | – | 0 | 100 | – | none | no | no |
| VUG | etf | 0 | 0 | 1 | – | – | 0 | 100 | – | none | no | no |
| V | stock | 0 | 0 | 1 | – | – | 0 | 100 | – | none | no | no |
| SPGI | stock | 0 | 0 | 1 | – | – | 0 | 100 | – | none | no | no |
| PGY | stock | 0 | 0 | 1 | – | – | 0 | 100 | – | none | no | no |

\* SPMO is an ETF misclassified by the static allow-list (see M-10).

Eligibility today: **5 of 12** names. The 5 lake names have essentially complete
daily history (largest gap = a weekend/holiday).

**Recovering the seven excluded holdings.** Tested in a copy of the production
DB (production untouched): `benchmarks.get_benchmark_series` fetched 265 daily
adjusted closes for each of V, QQQ, SOXX, SPMO, VUG, SPGI and PGY from yfinance
(the same code path as `GET /api/benchmarks/status?symbol=<S>&days=400`). With
those cached, `build_construction` covered **12/12 holdings, 249 common
observations**, condition number 149.7, and no exclusions. No code change is
needed for the backfill; it is a data operation that should be run knowingly
(it writes adjusted closes into `benchmark_prices`).

The construction endpoint never presents the subset as the whole book: it
returns `book_coverage` (included value, share, holdings) and the UI labels the
current weights as renormalised over the included universe.

---

## 6. NAV reconciliation

`queries.reconcile_snapshot` checks `NAV = cash + Σ market values + accrued cash`,
computing futures P&L separately because futures are not assets (their margin is
in cash). Results on the production book (read-only):

| Account | NAV | Cash | Equity/ETF MV | Accrued | Futures unrealised | Expected NAV | Residual | Status |
|---|---|---|---|---|---|---|---|---|
| DU_PAPER_REDACTED (paper) | redacted | redacted | redacted | redacted | redacted | redacted | **0.00** | ok — `futures_pnl_in_cash` |
| U_LIVE_REDACTED (live) | redacted | redacted | redacted | redacted | redacted | redacted | redacted | ok (within tolerance) |

The paper account reconciles exactly when futures P&L is **not** added: it is
already inside cash (variation margin). Adding it would create a large error.
The live account has a small unexplained residual (N-4).

**Against an IBKR Activity Statement:** no statement file exists in the
repository or data directory, so an exact line-by-line statement reconciliation
could not be performed. Components that a statement reconciliation would need
and that are currently missing: dated NAV history, deposits/withdrawals,
dividends/interest, commissions, and FX conversions for non-USD instruments.
The path to do it later: import a statement (Overview → Import statement) and
compare its NAV rows with the local snapshots per date; the importer already
writes both into the same tables. This is not claimed as done.

Currency: both accounts are USD and all current positions are USD. Accrued
interest is present (`accrued_cash` redacted on the paper account). Commissions
are included in transaction net amounts (M-1). Multipliers are applied for
cost basis (M-2).

---

## 7. IBKR connectivity diagnosis

Evidence from `docker logs ibgateway-live`:

```
IBC: detected dialog entitled: Second Factor Authentication; event=Opened
IBC: Duration since login: 785 seconds
IBC: Re-login after second factor authentication timeout in 5 second
IBC: Too many failed login attempts. Please wait 4 minutes & 55 seconds ...
IBC: Login attempt: 681 / 682 ...
```

| Candidate cause | Assessment |
|---|---|
| Gateway authentication | Credentials are being submitted and the server is reached. |
| **Two-factor authentication** | **Primary cause.** The 2FA dialog opens, is never approved, times out (~13 min), and the gateway re-logins in a loop until IBKR rate-limits it. |
| API configuration | Cannot be assessed until the session is logged in. `READ_ONLY_API=yes` is set. |
| Client-id conflict | Cannot be assessed until logged in. The app uses id 41; timeout (rather than "client id in use") suggests the API isn't up yet. |
| Session state | Gateway is running since 2026-12-19 with 1 restart, no health check; the API socket accepts TCP but never completes the handshake (`TimeoutError`). |
| Network / container | Not the cause for the live gateway: port 4003 is published on loopback and TCP connects. The paper gateway's internal proxy reports `connect 127.0.0.1:4002: Connection refused` (its API socket is not listening either). |

**What needs to be done (user action):** approve the pending 2FA prompt for the
live IBKR account (IB Key / mobile app), or complete it through the gateway's
VNC console at `127.0.0.1:5901`. Consider stopping `ibgateway-live` in the
meantime so the retry loop stops consuming login attempts. Once logged in,
verify the API is listening and re-run Sync. No safety guard was disabled and
no order was submitted.

---

## 8. Production database and deployment status

| Question | Answer |
|---|---|
| Has the service restarted since the migration was implemented? | **No.** PID 1652144 started 2026-12-19 18:49 (no `--reload`); the migration code is from today. |
| Has the migration executed? | **No.** `PRAGMA user_version = 0`, no `journal_entries`, positions unique index without `con_id`. |
| Does the live schema match the expected schema? | **No** (same evidence). |
| Are existing records intact? | **Yes.** accounts 2, snapshots 4, positions 21, transactions 0, cash_flows 0, sync_runs 20 (11 error / 9 ok), benchmark_prices 38, instrument_meta 0; `integrity_check = ok`. |
| Does the journal work against the deployed DB? | **No.** The running process serves old code: `GET /api/journal` → **404**. Even with new code it would fail until the migration runs at startup. |
| Backup | Created and verified: `data/portfolio.db.bak-20261223` (`integrity_check = ok`). Production data was not modified. |

Migration on a copy of the production DB was verified end-to-end (§1 H-9).
Restarting the service (which applies the migration) is **pending explicit
approval**; after the restart, `GET /api/journal` should return 200 and the
positions table should have the six-column identity.

---

## 9. Tests executed and results

- `python3 -m pytest -q` → **127 passed**, 2 third-party deprecation warnings.
  - New this round: `tests/test_backend_annualization.py` (6),
    `tests/test_backend_reconciliation.py` (5), plus OAS reference/PD tests,
    a PCA constant-column test and a price-precedence test.
- Read endpoints returned HTTP 200 against a copy of the production DB (15 in
  the first smoke; the 8 data-heavy routes re-run with the final code), plus
  journal create/delete over HTTP and the CSV export/404 paths. `POST /api/sync`
  and the statement upload were not exercised over HTTP this round (sync needs
  a gateway; the importer is tested in-process).
- Migration exercised on a copy of the production DB (data preserved).
- Frontend modules parse (`node --check`); **no browser was available**, so
  browser interaction tests were not executed. This is an environment
  limitation, not a pass.

---

## 10. Remaining limitations

- No FX conversion; multi-currency books are warned about, not converted.
- TWR assumes end-of-day flows and chains across missing snapshots.
- Complete-case alignment discards partial observations; heavy missingness can
  leave too few returns (quantified in §4).
- The account is chosen automatically; there is no account switcher.
- Journal hosts Phase-6 diagnostics and has no thesis/hypothesis model.
- `instrument_meta` is empty, so sector exposure is Unclassified and ETF
  classification relies on a static list (SPMO is misclassified).
- No authentication on write endpoints; the app is loopback/tailnet only.
- Sortino, FX, and live fundamentals are not implemented.
- XIRR may have multiple roots; bisection returns one.
- The OAS intensity is sklearn's large-p approximation.

---

## 11. Go / no-go per dashboard module

| Module | Verdict | Basis |
|---|---|---|
| **Overview** | CONDITIONAL GO — balances and holdings only | Snapshot values and reconciliation are correct for the active account; performance/TWR panel is NO-GO with one snapshot. |
| **Portfolio** | GO (single account, long-only equities) | Positions, weights and P&L verified; derivative identity fixed but not exercised on real derivative data (none in the book); no account switcher. |
| **Analytics** | CONDITIONAL GO | Concentration and correlation valid for the 5 names with history; sector exposure is NO-GO until metadata exists; beta rests on 32 days. |
| **Risk** | **NO-GO** | 1 snapshot / 0 returns: VaR, ES, drawdown, beta and component risk are all unavailable. Annualisation and horizons are fixed but unexercised on real data. |
| **Research** | CONDITIONAL GO | Book-derived holding metrics are correct; quality/valuation/reverse-DCF are NO-GO (no fundamentals source). |
| **Construction** | CONDITIONAL GO | Optimiser mathematics independently verified; current result covers 5/12 names (45.9% of value) and says so. 12/12 is reachable by backfilling price history. |
| **Journal** | **NO-GO on the deployed service** (404); GO after restart + migration | CRUD verified over HTTP on the migrated copy. |
| **Data & Integrations** | CONDITIONAL GO for diagnostics; sync NO-GO | Last attempt/success/freshness now shown; the gateway is unavailable (2FA loop). |
| **Settings** | GO | Local preferences; stale notice corrected. |

Overall: the **mathematics and data-integrity layer is now trustworthy given a
valid input matrix**, but **the operational book is not yet trustworthy for
performance or risk** because it has one live snapshot, no cash flows, no
statement import, and an unavailable broker gateway. The next highest-value
steps are: approve 2FA and restore the gateway, restart the service (migration),
import an Activity Statement, and backfill price history for the seven holdings.
