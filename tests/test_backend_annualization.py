"""Deterministic reference tests for return/volatility annualisation.

The reference values are derived from the definitions, not from the
implementation:

  annualised return  = (V_T / V_0) ** (1 / years) - 1,  years = calendar days / 365.25
  annualised vol     = stdev(period returns) * sqrt(returns per year)

so they are written out as independent formulas below.
"""

import math

import pytest

from backend.app.risk import (
    annualize_return,
    annualize_volatility,
    observation_frequency,
)


def test_geometric_annualization_exact_one_year():
    assert annualize_return(1.10, 1.0) == pytest.approx(0.10, abs=1e-12)
    assert annualize_return(2.0, 2.0) == pytest.approx(math.sqrt(2) - 1, abs=1e-12)


def test_five_percent_over_twelve_calendar_days():
    # Independently: 1.05 ** (365.25 / 12) - 1 = 3.4151889... (341.52%)
    expected = 1.05 ** (365.25 / 12.0) - 1.0
    actual = annualize_return(1.05, 12 / 365.25)
    assert actual == pytest.approx(expected, rel=1e-12)
    assert actual == pytest.approx(3.4151889124, rel=1e-9)

    # Regression guard: treating each snapshot as one trading day gave
    # 1.05 ** (252/3) - 1 = 59.24 (5,924%), which is not a valid annualisation.
    daily_assumption = 1.05 ** (252 / 3) - 1
    assert daily_assumption > 59
    assert actual < 4


def test_regular_daily_observations_recover_252():
    assert observation_frequency(252, 1.0) == pytest.approx(252.0)
    # One trading year of daily snapshots: 252 returns over 365.25 days.
    assert observation_frequency(252, 365.25 / 365.25) == pytest.approx(252.0)


def test_irregular_intervals_use_elapsed_time_not_observation_count():
    frequency = observation_frequency(3, 12 / 365.25)
    assert frequency == pytest.approx(3 * 365.25 / 12)  # 91.3125
    sd = 0.01
    expected_vol = sd * math.sqrt(3 * 365.25 / 12)
    assert annualize_volatility(sd, frequency) == pytest.approx(expected_vol)
    # Fewer observations over the same time must not be scaled as if daily.
    assert annualize_volatility(sd, frequency) < sd * math.sqrt(252)


def test_annualization_is_independent_of_snapshot_count():
    # Same growth and elapsed time -> same annualised return whatever the
    # number of intermediate snapshots (elapsed time, not count, is used).
    assert annualize_return(1.10, 0.5) == pytest.approx(1.10**2 - 1, rel=1e-12)


def test_degenerate_inputs_return_none():
    assert annualize_return(1.05, None) is None
    assert annualize_return(1.05, 0.0) is None
    assert annualize_return(0.0, 1.0) is None
    assert annualize_volatility(None, 252) is None
    assert annualize_volatility(0.01, None) is None
    assert observation_frequency(0, 1.0) is None
