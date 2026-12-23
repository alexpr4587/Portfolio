"""Pull a live snapshot from IBKR and persist it idempotently."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from .config import Settings
from .db import connect, init_db, utcnow_iso
from .ibkr import fetch_snapshot


def market_date() -> str:
    try:
        return datetime.now(ZoneInfo("America/New_York")).date().isoformat()
    except Exception:  # noqa: BLE001
        return datetime.utcnow().date().isoformat()


def _upsert_account(conn, snap: dict[str, Any], now: str) -> None:
    conn.execute(
        """
        INSERT INTO accounts(account_id, label, currency, is_paper, broker, created_at)
        VALUES (?, ?, ?, ?, 'IBKR', ?)
        ON CONFLICT(account_id) DO UPDATE SET
            currency = excluded.currency,
            is_paper = excluded.is_paper
        """,
        (
            snap["account_id"],
            f"IBKR {snap['mode']}",
            snap["currency"],
            1 if snap["is_paper"] else 0,
            now,
        ),
    )


def _upsert_snapshot(conn, account_id: str, as_of: str, snap: dict[str, Any], now: str) -> None:
    conn.execute(
        """
        INSERT INTO account_snapshots(
            account_id, as_of, net_liquidation, cash, gross_position_value,
            unrealized_pnl, realized_pnl, accrued_cash, currency, source, ingested_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'ibkr_sync', ?)
        ON CONFLICT(account_id, as_of) DO UPDATE SET
            net_liquidation = excluded.net_liquidation,
            cash = excluded.cash,
            gross_position_value = excluded.gross_position_value,
            unrealized_pnl = excluded.unrealized_pnl,
            realized_pnl = excluded.realized_pnl,
            accrued_cash = excluded.accrued_cash,
            currency = excluded.currency,
            source = excluded.source,
            ingested_at = excluded.ingested_at
        """,
        (
            account_id,
            as_of,
            snap.get("net_liquidation"),
            snap.get("cash"),
            snap.get("gross_position_value"),
            snap.get("unrealized_pnl"),
            snap.get("realized_pnl"),
            snap.get("accrued_cash"),
            snap.get("currency"),
            now,
        ),
    )


def _position_key(row) -> tuple:
    return (
        row["symbol"],
        row["sec_type"],
        row["currency"],
        row["con_id"] or 0,
    )


def _upsert_positions(conn, account_id: str, as_of: str, positions, now: str) -> int:
    count = 0
    for p in positions:
        conn.execute(
            """
            INSERT INTO positions(
                account_id, as_of, symbol, sec_type, currency, exchange, con_id,
                position, avg_cost, market_price, market_value, unrealized_pnl,
                realized_pnl, multiplier, asset_class, source, ingested_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ibkr_sync', ?)
            ON CONFLICT(account_id, as_of, symbol, sec_type, currency, con_id) DO UPDATE SET
                exchange = excluded.exchange,
                position = excluded.position,
                avg_cost = excluded.avg_cost,
                market_price = excluded.market_price,
                market_value = excluded.market_value,
                unrealized_pnl = excluded.unrealized_pnl,
                realized_pnl = excluded.realized_pnl,
                multiplier = excluded.multiplier,
                asset_class = excluded.asset_class,
                source = excluded.source,
                ingested_at = excluded.ingested_at
            """,
            (
                account_id,
                as_of,
                p["symbol"],
                p["sec_type"],
                p["currency"],
                p.get("exchange"),
                p.get("con_id") or 0,
                p.get("position"),
                p.get("avg_cost"),
                p.get("market_price"),
                p.get("market_value"),
                p.get("unrealized_pnl"),
                p.get("realized_pnl"),
                p.get("multiplier"),
                p.get("asset_class"),
                now,
            ),
        )
        count += 1

    # The broker snapshot is authoritative for this date: remove synced rows
    # that are no longer held (e.g. a position closed before a same-day resync).
    incoming = {_position_key(p) for p in positions}
    existing = conn.execute(
        """SELECT id, symbol, sec_type, currency, con_id FROM positions
           WHERE account_id=? AND as_of=? AND COALESCE(source, 'ibkr_sync')='ibkr_sync'""",
        (account_id, as_of),
    ).fetchall()
    stale = [row["id"] for row in existing if _position_key(row) not in incoming]
    if stale:
        conn.executemany("DELETE FROM positions WHERE id=?", [(row_id,) for row_id in stale])
    return count


def _insert_transactions(conn, account_id: str, executions, now: str) -> int:
    inserted = 0
    for e in executions:
        if not e.get("exec_id"):
            continue
        qty = e.get("quantity") or 0.0
        mult = e.get("multiplier") or 1.0
        price = e.get("price") or 0.0
        gross = qty * price * mult
        # Cash impact includes commission (IBKR reports it as a negative number
        # for both sides), so BUY = -gross + commission, SELL = +gross + commission.
        net = (-gross if e.get("side") == "BUY" else gross) + (e.get("commission") or 0.0)
        cursor = conn.execute(
            """
            INSERT OR IGNORE INTO transactions(
                account_id, exec_id, symbol, sec_type, currency, side, quantity,
                price, commission, net_amount, trade_time, exchange, multiplier,
                order_id, source, ingested_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ibkr_sync', ?)
            """,
            (
                account_id,
                e["exec_id"],
                e.get("symbol"),
                e.get("sec_type"),
                e.get("currency"),
                e.get("side"),
                e.get("quantity"),
                e.get("price"),
                e.get("commission"),
                net,
                e.get("trade_time"),
                e.get("exchange"),
                e.get("multiplier"),
                e.get("order_id"),
                now,
            ),
        )
        inserted += cursor.rowcount if cursor.rowcount and cursor.rowcount > 0 else 0
    return inserted


async def sync_from_ibkr(settings: Settings) -> dict[str, Any]:
    """Fetch + persist. Safe to call repeatedly; same-day snapshots upsert."""
    init_db(settings.db_path)
    started = utcnow_iso()

    with connect(settings.db_path) as conn:
        run = conn.execute(
            "INSERT INTO sync_runs(account_id, started_at, status) VALUES (NULL, ?, 'running')",
            (started,),
        )
        run_id = run.lastrowid

    try:
        snap = await fetch_snapshot(settings)
    except Exception as exc:  # noqa: BLE001
        with connect(settings.db_path) as conn:
            conn.execute(
                "UPDATE sync_runs SET finished_at=?, status='error', message=? WHERE id=?",
                (utcnow_iso(), str(exc)[:1000], run_id),
            )
        raise

    now = utcnow_iso()
    as_of = market_date()
    account_id = snap["account_id"]

    with connect(settings.db_path) as conn:
        _upsert_account(conn, snap, now)
        _upsert_snapshot(conn, account_id, as_of, snap, now)
        positions_count = _upsert_positions(conn, account_id, as_of, snap["positions"], now)
        tx_count = _insert_transactions(conn, account_id, snap["executions"], now)
        conn.execute(
            """
            UPDATE sync_runs
            SET account_id=?, finished_at=?, status='ok', message=?,
                positions_count=?, tx_count=?, snapshots_count=1
            WHERE id=?
            """,
            (
                account_id,
                utcnow_iso(),
                "; ".join(snap.get("warnings") or []) or None,
                positions_count,
                tx_count,
                run_id,
            ),
        )

    return {
        "ok": True,
        "account_id": account_id,
        "mode": snap["mode"],
        "as_of": as_of,
        "net_liquidation": snap.get("net_liquidation"),
        "cash": snap.get("cash"),
        "positions_count": positions_count,
        "tx_count": tx_count,
        "warnings": snap.get("warnings", []),
    }
