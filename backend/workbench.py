"""Things the user writes themselves: bookmarks and notes about sessions.

Kept in ``workbench.db``, apart from everything the app can rebuild from logs.
A bookmark points at a record by the agent's own id, plus a short copy of what
it said, so it still means something when the log is gone.
"""
from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from tt_paths import data_dir

TAGS = ("decision", "fix", "failure", "follow-up")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def db_path() -> Path:
    return data_dir() / "workbench.db"


def connect() -> sqlite3.Connection:
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.executescript(
            """CREATE TABLE IF NOT EXISTS bookmarks (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id    TEXT NOT NULL,
                agent         TEXT NOT NULL,
                ref           TEXT NOT NULL DEFAULT '',  -- '' is the whole session
                kind          TEXT NOT NULL,
                tag           TEXT NOT NULL DEFAULT '',
                label         TEXT NOT NULL,
                note          TEXT NOT NULL DEFAULT '',
                excerpt       TEXT NOT NULL DEFAULT '',
                recorded_at   TEXT,
                project       TEXT,
                session_title TEXT,
                created_at    TEXT NOT NULL,
                updated_at    TEXT NOT NULL,
                UNIQUE (session_id, ref)
            );"""
        )
        return conn
    except Exception:
        conn.close()
        raise


def bookmarks(session_id: Optional[str] = None) -> List[Dict[str, Any]]:
    where, args = ("WHERE session_id=?", (session_id,)) if session_id else ("", ())
    with closing(connect()) as conn:
        return [dict(r) for r in conn.execute(f"SELECT * FROM bookmarks {where} ORDER BY created_at DESC, id DESC", args)]


def save_bookmark(b: Dict[str, Any]) -> Dict[str, Any]:
    """Add one, or update it when that record is already saved."""
    now = _now()
    row = {**b, "created_at": now, "updated_at": now}
    cols = ("session_id", "agent", "ref", "kind", "tag", "label", "note", "excerpt", "recorded_at",
            "project", "session_title", "created_at", "updated_at")
    with closing(connect()) as conn, conn:
        conn.execute(
            f"INSERT INTO bookmarks ({','.join(cols)}) VALUES ({','.join('?' * len(cols))}) "
            "ON CONFLICT (session_id, ref) DO UPDATE SET tag=excluded.tag, label=excluded.label, "
            "note=excluded.note, updated_at=excluded.updated_at",
            [row.get(c) for c in cols])
        return dict(conn.execute("SELECT * FROM bookmarks WHERE session_id=? AND ref=?", (row["session_id"], row["ref"])).fetchone())


def delete_bookmark(bookmark_id: int) -> bool:
    with closing(connect()) as conn, conn:
        return conn.execute("DELETE FROM bookmarks WHERE id=?", (bookmark_id,)).rowcount > 0


def find_refs(refs: Iterable[str], texts: Iterable[Iterable[str]]) -> Dict[str, bool]:
    """Which of the agent's ids still appear in the log. ``texts`` is line
    iterators, read once each. A ref inside a subagent is ``<agent id>/<ref>``."""
    left = {r: f'"{r.rsplit("/", 1)[-1]}"' for r in refs if r}
    found = {r: False for r in left}
    for lines in texts:
        for line in lines:
            for r in [r for r, needle in left.items() if needle in line]:
                found[r] = True
                del left[r]
            if not left:
                return found
    return found
