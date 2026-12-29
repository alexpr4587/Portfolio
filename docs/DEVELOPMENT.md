# Development Guide

This guide covers local setup, the offline demo, tests and quality gates,
documentation generators, and the workflow for changing the project. It assumes
commands run from the repository root unless noted.

## 1. Tooling and layout

- Python `>=3.10` for the app; research and CI use Python 3.11; the Docker image
  uses Python 3.12.
- Backend: FastAPI + SQLite (`backend/app/`). Frontend: static HTML/CSS/vanilla
  JS served by FastAPI (`frontend/`); there is no Node build step.
- Research: notebooks in `research/notebooks/Phases/`, reusable code in `src/`,
  frozen data under `research/data/snapshots/` (gitignored).
- Tests: `tests/`, configured by `[tool.pytest.ini_options]` in `pyproject.toml`.
- No broker credentials are stored. `.env` is gitignored; copy from
  `.env.example`.

## 2. App setup and demo (no IBKR)

Install app dependencies and start from an isolated demo database:

```bash
python -m pip install -r requirements.txt
cp .env.example .env              # optional for the demo; no IBKR needed

PORTFOLIO_DATA_DIR=/tmp/portfolio-os-demo \
  python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8420
```

In another terminal, import the fictional Activity Statement fixture:

```bash
curl -F "file=@examples/demo_statement.csv" \
  http://127.0.0.1:8420/api/import/statement
```

Open `http://127.0.0.1:8420`. Re-importing the same file is idempotent.
`/tmp/portfolio-os-demo` can be deleted to reset the demo. The demo never
connects to IBKR and does not touch `data/portfolio.db`.

For normal host development with IBKR read-only sync, run `./scripts/run_dev.sh`
(creates `.env` if missing and starts uvicorn on `APP_HOST`/`APP_PORT`). For
Docker, `docker compose up -d --build` builds only `backend/` and `frontend/` and
mounts `DATABANK` read-only; the app cannot import `src/` or the research stack.

## 3. Research environment

```bash
python -m pip install -r requirements-research.txt   # includes requirements.txt
make research                                        # jupyter lab research/notebooks
```

The full labs need the frozen snapshot at
`research/data/snapshots/2026-12-19/` and the derived research books. The
snapshot is gitignored and not redistributed, so a clean clone can still run the
static checks and the runner smoke test but cannot reproduce every lab without
supplying the snapshot/data.

Useful commands when the snapshot and derived data are present:

```bash
make snapshot     # verify the snapshot loads
make run          # execute the six labs + master notebook via scripts/run_all.py
make verify       # run + consistency check + pytest
```

`make run` writes `research/results/run_manifest.json` with git commit, snapshot
id, package versions, per-notebook status/runtimes and error counts. The runner
can also be invoked as `python scripts/run_all.py` from the repo root.

## 4. Tests and quality gates

Fast, no-snapshot gates (what CI runs):

```bash
python -m pytest -q
make check-ci                      # static consistency checks; no frozen data
make smoke                         # runner smoke test on a fixture notebook
python docs/build_readme.py --check
python docs/build_docs.py --check
python scripts/render_features.py --check
python scripts/check_doc_numbers.py
```

- `pytest -q` covers backend importers/DB/performance/risk/construction/
  advanced, cross-implementation checks, builder tests and frontend chart logic.
- `make check-ci` writes `/tmp/consistency_report.json` and validates static
  invariants without data; `make check` is the fuller version that also checks
  data/results and writes `research/results/consistency_report.json`.
- `make smoke` runs `tests/fixtures/smoke_notebook.ipynb` through the runner.
- `docs/build_docs.py --check` verifies the six phase companion `.md` files match
  the results JSON and templates; `--assumptions` regenerates the parameter
  register.
- `docs/build_readme.py --check` verifies README numbers match results JSON.
- `scripts/render_features.py --check` verifies both feature-status views match
  `features_status.yaml`.
- `scripts/check_doc_numbers.py` scans current docs and notebooks for numeric
  claims absent from results/config. Do not add hand-typed result numbers; add
  them to JSON/templates/generators instead.

Optional linting: `ruff` is configured in `pyproject.toml` (line length 100), but
it is not part of CI. For JS changes, run `node --check` on each edited file.

## 5. Documentation generators and source-of-truth rules

| Output | Source | Regenerate |
|---|---|---|
| `README.md` (cheat sheet and current sections) | `docs/build_readme.py`, results JSON | `python docs/build_readme.py` |
| Phase companion `.md` files (`research/notebooks/Phases/*_lab.md`) | `docs/templates/phaseN.md.tmpl` + `research/results/*.json` | `python docs/build_docs.py` |
| `docs/ASSUMPTIONS.md` | `config/research_config.yaml` | `python docs/build_docs.py --assumptions` |
| `docs/PROJECT_STATUS.md`, `research/docs/features_status_generated.md` | `features_status.yaml` | `python scripts/render_features.py` |

Rules:

- Edit the source (template, YAML, results-producing notebook/code), not the
  generated file.
- When results change, rerun the affected notebook(s) with `scripts/run_all.py`,
  then regenerate companions/README/feature views.
- Keep historical audit/planning notes in `docs/history/`; they are not current
  documentation. Current docs: `README.md`, `ARCHITECTURE.md`, `docs/METHODS.md`,
  `docs/DATA_DICTIONARY.md`, `docs/DEVELOPMENT.md`, `docs/PROJECT_STATUS.md`,
  `docs/LIMITATIONS.md`, `docs/GUIA_DE_ESTUDIO.md`.
- Do not commit `.env`, `data/portfolio.db`, real statements/exports, the frozen
  snapshot or generated research data under `research/data/`. The synthetic
  fixture `examples/demo_statement.csv` is safe to commit.

## 6. Changing code

- **Features and capabilities**: add to `features_status.yaml` with an
  accurate `built`/`partial`/`planned` status and regenerate both feature views.
- **Research parameters**: add to `config/research_config.yaml` and regenerate
  `docs/ASSUMPTIONS.md`; do not bury new magic numbers in notebooks.
- **SQLite schema**: update `backend/app/db.py` migrations and
  `docs/DATA_DICTIONARY.md`; add a DB test in `tests/test_backend_db.py`.
- **Importers**: Activity Statement and cash-flow parsing live in
  `backend/app/importers.py`; fixtures/tests are in `tests/test_backend_importers.py`.
- **App math**: backend runtime computations live in `backend/app/`; research
  equivalents live in `src/`. They are intentionally separate paths; changes that
  affect both must keep cross-implementation tests meaningful rather than hiding
  differences.
- **Documentation**: update current prose for behavior changes; update
  `docs/METHODS.md` when a formula/assumption changes and `docs/LIMITATIONS.md`
  when a caveat is added/removed.

## 7. Contribution checklist

1. Make the change and add/update focused tests.
2. Run the relevant fast gates from section 4 (all of them before opening a PR).
3. If results or parameters changed, rerun the affected notebooks and regenerate
   generated docs; verify `--check` commands are clean.
4. Run `git status` and review the diff; ensure no secrets, account data or
   snapshot data are staged.
5. Commit with a concise message describing behavior, not just files touched.
   CI runs pytest, `make check-ci`, and `make smoke` on pushes/PRs to `main`
   and `audit-fixes`.

## 8. Common issues

- **Research lab fails on missing data**: the frozen snapshot and derived books
  are gitignored; supply them or run only the static/smoke gates.
- **Dashboard panels show coverage warnings**: benchmark/price backfills depend
  on the position history, benchmark cache, `DATABANK_DIR` or yfinance; the app
  remains usable and shows warnings instead of fabricating data.
- **`check_doc_numbers.py` fails**: a numeric claim in current docs does not
  match results/config. Move the number into a generator/result or fix the
  documented claim; historical docs under `docs/history/` are excluded.
- **Broker sync refused**: `REQUIRE_PAPER=true` rejects non-paper accounts unless
  explicitly disabled for a read-only live setup; check `ACCOUNT_ALLOWLIST`.
