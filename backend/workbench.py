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
            );
            CREATE TABLE IF NOT EXISTS work_items (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                title      TEXT NOT NULL,
                note       TEXT NOT NULL DEFAULT '',
                done_at    TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS work_item_sessions (
                item_id       INTEGER NOT NULL REFERENCES work_items(id) ON DELETE CASCADE,
                session_id    TEXT NOT NULL,
                agent         TEXT NOT NULL,
                project       TEXT,
                session_title TEXT,
                added_at      TEXT NOT NULL,
                PRIMARY KEY (item_id, session_id)
            );
            CREATE TABLE IF NOT EXISTS project_items (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                project     TEXT NOT NULL,
                kind        TEXT NOT NULL,          -- task, issue or next
                key         TEXT,                   -- set when it corrects something read from a log
                text        TEXT NOT NULL,
                source      TEXT NOT NULL,
                edited      INTEGER NOT NULL DEFAULT 0,
                session_id  TEXT,
                agent       TEXT,
                ref         TEXT,
                recorded_at TEXT,
                model       TEXT,
                resolved_at TEXT,
                created_at  TEXT NOT NULL,
                updated_at  TEXT NOT NULL,
                UNIQUE (project, key)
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


def work_items() -> List[Dict[str, Any]]:
    """Every group with its member sessions, unfinished first, then newest change."""
    with closing(connect()) as conn:
        items = [dict(r) for r in conn.execute("SELECT * FROM work_items ORDER BY done_at IS NOT NULL, updated_at DESC, id DESC")]
        members: Dict[int, List[Dict[str, Any]]] = {}
        for r in conn.execute("SELECT * FROM work_item_sessions ORDER BY added_at, session_id"):
            members.setdefault(r["item_id"], []).append(dict(r))
    return [{**i, "members": members.get(i["id"], [])} for i in items]


def add_work_item(title: str, note: str = "") -> int:
    now = _now()
    with closing(connect()) as conn, conn:
        return conn.execute("INSERT INTO work_items (title, note, created_at, updated_at) VALUES (?,?,?,?)",
                            (title, note, now, now)).lastrowid


def update_work_item(item_id: int, title: Optional[str] = None, note: Optional[str] = None, done: Optional[bool] = None) -> bool:
    now = _now()
    with closing(connect()) as conn, conn:
        return conn.execute(
            "UPDATE work_items SET title=COALESCE(?,title), note=COALESCE(?,note), updated_at=?, "
            "done_at=CASE ? WHEN 1 THEN COALESCE(done_at,?) WHEN 0 THEN NULL ELSE done_at END WHERE id=?",
            (title, note, now, None if done is None else int(done), now, item_id)).rowcount > 0


def delete_work_item(item_id: int) -> bool:
    with closing(connect()) as conn, conn:
        return conn.execute("DELETE FROM work_items WHERE id=?", (item_id,)).rowcount > 0


def add_to_work_item(item_id: int, session: Dict[str, Any]) -> bool:
    """False when there is no such group."""
    now = _now()
    with closing(connect()) as conn, conn:
        if not conn.execute("UPDATE work_items SET updated_at=? WHERE id=?", (now, item_id)).rowcount:
            return False
        conn.execute("INSERT OR IGNORE INTO work_item_sessions (item_id, session_id, agent, project, session_title, added_at) "
                     "VALUES (?,?,?,?,?,?)", (item_id, session["session_id"], session["agent"], session.get("project"),
                                              session.get("session_title"), now))
    return True


def remove_from_work_item(item_id: int, session_id: str) -> bool:
    with closing(connect()) as conn, conn:
        conn.execute("UPDATE work_items SET updated_at=? WHERE id=?", (_now(), item_id))
        return conn.execute("DELETE FROM work_item_sessions WHERE item_id=? AND session_id=?", (item_id, session_id)).rowcount > 0


def project_items(project: str) -> List[Dict[str, Any]]:
    with closing(connect()) as conn:
        return [{**dict(r), "edited": bool(r["edited"])}
                for r in conn.execute("SELECT * FROM project_items WHERE project=? ORDER BY id", (project,))]


def save_project_item(project: str, item: Dict[str, Any]) -> bool:
    """Update the item with this ``id``, or add one (over the same ``key`` if
    there is one). False when the id does not exist."""
    now = _now()
    resolved = now if item.get("resolved") else None
    with closing(connect()) as conn, conn:
        if item.get("id"):
            return conn.execute(
                "UPDATE project_items SET edited=edited OR text<>?, text=?, "
                "resolved_at=CASE WHEN ? IS NULL THEN NULL ELSE COALESCE(resolved_at,?) END, updated_at=? "
                "WHERE id=? AND project=?",
                (item["text"], item["text"], resolved, resolved, now, item["id"], project)).rowcount > 0
        conn.execute(
            "INSERT INTO project_items (project, kind, key, text, source, edited, session_id, agent, ref, recorded_at, model, "
            "resolved_at, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT (project, key) DO UPDATE SET text=excluded.text, edited=edited OR excluded.edited, "
            "resolved_at=excluded.resolved_at, updated_at=excluded.updated_at",
            (project, item["kind"], item.get("key"), item["text"], item["source"], int(bool(item.get("edited"))),
             item.get("session_id"), item.get("agent"), item.get("ref"), item.get("at"), item.get("model"), resolved, now, now))
    return True


def delete_project_item(project: str, item_id: int) -> bool:
    with closing(connect()) as conn, conn:
        return conn.execute("DELETE FROM project_items WHERE id=? AND project=?", (item_id, project)).rowcount > 0


def replace_draft(project: str, items: Iterable[Dict[str, Any]], model: str) -> None:
    """Swap the last draft for a new one, keeping what the user edited or resolved."""
    now = _now()
    with closing(connect()) as conn, conn:
        conn.execute("DELETE FROM project_items WHERE project=? AND source='draft' AND edited=0 AND resolved_at IS NULL", (project,))
        conn.executemany(
            "INSERT INTO project_items (project, kind, text, source, model, created_at, updated_at) VALUES (?,?,?,'draft',?,?,?)",
            [(project, i["kind"], i["text"], model, now, now) for i in items])


def with_subagent_sessions(ids: Iterable[str], sessions: Iterable[Dict[str, Any]]) -> Dict[str, str]:
    """Session id -> the member it came from. Codex subagents are sessions of
    their own, and their usage is not in the parent's numbers."""
    children: Dict[str, List[str]] = {}
    for s in sessions:
        if s.get("parent_session_id"):
            children.setdefault(s["parent_session_id"], []).append(s["id"])
    root = {i: i for i in ids}
    queue = list(root)
    while queue:
        parent = queue.pop()
        for child in children.get(parent, []):
            if child not in root:
                root[child] = root[parent]
                queue.append(child)
    return root


def usage(sessions: Iterable[Optional[Dict[str, Any]]]) -> Dict[str, Any]:
    """Recorded usage added up. A session that is None or has no saved counts
    is counted in ``usage_missing_count``, never as zero."""
    out: Dict[str, Any] = {"total": 0, "cost": 0.0, "session_count": 0, "usage_missing_count": 0, "cost_missing_count": 0}
    for s in sessions:
        out["session_count"] += 1
        if s is None or s.get("usage_missing"):
            out["usage_missing_count"] += 1
            out["cost_missing_count"] += 1
            if s is None:
                continue
        tokens = s.get("tokens") or {}
        total = (tokens.get("total") or 0) + (tokens.get("delegated_total") or 0)
        out["total"] += total
        out["cost"] += (s.get("cost") or 0) + (s.get("delegated_cost") or 0)
        if not s.get("usage_missing") and s.get("cost") is None and total:
            out["cost_missing_count"] += 1
    return out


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
