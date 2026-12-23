import sqlite3

from backend.app.benchmarks import _cache_covers, _dense_enough
from backend.app.db import SCHEMA


def test_dense_enough_rejects_holes_and_sparse_series():
    assert _dense_enough(["2026-01-02", "2026-01-05", "2026-01-06", "2026-01-07"])
    assert _dense_enough(["2026-01-02", "2026-01-05"])  # weekend gap is legitimate
    assert not _dense_enough(["2026-01-02", "2026-01-30"])  # 28-day hole
    assert not _dense_enough(["2026-01-02", "2026-01-20", "2026-01-21"])  # 18-day hole
    assert not _dense_enough(["not-a-date", "2026-01-02"])


def test_cache_with_two_points_does_not_count_as_coverage():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    conn.executemany(
        "INSERT INTO benchmark_prices(symbol, date, close) VALUES ('SPY', ?, 100.0)",
        [("2026-11-02",), ("2026-12-18",)],
    )
    assert _cache_covers(conn, "SPY", "2026-11-02", "2026-12-18") is None
    conn.close()
