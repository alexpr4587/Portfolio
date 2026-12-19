# Phases — end-to-end research notebooks

Runnable, research-only notebooks for each documented phase of Portfolio OS. They use a small **frozen yfinance snapshot** (`research/data/snapshots/2026-12-19/`) so every phase can be explored offline without IBKR, DATABANK, or the dashboard backend.

My master map, [`Quant-Research-Stack.ipynb`](../Quant-Research-Stack.ipynb), documents how these six labs fit into the wider quant research stack (return/risk/factor modeling, optimization, stress testing, ML, and infrastructure), what I still plan to build, and a static execution audit with a canonical-book scorecard. Each phase notebook and its narrative companion includes an extensions section with the current quant-stack outputs and a tailored `My quant stack connection` section covering what is built, what is partial, and the next experiments.

| # | Notebook | Phase / module | Core question |
|---|----------|----------------|---------------|
| 1 | `01_portfolio_overview_lab.ipynb` | Phase 1 — Portfolio Overview | What do I own and how is it doing? |
| 2 | `02_analytics_lab.ipynb` | Phase 2 — Portfolio Analytics | What am I actually exposed to? |
| 3 | `03_risk_lab.ipynb` | Phase 3 — Risk Management | How much can I lose, and where does risk come from? |
| 4 | `04_fundamentals_lab.ipynb` | Phase 4 — Quality Compounder Research | Is this a good business at a sensible price? |
| 5 | `05_construction_lab.ipynb` | Phase 5 — Portfolio Construction | How *should* I weight the book? |
| 6 | `06_advanced_lab.ipynb` | Phase 6 — Advanced Research | Do factors, regimes, and forecasts survive out of sample? |

Each notebook has a narrative companion explaining the idea, formulas, process, actual outputs, interpretation, and limitations:

- [`01_portfolio_overview_lab.md`](01_portfolio_overview_lab.md)
- [`02_analytics_lab.md`](02_analytics_lab.md)
- [`03_risk_lab.md`](03_risk_lab.md)
- [`04_fundamentals_lab.md`](04_fundamentals_lab.md)
- [`05_construction_lab.md`](05_construction_lab.md)
- [`06_advanced_lab.md`](06_advanced_lab.md)

## Sample universe

- Holdings: `AAPL, MSFT, NVDA, JPM, XOM, JNJ, PG, HD`
- Benchmark: `SPY`
- Phase 6 factor proxies: `SPY, IWM, IWD, IWF, QUAL, USMV`
- Extra research tickers: `QQQ` (overlap fixture), `^IRX` (13-week T-bill, preferred risk-free source), `^TNX` (10-year fallback)

`phase_utils.py` holds the shared frozen-snapshot data layer and plotting theme helpers. `load_prices`, `load_metadata`, statement/market-cap loaders, and `rf_annual_series`/`rf_daily_series` read from the dated snapshot under `research/data/snapshots/2026-12-19/` with no network calls. `book.py` builds and exports the canonical `buy_and_hold`, `rebalanced_daily`, and `rebalanced_monthly` research books to `research/data/book_*.parquet` for later phases and the master scorecard. A new snapshot date requires an explicit snapshot build.

## Run

```bash
# from the repo root
jupyter lab research/notebooks/Phases
```

Or execute headless:

```bash
jupyter nbconvert --to notebook --execute --inplace research/notebooks/Phases/02_analytics_lab.ipynb
```

Each notebook is top-to-bottom reproducible from the frozen snapshot (no network required), includes a toy/acceptance check where the plan specifies one, and ends with findings, limitations, and exercises.

## Research-only caveats

- The frozen snapshot is still current-vintage yfinance data, not point-in-time; it is fine for learning and prototyping, not for production backtests.
- Phase 4 fundamentals use frozen yfinance statement snapshots without SEC `filed` dates or accession numbers. Production Phase 4 should use DATABANK SEC facts.
- ETF overlap, ETF factor proxies, and bank/financial metrics use documented proxies/fixtures; read the limitations in each notebook before reusing a number.
- Graduation to `backend/app/` still requires a fixed input schema, documented formula/version, toy-case test, deterministic output, and a model card in `research/models/`.
