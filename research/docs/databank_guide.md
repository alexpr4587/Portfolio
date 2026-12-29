# DATABANK guide (research cheatsheet)

DATABANK is a local, free-first market-data lake: **Bronze → Silver → Gold**,
stored as ZSTD Parquet and queried with DuckDB, Polars or pandas. Canonical docs
live in `../../DATABANK/` (`DOCUMENTATION.md`, `DATA_DICTIONARY.md`,
`ARCHITECTURE.md`, `OPERATIONS.md`, `PROVIDERS.md`). This is the practical subset
you need for portfolio and risk research.

---

## 1. Layers

| Layer | Meaning | Rule |
|-------|---------|------|
| Bronze | raw provider records + provenance | never edited; append-only |
| Silver | cleaned, typed, UTC, deduped | current state per natural key |
| Gold | derived features | always regenerable from Silver + formula version |

**Never mix original data with computed indicators.** If you add a feature, put it
in Gold with a `formula_version`.

---

## 2. Paths

```
../DATABANK/
├── bronze/
│   ├── market/yahoo/daily_ohlcv/
│   ├── fundamentals/sec_filings/  fundamentals/sec_facts/
│   ├── macro/macro_observations/  macro/cot_reports/
│   ├── news/news_metadata/
│   ├── market/short_sale_volume/
│   └── quarantine/<dataset>/
├── silver/
│   ├── market/yahoo/daily_bars/          ← prices
│   ├── fundamentals/                     ← SEC facts
│   ├── macro/  news/  events/  etf/  options/
├── gold/
│   ├── technical_features/daily/         ← returns, vol, RSI, MACD
│   ├── adjusted_market/yahoo/adjusted_bars/  ← total-return index
│   ├── quality_metrics/  valuation/  volatility/
│   ├── macro_features/  options_analytics/  research_universe/
├── metadata/
│   ├── instrument_master.csv
│   ├── universe_membership.csv
│   ├── ticker_aliases.csv
│   └── catalog.parquet
├── state/databank.db
└── logs/
```

The project symlinks point to the local DATABANK lake (configured via `DATABANK_HOST_DIR`). In Docker the lake is
mounted read-only at `/databank`.

---

## 3. Schemas you will use

### Silver daily bars
`silver/market/yahoo/daily_bars/*.parquet`

| column | type | notes |
|--------|------|-------|
| `instrument_id` | string | bare upper ticker |
| `timestamp` | timestamp | UTC |
| `open, high, low, close, volume` | double | raw |
| `adjusted_close` | double | split/div adjusted (derived) |
| `frequency` | string | `1d` |
| `provider` | string | `yahoo` |
| `raw_timezone`, `is_adjusted` | | metadata |
| `source, retrieved_at, ingested_at, batch_id, schema_version, version` | | provenance |
| `year` | int | partition helper |

### Gold technical features
`gold/technical_features/daily/*.parquet` — Silver + `ret_1d, log_ret_1d,
vol_20d, sma_20, sma_50, sma_200, vol_mean_20, true_range, atr_14, rsi_14, macd,
formula_version, input_dataset, input_schema_version`.

### Gold adjusted bars
`gold/adjusted_market/yahoo/adjusted_bars/*.parquet` — `raw_*`, `split_factor`,
`split_adjusted_*`, `dividend_adjustment_factor`, `adjusted_*`,
**`total_return_index`**, `as_of`, `formula_version`.

Use `total_return_index` for rigorous total-return studies; use
`adjusted_close` only as a convenience.

### Fundamentals
Silver `fundamentals/` and Bronze `fundamentals/sec_facts`: `cik, concept, label,
unit, start, end/period_end, val, form, filed, accn, fy, fp, frame`.
**`filed` is the point-in-time anchor** — never use `period_end` alone in a
backtest.

### Macro
Bronze `macro/macro_observations`: `series_id, observation_date, value, units,
frequency, realtime_start, realtime_end, publication_date, ...`. ALFRED vintage
windows are in `realtime_start/end` when available.

---

## 4. DuckDB cookbook

```python
import duckdb
con = duckdb.connect()
```

**Daily bars for one symbol**
```python
df = con.sql("""
    SELECT CAST(timestamp AS DATE) AS d, open, high, low, close, adjusted_close, volume
    FROM read_parquet('../DATABANK/silver/market/yahoo/daily_bars/*.parquet')
    WHERE instrument_id = 'A'
    ORDER BY d
""").df()
```

**Discover coverage (important: the lake is not complete)**
```python
con.sql("""
    SELECT instrument_id, COUNT(*) AS n, MIN(timestamp) AS first, MAX(timestamp) AS last
    FROM read_parquet('../DATABANK/silver/market/yahoo/daily_bars/*.parquet')
    GROUP BY 1 ORDER BY n DESC LIMIT 20
""").df()
```

**Returns matrix**
```python
symbols = ['A', 'AAPL', 'MSFT']  # verify coverage first
prices = con.sql(f"""
    SELECT CAST(timestamp AS DATE) AS d, instrument_id, adjusted_close
    FROM read_parquet('../DATABANK/silver/market/yahoo/daily_bars/*.parquet')
    WHERE instrument_id IN {tuple(symbols)}
""").df().pivot(index='d', columns='instrument_id', values='adjusted_close')
returns = prices.pct_change().dropna()
```

**Technical features (no recompute)**
```python
tech = con.sql("""
    SELECT instrument_id, CAST(timestamp AS DATE) AS d, close, ret_1d, vol_20d, rsi_14, macd
    FROM read_parquet('../DATABANK/gold/technical_features/daily/*.parquet')
    WHERE instrument_id = 'A'
    ORDER BY d
""").df()
```

**Total-return index**
```python
tr = con.sql("""
    SELECT CAST(timestamp AS DATE) AS d, total_return_index
    FROM read_parquet('../DATABANK/gold/adjusted_market/yahoo/adjusted_bars/*.parquet')
    WHERE instrument_id = 'A'
    ORDER BY d
""").df()
```

**Point-in-time fundamentals**
```python
facts = con.sql("""
    SELECT cik, concept, start, "end", val, filed, form, accn
    FROM read_parquet('../DATABANK/silver/fundamentals/**/*.parquet')
    WHERE concept IN ('Revenues','NetIncomeLoss','OperatingIncomeLoss')
    ORDER BY filed
""").df()
```

**Macro series**
```python
macro = con.sql("""
    SELECT series_id, observation_date, value, realtime_start, realtime_end
    FROM read_parquet('../DATABANK/bronze/macro/macro_observations/*.parquet')
    WHERE series_id = 'DGS10'
    ORDER BY observation_date
""").df()
```

**Metadata**
```python
import pandas as pd
master = pd.read_csv('../DATABANK/metadata/instrument_master.csv')
membership = pd.read_csv('../DATABANK/metadata/universe_membership.csv')
```

---

## 5. Polars cookbook

```python
import polars as pl

bars = (
    pl.scan_parquet('../DATABANK/silver/market/yahoo/daily_bars/*.parquet')
      .filter(pl.col('instrument_id') == 'A')
      .select('timestamp', 'close', 'adjusted_close')
      .sort('timestamp')
      .collect()
)
```

---

## 6. CLI

```bash
cd ../DATABANK
python3 -m databank.cli status
python3 -m databank.cli catalog
python3 -m databank.cli ingest daily --limit 5 --start 2024-01-01
python3 -m databank.cli process daily
python3 -m databank.cli gold technicals
python3 -m databank.cli validate
python3 -m databank.cli dashboard      # http://127.0.0.1:8765
```

Backfills are explicit (`backfill daily --start ...`); there is no implicit
full-history fetch. The daily pipeline is automated by a systemd user timer.

---

## 7. Data quality & point-in-time rules

- **Check coverage before modelling.** Some tickers have only a handful of rows;
  ETFs/benchmarks may be absent. `SPY` was absent in this lake at build time.
- **Deduplicate** by natural key; Silver should already be deduped, but verify.
- **Align dates** across symbols; do not forward-fill prices across long gaps
  blindly.
- **Use `filed`, not `period_end`,** for fundamentals in backtests.
- **Respect vintages** for macro (`realtime_start/end`).
- **Adjusted vs total return:** prefer `total_return_index` for long-horizon
  return studies.
- **Legacy rows** may have `source/retrieved_at = "unavailable"`. Filter if you
  need full provenance.
- **Ticker identity:** use `instrument_id` and `ticker_aliases.csv`; universe
  membership is effective-dated.

---

## 8. Adding a symbol

1. Check `metadata/instrument_master.csv` and the universe config in
   `../DATABANK/config/universe.yaml`.
2. Add the ticker to the appropriate universe tier (or use the ingest `--ticker`
   flag for a one-off).
3. Run:
   ```bash
   python3 -m databank.cli ingest daily --ticker NEWTICKER --start 2024-01-01
   python3 -m databank.cli process daily
   python3 -m databank.cli gold technicals
   ```
4. Verify with a DuckDB query before relying on it.

---

## 9. Joining your portfolio to the lake

```python
import sqlite3, duckdb, pandas as pd

book = sqlite3.connect('data/portfolio.db')
pos = pd.read_sql("""
    SELECT symbol, position, market_value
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
returns = panel.pct_change().dropna()
portfolio = (returns * weights).sum(axis=1)
```

If a held symbol is missing from the lake, either add it (above) or fetch it with
`yfinance` into `research/data/` and document the source.

---

## 10. Reproducibility

- Record the **as-of date** of every extract.
- Save intermediate panels to `research/data/*.parquet`.
- Put the query in the notebook, not only in your head.
- Note the `formula_version` when using Gold features.
- Re-run after DATABANK backfills; numbers can change.
