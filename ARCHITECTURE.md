# Architecture — three systems, data flows and directory map

This document describes the repository as it actually exists today: a web
dashboard, a reusable research library, and a set of offline research labs.
It replaces the earlier Phase 1-only architecture note and points to current
documentation instead of `docs/history/PLAN.md`.

---

## 1. The three systems

| System | Location | Runtime role | Depends on |
|---|---|---|---|
| **Portfolio OS app** | `backend/app/`, `frontend/` | FastAPI API, SQLite book of record, read-only IBKR sync, statement import, dashboard analytics, vanilla JS UI | `requirements.txt`; does **not** import `src/` |
| **Research library** | `src/` | Reusable Python estimators, optimizers, portfolio engine, pipeline, advanced models, forecast evaluation | Research dependencies |
| **Research labs** | `research/notebooks/Phases/`, `research/notebooks/Quant-Research-Stack.ipynb` | Offline, reproducible six-phase experiments on a frozen snapshot; write results JSON and model cards | `requirements-research.txt`, frozen snapshot, generated book exports |

Boundaries are deliberate:

- The Docker image copies only `backend/` and `frontend/`, so the app cannot
  depend on `src/` at runtime.
- The app runs its own dashboard pipeline over the user's book and local price
  sources. It is not a thin wrapper around the notebooks.
- The labs are research-only. They do not touch IBKR, the live SQLite database,
  or app routes. Some models are conceptually graduated to `backend/app/`, but
  the two implementations are separate and cross-tested where they overlap.
- `docs/build_*.py` and `scripts/*` generate documentation and verify
  consistency; they are build/check tooling, not a fourth runtime system.

### System boundaries at a glance

```
┌───────────────────────── Portfolio OS app ─────────────────────────┐
│ Browser (frontend/)                                                │
│   │ same-origin /api/*                                             │
│   ▼                                                                │
│ FastAPI (backend/app/main.py)                                      │
│   ├─ read-only IBKR sync ──► ib-gateway (optional)                 │
│   ├─ Activity Statement / cash-flow CSV import                     │
│   ├─ SQLite book of record: data/portfolio.db                      │
│   ├─ performance / analytics / risk / fundamentals / optimizer     │
│   ├─ quant builders / advanced diagnostics / journal               │
│   └─ benchmark prices: SQLite cache → DATABANK → yfinance          │
└────────────────────────────────────────────────────────────────────┘
             │ no code dependency               │ separate workspace
             ▼                                  ▼
┌───────────────────────── Research stack ───────────────────────────┐
│ Frozen snapshot research/data/snapshots/YYYY-MM-DD/                │
│   → phase_utils.py (loaders, risk-free series)                     │
│   → Phase 1 book.py → canonical book exports research/data/book_*  │
│   → Phase 2..6 notebooks + src/ library                            │
│   → research/results/*.json, model cards, companions              │
│   → docs builders, feature status, consistency checks              │
└────────────────────────────────────────────────────────────────────┘
```

---

## 2. Data flows

### 2.1 App: live sync path

1. `POST /api/sync` takes `SYNC_LOCK` so two syncs never overlap.
2. `ingest.sync_from_ibkr()` creates a `sync_runs` row.
3. `ibkr.fetch_snapshot()` connects with `readonly=True`, reads account
   summary/positions/executions, enforces the paper guard when configured, and
   disconnects in `finally`.
4. `ingest` upserts accounts, same-day snapshots, positions and new
   transactions. Same-day broker rows are authoritative; imported rows are not
   deleted by a sync.
5. The API clears its short-lived response cache.

### 2.2 App: offline / demo path

1. `POST /api/import/statement` reads an uploaded CSV up to the configured size
   limit.
2. `importers.parse_statement()` recognises either an IBKR Activity Statement
   (sectioned CSV: trades, cash flows, NAV, open positions) or a simple
   `date,kind,symbol,amount,currency,description` cash-flow CSV.
3. `apply_import()` resolves the account (from the statement, request, or the
   existing single account), enforces the paper-account guard, and upserts rows
   idempotently using synthetic external ids.
4. `examples/demo_statement.csv` is a fictional Activity Statement that exercises
   this path without IBKR. With no network, the book and statement views still
   work; benchmark-dependent panels report coverage warnings.

### 2.3 App: dashboard compute path

Read endpoints open SQLite and compute from the book of record:

- `queries.py` shapes overview, positions, transactions, cash flows, sync
  history and account selection.
- `performance.py` builds the flow-adjusted TWR index, MWR/XIRR when eligible,
  periodic returns and benchmark comparison.
- `analytics.py` builds exposures, concentration, return histories, correlations
  and factor summaries from the book plus local price histories.
- `risk.py` builds volatility, drawdown, VaR/ES, beta/alpha and risk
  contributions. It distinguishes canonical Sharpe from the explicitly labelled
  zero-risk-free dashboard variant.
- `fundamentals.py` uses a local SEC/DATABANK fundamentals source if present and
  reports explicit `n/a`/unavailable states when it is absent.
- `optimizer.py` builds construction comparisons over symbols with local price
  history, with coverage diagnostics.
- `quant.py` builds Monte Carlo, Black-Litterman, frontier, factor, risk-chart,
  stress, covariance, tail and walk-forward panels.
- `advanced.py` builds dashboard versions of PCA/regime/clustering and related
  diagnostics.
- `journal.py` is the only user-authored write path besides imports/settings.

Heavy compute endpoints use a short in-memory TTL cache; sync and import clear
it. Static files are mounted last so `/api/*` routes win.

### 2.4 Research pipeline

1. `research/notebooks/Phases/phase_utils.py` loads the dated frozen snapshot and
   constructs the causal risk-free series (`^IRX` preferred, `^TNX` fallback).
2. Phase 1 runs the accounting simulation and `book.py` writes canonical exports
   (`buy_and_hold`, `rebalanced_daily`, `rebalanced_monthly`) under
   `research/data/` (gitignored).
3. Phases 2–6 load those exports and/or the snapshot, execute the models, and
   write `research/results/phaseN_*_metrics.json` (plus some Parquet/JSON
   artifacts).
4. `scripts/run_all.py` executes the active notebooks in dependency order and
   records commit, snapshot, package versions, seeds, runtimes and error counts
   in `research/results/run_manifest.json`.
5. `docs/build_docs.py` renders companion Markdown from templates + results JSON;
   phase number helpers (`docs/build_numbers*.py`) keep tables aligned with
   results.
6. `features_status.yaml` is the source of truth for built/partial/planned
   status; `scripts/render_features.py` derives both
   `research/docs/features_status_generated.md` and `docs/PROJECT_STATUS.md`.
7. `docs/build_readme.py` renders `README.md` including its result-backed cheat
   sheet.
8. Checks: `scripts/check_consistency.py` validates data/book/status consistency;
   `scripts/check_doc_numbers.py` rejects undocumented numeric claims in current
   docs; `pytest` covers both research math and app behavior.

### 2.5 App versus research math

Several ideas exist in both systems: covariance/shrinkage, minimum variance,
risk parity, HRP, Black-Litterman, max Sharpe, VaR/ES, PCA and regime models.
`tests/test_cross_implementations.py` compares key implementations on the same
inputs and documents real differences (for example HRP tree construction, a
legacy inverse-volatility helper that is not risk parity, and different default
caps). Do not assume one implementation silently replaces the other.

---

## 3. `PROJECT_STRUCTURE` — directory map

```text
Portfolio/
├── README.md                     generated overview, demo, reproduction, caveats
├── ARCHITECTURE.md               this file
├── Makefile                      dev, tests, research runner, checks, docs target
├── Dockerfile                    python slim image for backend + frontend only
├── docker-compose.yml            app + read-only IBKR network wiring
├── docker-compose.ibkr-live.yml  optional read-only live gateway setup
├── requirements.txt              app/runtime dependencies
├── requirements-research.txt     notebooks, modelling, tests
├── pyproject.toml                project metadata, ruff/pytest configuration
├── .env.example                  documented environment variables, no secrets
├── examples/
│   └── demo_statement.csv        synthetic Activity Statement for no-IBKR demo
│
├── backend/app/
│   ├── main.py                   FastAPI routes, static mount, response cache
│   ├── config.py                 env → immutable Settings; paper guard settings
│   ├── db.py                     SQLite schema, migrations, connection helpers
│   ├── classify.py               asset-class classification helpers
│   ├── ibkr.py                   read-only IBKR connection and snapshot fetch
│   ├── ingest.py                 live sync persistence
│   ├── importers.py              Activity Statement / cash-flow CSV parser
│   ├── queries.py                read-side book shaping and account selection
│   ├── benchmarks.py             cache → DATABANK → yfinance benchmark series
│   ├── performance.py            TWR, MWR/XIRR, periodic returns, benchmark math
│   ├── analytics.py              exposures, concentration, returns, correlations
│   ├── risk.py                   volatility, drawdown, VaR/ES, beta/alpha
│   ├── fundamentals.py           statement/fundamental metrics and reverse DCF
│   ├── optimizer.py              construction comparisons over book price history
│   ├── quant.py                  quant-lab builders and walk-forward
│   ├── advanced.py               dashboard advanced diagnostics
│   └── journal.py                journal CRUD
│
├── frontend/                     vanilla HTML/CSS/ES modules; no build step
│   ├── index.html                app shell
│   ├── css/                      tokens, base, layout, components, views
│   └── js/
│       ├── main.js, router.js, store.js, data.js, api.js, actions.js
│       ├── format.js, dom.js, icons.js, palette.js, preferences.js
│       ├── components/           chart, series, table, panel, modal, filters...
│       └── views/                overview, portfolio, analytics, risk, research,
│                                 construction, quantlab, journal, data, settings
│
├── src/                          research library (separate from app)
│   ├── estimators.py             covariance/shrinkage/Bayesian helpers
│   ├── optimizers.py             optimizers, BL, Kelly, CVaR LP, backtest
│   ├── factors.py                factor construction helpers
│   ├── portfolio_engine.py       walk-forward engine and performance helpers
│   ├── portfolio_pipeline.py     reusable pipeline orchestration
│   ├── advanced.py               PCA/regime/forecast/clustering helpers
│   └── forecast_eval.py          forecast metrics and DM evaluation helpers
│
├── research/
│   ├── README.md                 research workspace guide
│   ├── docs/                     databank/ibkr guides, generated feature map
│   ├── config/                   phase-specific JSON configs and factor universe
│   ├── data/                     gitignored snapshot/exports + versioned fixtures
│   ├── models/                   calibrated artifacts and model cards
│   ├── theses/                   company thesis notes and template
│   ├── results/                  executed metrics JSON, artifacts, run manifest
│   └── notebooks/
│       ├── Quant-Research-Stack.ipynb      master map and manifest scorecard
│       ├── 00_databank_tour.ipynb          lake tour
│       ├── 01_portfolio_data.ipynb         book/TWR walkthrough
│       ├── ibkr_connect.ipynb              optional IBKR inspection
│       ├── _template_model.ipynb           new-model template
│       ├── archive/                        archived legacy notebooks
│       └── Phases/
│           ├── 01..06_*_lab.ipynb          six executable phase labs
│           ├── 01..06_*_lab.md             generated companions (do not hand-edit)
│           ├── phase_utils.py              snapshot loaders + rf helpers
│           ├── book.py                     canonical book exports
│           ├── viz_linkedin.py             chart/export helper
│           └── README.md                   lab index
│
├── config/
│   └── research_config.yaml      central research parameters (assumptions source)
│
├── docs/
│   ├── METHODS.md, DATA_DICTIONARY.md, DEVELOPMENT.md, PROJECT_STATUS.md
│   ├── GUIA_DE_ESTUDIO.md        Spanish study guide
│   ├── ASSUMPTIONS.md            generated parameter register
│   ├── LIMITATIONS.md, GLOSSARY.md, CHANGELOG.md
│   ├── build_docs.py             companion + assumptions generator
│   ├── build_numbers*.py         phase number renderers
│   ├── build_readme.py           README generator
│   ├── templates/                phase companion/model-card templates
│   ├── assets/linkedin/          chart images
│   ├── history/                  historical audit/plan summaries (not current)
│   ├── audit/                    phase audit reports
│   ├── audit_progress.md         running audit log
│   └── audit_inventory.csv       phase inventory evidence
│
├── scripts/
│   ├── run_all.py                notebook runner + manifest
│   ├── check_consistency.py      full/static consistency checks
│   ├── check_doc_numbers.py      numeric-claim checker
│   ├── render_features.py        generated feature map + PROJECT_STATUS
│   ├── capture_screenshots.py    UI screenshot helper
│   ├── run_dev.sh, sync.sh       local server / read-only sync helper
│   ├── resolve_ib_host.sh        gateway IP helper
│   ├── seed_instrument_meta.py   instrument metadata seed
│   └── systemd/, tailscale helpers
│
├── data/                         gitignored SQLite DB and exports
└── tests/                        backend, research, docs, frontend chart tests
```

---

## 4. Book of record (SQLite)

`data/portfolio.db` (or the path configured by `PORTFOLIO_DATA_DIR`) is a
single-user transactional store. Research notebooks use their own frozen snapshot
and exports instead; they do not read the live book unless a notebook such as
`01_portfolio_data.ipynb` is explicitly opened against it.

Key tables (full column detail in `docs/DATA_DICTIONARY.md`):

- `accounts`, `account_snapshots`, `positions`, `transactions`, `cash_flows`,
  `sync_runs`, `instrument_meta`, `benchmark_prices`, `journal_entries`.

Important conventions:

- `cash_flows.amount` is signed cash impact: deposits positive,
  withdrawals/fees/taxes negative, dividends/interest signed. Migrations
  normalise legacy magnitudes.
- Positions are keyed by account/date/symbol/sec_type/currency/con_id, so two
  contracts on the same underlying do not collapse.
- Statement import is idempotent; re-importing the same file inserts nothing new.
- The selected account is the one with the newest snapshot; there is no account
  switcher in the UI.

---

## 5. Configuration and safety

- Runtime environment: `.env` copied from `.env.example`; gateway owns IBKR
  credentials, so the app stores no brokerage username/password.
- Read-only broker: `ibkr.py` connects with `readonly=True`; no order methods or
  order endpoints exist.
- Paper guard: `REQUIRE_PAPER=true` refuses non-`DU*` account imports unless
  explicitly lifted.
- App data path: `PORTFOLIO_DATA_DIR`; default `./data`.
- Research parameters: `config/research_config.yaml` plus
  `research/config/*.json`. `docs/ASSUMPTIONS.md` is generated from the YAML.
- Snapshot and derived research data are gitignored; clean-clone checks use
  `make check-ci` and `make smoke`.
- No FX conversion is performed in the dashboard; non-base currency positions
  and cash flows are summed with an explicit warning.

---

## 6. Where to extend a model

1. Prototype in a phase notebook with a toy/hand-computed check and explicit
   assumptions.
2. Write a model card in `research/models/` and record limitations.
3. Put reusable code in `src/` if labs need it; add unit tests.
4. Medal only after it has a fixed input schema, documented formula/version,
   toy-case test, deterministic output and limitations note.
5. If graduating to the dashboard, add a focused module in `backend/app/`, route
   in `main.py`, frontend view/component and backend tests. Keep the boundary:
   the app must not import `src/`.
6. Update `features_status.yaml`, run `scripts/render_features.py`, update docs
   and run the relevant checks.

See `docs/METHODS.md` for formulas/tests and `docs/DEVELOPMENT.md` for commands.
