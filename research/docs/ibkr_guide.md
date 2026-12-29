# IBKR guide (gateway, ib_async, statements)

Your broker access is an Interactive Brokers Gateway running in Docker: a **paper**
one (`tapedeck-ibgateway-1`, port 4004) and a **live, read-only** one
(`ibgateway-live`, port 4003) that the dashboard now uses. The app speaks the TWS/API
socket; the container owns login and 2FA. This guide covers connecting, what data you
can get, and how to import durable history.

---

## 1. The gateway container

| Item | Value |
|------|-------|
| Containers | `tapedeck-ibgateway-1` (paper), `ibgateway-live` (live, read-only) |
| Image | `ghcr.io/gnzsnz/ib-gateway:stable` |
| Mode | paper on the first, **live** on the second (`TRADING_MODE=live`) |
| API ports | paper `4002`/`4004`, live `4001`/`4003` (internal/socat) |
| Network | `tapedeck_default` |
| VNC | paper `127.0.0.1:5900`, live `127.0.0.1:5901` |
| Account prefix | `DU…` paper, `U…` live |

The host bridge IP is usually `172.19.0.2` but **can change** after a restart.
Find it with:

```bash
docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' tapedeck-ibgateway-1
# or
./scripts/resolve_ib_host.sh
```

The paper ports are not published to the host by the tapedeck compose file, so from
the host you connect to its bridge IP. The live gateway publishes `127.0.0.1:4003`.
In Docker mode, join `tapedeck_default` and use host `ibgateway-live` (or
`ibgateway` for paper).

**Client ids are per simultaneous connection and must be unique.** tapedeck uses
`1`; Portfolio OS defaults to `41`. If you run another tool, give it another id.

### 1.1 Live account (optional, read-only)

The same TWS API serves your **live** account; the Gateway just has to be logged into
it. In this image the live API port is **`4003`** (paper is `4004`).

`docker-compose.ibkr-live.yml` in the repo root starts a dedicated live gateway with
`READ_ONLY_API=yes`, VNC on `127.0.0.1:5901`, and the API published on
`127.0.0.1:4003`. It reuses the credentials in `../tapedeck/.env`:

```bash
docker compose -f docker-compose.ibkr-live.yml up -d
docker compose -f docker-compose.ibkr-live.yml logs -f
```

Then set `IB_LIVE_HOST=127.0.0.1` (and `IB_LIVE_PORT=4003`) in `.env`; section 9 of
`research/notebooks/ibkr_connect.ipynb` connects read-only.

Caveats:
- **One active session per username.** Paper and live share the login, so running both
  gateways can disconnect one of them. Either add a second IBKR username, or stop the
  paper gateway (`docker stop tapedeck-ibgateway-1`) while the live one runs and start
  it again afterwards.
- 2FA may need approval: watch the container logs or the Gateway GUI over VNC (`5901`).
- To make the dashboard ingest the live account, point `IB_HOST`/`IB_PORT` at
  `127.0.0.1:4003` and set `REQUIRE_PAPER=false`.

---

## 2. Connecting with `ib_async`

```python
import asyncio
from ib_async import IB, ExecutionFilter

async def main():
    ib = IB()
    await ib.connectAsync("172.19.0.2", 4004, clientId=41, timeout=10, readonly=True)
    try:
        accounts = ib.managedAccounts()
        acct = accounts[0]

        summary = await ib.accountSummaryAsync(acct)
        for row in summary:
            if row.tag in ("NetLiquidation", "TotalCashValue", "GrossPositionValue"):
                print(row.tag, row.value, row.currency)

        for item in ib.portfolio():
            c = item.contract
            print(c.symbol, c.secType, item.position, item.marketValue,
                  item.averageCost, item.unrealizedPNL, c.multiplier)

        fills = await ib.reqExecutionsAsync(ExecutionFilter())
        for f in fills:
            print(f.execution.execId, f.contract.symbol,
                  f.execution.side, f.execution.shares, f.execution.price)
    finally:
        ib.disconnect()

asyncio.run(main())
```

Notes:
- `readonly=True` prevents order methods client-side. Keep it.
- `portfolio()` is populated from account/position streams shortly after connect.
- `disconnect()` is synchronous in `ib_async` 2.x (there is no `disconnectAsync`).
- Reconnect logic: simple retry with a new client id if you get "client id in use".

---

## 3. What the API gives you

| Data | Available | Notes |
|------|-----------|-------|
| Net liquidation, cash, margins | ✅ | `accountSummary` |
| Positions + market value + PnL | ✅ | `portfolio()` |
| Today's executions | ✅ | `reqExecutionsAsync` (current session) |
| Account PnL | ✅ | `reqPnL` |
| Historical prices | ✅* | `reqHistoricalData` (pacing limits) |
| Historical trades | ❌ | use Activity Statement / Flex |
| Dividends received | ❌ | use Activity Statement / Flex |
| Deposits / withdrawals | ❌ | use Activity Statement / Flex |
| NAV history | ❌ | use Activity Statement "Change in NAV" / Flex |

\*For bulk research, DATABANK/yfinance is easier and cacheable.

### Futures semantics
- `marketValue` for futures is **notional** = `price × multiplier × contracts`.
  An account holding 48 MES can show ~1.8× NAV notional (e.g. a $500k account shows ~$900k notional).
- `averageCost` follows IB's convention; use execution prices if you need a clean
  cost basis.
- `GrossPositionValue` in the summary often **excludes** futures notional (it is
  stock/equity value). The app therefore reports futures notional separately.

---

## 4. Activity Statement CSV

The TWS API does not expose dividend, deposit or NAV history. Export an
**Activity Statement** and import it.

### Export steps
1. Client Portal → **Performance & Reports** → **Statements**.
2. Select **Activity**, a date range, **CSV**, download.
3. Dashboard → **Import statement** → drop the file.

### Sections the parser understands
| Section | Used for |
|---------|----------|
| `Trades` / `Transactions` | transactions |
| `Deposits & Withdrawals` | deposits / withdrawals |
| `Dividends` | dividends |
| `Interest` | interest |
| `Fees` | fees |
| `Taxes` | taxes |
| `Cash Transactions` | any other cash event (inferred kind) |
| `Change in NAV` / `NAV` | dated snapshots (net liq, cash, gross) |
| `Open Positions` / `Positions` | dated positions |
| `Statement` / `Account Information` | account id (key/value rows) |

The parser is tolerant of column-name changes and section ordering. Unrecognised
sections are ignored; recognised-but-empty ones produce a warning, not a failure.

### Idempotency
Transactions and cash flows get synthetic ids hashed from their fields, so
re-importing the same statement inserts nothing new. Snapshots and positions
upsert on `(account, date, symbol, …)`.

### Canonical fallback CSV
If a statement layout is unusual, use this simple format:

```csv
date,kind,symbol,amount,currency,description
2026-01-02,deposit,,10000,USD,Initial funding
2026-02-14,dividend,V,42.10,USD,V quarterly dividend
2026-03-01,fee,,−4.50,USD,Market data
```

`kind ∈ {deposit, withdrawal, dividend, interest, fee, tax, other}`. Amounts are
signed cash impacts: `deposit` > 0, `withdrawal`/`fee`/`tax` < 0, and
`dividend`/`interest`/`other` keep their sign (positive = cash in). The importer
also infers direction from the description/type and the amount sign.

---

## 5. Flex Query (for automation)

1. Client Portal → **Performance & Reports** → **Flex Queries**.
2. Create an **Activity Flex Query** with sections:
   - Trades
   - Cash Transactions (dividends, interest, fees, deposits, withdrawals)
   - Change in NAV
   - Open Positions
3. Save and note the **Query ID**.
4. Generate a **Flex Web Service token** (Settings → API → Flex Web Service).
5. Store the token in `.env` (never in git). A Phase 1.5 exercise is to add a
   downloader to `importers.py` that fetches the CSV/XML and reuses the parser.

Flex is the path to fully automated history. The manual CSV import already covers
everything you need to start.

---

## 6. Automating the daily sync

The API sync only needs to run once per trading day to create a snapshot.

```bash
# scripts/sync.sh
curl -fsS -X POST http://127.0.0.1:8420/api/sync
```

Crontab example (weekdays, after the US close):
```cron
30 21 * * 1-5 cd <REPO_ROOT> && ./scripts/sync.sh >> data/sync.log 2>&1
```

For dividends/deposits/NAV history, import a statement periodically (monthly is
plenty) or automate Flex.

---

## 7. Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| Connection refused | gateway down / wrong IP / port | `docker ps`, check IP, restart |
| `client id already in use` | id collision | change `IB_CLIENT_ID` |
| Empty portfolio | not settled yet / no positions | wait, re-sync |
| `UnrealizedPnL` missing | summary tags differ by session | app derives it from portfolio |
| Non-paper refusal | `DU` guard | use paper or set `REQUIRE_PAPER=false` |
| Executions 0 | API only exposes current session | import a statement |
| Benchmark unavailable | symbol not in DATABANK / network | try another symbol, check yfinance |
| Gateway resets daily | IB session expiry | re-sync after restart |
| Live gateway unreachable | not started / wrong port | `docker compose -f docker-compose.ibkr-live.yml up -d`, use `4003` |
| Live session keeps dropping | another session with the same username | stop the paper gateway or use a second username |

---

## 8. Safety

- Keep `readonly=True` and never add order endpoints to this app unless you are
  deliberately building execution (out of scope for Phases 1–6).
- Never commit `.env`, statements, account ids or Flex tokens.
- Treat paper and live as different worlds: the paper guard exists for a reason.
- The gateway logs in with credentials you manage outside this repo; this app
  never sees them.
