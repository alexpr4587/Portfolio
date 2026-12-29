# Portfolio OS — Plan, Dashboard Manual & Learning Path

This is the working document for the project. It has four jobs:

1. A **checklist** of what is done (Phase 1) and what is yours to build (Phases 2–6).
2. A precise explanation of **how the dashboard works** (files, requests, storage, math).
3. A **full field guide to DATABANK and IBKR** so you can build the models you want.
4. A **data-science-from-scratch learning path** with concrete exercises and recipes.

Read `ARCHITECTURE.md` for the file-by-file map. This document goes deeper on
*why* and *how to extend*.

---

## 1. What this system is (and is not)

**It is:** a local, read-only portfolio book of record. It pulls your IBKR paper
account, stores dated snapshots/positions/trades/cash flows, computes transparent
Phase 1 performance (TWR, MWR, benchmark), and gives you an institutional-style
terminal plus a research workspace.

**It is not:** an execution system, a backtester, or a black box. There are no
order endpoints. Phases 2–6 are deliberately blank — you build the models, and
you will learn far more that way.

---

## 2. The six modules ↔ six phases

| # | Module | Phase | Status | Core question |
|---|--------|-------|--------|---------------|
| 01 | Portfolio Overview | 1 | **done** | What do I own and how is it doing? |
| 02 | Portfolio Analytics | 2 | yours | What am I actually exposed to? |
| 03 | Risk Management | 3 | yours | How much can I lose, and where does risk come from? |
| 04 | Quality Compounder Research | 4 | yours | Is this a good business at a sensible price? |
| 05 | Portfolio Construction | 5 | yours | How *should* I weight the book? |
| 06 | Investment Journal | 6 | yours | Why do I own this, and what would change my mind? |

The UI renders Overview, Portfolio, Analytics, Risk, Research, Data &
Integrations and Settings. Modules 02–04 are designed placeholders with
capability lists, data sources and target files; 05–06 appear on the roadmap.
Replace them as you learn.

---

## 3. Phase 1 checklist (done)

### Broker & data
- [x] Read-only connection to the running `ib-gateway` container (paper `DU*`).
- [x] Client-id isolation from other tools (default `41`; tapedeck uses `1`).
- [x] Account summary: net liquidation, cash, gross position value, margins.
- [x] Positions with market value, cost, unrealized PnL, multiplier, asset class.
- [x] Today's executions → transactions (idempotent by execution id).
- [x] Daily snapshot persisted on every sync.
- [x] Paper-only guard (`REQUIRE_PAPER=true`).

### History & cash flows
- [x] Tolerant IBKR **Activity Statement CSV** importer:
      trades, dividends, interest, fees, taxes, deposits, withdrawals, NAV
      history, open positions.
- [x] Canonical simple cash-flow CSV fallback.
- [x] Idempotent re-import (synthetic hashed ids).
- [x] Cash-flow sign convention documented and enforced.

### Performance
- [x] TWR (flow-adjusted daily chaining).
- [x] MWR / XIRR (annualised), with explicit "unavailable" states.
- [x] Cumulative, monthly, annual returns.
- [x] Capital contributed vs current value.
- [x] Benchmark comparison (cache → DATABANK → yfinance).

### Product
- [x] Cozy six-module dashboard (no build step, no external JS).
- [x] SVG performance chart with hover, donut allocation, tables, data-health.
- [x] Statement import modal, toasts, connection chip, responsive layout.
- [x] CSV exports for research.

### Workspace & operations
- [x] `research/` workspace: DATABANK + IBKR guides, runnable starter notebooks,
      model-card and thesis templates.
- [x] Dockerfile + compose joining `tapedeck_default`, DATABANK mounted read-only.
- [x] Makefile and scripts (`run_dev`, `sync`, `resolve_ib_host`).
- [x] Dependency split: runtime (`requirements.txt`) vs research extras.

### Verify it yourself
```bash
curl -s localhost:8420/api/health
curl -s -X POST localhost:8420/api/sync | python3 -m json.tool
curl -s localhost:8420/api/overview | python3 -m json.tool
curl -s "localhost:8420/api/performance?benchmark=SPY&period=ALL" | python3 -m json.tool
```

**Known Phase 1 limits (by design):**
- The API only exposes **today's** executions; history comes from statements.
- Dividends are not available through the TWS API; import a statement/Flex.
- With one snapshot, TWR/MWR are undefined; history accrues daily.
- The equity donut excludes futures notional (shown separately as leverage).
- `avg_cost` for futures follows IB's convention; use execution prices for cost.

---

## 4. How the dashboard works

### 4.1 Process and request flow

```
Browser (frontend/js/main.js)
   │  boot(): GET /api/meta, /api/status, /api/overview, /api/positions,
   │          /api/performance, /api/transactions, /api/cashflows,
   │          /api/databank/status, /api/benchmarks/status
   │  auto-refresh (optional): re-fetch the active section (no broker call)
   │
   ├─ Sync button ──────────► POST /api/sync
   │                            └─ ibkr.fetch_snapshot() → ingest.sync_from_ibkr()
   │
   ├─ Import statement ─────► POST /api/import/statement (multipart CSV)
   │                            └─ importers.parse_statement() → apply_import()
   │
   ├─ Benchmark/period ─────► GET /api/performance?benchmark=&period=
   │
   └─ Export links ─────────► GET /api/export/{snapshots,positions,transactions,
                                               cashflows,benchmarks}.csv
```

The dashboard never talks to IBKR directly. Only the backend does, and only on
`/api/sync` or `/api/status?probe=true`.

### 4.2 Frontend state and rendering

The frontend is modular vanilla JS (native ES modules, no build step):

- `js/store.js` holds the state; `js/data.js` owns the loaders and per-slice
  loading/error flags; `js/main.js` renders the active route.
- `js/router.js` defines the sidebar and hash routes.
- `js/views/*.js` render Overview, Portfolio, Data & Integrations, Settings and
  the Phase 2–6 placeholders.
- `js/components/*.js` provide panels, metric tiles, tables, SVG charts, filters,
  status/empty/error states, the import modal and toasts.
- `css/tokens.css` defines the dark-first palette; Settings can switch to light.

Charts are hand-written SVG (no Chart.js): `lineChart()` draws the indexed
portfolio/benchmark series with a crosshair tooltip, and `donutChart()` renders
allocation. Phase 2–6 pages explain planned inputs and never show fake metrics.

**To add a module view:** add a route in `js/router.js`, a render function under
`js/views/`, and a `GET /api/<module>` route in `main.py`.

### 4.3 Storage

See `ARCHITECTURE.md` §4 for the table list. The important habits:

- **One row per account per day** for snapshots and positions → easy time series.
- **Unique keys** make every write idempotent (`ON CONFLICT`, `INSERT OR IGNORE`).
- **Cash flows are signed by `kind`**, not by amount.
- **Benchmark prices are cached** so research is reproducible offline.

### 4.4 Performance math (with a worked example)

Suppose:

| date | value | external flow |
|------|-------|---------------|
| 2026-11-03 | 100,000 | — |
| 2026-11-15 | — | +5,000 deposit |
| 2026-12-01 | 102,000 | — |
| 2026-12-05 | 101,000 | — |

TWR:

```
r1 = (102,000 − 5,000) / 100,000 − 1 = −3.00%
r2 = 101,000 / 102,000 − 1          = −0.98%
TWR = (1 − 0.03)(1 − 0.0098) − 1     = −3.95%
```

MWR (annualised XIRR) on `−100,000 @ Nov3`, `−5,000 @ Nov15`, `+101,000 @ Dec5`
is about **−36%** because a ~3.8% loss over 32 days annualises aggressively.
This is why the UI labels MWR "annualised".

**Exercise:** rebuild these two numbers by hand in `research/notebooks/01_portfolio_data.ipynb`,
then compare with `/api/performance`. If they disagree, you found a bug or a
different convention — write it down.

### 4.5 Benchmark resolution

`benchmarks.get_benchmark_series()` tries, in order:

1. **SQLite cache** (`benchmark_prices`) if it covers the window.
2. **DATABANK Silver** `silver/market/yahoo/daily_bars/*.parquet` via DuckDB.
3. **yfinance** (`auto_adjust=True`) as a free fallback.

Why three? DATABANK is your local, point-in-time-ish lake and should be preferred
for research; but its current universe may not include every ETF, so yfinance is a
pragmatic bridge. Every fetched series is cached with its source label so you can
see provenance in the UI.

---

## 5. Phase 2–6: your build plan

Each phase follows the same loop:

```
notebook (explore) → fixed function (formula + tests) → backend module → API route
→ frontend panel → journal entry about what you learned
```

### Phase 2 — Portfolio Analytics

**Goal:** describe the portfolio's true exposures.

Deliverables and approach:

1. **Asset / instrument allocation** — aggregate `positions.market_value` by
   `asset_class`; separate futures notional from equity value.
2. **Sector allocation** — join symbols to a sector map. Sources: DATABANK
   `metadata/instrument_master.csv`, SEC SIC codes in fundamentals, or yfinance
   `Ticker.info["sector"]` (cache it in `instrument_meta`).
3. **Geographic exposure** — map listing/domicile or revenue geography. For ETFs,
   you need holdings (see overlap below).
4. **Market-cap exposure** — pull shares outstanding × price from fundamentals;
   bucket into micro/small/mid/large/mega.
5. **Factor exposure** — start with simple proxies: value (P/B, P/E), quality
   (ROIC, margins), momentum (12-1 return), growth (revenue/EPS growth). Standardise
   cross-sectionally, then regress portfolio returns on factor returns later.
6. **Correlation matrix** — daily returns of held symbols; use a shrinkage
   estimator (Ledoit-Wolf) once you have many names.
7. **ETF overlap** — requires holdings. IBKR exposes ETF constituents via its
   fundamentals/Flex data; DATABANK may not. Document the limitation and start
   with a curated holdings file you maintain.
8. **Concentration** — HHI by company and sector; top-5/top-10 weights.

Acceptance test: given a toy 3-position portfolio with known weights, your
allocation sums to 100% of equity value and the concentration numbers match a
hand calculation.

### Phase 3 — Risk Management

**Goal:** quantify loss, tails, co-movement, and risk contribution.

1. **Returns** — daily simple and log returns; decide on dividends (use adjusted
   or total-return series from DATABANK Gold `adjusted_bars.total_return_index`).
2. **Volatility** — sample std, EWMA (`λ≈0.94`), and realised vol. Annualise with
   `√252`.
3. **Maximum drawdown** — `min(NAV_t / cummax(NAV) − 1)`; also duration and
   recovery.
4. **VaR / CVaR** — historical, parametric normal, and Cornish-Fisher (skew/kurt).
   Always state confidence, horizon, and method. CVaR = mean loss beyond VaR.
5. **Downside deviation** — std of negative returns vs a MAR (minimum acceptable
   return).
6. **Beta** — `cov(r_p, r_b) / var(r_b)` with a chosen benchmark; report R².
7. **Risk contribution** — marginal contribution to risk:
   `RC_i = w_i (Σw)_i / (wᵀΣw)`; sums to 1. Use it to see hidden concentration.
8. **Rolling correlations** — 60/120-day windows; watch regime shifts.
9. **Stress testing** — historical scenario replay (2008, 2020, 2022) and
   hypothetical shocks (equity −20%, rates +200bp, vol spike).

Acceptance test: on a 2-asset toy portfolio with known covariance, VaR/CVaR and
risk contributions match closed-form values.

### Phase 4 — Quality Compounder Research

**Goal:** a repeatable quality + valuation view per company.

1. **Point-in-time fundamentals** — use DATABANK SEC `filed` dates, never
   `period_end`, to avoid look-ahead.
2. **ROIC** — `NOPAT / invested capital`, where
   `NOPAT = EBIT × (1 − tax rate)` and `invested capital = debt + equity − cash`.
3. **ROE** — net income / average equity; decompose with DuPont.
4. **Margins** — gross, operating, net; trend and stability.
5. **FCF** — `CFO − capex`; FCF margin; conversion (FCF / net income).
6. **Growth** — revenue and EPS CAGR (3/5y), and sequential acceleration.
7. **Leverage** — `Debt / EBITDA`, net debt / EBITDA, interest coverage
   (`EBIT / interest`).
8. **Dilution** — share count change; buybacks net of issuance.
9. **Capital allocation** — capex, buybacks, dividends, M&A vs ROIC.
10. **Valuation** — P/E, EV/EBITDA, EV/FCF, FCF yield; reverse-DCF sanity check.
11. **Scoring** — a transparent 0–100 score with published weights; no black box.

Write the thesis as `research/theses/<TICKER>.md` (start from
`research/theses/_TEMPLATE.md`; module 06 mirrors the same structure).

Acceptance test: for one company, every metric can be recomputed from raw SEC
facts in a notebook and traced to an accession number.

### Phase 5 — Portfolio Construction

**Goal:** compare weighting schemes and simulate rebalancing.

1. **Covariance estimation** — sample, EWMA, and Ledoit-Wolf shrinkage; document
   the choice.
2. **Equal weight** — baseline; rebalance monthly/quarterly.
3. **Minimum variance** — `min wᵀΣw` s.t. `Σw = 1`, `w ≥ 0`.
4. **Risk parity** — equal risk contributions (solve or use cyclical coordinate
   descent).
5. **HRP** — hierarchical clustering on the correlation matrix, recursive
   bisection (López de Prado).
6. **Mean-variance** — max Sharpe or target return; show how sensitive it is to
   `μ` (it is very sensitive — a key lesson).
7. **Constraints** — max weight, sector caps, turnover, no-short; use `cvxpy`.
8. **Rebalancing** — transaction costs, drift bands, calendar vs threshold.

Acceptance test: on a 3-asset toy case, min-variance and risk-parity weights match
a brute-force numerical solution; HRP weights sum to 1.

### Phase 6 — Advanced Research

1. **PCA** — extract statistical factors from the return covariance; interpret
   loadings; variance explained.
2. **Factor models** — CAPM → Fama-French 3/5 → your own factors; time-series and
   cross-sectional regressions.
3. **Regime detection** — Gaussian HMM on returns/vol; label regimes; test
   stability (be skeptical).
4. **Bayesian methods** — Bayesian covariance/mean estimation, hierarchical
   priors across sectors.
5. **Forecasting (experimental)** — GARCH for vol, ARIMA/state-space for returns
   (returns are near-unpredictable; volatility is more tractable). Treat any
   equity-return forecast with extreme suspicion and out-of-sample discipline.

Acceptance test: every experiment has a train/validation split, a baseline, and a
written note on whether it survived out of sample.

---

## 6. DATABANK field guide

DATABANK is your local market-data lake: a Medallion architecture
(**Bronze → Silver → Gold**) stored as ZSTD Parquet and queried with DuckDB,
Polars or pandas. It is **free-first** and designed to run for years on a home
server. The canonical docs live in `../DATABANK/` (`DOCUMENTATION.md`,
`DATA_DICTIONARY.md`, `ARCHITECTURE.md`, `OPERATIONS.md`, `PROVIDERS.md`).

### 6.1 Paths that matter

```
../DATABANK/
├── bronze/     raw provider records + provenance + quarantine
├── silver/     cleaned, typed, UTC, deduped
│   ├── market/yahoo/daily_bars/*.parquet          ← prices
│   ├── fundamentals/                              ← SEC facts
│   ├── macro/                                     ← FRED
│   ├── news/                                      ← GDELT metadata
│   ├── events/  etf/  options/
├── gold/       derived features (always regenerable)
│   ├── technical_features/daily/*.parquet         ← returns, vol, RSI, MACD…
│   ├── adjusted_market/yahoo/adjusted_bars/*.parquet ← splits/divs, total-return index
│   ├── quality_metrics/  valuation/  volatility/
│   ├── macro_features/  options_analytics/  research_universe/
├── metadata/   instrument_master.csv, universe_membership.csv, catalog.parquet
├── state/      SQLite checkpoints/runs
└── logs/
```

The project symlinks (`silver`, `gold`, `bronze`, …) point to the real data disk
(configured with the `DATABANK_HOST_DIR` Docker Compose variable). In Docker they are mounted read-only at `/databank`.

### 6.2 Schemas you will use most

**Silver daily bars** — `silver/market/yahoo/daily_bars/*.parquet`

| column | notes |
|--------|-------|
| `instrument_id` | bare ticker, upper-case |
| `timestamp` | UTC ISO |
| `open, high, low, close, volume` | raw prices |
| `adjusted_close` | split/div adjusted (derived) |
| `frequency`, `provider`, `is_adjusted`, `raw_timezone` | metadata |
| `source, retrieved_at, ingested_at, batch_id, schema_version, version` | provenance |
| `year` | partition helper |

**Gold technical features** — `gold/technical_features/daily/*.parquet`
Adds `ret_1d, log_ret_1d, vol_20d, sma_20, sma_50, sma_200, vol_mean_20,
true_range, atr_14, rsi_14, macd` plus `formula_version` (`tech-v1`) and input
lineage. Never mix raw and derived in one table.

**Gold adjusted bars** — `gold/adjusted_market/yahoo/adjusted_bars/*.parquet`
`raw_*`, `split_factor`, `split_adjusted_*`, `dividend_adjustment_factor`,
`adjusted_*`, **`total_return_index`** (use this for true total-return studies),
`as_of`, `formula_version` (`ca-adj-v1`).

**Silver fundamentals** — `silver/fundamentals/` and Bronze `fundamentals/sec_facts`
Point-in-time anchored on **`filed`**. Use `filed` (not `period_end`) for
backtests. Fields include `cik, concept, label, unit, start, end/period_end, val,
form, filed, accn, fy, fp, frame`.

### 6.3 Query recipes

All examples assume you run them from the `Portfolio/` directory.

**Load one symbol's daily bars with DuckDB**
```python
import duckdb
con = duckdb.connect()
df = con.sql("""
    SELECT CAST(timestamp AS DATE) AS d,
           open, high, low, close, adjusted_close, volume
    FROM read_parquet('../DATABANK/silver/market/yahoo/daily_bars/*.parquet')
    WHERE instrument_id = 'GOOGL'
    ORDER BY d
""").df()
```

**Build a returns matrix for held symbols**
```python
symbols = ('GOOGL', 'V', 'MES')   # note: futures may not be in the lake
prices = con.sql(f"""
    SELECT CAST(timestamp AS DATE) AS d, instrument_id, adjusted_close
    FROM read_parquet('../DATABANK/silver/market/yahoo/daily_bars/*.parquet')
    WHERE instrument_id IN {symbols}
""").df().pivot(index='d', columns='instrument_id', values='adjusted_close')
returns = prices.pct_change().dropna()
```

**Technical features without recomputing**
```python
tech = con.sql("""
    SELECT instrument_id, CAST(timestamp AS DATE) AS d, close, ret_1d,
           vol_20d, rsi_14, macd
    FROM read_parquet('../DATABANK/gold/technical_features/daily/*.parquet')
    WHERE instrument_id = 'GOOGL'
    ORDER BY d
""").df()
```

**Total-return series**
```python
tr = con.sql("""
    SELECT CAST(timestamp AS DATE) AS d, total_return_index
    FROM read_parquet('../DATABANK/gold/adjusted_market/yahoo/adjusted_bars/*.parquet')
    WHERE instrument_id = 'V'
    ORDER BY d
""").df()
```

**Point-in-time fundamentals**
```python
facts = con.sql("""
    SELECT cik, concept, start, "end", val, filed, form, accn
    FROM read_parquet('../DATABANK/silver/fundamentals/**/*.parquet')
    WHERE concept IN ('Revenues', 'NetIncomeLoss', 'OperatingIncomeLoss')
    ORDER BY filed
""").df()
```

**Polars instead of DuckDB**
```python
import polars as pl
df = pl.scan_parquet('../DATABANK/silver/market/yahoo/daily_bars/*.parquet') \
       .filter(pl.col('instrument_id') == 'GOOGL') \
       .select('timestamp', 'close', 'adjusted_close') \
       .collect()
```

### 6.4 CLI you will use

```bash
cd ../DATABANK
python3 -m databank.cli status
python3 -m databank.cli catalog
python3 -m databank.cli ingest daily --limit 5 --start 2024-01-01
python3 -m databank.cli process daily
python3 -m databank.cli gold technicals
python3 -m databank.cli validate
python3 -m databank.cli dashboard            # http://127.0.0.1:8765
```

Mass backfills are explicit (`backfill daily --start ...`); the daily pipeline is
automated by a systemd user timer (see `OPERATIONS.md`).

### 6.5 Caveats (read these before modelling)

- **Coverage:** the current universe is SEC-derived (~6k instruments) and may
  omit ETFs/benchmarks. `SPY` was absent in this lake; the app falls back to
  yfinance for benchmarks. Check `instrument_master.csv` and extend the universe
  if you need a symbol.
- **Vintage:** Bronze macro carries ALFRED vintage windows where available; use
  them for point-in-time macro studies.
- **Adjusted vs raw:** `adjusted_close` is a derived convenience. For rigorous
  total-return work use Gold `total_return_index` and its `formula_version`.
- **Legacy rows:** some migrated rows have `source/retrieved_at = "unavailable"`
  and `schema_version = "legacy"`. Don't assume every row has full provenance.
- **No options greeks for free:** options analytics are scaffolding; missing
  greeks/OI are null, never invented.
- **Ticker ≠ identity:** use `instrument_id` / `metadata/ticker_aliases.csv` and
  effective-dated universe membership for history.

### 6.6 Join your portfolio to the lake

```python
import sqlite3, duckdb, pandas as pd

book = sqlite3.connect('data/portfolio.db')
pos = pd.read_sql("""
    SELECT symbol, position, market_value, asset_class
    FROM positions
    WHERE as_of = (SELECT MAX(as_of) FROM positions)
""", book)

con = duckdb.connect()
bars = con.sql("""
    SELECT CAST(timestamp AS DATE) AS d, instrument_id, adjusted_close
    FROM read_parquet('../DATABANK/silver/market/yahoo/daily_bars/*.parquet')
""").df()

panel = bars[bars.instrument_id.isin(pos.symbol)].pivot(
    index='d', columns='instrument_id', values='adjusted_close')
weights = pos.set_index('symbol').market_value
weights = weights / weights.sum()
port_value = (panel.pct_change().fillna(0) * weights).sum(axis=1).cumprod()
```

This is the bridge between Phase 1 and every later phase.

---

## 7. IBKR field guide

### 7.1 The gateway container

Your setup runs `ghcr.io/gnzsnz/ib-gateway:stable` as `tapedeck-ibgateway-1` in
**paper** mode (`TRADING_MODE=paper`). It logs in with IBC and exposes the API on
internal ports **4002** and **4004**; VNC is bound to `127.0.0.1:5900`.

- Container network: `tapedeck_default`; host bridge IP is typically
  `172.19.0.2` but **can change** when the container restarts.
- This app defaults to `172.19.0.2:4004` (host mode) or `ibgateway:4004` (Docker
  mode, same network).
- **Client ids must be unique per simultaneous connection.** tapedeck uses `1`;
  this app uses `41`.

Find the current IP:
```bash
docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' tapedeck-ibgateway-1
# or
./scripts/resolve_ib_host.sh
```

Check the socket from the host:
```bash
for p in 4002 4004; do timeout 2 bash -c "echo > /dev/tcp/172.19.0.2/$p" && echo "$p open"; done
```

### 7.2 `ib_async` patterns

```python
import asyncio
from ib_async import IB, ExecutionFilter

async def snapshot():
    ib = IB()
    await ib.connectAsync("172.19.0.2", 4004, clientId=41, timeout=10, readonly=True)
    try:
        acct = ib.managedAccounts()[0]                 # e.g. DU_PAPER_REDACTED
        summary = await ib.accountSummaryAsync(acct)    # NetLiquidation, Cash, margins
        for item in ib.portfolio():                     # position + market value + PnL
            print(item.contract.symbol, item.position, item.marketValue, item.unrealizedPNL)
        fills = await ib.reqExecutionsAsync(ExecutionFilter())
        for fill in fills:
            print(fill.execution.execId, fill.contract.symbol, fill.execution.shares)
    finally:
        ib.disconnect()

asyncio.run(snapshot())
```

Useful calls: `accountSummaryAsync`, `positions()`, `portfolio()`,
`reqExecutionsAsync`, `reqPnLAsync`, `reqHistoricalDataAsync`,
`reqMktData`/`reqTickersAsync`. Always `disconnect()`.

### 7.3 What the API cannot do (and what to use instead)

| Need | API | Reality |
|------|-----|---------|
| Current positions / NAV | ✅ | `portfolio()`, `accountSummary` |
| Today's executions | ✅ | `reqExecutionsAsync` (current session/day) |
| Historical trades | ❌ | Activity Statement / Flex |
| Dividends received | ❌ | Activity Statement / Flex |
| Deposits / withdrawals | ❌ | Activity Statement / Flex |
| NAV history | ❌ | Activity Statement "Change in NAV" / Flex |
| Historical prices | ✅* | `reqHistoricalData` (pacing-limited) — DATABANK/yfinance is easier |

\*Pacing limits and per-contract rules apply; for bulk research prefer DATABANK.

### 7.4 Getting a statement / Flex report

**Manual Activity Statement (easiest):**
1. IBKR Client Portal → **Performance & Reports** → **Statements**.
2. Choose **Activity**, a date range, **CSV** format, and download.
3. Dashboard → **Import statement** → drop the CSV.
4. The parser reads `Trades`, `Deposits & Withdrawals`, `Dividends`, `Interest`,
   `Fees`, `Taxes`, `Cash Transactions`, `Change in NAV`, `Open Positions`.

**Flex Query (for automation):**
1. Client Portal → **Performance & Reports** → **Flex Queries**.
2. Create an **Activity Flex Query** with sections: Trades, Cash Transactions,
   Change in NAV, Open Positions.
3. Note the **Query ID**; generate a **Flex Web Service token**.
4. (Optional) Extend `importers.py` with a Flex XML/CSV downloader — a great
   Phase 1.5 exercise. Keep the token in `.env`, never in git.

**Canonical fallback CSV** if a statement layout is unusual:
```csv
date,kind,symbol,amount,currency,description
2026-01-02,deposit,,10000,USD,Initial funding
2026-02-14,dividend,V,42.10,USD,V quarterly dividend
2026-03-01,fee,,−4.50,USD,Market data
```
`kind ∈ {deposit, withdrawal, dividend, interest, fee, tax, other}`. Amounts are
signed cash impacts: `deposit` > 0, `withdrawal`/`fee`/`tax` < 0, and
`dividend`/`interest`/`other` keep their sign (positive = cash in).

### 7.5 IBKR pitfalls

- **Client id in use:** error 326 / "client id already in use". Pick another id.
- **Read-only mode:** `readonly=True` prevents accidental orders client-side. The
  gateway may also enforce its own read-only setting.
- **Daily restart:** IB Gateway resets sessions; the container auto-restarts and
  re-logs in. Sync again after a reset.
- **2FA:** handled by the gateway (`TWOFA_TIMEOUT_ACTION=restart`); the app never
  sees credentials.
- **Pacing:** don't hammer `reqHistoricalData`; batch and cache.
- **Futures:** `marketValue` is notional (`price × multiplier × contracts`);
  `avg_cost` follows IB's convention. Use execution prices for cost basis.
- **Paper vs live:** this app refuses non-`DU` accounts unless `REQUIRE_PAPER=false`.

---

## 8. Learning data science from scratch (portfolio & risk)

A staged path. Each stage ends with a notebook and a written note. Do not skip the
toy examples — they are how you catch convention errors before real data hides
them.

### Stage 0 — Foundations (1–2 weeks)
- Python: functions, dataclasses, virtualenvs, exceptions.
- pandas: `read_sql`, `pivot`, `groupby`, `resample`, `merge_asof`.
- SQL: `SELECT`, `GROUP BY`, joins, window functions.
- Git: branches, commits, diffs.
- Deliverable: `00_databank_tour.ipynb` runs end-to-end.

### Stage 1 — Returns & statistics (2–3 weeks)
- Simple vs log returns; aggregation over time; annualisation.
- Mean, variance, covariance, correlation; why correlation is unstable.
- Distributions: skew, kurtosis, fat tails; QQ plots.
- Exercises: compute daily/annual returns for 3 symbols; compare simple vs log;
  build a correlation heatmap; compute rolling 60-day correlation.
- Deliverable: a reusable `returns.py` helper with tests.

### Stage 2 — Portfolio math (2–3 weeks)
- Weights, portfolio return/variance, diversification.
- Covariance matrix estimation; shrinkage (Ledoit-Wolf).
- TWR vs MWR; why deposits distort naive returns.
- Exercises: reproduce the Phase 1 TWR/MWR example; compute risk contributions on
  a 2-asset toy; compare equal-weight vs market-cap weight.
- Deliverable: `01_portfolio_data.ipynb` with a hand-checked TWR.

### Stage 3 — Risk (3–4 weeks)
- Volatility estimators: sample, EWMA, realised.
- Drawdowns; VaR/CVaR (historical, parametric, Cornish-Fisher).
- Beta, tracking error, factor exposures.
- Stress tests and Monte Carlo (bootstrap vs parametric).
- Exercises: compute 95%/99% VaR/CVaR three ways; backtest VaR exceptions;
  decompose risk by position; replay 2020.
- Deliverable: `03_risk_lab.ipynb` + a `risk.py` with toy-case tests.

### Stage 4 — Fundamentals & factors (3–4 weeks)
- Accounting basics: income statement, balance sheet, cash flow.
- ROIC/ROE, margins, FCF, leverage, dilution.
- Point-in-time discipline (`filed`), survivorship bias.
- Factor construction and cross-sectional standardisation.
- Exercises: build a 5-year quality panel for 10 companies from SEC facts; rank
  by a transparent score; regress returns on a simple value/momentum factor.
- Deliverable: `04_fundamentals_lab.ipynb` + one thesis Markdown.

### Stage 5 — Optimisation (3–4 weeks)
- Convex optimisation basics; `cvxpy`.
- Min-variance, max-Sharpe, risk parity, HRP.
- Constraints, turnover, transaction costs.
- Exercises: solve the same 3-asset problem four ways; show sensitivity to `μ`;
  simulate monthly rebalancing with costs.
- Deliverable: `05_construction_lab.ipynb` + `optimizer.py` with toy tests.

### Stage 6 — Advanced (ongoing)
- PCA and statistical factors.
- Fama-French regressions; custom factors.
- Regime detection (HMM), Bayesian estimation.
- Volatility forecasting (GARCH), return forecasting (be skeptical).
- Rigorous backtesting: walk-forward, purged CV, deflated Sharpe.
- Deliverable: one experiment per quarter, each with a baseline and an
  out-of-sample verdict.

### Reading list
- Wes McKinney, *Python for Data Analysis* (pandas foundations).
- Marcos López de Prado, *Advances in Financial Machine Learning* (backtesting,
  purged CV, HRP) and *Machine Learning for Asset Managers*.
- Grinold & Kahn, *Active Portfolio Management* (factors, risk).
- McNeil, Frey & Embrechts, *Quantitative Risk Management* (VaR/CVaR rigor).
- Rob Carver, *Systematic Trading* (practical portfolio construction).
- John Hull, *Options, Futures and Other Derivatives* (derivatives context).
- Ernest Chan, *Algorithmic Trading* (careful, dated but useful).

---

## 9. Model recipes (formulas you will implement)

### Risk
```
vol_annual      = std(r_daily) * sqrt(252)
EWMA variance   = λ σ²_{t-1} + (1-λ) r²_t          (λ≈0.94)
max_drawdown    = min(NAV_t / cummax(NAV_t) - 1)
VaR_hist(α)     = quantile(r, 1-α)
CVaR_hist(α)    = mean(r | r <= VaR_hist(α))
VaR_param(α)    = -(μ + z_{1-α} σ)                  (loss sign convention)
beta            = cov(r_p, r_b) / var(r_b)
RC_i            = w_i (Σw)_i / (wᵀΣw)               (sums to 1)
```

### Quality
```
ROIC   = EBIT(1 - tax) / (debt + equity - cash)
ROE    = net_income / avg_equity
FCF    = CFO - capex
FCF_yield = FCF / market_cap
Debt/EBITDA, interest_coverage = EBIT / interest
dilution = Δshares / shares_lag
```

### Construction
```
min_variance:  min wᵀΣw        s.t. 1ᵀw = 1, w >= 0
max_sharpe:    max (wᵀμ - rf) / sqrt(wᵀΣw)
risk_parity:   w_i (Σw)_i equal for all i
HRP:           cluster corr → quasi-diagonalise → recursive bisection
```

### Factors / PCA
```
r_i,t = α_i + β_i F_t + ε_i,t
Σ ≈ B Σ_F Bᵀ + D
PCA: eigen-decompose correlation matrix; keep k components explaining ≥ X%
```

---

## 10. Research workflow (notebook → model → app)

1. **Explore** in `research/notebooks/` with data from `data/portfolio.db` and
   `../DATABANK`.
2. **Freeze** the idea into a function with a documented input schema, formula
   version, and a toy-case test.
3. **Graduate** it to `backend/app/<module>.py`.
4. **Expose** it with a route in `main.py`.
5. **Render** it by adding a view under `frontend/js/views/` and a route in
   `frontend/js/router.js`.
6. **Journal** what you learned (module 06 / `research/theses/`).

Keep notebooks runnable top-to-bottom. Export intermediate data to
`research/data/` (Parquet preferred) so later notebooks are fast and reproducible.

---

## 11. Operational runbook

### Start / stop (host)
```bash
./scripts/run_dev.sh                      # foreground, Ctrl-C to stop
# or as a persistent user service:
make service                              # install + enable portfolio-os.service
systemctl --user restart portfolio-os
```

### Docker
```bash
make docker-up        # build + start on http://127.0.0.1:8420
make docker-logs      # follow logs
make docker-down      # stop
```

### Remote access (Tailscale, tailnet only)
Primary: `https://<TAILNET_HOST>:8443/`
Short URL: `http://<TAILNET_SHORT_HOST>:8420` (or `http://<TAILSCALE_IP>:8420`)

```bash
make service          # app on 127.0.0.1:8420 (user service)
make tailscale        # short-URL socat proxy on the Tailscale IP
tailscale serve status
```

Tailscale Serve is already configured and persists in tailscaled. To recreate it:
```bash
tailscale serve --bg --https=8443 http://127.0.0.1:8420
```
`--operator=$USER` is already set, so serve no longer needs sudo.
Do **not** Funnel this app — it is private financial data.

### Daily sync (optional automation)
```bash
./scripts/sync.sh
# crontab example (weekdays 21:30 local):
# 30 21 * * 1-5 cd <REPO_ROOT> && ./scripts/sync.sh >> data/sync.log 2>&1
```

### Backup
```bash
sqlite3 data/portfolio.db ".backup 'data/portfolio-$(date +%F).db'"
```
Or simply copy `data/portfolio.db` while the app is idle.

### Troubleshooting

| Symptom | Check | Fix |
|---------|-------|-----|
| `Gateway unreachable` | `docker ps`, IP, port | restart gateway, update `IB_HOST` |
| `client id already in use` | other tools | change `IB_CLIENT_ID` |
| `Refusing non-paper account` | account id | use paper or set `REQUIRE_PAPER=false` |
| Unrealized PnL `—` | summary tags / import | sync live, or import a statement |
| TWR/MWR `—` | <2 snapshots / no flows | sync daily, import NAV + cash flows |
| Benchmark unavailable | symbol coverage / network | choose another symbol, check yfinance |
| Import inserts 0 | already imported | expected (idempotent); use a new file/date |
| Gateway IP changed | container restart | update `.env` or use Docker mode |

---

## 12. Guardrails

- Keep the broker **read-only** unless you are consciously building execution
  (out of scope for Phases 1–6).
- Never commit `.env`, statements, or account identifiers.
- Every model gets a baseline and an out-of-sample check.
- Document formula versions and data vintages; future-you will thank you.
- When a number surprises you, reproduce it on a toy example before trusting it.

Happy building. The interesting part is yours.
