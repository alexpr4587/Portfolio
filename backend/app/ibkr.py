"""Read-only Interactive Brokers connection.

This module NEVER imports or calls order methods. It opens a short-lived API
session against the running ib-gateway container, reads account summary,
positions and today's executions, then disconnects.

The gateway container owns authentication; we only need host/port/client id.
"""

from __future__ import annotations

import asyncio
import math
from datetime import datetime, timezone
from typing import Any

from ib_async import IB, ExecutionFilter

from .classify import classify_asset_class
from .config import Settings

# Summary tags we care about (others are kept as-is for the raw panel).
SUMMARY_TAGS = (
    "NetLiquidation",
    "TotalCashValue",
    "GrossPositionValue",
    "UnrealizedPnL",
    "RealizedPnL",
    "AccruedCash",
    "AvailableFunds",
    "BuyingPower",
    "MaintMarginReq",
    "ExcessLiquidity",
)


class IBKRError(RuntimeError):
    """Raised for connection or safety failures."""


def _num(value: Any) -> float | None:
    try:
        if value is None:
            return None
        result = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(result) or math.isinf(result):
        return None
    return result


def _mult(value: Any) -> float | None:
    result = _num(value)
    if result is None or result == 0:
        return None
    return result


async def _settle(ib: IB, timeout: float) -> None:
    """Give IB a moment to stream account/portfolio updates after connect."""
    deadline = asyncio.get_event_loop().time() + min(max(timeout, 2.0), 8.0)
    waited = 0.0
    while asyncio.get_event_loop().time() < deadline:
        await asyncio.sleep(0.25)
        waited += 0.25
        if ib.accountValues() and (ib.portfolio() or waited >= 2.0):
            return


def _summarize(
    rows: list[Any], account_currency: str
) -> dict[str, dict[str, Any]]:
    """Collapse duplicate summary rows, preferring the account currency."""
    out: dict[str, dict[str, Any]] = {}
    for row in rows:
        tag = getattr(row, "tag", None)
        if not tag:
            continue
        currency = (getattr(row, "currency", "") or "").upper()
        value = _num(getattr(row, "value", None))
        if tag in out:
            existing = out[tag]
            # Replace a BASE row with a concrete-currency row.
            if existing.get("currency") == "BASE" and currency != "BASE":
                out[tag] = {"value": value, "currency": currency}
            continue
        out[tag] = {"value": value, "currency": currency or account_currency}
    return out


def _positions(ib: IB, account_id: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in ib.portfolio():
        contract = item.contract
        symbol = (contract.symbol or "").upper()
        sec_type = (contract.secType or "").upper()
        currency = (contract.currency or "").upper() or "USD"
        rows.append(
            {
                "account_id": account_id,
                "symbol": symbol,
                "sec_type": sec_type,
                "currency": currency,
                "exchange": contract.exchange or "",
                "con_id": _int(contract.conId),
                "position": _num(item.position),
                "avg_cost": _num(item.averageCost),
                "market_price": _num(item.marketPrice),
                "market_value": _num(item.marketValue),
                "unrealized_pnl": _num(item.unrealizedPNL),
                "realized_pnl": _num(item.realizedPNL),
                "multiplier": _mult(contract.multiplier),
                "asset_class": classify_asset_class(symbol, sec_type),
            }
        )
    # Stable order: biggest absolute market value first.
    rows.sort(key=lambda r: abs(r.get("market_value") or 0.0), reverse=True)
    return rows


def _int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _executions(ib: IB) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for fill in ib.executions():
        execution = getattr(fill, "execution", None)
        if execution is None:
            continue
        contract = getattr(fill, "contract", None)
        report = getattr(fill, "commissionReport", None)
        symbol = (getattr(contract, "symbol", "") or "").upper()
        sec_type = (getattr(contract, "secType", "") or "").upper()
        side_raw = (getattr(execution, "side", "") or "").upper()
        side = "BUY" if side_raw in {"BOT", "BUY"} else "SELL" if side_raw in {"SLD", "SELL"} else side_raw
        trade_time = getattr(execution, "time", None)
        rows.append(
            {
                "exec_id": str(getattr(execution, "execId", "")),
                "symbol": symbol,
                "sec_type": sec_type,
                "currency": (getattr(contract, "currency", "") or "USD").upper(),
                "side": side,
                "quantity": _num(getattr(execution, "shares", None)),
                "price": _num(getattr(execution, "price", None)),
                "commission": _num(getattr(report, "commission", None)),
                "net_amount": None,
                "trade_time": trade_time.isoformat() if isinstance(trade_time, datetime) else str(trade_time or ""),
                "exchange": getattr(execution, "exchange", "") or "",
                "multiplier": _mult(getattr(contract, "multiplier", None)),
                "order_id": str(getattr(execution, "orderId", "") or ""),
            }
        )
    return rows


async def fetch_snapshot(settings: Settings) -> dict[str, Any]:
    """Connect, read a read-only snapshot, disconnect."""
    warnings: list[str] = []
    ib = IB()
    try:
        await ib.connectAsync(
            settings.ib_host,
            settings.ib_port,
            clientId=settings.ib_client_id,
            timeout=max(settings.ib_timeout, 1.0),
            readonly=True,
        )
    except Exception as exc:  # noqa: BLE001
        # str(TimeoutError()) is empty; never surface a blank reason.
        name = type(exc).__name__
        reason = str(exc).strip()
        detail = f"{name}: {reason}" if reason and reason != name else name
        raise IBKRError(
            f"Could not connect to IB Gateway at {settings.ib_host}:{settings.ib_port} "
            f"(client id {settings.ib_client_id}): {detail}"
        ) from exc

    try:
        await _settle(ib, settings.ib_timeout)

        accounts = ib.managedAccounts()
        if not accounts:
            raise IBKRError("IB Gateway is connected but reported no managed accounts.")
        allowed = settings.account_filter
        if allowed:
            accounts = [a for a in accounts if a in allowed] or accounts

        account_id = accounts[0]
        is_paper = account_id.startswith("DU")
        if settings.require_paper and not is_paper:
            raise IBKRError(
                f"Refusing non-paper account {account_id!r}. "
                "Set REQUIRE_PAPER=false only if you truly intend to read a live account."
            )

        try:
            summary_rows = await ib.accountSummaryAsync(account_id)
        except Exception:  # noqa: BLE001
            summary_rows = await ib.accountSummaryAsync()

        currency = "USD"
        for row in summary_rows:
            if getattr(row, "tag", "") == "NetLiquidation" and getattr(row, "currency", ""):
                if (row.currency or "").upper() != "BASE":
                    currency = row.currency.upper()
                    break

        summary = _summarize(summary_rows, currency)

        def val(tag: str) -> float | None:
            entry = summary.get(tag)
            return entry["value"] if entry else None

        positions = _positions(ib, account_id)

        # Some read-only summary pulls omit PnL tags. Derive them from the
        # portfolio stream, which carries the same numbers per position.
        portfolio_unrealized = sum((p.get("unrealized_pnl") or 0.0) for p in positions)
        portfolio_realized = sum((p.get("realized_pnl") or 0.0) for p in positions)
        unrealized = val("UnrealizedPnL")
        realized = val("RealizedPnL")
        if unrealized is None and positions:
            unrealized = round(portfolio_unrealized, 2)
        if realized is None and positions:
            realized = round(portfolio_realized, 2)

        executions: list[dict[str, Any]] = []
        try:
            await ib.reqExecutionsAsync(ExecutionFilter())
            executions = _executions(ib)
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"Executions unavailable this session: {exc}")

        return {
            "account_id": account_id,
            "is_paper": is_paper,
            "currency": currency,
            "mode": "paper" if is_paper else "live",
            "server_version": ib.client.serverVersion(),
            "connected_at": datetime.now(timezone.utc).isoformat(),
            "summary": summary,
            "net_liquidation": val("NetLiquidation"),
            "cash": val("TotalCashValue"),
            "gross_position_value": val("GrossPositionValue"),
            "unrealized_pnl": unrealized,
            "realized_pnl": realized,
            "accrued_cash": val("AccruedCash"),
            "positions": positions,
            "executions": executions,
            "warnings": warnings,
        }
    finally:
        try:
            ib.disconnect()
        except Exception:  # noqa: BLE001
            pass
