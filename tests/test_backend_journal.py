import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.db import SCHEMA  # noqa: E402
from backend.app.journal import create_entry, delete_entry, list_entries  # noqa: E402


@pytest.fixture()
def conn(tmp_path):
    connection = sqlite3.connect(tmp_path / "journal.db")
    connection.row_factory = sqlite3.Row
    connection.executescript(SCHEMA)
    yield connection
    connection.close()


def test_create_list_delete_roundtrip(conn):
    entry = create_entry(
        conn,
        {"title": "Trimmed NVDA", "body": "Took profit", "tags": ["trim"], "symbols": ["NVDA"]},
    )
    assert entry["id"]
    assert entry["tags"] == "trim"
    assert entry["symbols"] == "NVDA"

    entries = list_entries(conn)
    assert len(entries) == 1
    assert entries[0]["title"] == "Trimmed NVDA"

    assert delete_entry(conn, entry["id"]) is True
    assert list_entries(conn) == []
    assert delete_entry(conn, entry["id"]) is False


def test_title_is_required(conn):
    with pytest.raises(ValueError, match="title"):
        create_entry(conn, {"body": "no title"})


def test_entry_date_is_validated(conn):
    with pytest.raises(ValueError, match="entry_date"):
        create_entry(conn, {"title": "x", "entry_date": "02/01/2026"})


def test_defaults_to_today(conn):
    entry = create_entry(conn, {"title": "Default date"})
    assert len(entry["entry_date"]) == 10
    assert entry["entry_date"][4] == "-"
