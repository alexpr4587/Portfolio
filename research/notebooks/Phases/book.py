"""Canonical research-book simulator shared by the Phase 1-6 notebooks.

One book definition lives here: holdings, target weights, external flows, cash
that earns the risk-free rate, and three rebalancing modes.  Phase 1 builds and
exports the books; later phases read the frozen exports instead of rebuilding a
different portfolio under the same name.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from phase_utils import cache_dir, rf_daily_series


BOOK_MODES = ("buy_and_hold", "rebalanced_daily", "rebalanced_monthly")


@dataclass
class ResearchBook:
    mode: str
    nav: pd.Series
    holdings: pd.DataFrame
    cash: pd.Series
    weights_over_time: pd.DataFrame
    flow_adjusted_returns: pd.Series
    flows: pd.Series
    target_weights: pd.Series
    invest_flows: bool


def _normalise_weights(weights) -> pd.Series:
    series = pd.Series(weights, dtype=float).dropna().sort_index()
    if series.empty:
        raise ValueError("weights must contain at least one asset")
    if (series < 0).any():
        raise ValueError("weights must be non-negative")
    total = float(series.sum())
    if not np.isclose(total, 1.0, atol=1e-6):
        raise ValueError(f"weights must sum to 1.0, got {total:.8f}")
    return series / total


def _map_flows_to_index(flows, index: pd.DatetimeIndex) -> pd.Series:
    mapped = pd.Series(0.0, index=index, name="flow", dtype=float)
    if flows is None:
        return mapped
    if isinstance(flows, pd.DataFrame):
        if "flow" in flows.columns:
            flow_series = pd.Series(flows["flow"].to_numpy(), index=pd.to_datetime(flows.index))
        else:
            flow_series = flows.iloc[:, 0].astype(float)
    else:
        flow_series = pd.Series(flows, dtype=float)
    flow_series.index = pd.to_datetime(flow_series.index)
    for stamp, amount in flow_series.sort_index().items():
        amount = float(amount)
        if amount == 0.0:
            continue
        pos = int(index.searchsorted(pd.Timestamp(stamp), side="left"))
        if pos >= len(index):
            raise ValueError(f"flow date {stamp.date()} is after the last price date {index[-1].date()}")
        mapped.iloc[pos] += amount
    return mapped


def build_book(
    prices: pd.DataFrame,
    weights,
    flows=None,
    start: str | pd.Timestamp = "2019-01-01",
    mode: str = "buy_and_hold",
    initial_capital: float = 100_000.0,
    invest_flows: bool = True,
) -> ResearchBook:
    """Simulate a canonical research book with cash earning the risk-free rate.

    ``mode`` is one of ``buy_and_hold``, ``rebalanced_daily`` or
    ``rebalanced_monthly``.  Positive external flows are added to cash at that
    close; when ``invest_flows=True`` they are invested at the *next* trading
    close according to ``weights``.  With ``invest_flows=False`` deposits remain
    in interest-bearing cash.  Withdrawals reduce cash first and sell assets
    pro-rata at the close if cash is insufficient.
    """
    if mode not in BOOK_MODES:
        raise ValueError(f"mode must be one of {BOOK_MODES}, got {mode!r}")
    target = _normalise_weights(weights)
    assets = list(target.index)
    missing = [asset for asset in assets if asset not in prices.columns]
    if missing:
        raise KeyError(f"prices is missing weight assets: {missing}")

    asset_prices = prices.loc[pd.Timestamp(start):, assets].ffill().dropna()
    if asset_prices.empty:
        raise ValueError(f"no complete price rows for {assets} from {start}")
    index = asset_prices.index
    rf_daily = rf_daily_series(prices).reindex(index).ffill().fillna(0.0)
    flows_mapped = _map_flows_to_index(flows, index)

    first_prices = asset_prices.iloc[0].astype(float)
    shares = (float(initial_capital) * target / first_prices).astype(float)
    cash = 0.0
    pending_deposit = 0.0

    nav_values: list[float] = []
    cash_values: list[float] = []
    holdings_rows: list[pd.Series] = []

    for i, date in enumerate(index):
        px = asset_prices.loc[date].astype(float)
        pending_to_invest = pending_deposit if invest_flows else 0.0

        if cash > 0.0:
            cash *= 1.0 + float(rf_daily.loc[date])

        flow_today = float(flows_mapped.loc[date])
        if flow_today != 0.0:
            cash += flow_today
            if flow_today > 0.0 and invest_flows:
                pending_deposit += flow_today
            if cash < 0.0:
                holdings_value = float((shares * px).sum())
                needed = -cash
                if holdings_value > 0.0:
                    sell_fraction = min(1.0, needed / holdings_value)
                    proceeds = holdings_value * sell_fraction
                    shares = shares * (1.0 - sell_fraction)
                    cash += proceeds

        if invest_flows and pending_to_invest > 0.0:
            invest_amount = min(pending_to_invest, max(cash, 0.0))
            if invest_amount > 0.0:
                shares = shares + (invest_amount * target / px)
                cash -= invest_amount
                pending_deposit -= invest_amount
            if pending_deposit <= 1e-12:
                pending_deposit = 0.0

        if mode == "rebalanced_daily":
            should_rebalance = True
        elif mode == "rebalanced_monthly":
            should_rebalance = (i == len(index) - 1) or (
                index[i + 1].to_period("M") != date.to_period("M")
            )
        else:
            should_rebalance = False

        if should_rebalance:
            holdings_value = float((shares * px).sum())
            if invest_flows:
                investable = holdings_value + max(cash - pending_deposit, 0.0)
                if investable > 0.0:
                    shares = (investable * target / px).astype(float)
                    cash = float(pending_deposit)
            else:
                if holdings_value > 0.0:
                    shares = (holdings_value * target / px).astype(float)

        holdings_value = (shares * px).astype(float)
        nav_t = float(holdings_value.sum() + cash)
        holdings_rows.append(holdings_value)
        nav_values.append(nav_t)
        cash_values.append(cash)

    holdings = pd.DataFrame(holdings_rows, index=index, columns=assets)
    nav = pd.Series(nav_values, index=index, name="nav")
    cash_series = pd.Series(cash_values, index=index, name="cash")
    weights_over_time = holdings.div(nav.replace(0.0, np.nan), axis=0).fillna(0.0)
    flow_adjusted = (nav - flows_mapped) / nav.shift(1) - 1.0
    if len(flow_adjusted):
        flow_adjusted.iloc[0] = 0.0
    flow_adjusted = flow_adjusted.fillna(0.0).rename("return")

    return ResearchBook(
        mode=mode,
        nav=nav,
        holdings=holdings,
        cash=cash_series,
        weights_over_time=weights_over_time,
        flow_adjusted_returns=flow_adjusted,
        flows=flows_mapped,
        target_weights=target,
        invest_flows=bool(invest_flows),
    )


def book_performance(returns: pd.Series, rf_daily: pd.Series, periods: int = 252) -> pd.Series:
    """Annualised return, volatility, dynamic-rf Sharpe, and max drawdown."""
    r = pd.Series(returns, dtype=float).dropna()
    if r.empty:
        return pd.Series(
            {"annualised_return": np.nan, "annualised_vol": np.nan, "sharpe": np.nan, "max_drawdown": np.nan}
        )
    rf = pd.Series(rf_daily, dtype=float).reindex(r.index).ffill().fillna(0.0)
    wealth = (1.0 + r).cumprod()
    annualised_return = float(wealth.iloc[-1] ** (periods / len(r)) - 1.0)
    annualised_vol = float(r.std(ddof=1) * np.sqrt(periods)) if len(r) > 1 else np.nan
    excess = r - rf
    sd = excess.std(ddof=1)
    sharpe = float(excess.mean() / sd * np.sqrt(periods)) if len(r) > 1 and sd > 0 else np.nan
    max_dd = float((wealth / wealth.cummax() - 1.0).min())
    return pd.Series(
        {
            "annualised_return": annualised_return,
            "annualised_vol": annualised_vol,
            "sharpe": sharpe,
            "max_drawdown": max_dd,
        }
    )


def _frames_for_book(book: ResearchBook) -> dict[str, pd.DataFrame]:
    nav_frame = pd.DataFrame(
        {
            "nav": book.nav,
            "holdings": book.holdings.sum(axis=1),
            "cash": book.cash,
        }
    )
    nonzero_flows = book.flows[book.flows != 0.0]
    flows_frame = pd.DataFrame(
        {
            "flow": nonzero_flows.to_numpy(),
            "kind": np.where(nonzero_flows.to_numpy() >= 0.0, "deposit", "withdrawal"),
        },
        index=nonzero_flows.index,
    )
    flows_frame.index.name = "date"
    returns_frame = book.flow_adjusted_returns.rename("return").to_frame()
    weights_frame = book.weights_over_time.copy()
    for frame in (nav_frame, returns_frame, weights_frame):
        frame.index.name = "date"
    return {
        "nav": nav_frame,
        "flows": flows_frame,
        "weights": weights_frame,
        "returns": returns_frame,
    }


def _combined_frame(frames_by_mode: dict[str, pd.DataFrame]) -> pd.DataFrame:
    parts = []
    for mode, frame in frames_by_mode.items():
        part = frame.copy()
        if part.index.name is None:
            part.index.name = "date"
        part = part.reset_index()
        part.insert(0, "mode", mode)
        parts.append(part)
    if not parts:
        return pd.DataFrame()
    return pd.concat(parts, ignore_index=True)


def export_books(
    books: dict[str, ResearchBook],
    data_dir: str | Path | None = None,
) -> Path:
    """Write per-mode exports plus combined ``book_*.parquet`` files."""
    out_dir = Path(data_dir) if data_dir is not None else cache_dir()
    out_dir.mkdir(parents=True, exist_ok=True)
    suffixed: dict[str, dict[str, pd.DataFrame]] = {}
    combined_parts: dict[str, dict[str, pd.DataFrame]] = {
        "nav": {},
        "flows": {},
        "weights": {},
        "returns": {},
    }
    for mode, book in books.items():
        frames = _frames_for_book(book)
        suffixed[mode] = frames
        for key, frame in frames.items():
            combined_parts[key][mode] = frame
    for mode, frames in suffixed.items():
        frames["nav"].to_parquet(out_dir / f"book_nav_{mode}.parquet")
        frames["flows"].to_parquet(out_dir / f"book_flows_{mode}.parquet")
        frames["weights"].to_parquet(out_dir / f"book_weights_over_time_{mode}.parquet")
        frames["returns"].to_parquet(out_dir / f"book_returns_daily_{mode}.parquet")
    _combined_frame(combined_parts["nav"]).to_parquet(out_dir / "book_nav.parquet")
    _combined_frame(combined_parts["flows"]).to_parquet(out_dir / "book_flows.parquet")
    _combined_frame(combined_parts["weights"]).to_parquet(out_dir / "book_weights_over_time.parquet")
    _combined_frame(combined_parts["returns"]).to_parquet(out_dir / "book_returns_daily.parquet")
    return out_dir


def export_book(book: ResearchBook, data_dir: str | Path | None = None) -> Path:
    return export_books({book.mode: book}, data_dir=data_dir)


def load_book_exports(mode: str, data_dir: str | Path | None = None) -> dict[str, pd.DataFrame]:
    """Load one mode's canonical Phase 1 exports."""
    if mode not in BOOK_MODES:
        raise ValueError(f"mode must be one of {BOOK_MODES}, got {mode!r}")
    data_path = Path(data_dir) if data_dir is not None else cache_dir()
    return {
        "nav": pd.read_parquet(data_path / f"book_nav_{mode}.parquet"),
        "flows": pd.read_parquet(data_path / f"book_flows_{mode}.parquet"),
        "weights": pd.read_parquet(data_path / f"book_weights_over_time_{mode}.parquet"),
        "returns": pd.read_parquet(data_path / f"book_returns_daily_{mode}.parquet"),
    }


def load_all_book_exports(data_dir: str | Path | None = None) -> dict[str, dict[str, pd.DataFrame]]:
    return {mode: load_book_exports(mode, data_dir=data_dir) for mode in BOOK_MODES}
