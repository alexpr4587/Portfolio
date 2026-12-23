"""Investment journal entries stored in the book of record."""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from .db import utcnow_iso

MAX_TITLE = 200
MAX_BODY = 20_000


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return ",".join(str(item) for item in value)
    return str(value)


def list_entries(conn: sqlite3.Connection, limit: int = 100) -> list[dict[str, Any]]:
    rows = conn.execute(
        """SELECT * FROM journal_entries
           ORDER BY entry_date DESC, id DESC LIMIT ?""",
        (limit,),
    ).fetchall()
    return [dict(row) for row in rows]


def create_entry(conn: sqlite3.Connection, payload: dict[str, Any]) -> dict[str, Any]:
    title = _as_text(payload.get("title")).strip()[:MAX_TITLE]
    if not title:
        raise ValueError("A journal title is required.")
    entry_date = _as_text(payload.get("entry_date")).strip()[:10] or date.today().isoformat()
    try:
        date.fromisoformat(entry_date)
    except ValueError as exc:
        raise ValueError(f"Invalid entry_date {entry_date!r} (expected YYYY-MM-DD).") from exc
    body = _as_text(payload.get("body"))[:MAX_BODY]
    tags = _as_text(payload.get("tags"))[:500]
    symbols = _as_text(payload.get("symbols"))[:500]
    created = utcnow_iso()
    cursor = conn.execute(
        """INSERT INTO journal_entries(entry_date, title, body, tags, symbols, created_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (entry_date, title, body, tags, symbols, created),
    )
    return {
        "id": cursor.lastrowid,
        "entry_date": entry_date,
        "title": title,
        "body": body,
        "tags": tags,
        "symbols": symbols,
        "created_at": created,
    }


def delete_entry(conn: sqlite3.Connection, entry_id: int) -> bool:
    cursor = conn.execute("DELETE FROM journal_entries WHERE id=?", (entry_id,))
    return cursor.rowcount > 0
