#!/usr/bin/env python3
"""Generate README.md from static project text plus executed results JSON.

The single result value quoted in the README is filled from
``research/results/phase1_overview_metrics.json``; no README number is
hand-typed from notebook output. Use ``--check`` to verify that the committed
README matches the generator without writing it.
"""

from __future__ import annotations

import argparse
import difflib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "research" / "results"
README = ROOT / "README.md"


def pct(value, digits=2):
    if value is None:
        return "n/a"
    return f"{value:.{digits}%}"


def load(name):
    return json.loads((RESULTS / name).read_text())


def one_match(rows, key, value, label):
    matches = [row for row in rows if row[key] == value]
    if len(matches) != 1:
        raise ValueError(f"expected one {label}, found {len(matches)}")
    return matches[0]


def render() -> str:
    p1 = load("phase1_overview_metrics.json")
    latest_nvda_weight = one_match(
        p1["latest_allocation"], "ticker", "NVDA", "NVDA latest allocation"
    )["weight"]

    lines = [
        "# Portfolio OS",
        "",
        "A personal portfolio research and management system: read-only IBKR sync and",
        "statement import, a FastAPI + SQLite dashboard, a reusable Python research",
        "library, and six reproducible quant-research notebooks.",
        "",
        "![Portfolio overview](docs/assets/screenshots/overview.png)",
        "",
        "*Portfolio overview on a fully synthetic multi-year demo book. Demo data",
        "(synthetic): holdings, prices, cash flows and results are fictional.*",
        "",
        "## What it does",
        "",
        "- **App** (`backend/app/`, `frontend/`): FastAPI + SQLite + vanilla JS dashboard.",
        "  Syncs read-only IBKR snapshots or imports IBKR Activity Statements, keeps a dated",
        "  book of record, and computes performance (TWR, MWR/XIRR), exposures, risk/VaR/ES,",
        "  fundamentals, construction comparisons, quant-lab panels, advanced diagnostics",
        "  and a journal.",
        "- **Research library** (`src/`): estimators, shrinkage covariance, optimizers",
        "  (min-variance, risk parity, HRP, Black-Litterman, CVaR LP, Kelly), a portfolio",
        "  engine, advanced diagnostics and forecast-evaluation helpers.",
        "- **Research notebooks** (`research/notebooks/Phases/`): six executable labs —",
        "  accounting and attribution, analytics, risk and tails, fundamentals, portfolio",
        "  construction, and advanced research. They run offline from the frozen snapshot",
        "  and write results JSON and model cards. They are not wired into the dashboard.",
        "",
        "The app does not import `src/`; the two share concepts but are separate code",
        "paths. See [`ARCHITECTURE.md`](ARCHITECTURE.md) for the system boundaries.",
        "",
        "![Risk management](docs/assets/screenshots/risk.png)",
        "",
        "*Risk management on the synthetic demo book: volatility, drawdowns, VaR/ES by",
        "method and beta. Demo data (synthetic).*",
        "",
        "![Portfolio construction](docs/assets/screenshots/construction.png)",
        "",
        "*Portfolio construction on the synthetic demo book: equal weight, minimum",
        "variance, risk parity and HRP compared with the held book. Demo data (synthetic).*",
        "",
        "![Quant Lab](docs/assets/screenshots/quantlab.png)",
        "",
        "*Quant Lab on the synthetic demo book: Monte Carlo, Black-Litterman, efficient",
        "frontier, factor structure and stress. Demo data (synthetic).*",
        "",
        "Research results are diagnostics from a frozen snapshot, not a live track record.",
        f"In the 2019+ canonical book, NVDA latest weight {pct(latest_nvda_weight)} reflects",
        "price drift, not a target allocation. Full tables, interpretations and caveats live",
        "in [`docs/METHODS.md`](docs/METHODS.md), [`docs/PROJECT_STATUS.md`](docs/PROJECT_STATUS.md)",
        "and the phase companions under `research/notebooks/Phases/`.",
        "",
        "## What I learned",
        "",
        "**Look-ahead bias can make a backtest look brilliant for the wrong reason.** The",
        "Phase 5 walk-forward gave the strategy today's market-cap weights and today's",
        "Phase 4 scores to trade from 2019, and passed today's flat risk-free rate into past",
        "rebalances. Black-Litterman therefore \"knew the future\": its headline Sharpe was",
        "the highest in the table and was invalid as a backtest result.",
        "",
        "What changed: Black-Litterman was removed from the walk-forward strategy list and",
        "all backtest comparisons, while the static Black-Litterman section remains and is",
        "labelled as of the snapshot date, not backtested. The risk-free rate is now looked",
        "up from the rate known at each rebalance date. A regression test mutates every",
        "observation after a rebalance date — returns, rates and market context — and asserts",
        "that the weights chosen on that date do not change:",
        "[`tests/test_phase5_causal.py`](tests/test_phase5_causal.py). The trailing-window",
        "causality and cost checks are in",
        "[`tests/test_phase3_audit.py`](tests/test_phase3_audit.py).",
        "",
        "The full before/after explanation is in",
        "[`docs/history/FIX_REPORT.md`](docs/history/FIX_REPORT.md) and the method register",
        "in [`docs/METHODS.md`](docs/METHODS.md).",
        "",
        "## Data flow",
        "",
        "```mermaid",
        "flowchart LR",
        "  subgraph APP[\"Portfolio OS app\"]",
        "    UI[Browser UI] --> API[FastAPI API]",
        "    API --> IMP[Statement importer]",
        "    API -->|read-only sync| IBKR[IBKR gateway]",
        "    IBKR --> ING[ingest]",
        "    IMP --> DB[(SQLite book of record)]",
        "    ING --> DB",
        "    DB --> API",
        "    API --> BM[Benchmark prices: cache, DATABANK, yfinance]",
        "  end",
        "  subgraph RES[\"Offline research stack\"]",
        "    SNAP[Frozen dated snapshot] --> UTILS[phase_utils loaders]",
        "    UTILS --> P1[Phase 1 accounting and book exports]",
        "    P1 --> LABS[Phase 2 to Phase 6 labs and src library]",
        "    LABS --> OUT[Results JSON and model cards]",
        "    OUT --> DOCS[docs builders and consistency checks]",
        "  end",
        "```",
        "",
        "The app runs its own pipeline over the user's book; the research labs read the",
        "frozen snapshot and never touch the live database or app routes.",
        "",
        "## Tech stack",
        "",
        "- **App:** Python, FastAPI, SQLite, vanilla HTML/CSS/ES modules (no build step),",
        "  `ib_async`, pandas, NumPy, yfinance.",
        "- **Research:** Jupyter, pandas, NumPy, SciPy, statsmodels, scikit-learn, cvxpy,",
        "  arch, hmmlearn, PyTorch, XGBoost, LightGBM.",
        "- **Quality and ops:** pytest, Ruff config, GitHub Actions, Docker Compose, and",
        "  consistency/document-number checks.",
        "",
        "## Quickstart",
        "",
        "Tested from a clean dependency install with an isolated demo database and no IBKR",
        "connection. The demo CSV is fictional (`DU0000000`) and re-importing it is",
        "idempotent.",
        "",
        "```bash",
        "python -m venv .venv",
        "source .venv/bin/activate",
        "python -m pip install -r requirements.txt",
        "cp .env.example .env",
        "",
        "PORTFOLIO_DATA_DIR=/tmp/portfolio-os-demo \\",
        "  python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8420",
        "```",
        "",
        "In a second terminal, import the synthetic Activity Statement:",
        "",
        "```bash",
        "curl -F \"file=@examples/demo_statement.csv\" \\",
        "  http://127.0.0.1:8420/api/import/statement",
        "```",
        "",
        "Open `http://127.0.0.1:8420`. With no network, the book, performance and statement",
        "views still work; benchmark-dependent panels show coverage warnings unless a",
        "cached or seeded history is present. The README screenshots use a deterministic",
        "multi-year synthetic demo generated into an isolated directory:",
        "",
        "```bash",
        "python scripts/seed_demo.py --data-dir /tmp/portfolio-os-demo",
        "PORTFOLIO_DATA_DIR=/tmp/portfolio-os-demo \\",
        "  python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8420",
        "```",
        "",
        "For the notebook environment, install `requirements-research.txt` and run",
        "`make research`.",
        "",
        "## Tests and checks",
        "",
        "```bash",
        "python -m pytest -q       # unit and integration tests",
        "make check-ci             # static consistency checks (no frozen data)",
        "make smoke                # notebook-runner smoke test",
        "make check                # full consistency checks (needs the local frozen snapshot)",
        "```",
        "",
        "The frozen snapshot is gitignored, so a clean clone can run the tests, static checks",
        "and runner smoke test, but cannot rerun every lab without supplying the data. More",
        "commands are in [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md).",
        "",
        "## Repository structure",
        "",
        "```text",
        "backend/app/    FastAPI API, SQLite schema, importers, performance/risk/analytics",
        "frontend/       static dashboard (HTML/CSS/vanilla JS, no build step)",
        "src/            reusable research library (estimators, optimizers, engine, models)",
        "research/       six phase notebooks, results JSON, model cards, configs, snapshot",
        "docs/           methods, data dictionary, limitations, status, study guide",
        "scripts/        notebook runner, consistency checks, doc helpers",
        "tests/          backend, research, documentation and chart-logic tests",
        "```",
        "",
        "Detailed mapping: [`ARCHITECTURE.md`](ARCHITECTURE.md).",
        "",
        "## Limitations and roadmap",
        "",
        "- **Not a trading system:** read-only broker access; no order endpoints or execution.",
        "- **Not a live track record:** research books are diagnostics from a frozen snapshot,",
        "  not the user's account performance. The data is current-vintage yfinance, so",
        "  survivorship, restatements and look-ahead risks remain.",
        "- **Clean-clone limits:** the frozen snapshot is not committed; full lab",
        "  reproduction requires supplying it. The dashboard does not convert FX and reports",
        "  a warning when non-base currencies are summed.",
        "- **Honest status:** some features are partial or planned; see",
        "  [`docs/PROJECT_STATUS.md`](docs/PROJECT_STATUS.md) and",
        "  [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md).",
        "",
        "Roadmap: point-in-time, survivorship-free datasets; richer transaction-cost and",
        "slippage models with event-driven backtesting; fitted copula tail dependence; and",
        "model monitoring/drift detection. The live backlog is tracked in",
        "`features_status.yaml` and rendered in [`docs/PROJECT_STATUS.md`](docs/PROJECT_STATUS.md).",
        "",
        "## Author",
        "",
        "Built by a Data Science Engineering student as a learning and research project. The",
        "project was developed with help from AI coding tools; results are generated by",
        "reproducible scripts and verified by the test suite.",
        "",
        "More detail: [`docs/DATA_DICTIONARY.md`](docs/DATA_DICTIONARY.md),",
        "[`docs/ASSUMPTIONS.md`](docs/ASSUMPTIONS.md),",
        "[`docs/GLOSSARY.md`](docs/GLOSSARY.md), and the Spanish study guide",
        "[`docs/GUIA_DE_ESTUDIO.md`](docs/GUIA_DE_ESTUDIO.md).",
        "",
    ]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Fail if README.md differs from generated output.")
    args = parser.parse_args(argv)
    rendered = render()
    if args.check:
        current = README.read_text() if README.exists() else ""
        if current != rendered:
            sys.stdout.writelines(
                difflib.unified_diff(
                    current.splitlines(keepends=True),
                    rendered.splitlines(keepends=True),
                    fromfile=str(README.relative_to(ROOT)),
                    tofile="generated README.md",
                )
            )
            print("README.md is out of date; run docs/build_readme.py", file=sys.stderr)
            return 1
        print("README.md matches generator")
        return 0
    README.write_text(rendered)
    print("Wrote README.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
