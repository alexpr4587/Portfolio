"""Portfolio OS — Phase 1 API + static dashboard.

Read-only towards IBKR. No order endpoints exist by design.
"""

from __future__ import annotations

import asyncio
import csv
import io
import logging
from contextlib import asynccontextmanager
from datetime import date, timedelta
from typing import Any

from fastapi import Body, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from .advanced import build_advanced
from .analytics import build_analytics
from .benchmarks import get_benchmark_series
from .config import SETTINGS
from .db import connect, init_db, table_counts, utcnow_iso
from .fundamentals import build_fundamentals
from .ibkr import IBKRError, fetch_snapshot
from .importers import apply_import, parse_statement
from .ingest import sync_from_ibkr
from .journal import create_entry, delete_entry, list_entries
from .optimizer import build_construction
from .performance import build_performance
from .risk import build_risk
from .queries import (
    cashflows_view,
    get_account,
    last_successful_sync,
    last_sync,
    overview,
    positions_view,
    sync_history,
    transactions_view,
)

logging.basicConfig(level=getattr(logging, SETTINGS.log_level.upper(), logging.INFO))
log = logging.getLogger("portfolio")

SYNC_LOCK = asyncio.Lock()
MAX_UPLOAD_BYTES = 25 * 1024 * 1024


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db(SETTINGS.db_path)
    with connect(SETTINGS.db_path) as conn:
        # A run left "running" by a crash would otherwise show as active forever.
        conn.execute(
            """UPDATE sync_runs SET status='error', finished_at=?,
                      message=COALESCE(message, 'interrupted by restart')
               WHERE status='running'""",
            (utcnow_iso(),),
        )
    log.info("Portfolio OS ready. DB=%s IB=%s:%s", SETTINGS.db_path, SETTINGS.ib_host, SETTINGS.ib_port)
    yield


app = FastAPI(title="Portfolio OS", version="0.1.0", lifespan=lifespan)


# --------------------------------------------------------------------------- #
# Health / status / meta
# --------------------------------------------------------------------------- #
@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"ok": True, "service": "portfolio-os", "phase": 1}


@app.get("/api/status")
async def status(probe: bool = Query(False)) -> dict[str, Any]:
    with connect(SETTINGS.db_path) as conn:
        account = get_account(conn)
        sync = last_sync(conn)
        last_ok = last_successful_sync(conn)
        counts = table_counts(conn)
        accounts = [
            dict(row)
            for row in conn.execute(
                "SELECT account_id, label, currency, is_paper FROM accounts ORDER BY created_at"
            ).fetchall()
        ]

    payload: dict[str, Any] = {
        "ok": True,
        "phase": 1,
        "account": account,
        "accounts": accounts,
        "last_sync": sync,
        "last_successful_sync": last_ok,
        "counts": counts,
        "ibkr": {
            "host": SETTINGS.ib_host,
            "port": SETTINGS.ib_port,
            "client_id": SETTINGS.ib_client_id,
            "require_paper": SETTINGS.require_paper,
            "probed": False,
        },
        "databank_dir": str(SETTINGS.databank_dir),
        "db_path": str(SETTINGS.db_path),
        "benchmark": SETTINGS.default_benchmark,
    }

    if probe:
        async with SYNC_LOCK:
            try:
                snap = await fetch_snapshot(SETTINGS)
                payload["ibkr"].update(
                    {
                        "probed": True,
                        "connected": True,
                        "account_id": snap["account_id"],
                        "mode": snap["mode"],
                        "server_version": snap["server_version"],
                        "net_liquidation": snap["net_liquidation"],
                        "positions_count": len(snap["positions"]),
                    }
                )
            except IBKRError as exc:
                payload["ibkr"].update(
                    {"probed": True, "connected": False, "error": str(exc)}
                )
    return payload


@app.get("/api/meta")
def meta() -> dict[str, Any]:
    with connect(SETTINGS.db_path) as conn:
        counts = table_counts(conn)
        history = sync_history(conn, limit=10)
    return {
        "app": "Portfolio OS",
        "phase": 1,
        "phase_label": "Portfolio Tracker",
        "db_path": str(SETTINGS.db_path),
        "data_dir": str(SETTINGS.data_dir),
        "databank_dir": str(SETTINGS.databank_dir),
        "frontend_dir": str(SETTINGS.frontend_dir),
        "counts": counts,
        "sync_history": history,
        "modules": [
            {"id": "overview", "number": "01", "title": "Portfolio Overview", "phase": 1, "status": "live"},
            {"id": "analytics", "number": "02", "title": "Portfolio Analytics", "phase": 2, "status": "live"},
            {"id": "risk", "number": "03", "title": "Risk Management", "phase": 3, "status": "live"},
            {"id": "research", "number": "04", "title": "Quality Compounder Research", "phase": 4, "status": "partial"},
            {"id": "construction", "number": "05", "title": "Portfolio Construction", "phase": 5, "status": "live"},
            {"id": "journal", "number": "06", "title": "Investment Journal", "phase": 6, "status": "live"},
        ],
    }


# --------------------------------------------------------------------------- #
# Sync / overview / books
# --------------------------------------------------------------------------- #
@app.post("/api/sync")
async def sync() -> dict[str, Any]:
    async with SYNC_LOCK:
        try:
            result = await sync_from_ibkr(SETTINGS)
        except IBKRError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        except Exception as exc:  # noqa: BLE001
            log.exception("sync failed")
            raise HTTPException(status_code=500, detail=f"Sync failed: {exc}") from exc
    return result


@app.get("/api/overview")
def api_overview() -> dict[str, Any]:
    with connect(SETTINGS.db_path) as conn:
        return overview(conn)


@app.get("/api/positions")
def api_positions() -> dict[str, Any]:
    with connect(SETTINGS.db_path) as conn:
        return positions_view(conn)


@app.get("/api/transactions")
def api_transactions(limit: int = Query(200, ge=1, le=5000)) -> dict[str, Any]:
    with connect(SETTINGS.db_path) as conn:
        return transactions_view(conn, limit=limit)


@app.get("/api/cashflows")
def api_cashflows(limit: int = Query(200, ge=1, le=5000)) -> dict[str, Any]:
    with connect(SETTINGS.db_path) as conn:
        return cashflows_view(conn, limit=limit)


@app.get("/api/performance")
def api_performance(
    benchmark: str = Query(default=SETTINGS.default_benchmark),
    period: str = Query(default="ALL"),
) -> dict[str, Any]:
    with connect(SETTINGS.db_path) as conn:
        return build_performance(conn, SETTINGS, benchmark=benchmark, period=period)


# --------------------------------------------------------------------------- #
# Phase 2/3 analytics on the book + Phase 1-6 research artifacts
# --------------------------------------------------------------------------- #
@app.get("/api/analytics")
def api_analytics(
    benchmark: str = Query(default=SETTINGS.default_benchmark),
    window_days: int = Query(default=365, ge=30, le=3650),
) -> dict[str, Any]:
    with connect(SETTINGS.db_path) as conn:
        return build_analytics(conn, SETTINGS, benchmark=benchmark, window_days=window_days)


@app.get("/api/risk")
def api_risk(
    benchmark: str = Query(default=SETTINGS.default_benchmark),
    period: str = Query(default="ALL"),
) -> dict[str, Any]:
    with connect(SETTINGS.db_path) as conn:
        return build_risk(conn, SETTINGS, benchmark=benchmark, period=period)


@app.get("/api/fundamentals")
def api_fundamentals() -> dict[str, Any]:
    with connect(SETTINGS.db_path) as conn:
        return build_fundamentals(conn, SETTINGS)


@app.get("/api/construction")
def api_construction(
    window_days: int = Query(default=365, ge=60, le=3650),
    max_weight: float = Query(default=0.35, gt=0.0, le=1.0),
    allow_price_sync: bool = Query(default=False),
) -> dict[str, Any]:
    with connect(SETTINGS.db_path) as conn:
        return build_construction(
            conn,
            SETTINGS,
            window_days=window_days,
            max_weight=max_weight,
            allow_price_sync=allow_price_sync,
        )


@app.get("/api/advanced")
def api_advanced(
    benchmark: str = Query(default=SETTINGS.default_benchmark),
    window_days: int = Query(default=365, ge=60, le=3650),
) -> dict[str, Any]:
    with connect(SETTINGS.db_path) as conn:
        return build_advanced(conn, SETTINGS, benchmark=benchmark, window_days=window_days)


# --------------------------------------------------------------------------- #
# Investment journal (the only user-authored writes in the app)
# --------------------------------------------------------------------------- #
@app.get("/api/journal")
def api_journal(limit: int = Query(default=100, ge=1, le=500)) -> dict[str, Any]:
    with connect(SETTINGS.db_path) as conn:
        return {"entries": list_entries(conn, limit=limit)}


@app.post("/api/journal")
def api_journal_create(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    with connect(SETTINGS.db_path) as conn:
        try:
            return create_entry(conn, payload)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/journal/{entry_id}")
def api_journal_delete(entry_id: int) -> dict[str, Any]:
    with connect(SETTINGS.db_path) as conn:
        deleted = delete_entry(conn, entry_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Journal entry {entry_id} not found.")
    return {"deleted": entry_id}


# --------------------------------------------------------------------------- #
# Statement import
# --------------------------------------------------------------------------- #
@app.post("/api/import/statement")
async def import_statement(
    file: UploadFile = File(...),
    account_id: str | None = Form(default=None),
) -> dict[str, Any]:
    payload = await file.read()
    if not payload:
        raise HTTPException(status_code=400, detail="Empty upload.")
    if len(payload) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File too large (max 25 MB).")
    try:
        parsed = parse_statement(payload)
        with connect(SETTINGS.db_path) as conn:
            result = apply_import(conn, SETTINGS, parsed, requested_account=account_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        log.exception("import failed")
        raise HTTPException(status_code=500, detail=f"Import failed: {exc}") from exc
    result["filename"] = file.filename
    return result


# --------------------------------------------------------------------------- #
# CSV exports (for research notebooks)
# --------------------------------------------------------------------------- #
_EXPORT_QUERIES = {
    "snapshots": "SELECT * FROM account_snapshots ORDER BY as_of",
    "positions": "SELECT * FROM positions ORDER BY as_of, symbol",
    "transactions": "SELECT * FROM transactions ORDER BY trade_time, id",
    "cashflows": "SELECT * FROM cash_flows ORDER BY flow_date, id",
    "benchmarks": "SELECT * FROM benchmark_prices ORDER BY symbol, date",
}


@app.get("/api/export/{dataset}.csv")
def export_csv(dataset: str) -> Response:
    query = _EXPORT_QUERIES.get(dataset)
    if query is None:
        raise HTTPException(status_code=404, detail=f"Unknown dataset {dataset!r}")
    with connect(SETTINGS.db_path) as conn:
        cursor = conn.execute(query)
        columns = [d[0] for d in cursor.description]
        rows = cursor.fetchall()
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(columns)
    for row in rows:
        writer.writerow([row[k] for k in columns])
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{dataset}.csv"'},
    )


# --------------------------------------------------------------------------- #
# Benchmark source probe (for Data & Integrations diagnostics)
# --------------------------------------------------------------------------- #
@app.get("/api/benchmarks/status")
def benchmark_status(
    symbol: str = Query(default=SETTINGS.default_benchmark),
    days: int = Query(default=30, ge=2, le=365),
) -> dict[str, Any]:
    end = date.today()
    start = end - timedelta(days=days)
    with connect(SETTINGS.db_path) as conn:
        result = get_benchmark_series(
            conn,
            SETTINGS.databank_dir,
            symbol.upper(),
            start.isoformat(),
            end.isoformat(),
        )
    series = result.get("series") or []
    return {
        "symbol": result.get("symbol", symbol.upper()),
        "source": result.get("source"),
        "points": len(series),
        "first": series[0]["date"] if series else None,
        "last": series[-1]["date"] if series else None,
        "warning": result.get("warning"),
    }


# --------------------------------------------------------------------------- #
# DATABANK status (read-only)
# --------------------------------------------------------------------------- #
@app.get("/api/databank/status")
def databank_status() -> dict[str, Any]:
    root = SETTINGS.databank_dir
    layers: dict[str, Any] = {}
    if root.exists():
        for layer in ("silver", "gold", "bronze"):
            path = root / layer
            count = 0
            if path.exists():
                for _ in path.rglob("*.parquet"):
                    count += 1
                    if count >= 5000:
                        break
            layers[layer] = {"exists": path.exists(), "parquet_files": count}
    benchmark_path = root / "silver" / "market" / "yahoo" / "daily_bars"
    return {
        "available": root.exists(),
        "root": str(root),
        "layers": layers,
        "daily_bars": {
            "path": str(benchmark_path),
            "exists": benchmark_path.exists(),
        },
        "note": (
            "DATABANK is used read-only for benchmark prices and in research "
            "notebooks. Portfolio data is never written there."
        ),
    }


@app.exception_handler(Exception)
async def unhandled_exception(request, exc):  # noqa: ANN001, ANN201
    log.exception("unhandled error on %s", request.url.path)
    return JSONResponse(status_code=500, content={"detail": str(exc)})


# Static dashboard last so /api/* wins.
app.mount(
    "/",
    StaticFiles(directory=str(SETTINGS.frontend_dir), html=True),
    name="frontend",
)
