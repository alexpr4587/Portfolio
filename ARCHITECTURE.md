# Architecture — explainable file by file

This document explains **what every file is for**, how a request flows, how data
is stored, and where you plug in the models for Phases 2–6. Read it once, then use
`docs/history/PLAN.md` as the working manual.

---

## 1. One-screen mental model

```
          ┌──────────────────────────── Browser ────────────────────────────┐
          │  frontend/index.html + css/ + js/  (modular vanilla terminal)    │
          └───────────────▲─────────────────────────────────────────────────┘
                          │  JSON over same-origin /api/*
          ┌───────────────┴─────────────────────────────────────────────────┐
          │                     FastAPI  (backend/app/main.py)              │
          │  status · sync · overview · positions · books · performance     │
          │  import · exports · databank + benchmark diagnostics            │
          └───────┬───────────────────────┬──────────────────────┬──────────┘
                  │                       │                      │
        ┌─────────▼─────────┐   ┌─────────▼─────────┐   ┌────────▼─────────┐
        │  IBKR client      │   │  SQLite book      │   │  Benchmarks      │
        │  ibkr.py          │   │  db.py + queries  │   │  benchmarks.py   │
        │  (read-only)      │   │  data/portfolio.db│   │ cache→lake→yf    │
        └─────────┬─────────┘   └─────────▲─────────┘   └────────┬─────────┘
                  │                       │                      │
        ┌─────────▼─────────┐   ┌─────────┴─────────┐   ┌────────▼─────────┐
        │ ib-gateway        │   │ ingest.py         │   │ DATABANK (RO)    │
        │ container :4004   │   │ importers.py      │   │ Parquet + DuckDB │
        │ paper account     │   │ performance.py    │   │ Silver / Gold    │
        └───────────────────┘   └───────────────────┘   └──────────────────┘
```

**Design rule:** the dashboard is a *reporting and tracking* layer. All modelling
(VaR, factors, optimisation, ML) lives in `research/` and, when mature, graduates
into a new backend module. The Phase 1 app never pretends to do the models.

---

## 2. Directory tree with purpose

```
Portfolio/
├── README.md                     quickstart + module/phase table
├── ARCHITECTURE.md               this file
├── docs/history/PLAN.md          checklist, dashboard mechanics, DATABANK/IBKR manual,
│                                 data-science learning path, model recipes
├── requirements.txt              runtime dependencies (API, broker, data)
├── requirements-research.txt     notebooks, plotting, modelling extras
├── pyproject.toml                project metadata / ruff / pytest config
├── .env.example                  all configuration, no secrets (gateway owns login)
├── .gitignore                    ignores .env, data/, notebooks checkpoints
├── Dockerfile                    python:3.12-slim image for the API + static UI
├── docker-compose.yml            joins external tapedeck_default network (IBKR)
├── Makefile                      tiny developer shortcuts
│
├── backend/
│   └── app/
│       ├── __init__.py
│       ├── config.py             env → immutable Settings; path resolution; paper guard
│       ├── db.py                 SQLite schema, connection context, counts
│       ├── classify.py           stock/ETF/future/option classification
│       ├── ibkr.py               read-only IB connection: summary, positions, executions
│       ├── ingest.py             live sync → upsert account/snapshot/positions/trades
│       ├── importers.py          tolerant IBKR Activity Statement CSV parser + persistence
│       ├── queries.py            read-side shaping for overview/positions/books
│       ├── benchmarks.py         cache → DATABANK Silver → yfinance; normalized series
│       ├── performance.py        TWR, MWR (XIRR), periodic returns, benchmark compare
│       └── main.py               FastAPI routes, static mount, CSV exports
│
├── frontend/                     no build step; native ES modules
│   ├── index.html                app shell: sidebar, topbar, content, footer
│   ├── css/
│   │   ├── tokens.css            dark/light design tokens
│   │   ├── base.css              reset, typography, utilities
│   │   ├── layout.css            app shell, sidebar, topbar, responsive grids
│   │   ├── components.css        buttons, panels, tables, charts, states, modal
│   │   └── views.css             view-specific layout + density modes
│   └── js/
│       ├── main.js               bootstrap, shell wiring, auto-refresh
│       ├── router.js             hash routes + navigation model
│       ├── store.js              central state + subscriptions
│       ├── data.js               API loaders with loading/error flags
│       ├── api.js                fetch wrapper + ApiError
│       ├── format.js             money/percent/date/status formatting
│       ├── dom.js                small DOM/SVG builders
│       ├── icons.js              inline SVG icon set
│       ├── preferences.js        localStorage theme/density/defaults
│       ├── actions.js            sync / refresh / import actions
│       ├── components/           panel, table, chart, status, filters, modal, toast
│       └── views/                overview, portfolio, analytics, risk, research,
│                                 construction, journal, data, settings
│
├── data/                         (gitignored) portfolio.db, exports
│   └── .gitkeep
│
├── research/                     YOUR workspace
│   ├── README.md                 notebook/model workflow
│   ├── docs/
│   │   ├── databank_guide.md     lake schemas, paths, query recipes
│   │   └── ibkr_guide.md         gateway + ib_async + Flex/CSV recipes
│   ├── notebooks/
│   │   ├── 00_databank_tour.ipynb
│   │   ├── 01_portfolio_data.ipynb
│   │   └── _template_model.ipynb
│   ├── models/                   calibrated artefacts + model cards (README)
│   ├── data/                     intermediate parquet/csv (gitignored)
│   └── theses/                   one Markdown file per company (Phase 6)
│
└── scripts/
    ├── run_dev.sh                launch uvicorn on APP_HOST:APP_PORT
    ├── sync.sh                   curl the sync endpoint (cron-friendly)
    ├── resolve_ib_host.sh        print the gateway container IP
    ├── install_service.sh        install/enable the app systemd --user unit
    ├── tailscale_proxy.sh        tailnet-only socat proxy → 127.0.0.1:8420
    ├── install_tailscale_proxy.sh  install/enable the systemd --user proxy
    └── systemd/
        ├── portfolio-os.service
        └── portfolio-tailscale-proxy.service
```

---

## 3. Request lifecycle

### `POST /api/sync` — live broker snapshot
1. `main.sync()` takes an `asyncio.Lock` (so two syncs never collide).
2. `ingest.sync_from_ibkr()` opens a `sync_runs` row with status `running`.
3. `ibkr.fetch_snapshot()`:
   - connects with `readonly=True`, a dedicated `clientId` (default 41);
   - waits briefly for account/portfolio streams to settle;
   - reads `managedAccounts`, `accountSummary`, `portfolio()`, `reqExecutions`;
   - enforces the paper guard (`DU*`);
   - derives PnL from the portfolio if the summary omits those tags;
   - always disconnects in `finally`.
4. `ingest` upserts `accounts`, today's `account_snapshots`, today's `positions`,
   and any new `transactions` (execution ids dedupe).
5. `sync_runs` is closed `ok`/`error`. The endpoint returns a small summary.

### `POST /api/import/statement` — durable history
1. Upload is size-checked (≤ 25 MB) and parsed by `importers.parse_statement`.
2. If the file is an Activity Statement (sectioned CSV), it extracts:
   - `Trades` / `Transactions` → transactions,
   - `Deposits & Withdrawals`, `Dividends`, `Interest`, `Fees`, `Taxes`,
     `Cash Transactions` → cash flows,
   - `Change in NAV` / `NAV` → dated snapshots,
   - `Open Positions` → dated positions.
3. Otherwise it tries a canonical cash-flow CSV (`date,kind,amount,...`).
4. `apply_import()` resolves/creates the account and upserts idempotently
   (synthetic ids are hashes, so re-importing the same file inserts nothing new).

### `GET /api/performance` — tracking math
`performance.build_performance()`:
- loads dated snapshots and deposit/withdrawal flows,
- builds a **TWR index** (flow-adjusted daily chaining),
- computes **MWR** as XIRR (annualised),
- aggregates monthly/annual returns from the index,
- asks `benchmarks.get_benchmark_series()` for the same window,
- returns series for the chart plus a metrics block and human notes.

### `GET /api/overview` / `positions` / `transactions` / `cashflows`
Pure reads from SQLite shaped by `queries.py`. No network calls.

---

## 4. Book of record (SQLite)

`data/portfolio.db` is the transactional store. It is deliberately simple and
portable. Research notebooks export it to Parquet and query with DuckDB, mirroring
DATABANK's medallion workflow.

| Table | Grain | Key columns | Why |
|-------|-------|-------------|-----|
| `accounts` | one row per IBKR account | `account_id`, `is_paper` | identity + paper guard |
| `account_snapshots` | one row per account per day | `as_of`, `net_liquidation`, `cash`, PnL | performance time series |
| `positions` | one row per account/day/instrument | `symbol`, `position`, `market_value`, `asset_class` | history + allocation |
| `transactions` | one row per execution | `exec_id`, `side`, `quantity`, `price` | trade ledger |
| `cash_flows` | one row per cash event | `flow_date`, `kind`, `amount` | dividends, deposits, TWR/MWR |
| `sync_runs` | one row per sync attempt | `status`, counts | observability |
| `instrument_meta` | one row per symbol | `asset_class`, `sector` | manual overrides |
| `benchmark_prices` | symbol/date | `close`, `source` | offline, reproducible benchmark cache |

**Sign convention for `cash_flows`:** `amount` is the signed cash impact on the
account: `deposit > 0`, `withdrawal < 0`, `dividend`/`interest`/`other` signed,
`fee`/`tax < 0`. So `capital_contributed = Σamount` over deposit/withdrawal rows
and TWR/XIRR read the sign directly. A schema migration normalises legacy rows
that stored withdrawals as positive magnitudes.

### Why SQLite and not Postgres?
A single user, a few thousand rows, zero operations. SQLite is a file you can
copy, inspect, and query from pandas in one line. If this ever needs concurrency,
`db.py` is the only place to change.

---

## 5. Phase 1 math (transparent, intentionally small)

**TWR (time-weighted return)** — removes the effect of deposits/withdrawals:

```
for each consecutive snapshot pair (V_{t-1}, V_t):
    F_t = net external flow in (t-1, t]      # deposits − withdrawals
    r_t = (V_t − F_t) / V_{t-1} − 1
    index_t = index_{t-1} × (1 + r_t)
TWR = index_last − 1
```

**MWR (money-weighted return)** — XIRR of external flows plus the terminal value:

```
NPV(r) = Σ  cf_i / (1 + r)^(days_i / 365) = 0
cf: −start_value, −deposits, +withdrawals, +end_value
```

MWR is **annualised**. With only one snapshot it is undefined; with no imported
flows the app says so explicitly instead of inventing a number.

**Benchmark comparison** uses adjusted closes over the same date window and
normalises both series to an index of 100 at the start. Excess = TWR − benchmark.

These formulas are explained again, with worked examples and exercises, in
`docs/history/PLAN.md` §6.

---

## 6. Where Phases 2–6 plug in

All six modules now run their own backend pipeline from the book of record: `analytics.py` (P2), `risk.py` (P3), `fundamentals.py` (P4), `optimizer.py` (P5), `advanced.py` + `journal.py` (P6). The graduation pattern, for extending them:

```
research/notebooks/02_analytics_lab.ipynb
        │  (explore, validate, write tests)
        ▼
backend/app/analytics.py         new read module: allocation, exposure, correlation
        │
        ▼
GET /api/analytics                new route in main.py
        │
        ▼
frontend/js/views/<module>.js     wire the real view to the new route
```

Same pattern for:

| Phase | Backend module (suggested) | Notebook | Key data |
|-------|---------------------------|----------|----------|
| 2 Analytics | `analytics.py` | `02_analytics_lab.ipynb` | positions + DATABANK prices |
| 3 Risk | `risk.py` | `03_risk_lab.ipynb` | returns matrix, weights |
| 4 Fundamentals | `fundamentals.py` | `04_fundamentals_lab.ipynb` | DATABANK SEC fundamentals |
| 5 Construction | `optimizer.py` | `05_construction_lab.ipynb` | covariance + constraints |
| 6 Journal | `journal.py` + new table | `06_journal.ipynb` | positions + Markdown theses |

**Rule of thumb:** a model is ready to leave the notebook when it has (a) a fixed
input schema, (b) a documented formula/version, (c) a unit test on a known toy
case, and (d) a deterministic output. Until then it stays in `research/`.

---

## 7. Safety and operations

- **Read-only broker:** `ibkr.py` imports only `IB` and `ExecutionFilter`; no
  order methods are called. `readonly=True` is passed on connect.
- **Paper guard:** `config.Settings.require_paper` + account prefix check.
- **Client id isolation:** tapedeck uses `1`; this app defaults to `41`. Change
  `IB_CLIENT_ID` if you run more tools.
- **No secrets here:** the gateway container logs in; this app needs only
  host/port/client id.
- **Graceful degradation:** if DATABANK is absent, benchmarks fall back to
  yfinance; if the gateway is down, the dashboard still renders the last book and
  shows a clear connection error.

See `docs/history/PLAN.md` §11 for the operational runbook.
