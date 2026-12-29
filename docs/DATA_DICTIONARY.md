# Data Dictionary

This document describes the data stores, file schemas and result artifacts used by
Portfolio OS and the research stack. It covers the live SQLite book of record,
the import formats, the frozen research snapshot, derived research artifacts,
configuration and result JSON files.

Conventions used below:

- Dates are ISO `YYYY-MM-DD`; timestamps are UTC or exchange-local strings as
  noted by the source table.
- Money values are in the account/reporting currency stated by the row. The
  dashboard does **not** convert FX; mixed-currency totals carry a warning.
- Portfolio weights are fractions (for example `0.18` means 18%) unless a field
  name or source says otherwise.
- The research snapshot is current-vintage yfinance data, not point-in-time, and
  is gitignored. Do not commit downloaded snapshots or live account exports.

---

## 1. SQLite book of record

Path: `PORTFOLIO_DATA_DIR/portfolio.db` (default `data/portfolio.db`, gitignored).
Schema version is tracked with SQLite `PRAGMA user_version`; migrations are in
`backend/app/db.py`.

### `accounts`

| Column | Type | Meaning |
|---|---|---|
| `account_id` | TEXT PK | Broker account id (for example paper `DU...`) |
| `label` | TEXT | Human-readable account label |
| `currency` | TEXT | Base currency |
| `is_paper` | INTEGER | `1` paper / `0` live |
| `broker` | TEXT | Defaults to `IBKR` |
| `created_at` | TEXT | Creation timestamp |

### `account_snapshots`

Grain: one row per account and market date. Source values include `ibkr_sync`,
`statement_import` and `manual`.

| Column | Type | Meaning |
|---|---|---|
| `id` | INTEGER PK | Surrogate id |
| `account_id` | TEXT | Account reference |
| `as_of` | TEXT | Market date `YYYY-MM-DD` |
| `net_liquidation` | REAL | Net liquidation value (NAV) |
| `cash` | REAL | Cash balance |
| `gross_position_value` | REAL | Gross holdings value |
| `unrealized_pnl` | REAL | Unrealised P&L |
| `realized_pnl` | REAL | Realised P&L |
| `accrued_cash` | REAL | Accrued cash |
| `currency` | TEXT | Snapshot currency |
| `source` | TEXT | Origin of the row |
| `ingested_at` | TEXT | Ingestion timestamp |

Unique key: `(account_id, as_of)`.

### `positions`

Grain: one row per account, date, symbol, security type, currency and contract id.
Source values include `ibkr_sync` and `statement_import`.

| Column | Type | Meaning |
|---|---|---|
| `id` | INTEGER PK | Surrogate id |
| `account_id` | TEXT | Account reference |
| `as_of` | TEXT | Snapshot date |
| `symbol` | TEXT | Instrument symbol |
| `sec_type` | TEXT | Broker security type (`STK`, `OPT`, `FUT`, `CASH`, `BOND`, `FUND`) |
| `currency` | TEXT | Instrument currency |
| `exchange` | TEXT | Exchange |
| `con_id` | INTEGER | IBKR contract id; `0` when unknown |
| `position` | REAL | Signed quantity (contracts) held |
| `avg_cost` | REAL | Average cost per unit |
| `market_price` | REAL | Mark price |
| `market_value` | REAL | Position market value |
| `unrealized_pnl` | REAL | Unrealised P&L |
| `realized_pnl` | REAL | Realised P&L |
| `multiplier` | REAL | Contract multiplier |
| `asset_class` | TEXT | Normalised class: `stock`, `etf`, `future`, `option`, `cash`, `other` |
| `source` | TEXT | Origin of the row |
| `ingested_at` | TEXT | Ingestion timestamp |

Unique key: `(account_id, as_of, symbol, sec_type, currency, con_id)`. The
`con_id` is part of the identity so distinct contracts on the same underlying are
kept separate.

### `transactions`

Grain: one row per execution.

| Column | Type | Meaning |
|---|---|---|
| `id` | INTEGER PK | Surrogate id |
| `account_id` | TEXT | Account reference |
| `exec_id` | TEXT | Broker execution id or synthetic statement hash |
| `symbol`, `sec_type`, `currency` | TEXT | Instrument identity |
| `side` | TEXT | `BUY` or `SELL` |
| `quantity` | REAL | Executed quantity |
| `price` | REAL | Execution price |
| `commission` | REAL | Commission/fee |
| `net_amount` | REAL | Signed cash impact including commission |
| `trade_time` | TEXT | Trade timestamp/date |
| `exchange` | TEXT | Execution exchange |
| `multiplier` | REAL | Contract multiplier |
| `order_id` | TEXT | Broker order id if available |
| `source` | TEXT | Origin of the row |
| `ingested_at` | TEXT | Ingestion timestamp |

Unique key: `(account_id, exec_id)`.

### `cash_flows`

Grain: one row per cash event. `amount` is signed cash impact: deposits
positive, withdrawals/fees/taxes negative, dividends/interest/other signed.

| Column | Type | Meaning |
|---|---|---|
| `id` | INTEGER PK | Surrogate id |
| `account_id` | TEXT | Account reference |
| `flow_date` | TEXT | Cash-flow date |
| `kind` | TEXT | `deposit`, `withdrawal`, `dividend`, `interest`, `fee`, `tax`, `other` |
| `symbol` | TEXT | Optional instrument symbol |
| `amount` | REAL | Signed cash impact |
| `currency` | TEXT | Currency |
| `description` | TEXT | Source description |
| `external_id` | TEXT | Stable synthetic id for idempotency |
| `source` | TEXT | Origin of the row |
| `ingested_at` | TEXT | Ingestion timestamp |

Unique key: `(account_id, external_id)`. The legacy sign migration is idempotent
and preserves external ids based on magnitudes for non-`other` kinds.

### `sync_runs`

One row per sync attempt: `id`, `account_id`, `started_at`, `finished_at`,
`status` (`running`, `ok`, `error`), `message`, `positions_count`, `tx_count`,
`snapshots_count`. Used for observability and crash cleanup at startup.

### `instrument_meta`

One row per symbol: `symbol` PK, `name`, `asset_class`, `sector`, `subsector`,
`currency`, `updated_at`. Seeded/updated by `scripts/seed_instrument_meta.py`;
manual classification overrides are stored here.

### `benchmark_prices`

One row per symbol/date: `symbol`, `date`, `close`, `source`, `fetched_at`.
Primary key `(symbol, date)`. Cache lookup prefers this table, then DATABANK
Silver Parquet, then yfinance; a cache is rejected if it is too sparse or has
large date gaps.

### `journal_entries`

One row per journal note: `id` PK, `entry_date`, `title`, `body`, `tags`,
`symbols`, `created_at`. Writes are via the journal API only.

### SQLite helpers and indexes

Indexes exist on snapshots by account/date, positions by account/date, cash flows
by account/date, and transactions by account/time. `db.py` also provides
`connect()` (commit/rollback context manager), `init_db()` and schema migrations.

---

## 2. Imported statement formats

### IBKR Activity Statement CSV

Expected shape: sectioned CSV with rows `Section,Header,...` and
`Section,Data,...`. Recognised sections include:

- `Statement` / `Account Information`: account id (must look like a broker
  account id; paper accounts start with `DU`).
- `Trades` / `Transactions`: symbol, date/time, buy/sell or quantity sign, price,
  commission, asset category, currency, exchange, net amount.
- `Deposits & Withdrawals`, `Dividends`, `Interest`, `Fees`, `Taxes`,
  `Cash Transactions`: date, amount, description/type, currency, symbol.
- `Change in NAV` / `NAV` / `Net Asset Value History`: date, net liquidation,
  cash, gross position value, P&L fields.
- `Open Positions` / `Positions`: symbol, category, currency, quantity, cost
  price, mark price, value, unrealised/realised P&L, exchange.

The synthetic demo fixture `examples/demo_statement.csv` follows this format.

### Simple cash-flow CSV

Accepted when the file is not an Activity Statement:

```csv
date,kind,symbol,amount,currency,description
2026-01-02,deposit,,10000,USD,funding
```

Required headers: `date`, `amount`. Optional: `kind`, `symbol`, `currency`,
`description`. Kinds are `deposit`, `withdrawal`, `dividend`, `interest`, `fee`,
`tax`, `other`; signs are normalised to the cash-impact convention above. This
format has no NAV or positions, so performance/risk views will report missing
history until snapshots/positions are imported or synced.

---

## 3. Frozen research snapshot

Directory: `research/data/snapshots/<YYYY-MM-DD>/` (current snapshot
`2026-12-19`, prices through `2026-12-18`). Files are read-only research inputs;
the snapshot is gitignored and its manifest records SHA-256 hashes.

| File | Shape / grain | Columns / fields | Notes |
|---|---|---|---|
| `prices.parquet` | Date × ticker | Ticker columns: sample holdings, factor proxies, `QQQ`, `^IRX`, `^TNX` | Adjusted closes; dates are the index. Risk-free series (`^IRX`, `^TNX`) are annualized quote levels, not price returns. |
| `prices_universe50.parquet` | Date × ticker | 50-name broad universe plus benchmark/factor proxies and risk-free tickers | Used by Phase 2 broad z-scores and Phase 6 50-name cross-section. |
| `splits.parquet` | One row per split | `ticker`, `date`, `ratio` | Used in Phase 4 split audit. |
| `metadata.json` | Object keyed by ticker | `ticker`, `name`, `sector`, `industry`, `country`, `marketCap`, `trailingPE`, `priceToBook`, `returnOnEquity`, `operatingMargins`, `revenueGrowth`, `earningsGrowth`, `beta` | Current-vintage metadata, not point-in-time. |
| `market_caps.json` | Object keyed by ticker | Market capitalisation in reporting currency | Snapshot market caps for Black–Litterman prior and cap buckets. |
| `info/<TICKER>.json` | Object per sample ticker | yfinance `info` fields (profile, quote stats, fundamentals, risk, analyst fields) | Includes current price/volume/bid/ask fields; use with vintage caveats. |
| `statements/<TICKER>_<statement>.parquet` | Line item × fiscal period | Rows are statement line items; columns are fiscal period dates (for example annual periods) | Financials, balance sheet and cash-flow statements; no SEC `filed` dates or accession numbers. |
| `manifest.json` | Object | `snapshot_date`, `downloaded_at_utc`, `yfinance_version`, `tickers`, `row_counts`, `sha256`, `files` | Integrity manifest; `tickers` lists prices/metadata/statements available. |

### Derived ETF holdings fixtures

`research/data/etf_holdings/` contains `SPY_2026-12-19.csv`,
`QQQ_2026-12-19.csv` and `TEMPLATE.csv`. Columns:

| Column | Meaning |
|---|---|
| `ticker` | Holding symbol |
| `weight` | Fraction of fund |
| `as_of` | Snapshot date |
| `source` | Source note (top-10 holdings excerpt, current undated source) |

These are top-10 excerpts, not full holdings, and are used only as proxies.

### Derived canonical books

Generated by Phase 1 `book.py` from the snapshot and written under
`research/data/` (gitignored). `BOOK_MODES` are `buy_and_hold`,
`rebalanced_daily` and `rebalanced_monthly`.

| Files | Grain | Columns |
|---|---|---|
| `book_nav.parquet` (long) and `book_nav_<mode>.parquet` (wide per mode) | Date per mode | `nav`, `holdings`, `cash` (and `mode`, `date` in long form) |
| `book_returns_daily.parquet` and per-mode files | Date per mode | `return` (simple daily return) |
| `book_weights_over_time.parquet` and per-mode files | Date per mode | One weight column per sample ticker |
| `book_flows.parquet` and per-mode files | Flow event | `date`, `flow`, `kind` (`deposit`/`withdrawal`) |

Other research data under `research/data/`:

- `phase_metadata.json`: ticker metadata used by Phase 2/3.
- `phase_universe_prices.parquet`: aligned price panel for the sample universe.
- `factors/`: factor inputs (ETF proxies or local Ken French CSVs when present).
- `fundamental_features_2026-12-19.parquet` and
  `fundamental_features_latest.parquet`: Phase 4 feature output; schema is in
  `fundamental_features_schema.json`.

---

## 4. Configuration files

| File | Purpose | Key fields |
|---|---|---|
| `config/research_config.yaml` | Central research parameters; source for `docs/ASSUMPTIONS.md` | `snapshot`, `universe`, `weights`, `windows`, `seeds`, `risk_free`, `covariance`, `risk_measures`, `stress`, `pOT`, `liquidity`, `phase4`, `phase5`, `phase6` |
| `research/config/construction_config.json` | Phase 5 construction/backtest parameters | lookbacks, backtest start, max weight, leverage/borrow spread, BL parameters, cost grid, CVaR, cardinality, vol target |
| `research/config/fundamentals_config.json` | Phase 4 thresholds and template masking lists | P/E divergence threshold, discount-rate/terminal-growth grids, bank/financial rules |
| `research/config/risk_liquidity_config.json` | Phase 3 liquidity assumptions | portfolio value, participation, impact coefficient, spread/ADV fallbacks |
| `research/config/advanced_config.json` | Phase 6 model settings | train/test/factor windows, HMM grid, forecast lags/embargo/refit, neural/anomaly/clustering settings |
| `research/config/benchmark_factor_universe.csv` | Broad factor universe definitions | Ticker/sector/factor inputs used by Phase 2 and Phase 4 |

`docs/ASSUMPTIONS.md` is generated from `config/research_config.yaml` by
`docs/build_docs.py --assumptions`; edit the YAML, not the generated register.

---

## 5. Result and verification JSON

All research outputs are under `research/results/` (plus some generated Parquet
and JSON artifacts). Main files:

| File | Top-level contents |
|---|---|
| `phase1_overview_metrics.json` | `snapshot`, `risk_free`, `inputs`, `main`, `deposit_policy`, `book_comparison`, `drawdowns`, `latest_allocation`, `relative_metrics`, `arithmetic_attribution`, `carino_attribution`, `brinson_fachler`, `factor_attribution`, `start_date_sensitivity` |
| `phase2_analytics_metrics.json` | `snapshot_date`, `universe`, weights and exposures, `factor_inputs`, `factor_scores_*`, `portfolio_factor_exposure`, `winsorization_audit`, `lw_shrinkage`, covariance/vol tables, `etf_overlap`, `concentration`, `oos_covariance`, rolling betas |
| `phase3_risk_metrics.json` | `book_mode`, `snapshot_window`, `summary`, `vol_table`, `drawdowns`, `beta`, `cf_1d_99`, `cf_21d_99`, `garch_params`, `student_t_params`, `pot_full`, `all_methods_1d`, `all_methods_21d`, `backtest`, liquidity/tail/component/stress tables |
| `phase4_fundamentals_metrics.json` | `config`, `universe`, `acceptance_checks`, `split_audit`, `pe_check`, `metrics`, `persistence`, `scoring`, `factor_features`, `reverse_dcf`, `thesis` |
| `phase5_construction_metrics.json` | `config`, covariance and weight tables, BL tables, `frontier_*`, `expected_return_*`, `cvar_*`, `advanced_*`, `backtest_table`, `cost_grid`, `significance_table`, `chosen_model`, `phase6_integration` |
| `phase6_advanced_metrics.json` | `config`, `pca`, `factor_*`, `hmm`, `bayes_means`, `bayes_covariance`, `forecast`, `volatility`, `dcc`, `autoencoder`, `anomaly`, `clustering`, `scorecard`, exports |
| `phase6_hierarchical_bayes_means.json` | Phase 6 hierarchical-Bayes export consumed by Phase 5 |
| `run_manifest.json` | Runner schema, timestamp, git info, snapshot id, environment/packages, seeds, options, per-notebook status/runtimes/error counts, failures |
| `consistency_report.json` | `passed`, `error_count`, `errors`, `checked_at_utc` from the consistency checker |
| `baseline_before.json` | Stage 0 baseline snapshot retained for audit comparison |
| `verification_*.json` | Stage verification checklists |
| `phase6_bayes_cov.parquet`, `phase6_bayes_means.parquet`, `phase6_regime_cov.parquet` | Phase 6 exported artifacts used by provenance checks and Phase 5 consumption |

Characteristics:

- Result JSON is the source for generated companions (`docs/build_docs.py`) and
  the README cheat sheet (`docs/build_readme.py`).
- Numeric tokens in current docs are checked against results/config by
  `scripts/check_doc_numbers.py`.
- Relative paths inside results are repository-relative after the cleanup pass;
  do not hand-edit result numbers. Re-run the affected notebook and regenerate.

---

## 6. Ownership and retention

- **Live account data** (`data/portfolio.db`, exports, statements) is private
  and gitignored; never commit it.
- **Synthetic demo data** (`examples/demo_statement.csv`) is fictional and safe
  to commit.
- **Frozen market snapshot** (`research/data/snapshots/...`) is read-only,
  gitignored and not redistributed; preserve its manifest hashes if copied.
- **Generated documentation** (`README.md`, `docs/PROJECT_STATUS.md`,
  `docs/ASSUMPTIONS.md`, phase companions,
  `research/docs/features_status_generated.md`) is regenerated by its script;
  fix the source/generator rather than editing by hand.
