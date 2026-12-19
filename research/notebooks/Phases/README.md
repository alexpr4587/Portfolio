# Phases — end-to-end research notebooks

Runnable, research-only notebooks for each documented phase of Portfolio OS. They use a small **yfinance** universe so every phase can be explored without IBKR, DATABANK, or the dashboard backend.

My master map, [`Quant-Research-Stack.ipynb`](../Quant-Research-Stack.ipynb), documents how these six labs fit into the wider quant research stack (return/risk/factor modeling, optimization, stress testing, ML, and infrastructure) and what I still plan to build. Each phase notebook and its narrative companion includes an extensions section with the current quant-stack outputs and a tailored `My quant stack connection` section covering what is built, what is partial, and the next experiments.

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

`phase_utils.py` holds the shared download/cache and plotting theme helpers. Prices are cached under `research/data/phase_universe_prices.parquet` (gitignored); delete it to force a fresh download. `load_metadata` similarly caches current yfinance metadata under `research/data/phase_metadata.json`.

## Run

```bash
# from the repo root
jupyter lab research/notebooks/Phases
```

Or execute headless:

```bash
jupyter nbconvert --to notebook --execute --inplace research/notebooks/Phases/02_analytics_lab.ipynb
```

Each notebook is top-to-bottom reproducible, includes a toy/acceptance check where the plan specifies one, and ends with findings, limitations, and exercises.

## Research-only caveats

- yfinance prices/metadata are current-vintage, not point-in-time; they are fine for learning and prototyping, not for production backtests.
- Phase 4 fundamentals use yfinance statement snapshots without SEC `filed` dates or accession numbers. Production Phase 4 should use DATABANK SEC facts.
- ETF overlap and bank/financial metrics use documented proxies/fixtures; read the limitations in each notebook before reusing a number.
- Graduation to `backend/app/` still requires a fixed input schema, documented formula/version, toy-case test, deterministic output, and a model card in `research/models/`.
