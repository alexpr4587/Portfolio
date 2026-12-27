import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.db import SCHEMA  # noqa: E402
from backend.app.fundamentals import (  # noqa: E402
    build_fundamentals,
    reverse_dcf_implied_growth,
)


@pytest.fixture()
def book(tmp_path):
    conn = sqlite3.connect(tmp_path / "book.db")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    conn.execute(
        "INSERT INTO accounts(account_id, currency, created_at) VALUES ('A1', 'USD', '2026-01-01')"
    )
    conn.execute(
        """INSERT INTO account_snapshots(account_id, as_of, net_liquidation, cash, currency, source, ingested_at)
           VALUES ('A1', '2026-01-02', 1000.0, 400.0, 'USD', 'manual', '2026-01-02')"""
    )
    rows = [
        ("AAA", "stock", 10.0, 50.0, 600.0, 100.0),
        ("BBB", "etf", 4.0, 100.0, 400.0, -50.0),
    ]
    for symbol, asset_class, qty, cost, value, pnl in rows:
        conn.execute(
            """INSERT INTO positions(account_id, as_of, symbol, sec_type, currency, position,
                   avg_cost, market_price, market_value, unrealized_pnl, asset_class, source, ingested_at)
               VALUES ('A1', '2026-01-02', ?, 'STK', 'USD', ?, ?, ?, ?, ?, ?, 'manual', '2026-01-02')""",
            (symbol, qty, cost, value / qty, value, pnl, asset_class),
        )
    conn.execute(
        "INSERT INTO instrument_meta(symbol, sector) VALUES ('AAA', 'Technology')"
    )
    conn.execute(
        """INSERT INTO cash_flows(account_id, flow_date, kind, symbol, amount, external_id)
           VALUES ('A1', '2026-01-02', 'dividend', 'BBB', 12.0, 'd1')"""
    )
    yield conn
    conn.close()


def test_book_derived_holding_metrics(book, tmp_path):
    settings = SimpleNamespace(databank_dir=tmp_path / "lake")
    result = build_fundamentals(book, settings)
    assert result["has_data"] is True
    holdings = {row["symbol"]: row for row in result["holdings"]}
    assert holdings["AAA"]["weight"] == pytest.approx(0.6)
    assert holdings["AAA"]["unrealized_return"] == pytest.approx(600 / 500 - 1)
    assert holdings["BBB"]["dividends_received"] == pytest.approx(12.0)
    assert result["summary"]["cost_basis"] == pytest.approx(900.0)
    assert result["summary"]["unrealized_pnl"] == pytest.approx(50.0)
    assert result["summary"]["dividend_payers"] == ["BBB"]
    assert result["summary"]["yield_on_cost"] == pytest.approx(12.0 / 900.0)
    assert result["concentration"]["hhi"] == pytest.approx(0.36 + 0.16)


def test_missing_fundamentals_source_is_explicit(book, tmp_path):
    settings = SimpleNamespace(databank_dir=tmp_path / "lake")
    result = build_fundamentals(book, settings)
    assert result["sources"]["databank_fundamentals"]["available"] is False
    assert result["sources"]["ibkr_fundamentals"]["available"] is False
    assert result["sources"]["statement_metrics"]["available"] is False
    assert any("fundamentals source" in warning for warning in result["coverage"]["warnings"])


def _write_sec_bronze(lake: Path) -> None:
    import pyarrow as pa
    import pyarrow.parquet as pq

    cik = "0000796343"  # ADBE
    start, end = "2024-12-01", "2025-11-30"

    def row(concept, val, unit="USD", s=start, e=end, fp="FY", form="10-K"):
        return {
            "cik": cik,
            "taxonomy": "us-gaap",
            "concept": concept,
            "unit": unit,
            "start": s,
            "end": e,
            "val": float(val),
            "fy": 2025,
            "fp": fp,
            "form": form,
            "filed": "2026-01-15",
            "version": 1,
        }

    rows = [
        # Stale synonym: pooling must pick the latest period, not this 2020 row.
        row("Revenues", 5000, s="2019-12-01", e="2020-11-30"),
        row("RevenueFromContractWithCustomerExcludingAssessedTax", 20000),
        row("OperatingIncomeLoss", 6000),
        row("NetIncomeLoss", 5000),
        row("IncomeTaxExpenseBenefit", 1000),
        row(
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
            6000,
        ),
        row("NetCashProvidedByUsedInOperatingActivities", 7000),
        # Capex only under the fallback concept at the latest period.
        row("PaymentsToAcquirePropertyPlantAndEquipment", 999, s="2019-12-01", e="2020-11-30"),
        row("PaymentsToAcquireProductiveAssets", 2000),
        row("Assets", 30000, s="", fp="FY"),
        row("LiabilitiesCurrent", 10000, s="", fp="FY"),
        row("WeightedAverageNumberOfDilutedSharesOutstanding", 100, unit="shares", s=start),
    ]
    table = pa.Table.from_pylist(rows)
    target = lake / "bronze" / "fundamentals" / "sec" / "sec_facts"
    target.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, target / "compacted.parquet")


@pytest.fixture()
def sec_book(tmp_path):
    lake = tmp_path / "lake"
    _write_sec_bronze(lake)
    conn = sqlite3.connect(tmp_path / "sec.db")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    conn.execute(
        "INSERT INTO accounts(account_id, currency, created_at) VALUES ('A1', 'USD', '2026-01-01')"
    )
    conn.execute(
        """INSERT INTO account_snapshots(account_id, as_of, net_liquidation, cash, currency, source, ingested_at)
           VALUES ('A1', '2026-01-02', 10000.0, 4000.0, 'USD', 'manual', '2026-01-02')"""
    )
    rows = [
        ("ADBE", "stock", 10.0, 50.0, 100.0, 1000.0),
        ("SOXX", "etf", 4.0, 100.0, 100.0, 400.0),
        ("GOOGL", "stock", 2.0, 100.0, 100.0, 200.0),
    ]
    for symbol, asset_class, qty, cost, price, value in rows:
        conn.execute(
            """INSERT INTO positions(account_id, as_of, symbol, sec_type, currency, position,
                   avg_cost, market_price, market_value, unrealized_pnl, asset_class, source, ingested_at)
               VALUES ('A1', '2026-01-02', ?, 'STK', 'USD', ?, ?, ?, ?, 0.0, ?, 'manual', '2026-01-02')""",
            (symbol, qty, cost, price, value, asset_class),
        )
    yield conn, SimpleNamespace(databank_dir=lake)
    conn.close()


def test_sec_bronze_metrics_and_explicit_na(sec_book):
    conn, settings = sec_book
    result = build_fundamentals(conn, settings)
    holdings = {row["symbol"]: row for row in result["holdings"]}

    adbe = holdings["ADBE"]
    assert adbe["statement_status"] == "ok"
    assert adbe["cik"] == "0000796343"
    assert adbe["statement"]["fiscal_end"] == "2025-11-30"
    assert adbe["statement"]["inputs"]["revenue"]["concept"] == (
        "RevenueFromContractWithCustomerExcludingAssessedTax"
    )
    assert adbe["operating_margin"] == pytest.approx(0.30)
    assert adbe["net_margin"] == pytest.approx(0.25)
    assert adbe["free_cash_flow"] == pytest.approx(5000.0)
    # NOPAT = 6000 * (1 - 1000/6000); IC = 30000 - 10000 -> 5000/20000
    assert adbe["roic"] == pytest.approx(0.25)
    rdcf = adbe["statement"]["reverse_dcf"]
    assert rdcf["available"] is True
    assert rdcf["market_cap"] == pytest.approx(100.0 * 100.0)
    assert -0.90 < rdcf["implied_growth_10y"] < 0.0

    soxx = holdings["SOXX"]
    assert soxx["statement_status"] == "etf_na"
    assert soxx["statement_reason"] == "ETF — N/A"
    assert soxx["roic"] is None and soxx["cik"] is None

    googl = holdings["GOOGL"]
    assert googl["statement_status"] == "not_in_bronze"
    assert googl["statement_reason"] == "N/A (not in SEC bronze)"
    assert googl["free_cash_flow"] is None

    sec = result["sources"]["sec_bronze"]
    assert sec["available"] is True
    assert sec["covered_tickers"] == ["ADBE"]
    assert sec["not_in_bronze_tickers"] == ["GOOGL"]
    assert sec["etf_na_tickers"] == ["SOXX"]
    assert result["statement_metrics"]["available"] is True
    assert result["statement_metrics"]["disabled_fields"] == []
    assert result["coverage"]["fundamentals_covered"] == ["ADBE"]
    assert result["coverage"]["fundamentals_not_in_bronze"] == ["GOOGL"]
    assert result["coverage"]["etf_na"] == ["SOXX"]


def test_reverse_dcf_unavailable_without_inputs():
    assert reverse_dcf_implied_growth(None, 100.0, 10.0)["available"] is False
    assert reverse_dcf_implied_growth(-5.0, 100.0, 10.0)["available"] is False
    assert reverse_dcf_implied_growth(100.0, None, 10.0)["available"] is False
    assert reverse_dcf_implied_growth(100.0, 100.0, None)["available"] is False


def test_missing_sec_bronze_is_explicit(book, tmp_path):
    settings = SimpleNamespace(databank_dir=tmp_path / "lake")
    result = build_fundamentals(book, settings)
    sec = result["sources"]["sec_bronze"]
    assert sec["available"] is False
    assert sec["parquet_files"] == 0
    assert result["statement_metrics"]["available"] is False
    assert result["statement_metrics"]["disabled_fields"]
    aaa = {row["symbol"]: row for row in result["holdings"]}["AAA"]
    assert aaa["statement_status"] == "no_cik_mapping"
    assert aaa["roic"] is None


def test_no_book_returns_empty_state(tmp_path):
    conn = sqlite3.connect(tmp_path / "empty.db")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    settings = SimpleNamespace(databank_dir=tmp_path / "lake")
    result = build_fundamentals(conn, settings)
    assert result["has_data"] is False
    conn.close()
