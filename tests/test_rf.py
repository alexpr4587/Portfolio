import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

PHASE_DIR = Path(__file__).resolve().parents[1] / "research" / "notebooks" / "Phases"
if str(PHASE_DIR) not in sys.path:
    sys.path.insert(0, str(PHASE_DIR))

from phase_utils import rf_annual_series, rf_daily_series


def _prices(years=252):
    index = pd.bdate_range("2024-01-01", periods=years)
    return pd.DataFrame(
        {
            "AAPL": np.linspace(100.0, 120.0, years),
            "^IRX": 4.25,
            "^TNX": 3.80,
        },
        index=index,
    )


def test_daily_rf_is_positive_and_has_no_nans_after_first_valid():
    prices = _prices()
    annual = rf_annual_series(prices)
    daily = rf_daily_series(prices)
    first_valid = annual.first_valid_index()
    assert first_valid is not None
    assert (daily > 0).all()
    assert not annual.loc[first_valid:].isna().any()
    assert not daily.loc[first_valid:].isna().any()


def test_daily_compounds_to_annual_rf():
    prices = _prices()
    annual = rf_annual_series(prices)
    daily = rf_daily_series(prices)
    assert np.allclose((1.0 + daily) ** 252 - 1.0, annual, rtol=1e-12, atol=1e-12)


def test_tnx_fallback_is_used_only_where_irx_is_missing_and_warns():
    prices = _prices()
    missing_date = prices.index[10]
    prices.loc[missing_date, "^IRX"] = np.nan
    with pytest.warns(RuntimeWarning, match="fallback"):
        annual = rf_annual_series(prices)
    assert annual.loc[prices.index[9]] == pytest.approx(0.0425)
    assert annual.loc[missing_date] == pytest.approx(0.0380)
    assert annual.loc[prices.index[11]] == pytest.approx(0.0425)


def test_remaining_gaps_are_forward_filled_after_first_valid():
    prices = _prices()
    gap_date = prices.index[5]
    prices.loc[gap_date, "^IRX"] = np.nan
    prices.loc[gap_date, "^TNX"] = np.nan
    annual = rf_annual_series(prices)
    daily = rf_daily_series(prices)
    assert not annual.loc[prices.index[0]:].isna().any()
    assert not daily.loc[prices.index[0]:].isna().any()
    assert annual.loc[gap_date] == pytest.approx(0.0425)
