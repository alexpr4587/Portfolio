import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.app.db import SCHEMA, normalize_cash_flow_signs
from backend.app.importers import _synthetic_id, apply_import, parse_statement
from backend.app.queries import cashflow_totals, cashflows_view, overview

STATEMENT = """Statement,Header,Field Name,Field Value
Statement,Data,Account,DU1234567
Deposits & Withdrawals,Header,Currency,Date,Type,Amount,Description
Deposits & Withdrawals,Data,USD,2026-01-05,Deposits,10000.00,ELECTRONIC FUND TRANSFER
Deposits & Withdrawals,Data,USD,2026-01-10,Withdrawals,-2000.00,ELECTRONIC FUND TRANSFER
Deposits & Withdrawals,Data,USD,2026-01-11,Withdrawals,500.00,ELECTRONIC FUND TRANSFER
Deposits & Withdrawals,Data,USD,2026-01-12,Deposits,-250.00,REVERSAL
Interest,Header,Currency,Date,Description,Amount
Interest,Data,USD,2026-01-31,USD Debit Interest,-12.34
Dividends,Header,Currency,Date,Description,Amount
Dividends,Data,USD,2026-02-01,USD DIVIDEND ADJUSTMENT,-3.00
Fees,Header,Currency,Date,Description,Amount
Fees,Data,USD,2026-01-31,Market Data Fee,-4.50
Change in NAV,Header,Date,Ending Value,Ending Cash
Change in NAV,Data,2026-01-05,10000,5000
Change in NAV,Data,2026-01-06,12500,5500
"""


def _parsed():
    return parse_statement(STATEMENT.encode())


def _cash(parsed, kind):
    return [flow for flow in parsed["cash_flows"] if flow["kind"] == kind]


def test_withdrawal_is_not_booked_as_deposit():
    parsed = _parsed()
    withdrawals = _cash(parsed, "withdrawal")
    # -2000 (negative), +500 (positive but Type=Withdrawals), -250 (in a
    # Deposits row: an outflow must not become a deposit). Signed convention:
    # withdrawals are stored negative.
    assert [f["amount"] for f in withdrawals] == [
        pytest.approx(-2000.0),
        pytest.approx(-500.0),
        pytest.approx(-250.0),
    ]
    assert [f["amount"] for f in _cash(parsed, "deposit")] == [pytest.approx(10000.0)]


def test_debit_interest_and_negative_dividend_keep_their_sign():
    parsed = _parsed()
    assert _cash(parsed, "interest")[0]["amount"] == pytest.approx(-12.34)
    assert _cash(parsed, "dividend")[0]["amount"] == pytest.approx(-3.00)


def test_ending_cash_is_imported_from_nav_section():
    parsed = _parsed()
    assert [snap["cash"] for snap in parsed["snapshots"]] == [5000.0, 5500.0]


def test_parenthesised_amount_is_negative():
    parsed = parse_statement(
        b"date,kind,symbol,amount,currency,description\n"
        b'2026-01-02,fee,,"(1,234.56)",USD,Advisory fee\n'
    )
    assert parsed["cash_flows"][0]["amount"] == pytest.approx(-1234.56)


def test_simple_cashflow_csv_uses_signed_convention():
    parsed = parse_statement(
        b"date,kind,symbol,amount,currency,description\n"
        b"2026-01-02,deposit,,1000,USD,funding\n"
        b"2026-01-03,withdrawal,,250,USD,rent\n"
        b"2026-01-04,fee,,-5,USD,fee\n"
        b"2026-01-05,dividend,AAA,-2,USD,adjustment\n"
    )
    amounts = {flow["kind"]: flow["amount"] for flow in parsed["cash_flows"]}
    assert amounts == {
        "deposit": 1000.0,
        "withdrawal": -250.0,
        "fee": -5.0,
        "dividend": -2.0,
    }


def _conn():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def test_reimporting_the_same_statement_is_idempotent():
    conn = _conn()
    settings = SimpleNamespace(require_paper=False)
    first = apply_import(conn, settings, _parsed())
    second = apply_import(conn, settings, _parsed())
    assert first["inserted"]["cash_flows"] == 7
    assert second["inserted"]["cash_flows"] == 0
    assert conn.execute("SELECT COUNT(*) FROM cash_flows").fetchone()[0] == 7
    conn.close()


def test_signed_cash_flows_round_trip_through_queries():
    conn = _conn()
    apply_import(conn, SimpleNamespace(require_paper=False), _parsed())
    account_id = "DU1234567"

    totals = cashflow_totals(conn, account_id)
    assert totals["deposit"] == pytest.approx(10000.0)
    assert totals["withdrawal"] == pytest.approx(-2750.0)
    assert totals["interest"] == pytest.approx(-12.34)
    assert totals["dividend"] == pytest.approx(-3.00)
    assert totals["fee"] == pytest.approx(-4.50)

    view = cashflows_view(conn)
    withdrawals = sorted(
        row["amount"] for row in view["cashflows"] if row["kind"] == "withdrawal"
    )
    assert withdrawals == [-2000.0, -500.0, -250.0]

    payload = overview(conn)
    assert payload["capital_contributed"] == pytest.approx(10000.0 - 2750.0)
    assert payload["capital_withdrawn"] == pytest.approx(2750.0)
    assert payload["fees_paid"] == pytest.approx(4.50)
    conn.close()


def test_reimport_after_sign_migration_does_not_duplicate_legacy_rows():
    conn = _conn()
    # Rows written by the legacy importer: positive magnitudes and external ids
    # hashed from them for every kind except "other".
    legacy = [
        ("fee", 4.50, "fees", "Market Data Fee"),
        ("interest", 12.34, "interest", "USD Debit Interest"),
    ]
    for kind, amount, section, description in legacy:
        conn.execute(
            """INSERT INTO cash_flows(account_id, flow_date, kind, amount, external_id)
               VALUES ('DU1234567', '2026-01-31', ?, ?, ?)""",
            (
                kind,
                amount,
                _synthetic_id("cash", section, "2026-01-31", kind, amount, "", description),
            ),
        )
    normalize_cash_flow_signs(conn)

    parsed = parse_statement(
        b"Statement,Header,Field Name,Field Value\n"
        b"Statement,Data,Account,DU1234567\n"
        b"Fees,Header,Currency,Date,Description,Amount\n"
        b"Fees,Data,USD,2026-01-31,Market Data Fee,-4.50\n"
        b"Interest,Header,Currency,Date,Description,Amount\n"
        b"Interest,Data,USD,2026-01-31,USD Debit Interest,-12.34\n"
    )
    result = apply_import(conn, SimpleNamespace(require_paper=False), parsed)

    assert result["inserted"]["cash_flows"] == 0
    rows = dict(conn.execute("SELECT kind, amount FROM cash_flows").fetchall())
    assert rows["fee"] == pytest.approx(-4.50)
    assert conn.execute("SELECT COUNT(*) FROM cash_flows").fetchone()[0] == 2
    conn.close()


def test_ambiguous_account_is_refused():
    conn = _conn()
    conn.execute("INSERT INTO accounts(account_id, created_at) VALUES ('U1','2026-01-01')")
    conn.execute("INSERT INTO accounts(account_id, created_at) VALUES ('DU1','2026-01-02')")
    parsed = parse_statement(b"date,kind,amount\n2026-01-02,deposit,100\n")
    with pytest.raises(ValueError, match="account_id"):
        apply_import(conn, SimpleNamespace(require_paper=False), parsed)
    conn.close()


def test_readme_demo_statement_is_parseable_and_import_is_idempotent():
    demo = (Path(__file__).resolve().parents[1] / "examples" / "demo_statement.csv").read_bytes()
    parsed = parse_statement(demo)
    assert parsed["format"] == "activity_statement"
    assert parsed["account_id"] == "DU0000000"
    assert parsed["warnings"] == []
    assert len(parsed["snapshots"]) == 5
    assert len(parsed["positions"]) == 3
    assert len(parsed["transactions"]) == 3
    assert len(parsed["cash_flows"]) == 3

    conn = _conn()
    settings = SimpleNamespace(require_paper=False)
    apply_import(conn, settings, parsed)
    apply_import(conn, settings, parsed)
    for table, expected in (
        ("account_snapshots", 5),
        ("positions", 3),
        ("transactions", 3),
        ("cash_flows", 3),
    ):
        assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == expected
    conn.close()
