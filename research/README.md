# research/ — your lab

Everything here is yours. The dashboard is the *tracking* layer; this folder is
where the models, experiments, theses and learning notes live. Nothing here is
wired into the app automatically — graduation is a deliberate step.

## Layout

```
research/
├── README.md                 this file
├── docs/
│   ├── databank_guide.md     lake schemas, paths, DuckDB/Polars cookbook
│   └── ibkr_guide.md         gateway, ib_async, Activity Statement / Flex
├── notebooks/
│   ├── Quant-Research-Stack.ipynb  master map of my quant research stack, statuses and backlog
│   ├── archive/Portfolio-Research.ipynb  archived end-to-end BL / MVO / risk / simulation pipeline
│   ├── 00_databank_tour.ipynb      tour the lake (runnable)
│   ├── 01_portfolio_data.ipynb     read the book, hand-check TWR (runnable)
│   ├── ibkr_connect.ipynb          connect to IBKR, inspect the account (runnable)
│   ├── _template_model.ipynb       copy this for every new model
│   └── Phases/                     end-to-end research labs for Phases 1–6 (frozen yfinance snapshots)
├── models/                   calibrated artefacts, model cards
├── data/                     intermediate Parquet/CSV (gitignored)
└── theses/                   one Markdown thesis per company (Phase 6)
```

## Quickstart

```bash
# from the repo root
pip install -r requirements.txt
jupyter lab research/notebooks
```

The notebooks read:

- **Your book:** `data/portfolio.db` (SQLite) — snapshots, positions, transactions,
  cash flows.
- **The lake:** `../DATABANK/silver/...` and `../DATABANK/gold/...` (Parquet).
- **The phase labs:** a dated frozen snapshot under `research/data/snapshots/`
  (prices, metadata, statements, market caps, manifest) plus canonical
  `research/data/book_*.parquet` exports from Phase 1. Phase notebooks execute
  offline from these files.

## Conventions

- **Notebooks are runnable top-to-bottom.** No hidden state.
- **Export intermediates to `research/data/` as Parquet**, not CSV, when they get
  large. This keeps later notebooks fast and reproducible.
- **Name model artefacts with a date and version:** `hrp_weights_2026-12-07_v1.parquet`.
- **Write a model card** in `research/models/<name>.md`: purpose, inputs, formula,
  data vintage, validation, known failure modes.
- **Never commit** `research/data/`, `.env`, statements, or account identifiers.
- **Toy test first.** Every model gets a hand-computable example before real data.

## Graduation checklist (notebook → app)

A model may move into `backend/app/` when it has:

- [ ] a fixed input schema (and a loader),
- [ ] a documented formula and version,
- [ ] a unit test on a known toy case,
- [ ] deterministic output,
- [ ] a short note on limitations.

Then: add `<module>.py`, a route in `backend/app/main.py`, and replace the
corresponding view under `frontend/js/views/`.

## Quant research map

- `notebooks/Quant-Research-Stack.ipynb` — my master map of the quant research stack (return/risk/factor modeling, optimization, stress testing, ML, and data/engineering), with `Built` / `Partial` / `Planned` / `Platform` statuses, prioritized next experiments, and static execution-audit cells.
- `notebooks/archive/Portfolio-Research.ipynb` — archived end-to-end portfolio construction and risk pipeline (Black-Litterman, constrained optimization, Monte Carlo, VaR/CVaR, walk-forward); it was not audited in this pass and its Black-Litterman/equilibrium details should be rechecked before relying on them.
- `notebooks/Phases/README.md` — index of the six phase labs and their written companions. Each phase notebook and companion ends with both an extensions section and a tailored `My quant stack connection` section listing what is built, what is partial, and the next experiments from the master map.

## Phase roadmap

| Phase | Notebook | Model folder | Backend target |
|-------|----------|--------------|----------------|
| 1 Overview | `Phases/01_portfolio_overview_lab.ipynb` | — | `performance.py` (live) |
| 2 Analytics | `Phases/02_analytics_lab.ipynb` | — | `analytics.py` |
| 3 Risk | `Phases/03_risk_lab.ipynb` | — | `risk.py` |
| 4 Fundamentals | `Phases/04_fundamentals_lab.ipynb` | — | `fundamentals.py` |
| 5 Construction | `Phases/05_construction_lab.ipynb` | `research/models/` | `optimizer.py` |
| 6 Advanced | `Phases/06_advanced_lab.ipynb` | `research/models/` | `research.py` |

The `Phases/` notebooks are research-only and runnable end-to-end offline from dated frozen snapshots (`phase_utils.py` loads snapshot data; `book.py` exports/loads the canonical Phase 1 research books). They are not wired to the dashboard: the app runs its own pipeline (`backend/app/analytics.py`, `risk.py`, `fundamentals.py`, `optimizer.py`, `advanced.py`, `journal.py`) from the book of record, and the notebooks remain the place for research and experimentation. See `Phases/README.md` for details.

## Reading order

1. `notebooks/Quant-Research-Stack.ipynb` for the full quant research map, statuses, and backlog.
2. `notebooks/archive/Portfolio-Research.ipynb` for the archived portfolio construction and risk pipeline (not audited in the Phase 1–6 pass).
3. `../docs/history/PLAN.md` §6 (DATABANK) and §7 (IBKR) for the data plumbing.
4. `docs/databank_guide.md` while querying the lake.
5. `docs/ibkr_guide.md` while importing history.
6. `../docs/history/PLAN.md` §8 for the learning path and §9 for formulas.
