# Portfolio OS

A personal **portfolio research & management system** with a professional,
institutional-style web terminal. Phase 1 (Portfolio Tracker) is live and
connected to a running **Interactive Brokers Gateway** container. Phases 2–6 in
the web app remain placeholders for you to build the production quantitative
models yourself; independent exploratory research labs for those topics live
under `research/notebooks/Phases/` and are not wired into the app.

> Read-only towards the broker. No order endpoints exist in this app.

![modules](https://img.shields.io/badge/modules-6-10131a) ![phase](https://img.shields.io/badge/phase_1-live-7fd1c0) ![phases](https://img.shields.io/badge/phases_2--6-your_lab-a79bf0)

## What works today (Phase 1)

- **IBKR connection** to the `ib-gateway` container (paper account, read-only).
- **Transactions import** from IBKR Activity Statement CSV (trades, dividends,
  interest, fees, deposits, withdrawals, NAV history, open positions).
- **Position history** — every sync stores a dated position snapshot.
- **Performance tracking** — daily NAV snapshots, TWR and MWR (XIRR), monthly and
  annual returns.
- **Dividends & cash flows** — totals and a ledger.
- **Benchmark comparison** — cache → DATABANK Silver → yfinance fallback.
- **CSV exports** for research notebooks.
- **Institutional terminal UI** — persistent sidebar, Overview, Portfolio,
  Data & Integrations and Settings, with compact tables, charts and diagnostics.
- **Phase 2–6 placeholders** that explain the planned inputs and build targets
  without fabricating analytics or risk metrics. The separate Phase 1–6 research
  notebooks under `research/notebooks/Phases/` are exploratory labs only and are
  not connected to the UI or backend.

## The six modules

| # | Module | Phase | Status |
|---|--------|-------|--------|
| 01 | Portfolio Overview | 1 | **live** |
| 02 | Portfolio Analytics | 2 | placeholder |
| 03 | Risk Management | 3 | placeholder |
| 04 | Quality Compounder Research | 4 | placeholder |
| 05 | Portfolio Construction | 5 | planned |
| 06 | Investment Journal | 6 | planned |

## Quickstart (host mode)

Prerequisites: Python 3.10+, the `tapedeck-ibgateway-1` container running, and
optionally the sibling `../DATABANK` checkout.

```bash
cp .env.example .env
# If the gateway IP is not 172.19.0.2, find it with:
docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' tapedeck-ibgateway-1
# ...then set IB_HOST in .env.

pip install -r requirements.txt
./scripts/run_dev.sh          # http://127.0.0.1:8420
```

For the research notebooks, install the extra tooling and start Jupyter:

```bash
pip install -r requirements-research.txt
make research                 # jupyter lab research/notebooks
```

Open the dashboard, press **Sync IBKR**, and your account appears. The API only
exposes today's executions, so for dividends/deposits/NAV history use
**Import statement** with an Activity Statement CSV (see `PLAN.md` §7).

## Docker mode (robust to gateway IP changes)

The gateway lives on the `tapedeck_default` docker network. Run Portfolio OS on
the same network and address it by container name:

```bash
docker compose up -d --build   # http://127.0.0.1:8420
```

`docker-compose.yml` joins the external `tapedeck_default` network and mounts the
real DATABANK lake read-only at `/databank`.

## Remote access (Tailscale)

**Primary (HTTPS, tailnet only):** `https://alexhome.tailc08cba.ts.net:8443/`

**Short URL (HTTP over WireGuard):** `http://alexhome:8420/` or
`http://100.78.117.94:8420/`

The app stays bound to `127.0.0.1`. Tailscale Serve terminates TLS and proxies to
it; a small `socat` user service provides the short-URL fallback. Neither uses
Funnel, so nothing is exposed publicly.

Both are enabled `systemd --user` units (lingering is on, so they start at boot):

```bash
make service      # app on 127.0.0.1:8420
make tailscale    # short-URL proxy on the Tailscale IP
```

Serve is already configured and persists. To recreate it after a reset:

```bash
tailscale serve --bg --https=8443 http://127.0.0.1:8420
tailscale serve status
```

Stop the short-URL fallback with
`systemctl --user disable --now portfolio-tailscale-proxy`.

Do **not** use `tailscale funnel` for this app — that would expose your portfolio
publicly.

## Project map

```
Portfolio/
├── backend/app/        FastAPI API, IBKR client, storage, performance
├── frontend/           vanilla HTML/CSS/JS dashboard (no build step)
├── research/           notebooks, models, theses, learning docs  ← you work here
├── data/               SQLite book of record + exports (gitignored)
├── scripts/            dev / sync / helper scripts
├── ARCHITECTURE.md     explainable file-by-file architecture
├── PLAN.md             checklist + how it works + DATABANK/IBKR learning manual
└── docker-compose.yml
```

## Safety

- The app only calls read methods (`accountSummary`, `positions`, `portfolio`,
  `executions`, `PnL`). There is no order code path.
- `REQUIRE_PAPER=true` refuses to ingest an account whose id does not start with
  `DU` unless you explicitly disable it.
- Use a client id that does **not** collide with other tools (tapedeck uses `1`;
  this app defaults to `41`).

## Documentation

- **[ARCHITECTURE.md](ARCHITECTURE.md)** — how every file fits together.
- **[PLAN.md](PLAN.md)** — Phase checklist, dashboard mechanics, full guide to
  using DATABANK + IBKR to build the models, and a data-science learning path.
- **[research/README.md](research/README.md)** — notebook and model workflow.
- **[research/docs/databank_guide.md](research/docs/databank_guide.md)** — lake
  schemas, paths, and DuckDB/Polars recipes.
- **[research/docs/ibkr_guide.md](research/docs/ibkr_guide.md)** — gateway,
  `ib_async`, Activity Statement and Flex imports.
