import numpy as np
import pytest

from backend.app.analytics import (
    aligned_returns,
    benchmark_return_on_dates,
    correlation_from_prices,
)


def test_aligned_returns_uses_common_price_dates():
    # A trades daily, B every second day. Every column must be a return over
    # the same interval, computed from the shared price dates.
    days = [f"2020-01-{i:02d}" for i in range(1, 31)]
    prices_a = {d: 100.0 + i for i, d in enumerate(days)}
    prices_b = {d: 50.0 * (1.01**i) for i, d in enumerate(days) if i % 2 == 0}
    result = aligned_returns({"A": prices_a, "B": prices_b}, ["A", "B"])
    assert result["reason"] is None
    assert result["price_dates"] == sorted(prices_b)
    matrix = result["matrix"]
    assert matrix.shape == (len(result["price_dates"]) - 1, 2)
    for i, day in enumerate(result["dates"]):
        previous = result["price_dates"][i]
        assert matrix[i, 1] == pytest.approx(prices_b[day] / prices_b[previous] - 1)


def test_correlation_from_prices_matches_price_aligned_reference():
    rng = np.random.default_rng(3)
    days = [f"d{i:03d}" for i in range(120)]
    common = 100 * np.cumprod(1 + rng.normal(0, 0.01, 120))
    other = 100 * np.cumprod(1 + 0.8 * rng.normal(0, 0.01, 120))
    histories = {
        "A": dict(zip(days, common)),
        "B": {d: other[i] for i, d in enumerate(days) if i % 2 == 0},
    }
    _, matrix, observations = correlation_from_prices(histories)
    shared = sorted(set(histories["A"]) & set(histories["B"]))
    a = np.array([histories["A"][d] for d in shared])
    b = np.array([histories["B"][d] for d in shared])
    reference = np.corrcoef(np.diff(a) / a[:-1], np.diff(b) / b[:-1])[0, 1]
    assert matrix[0][1] == pytest.approx(reference)
    assert observations["A/B"] == len(shared) - 1


def test_benchmark_return_on_dates_covers_the_same_intervals():
    prices = {
        "2020-01-01": 100.0,
        "2020-01-03": 101.0,
        "2020-01-06": 102.0,
    }
    returns = benchmark_return_on_dates(prices, ["2020-01-01", "2020-01-06", "2020-01-07"])
    assert returns["2020-01-06"] == pytest.approx(0.02)
    assert "2020-01-07" not in returns  # no observation: never fabricate 0.0


def test_benchmark_return_on_dates_skips_unclosed_dates():
    prices = {"2020-01-01": 100.0, "2020-01-06": 102.0}
    returns = benchmark_return_on_dates(prices, ["2020-01-01", "2020-01-03", "2020-01-06"])
    # No benchmark observation on 01-03: neither interval can be measured
    # exactly, and nothing is fabricated.
    assert returns == {}


def test_benchmark_return_on_dates_bounded_lookback_never_reuses_a_stale_price():
    prices = {"2020-01-01": 100.0, "2020-01-06": 102.0}
    dates = ["2020-01-01", "2020-01-06", "2020-01-08"]
    bounded = benchmark_return_on_dates(prices, dates, max_lookback_days=7)
    assert bounded["2020-01-06"] == pytest.approx(0.02)
    # 2020-01-08 resolves to the same 01-06 price as the previous boundary:
    # there is no new observation, so no fabricated 0.0 return is emitted.
    assert "2020-01-08" not in bounded


def test_position_marks_do_not_splice_into_adjusted_price_history(tmp_path):
    import sqlite3

    from backend.app.analytics import price_histories
    from backend.app.db import SCHEMA

    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    conn.executemany(
        "INSERT INTO benchmark_prices(symbol, date, close) VALUES ('AAA', ?, ?)",
        [("2020-01-02", 100.0), ("2020-01-03", 101.0)],
    )
    conn.execute(
        """INSERT INTO positions(account_id, as_of, symbol, sec_type, currency, con_id,
               position, market_price, market_value, asset_class, source, ingested_at)
           VALUES ('A1','2020-01-03','AAA','STK','USD',0,1,999.0,999.0,'stock','ibkr_sync','x')"""
    )
    histories = price_histories(conn, tmp_path / "lake", "A1", ["AAA"], "2020-01-01", "2020-01-10")
    assert histories["AAA"] == {"2020-01-02": 100.0, "2020-01-03": 101.0}
    conn.close()
