import dataclasses
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.optimizers import (
    WALK_FORWARD_STRATEGIES,
    StrategyContext,
    run_backtest,
    strategy_weights,
)

ASSETS = ["A", "B", "C", "D"]
SECTORS = pd.Series(["Tech", "Tech", "Health", "Financials"], index=ASSETS)


def _synthetic_returns(rows: int = 300, seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    daily_cov = np.array(
        [
            [0.00020, 0.00004, 0.00002, 0.00003],
            [0.00004, 0.00030, 0.00003, 0.00005],
            [0.00002, 0.00003, 0.00025, 0.00002],
            [0.00003, 0.00005, 0.00002, 0.00035],
        ]
    )
    means = np.array([0.0004, 0.0003, 0.0002, 0.00035])
    draws = rng.multivariate_normal(means, daily_cov, size=rows)
    index = pd.bdate_range("2020-01-01", periods=rows)
    return pd.DataFrame(draws, index=index, columns=ASSETS)


def _weights_at_rebalance(
    name: str,
    returns: pd.DataFrame,
    rf_annual: pd.Series,
    rf_daily: pd.Series,
    market_returns: pd.Series,
    start_date: pd.Timestamp,
) -> pd.Series:
    context = StrategyContext(
        risk_free_annual_series=rf_annual,
        risk_free_daily=rf_daily,
        sectors=SECTORS,
        market_returns=market_returns,
        resample_draws=3,
        resample_block=10,
        hcp_clusters=2,
    )

    def weight_fn(history: pd.DataFrame, _name: str = name) -> pd.Series:
        return strategy_weights(_name, history, context)

    result = run_backtest(
        returns,
        weight_fn,
        rf_daily,
        lookback=240,
        start=str(start_date.date()),
        mode="monthly",
        cost_spec={"mode": "flat", "cost_bps": 0.0},
    )
    assert start_date in result.weights.index
    return result.weights.loc[start_date].copy()


def test_walk_forward_strategies_exclude_black_litterman_and_future_context_fields():
    assert "Black-Litterman" not in WALK_FORWARD_STRATEGIES
    fields = {field.name for field in dataclasses.fields(StrategyContext)}
    assert "score_z" not in fields
    assert "market_weights" not in fields
    assert "risk_free_annual" not in fields


def test_future_data_does_not_change_weights_on_rebalance_date():
    returns = _synthetic_returns()
    first_of_last_month = returns.index[
        (returns.index.month == returns.index[-1].month)
        & (returns.index.year == returns.index[-1].year)
    ][0]
    start_idx = max(252, int(returns.index.get_loc(first_of_last_month)))
    start_date = returns.index[start_idx]
    rf_annual = pd.Series(0.03, index=returns.index, name="rf_annual")
    rf_daily = pd.Series((1.03) ** (1.0 / 252.0) - 1.0, index=returns.index, name="rf_daily")
    market_returns = returns.mean(axis=1)

    future = returns.index > start_date
    assert future.any()
    returns_future_changed = returns.copy()
    returns_future_changed.loc[future] = -4.0 * returns_future_changed.loc[future] + 0.02
    rf_annual_future_changed = rf_annual.copy()
    rf_annual_future_changed.loc[future] = 0.50
    rf_daily_future_changed = rf_daily.copy()
    rf_daily_future_changed.loc[future] = 0.25 / 252.0
    market_future_changed = market_returns.copy()
    market_future_changed.loc[future] = 0.10

    for name in WALK_FORWARD_STRATEGIES:
        base = _weights_at_rebalance(
            name, returns, rf_annual, rf_daily, market_returns, start_date
        )
        changed = _weights_at_rebalance(
            name,
            returns_future_changed,
            rf_annual_future_changed,
            rf_daily_future_changed,
            market_future_changed,
            start_date,
        )
        assert np.isfinite(base.to_numpy()).all(), name
        assert np.allclose(base.to_numpy(), changed.to_numpy(), atol=1e-10), name
