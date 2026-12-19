"""A record of every AI summary attempt, so a failure is visible after the fact.

``summaries`` keeps results; this keeps what happened: when a run waited, ran,
finished or failed, how long it took, and what the server said about the model
and tokens. Rows live in an extra table of ``summaries.db``. Recording is best
effort and never stops a summary.
"""
from __future__ import annotations

import logging
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import summaries
from summarizers.errors import classify

_log = logging.getLogger("tokentelemetry.summary_runs")

# Runs only live inside this process. One left open by an earlier process can
# never finish, so it is closed as interrupted the next time anything is read.
_PROCESS = uuid.uuid4().hex
_KEEP = 500
_OPEN = "('queued','running')"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _connect() -> sqlite3.Connection:
    conn = summaries._conn()
    try:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS summary_runs (
                id                INTEGER PRIMARY KEY AUTOINCREMENT,
                process           TEXT NOT NULL,
                session_id        TEXT NOT NULL,
                agent             TEXT,
                kind              TEXT NOT NULL,
                status            TEXT NOT NULL,
                backend           TEXT,
                configured_model  TEXT,
                reported_model    TEXT,
                queued_at         TEXT NOT NULL,
                started_at        TEXT,
                finished_at       TEXT,
                prompt_tokens     INTEGER,
                completion_tokens INTEGER,
                error             TEXT
            )"""
        )
        conn.execute(
            f"UPDATE summary_runs SET status='interrupted' "
            f"WHERE status IN {_OPEN} AND process != ?", (_PROCESS,))
        conn.commit()
        return conn
    except Exception:
        conn.close()
        raise


def _write(sql: str, args: tuple) -> Optional[int]:
    try:
        with closing(_connect()) as conn:
            cur = conn.execute(sql, args)
            conn.commit()
            return cur.lastrowid
    except sqlite3.Error as e:
        _log.warning("could not record a summary run: %s", e)
        return None


def interrupt_open() -> None:
    """Runs restored from a backup look like this process's own; none of them is still going."""
    global _PROCESS
    _PROCESS = uuid.uuid4().hex


def queue(session_id: str, agent: str, kind: str, backend: str, model: Optional[str]) -> Optional[int]:
    run = _write(
        "INSERT INTO summary_runs (process, session_id, agent, kind, status, backend, configured_model, queued_at) "
        "VALUES (?,?,?,?,'queued',?,?,?)",
        (_PROCESS, session_id, agent, kind, backend, model, _now().isoformat()))
    _write("DELETE FROM summary_runs WHERE id <= (SELECT MAX(id) FROM summary_runs) - ?", (_KEEP,))
    return run


def start(run: Optional[int], backend: str, model: Optional[str]) -> None:
    """The backend and model can be changed while a run waits, so set both again."""
    _write("UPDATE summary_runs SET status='running', started_at=?, backend=?, configured_model=? WHERE id=?",
           (_now().isoformat(), backend, model, run))


def drop(run: Optional[int]) -> None:
    """A queued run that turned out not to be needed."""
    _write("DELETE FROM summary_runs WHERE id=?", (run,))


def finish(run: Optional[int], error: Optional[str], response: Optional[Dict[str, Any]] = None) -> None:
    """Close a run. Does nothing to one that is already closed."""
    r = response or {}
    _write(
        f"UPDATE summary_runs SET status=?, finished_at=?, reported_model=?, prompt_tokens=?, "
        f"completion_tokens=?, error=? WHERE id=? AND status IN {_OPEN}",
        ("failed" if error else "completed", _now().isoformat(), r.get("model"),
         r.get("prompt_tokens"), r.get("completion_tokens"), error, run))


def _seconds(a: Optional[str], b: Optional[str]) -> Optional[float]:
    if not a or not b:
        return None
    return round((datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds(), 1)


def _public(row: sqlite3.Row) -> Dict[str, Any]:
    out = {k: row[k] for k in (
        "id", "session_id", "agent", "kind", "status", "backend", "configured_model", "reported_model",
        "queued_at", "started_at", "finished_at", "prompt_tokens", "completion_tokens")}
    out["waited_sec"] = _seconds(row["queued_at"], row["started_at"])
    out["duration_sec"] = _seconds(row["started_at"], row["finished_at"])
    out["error_info"] = classify(row["error"], backend_name=row["backend"] or "") if row["error"] else None
    return out


def latest(session_id: str) -> Optional[Dict[str, Any]]:
    """The newest summary attempt for one session."""
    try:
        with closing(_connect()) as conn:
            row = conn.execute(
                "SELECT * FROM summary_runs WHERE session_id=? AND kind='summary' ORDER BY id DESC LIMIT 1",
                (session_id,)).fetchone()
    except sqlite3.Error:
        return None
    return _public(row) if row else None


def report(limit: int = 25) -> Dict[str, Any]:
    """Counts plus the newest runs. A read error is raised, not shown as zero."""
    with closing(_connect()) as conn:
        counts = {s: 0 for s in ("queued", "running", "completed", "failed", "interrupted")}
        counts.update({r[0]: r[1] for r in conn.execute("SELECT status, COUNT(*) FROM summary_runs GROUP BY status")})
        rows = conn.execute("SELECT * FROM summary_runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        since = conn.execute("SELECT MIN(queued_at) FROM summary_runs").fetchone()[0]
        reported = conn.execute(
            "SELECT reported_model, finished_at FROM summary_runs WHERE reported_model IS NOT NULL "
            "ORDER BY id DESC LIMIT 1").fetchone()
        # Attempts from before runs were recorded left a row with no summary text.
        empty = conn.execute(
            "SELECT COUNT(*) FROM summaries WHERE backend != '' AND (narrative_json IS NULL OR narrative_json='{}')"
        ).fetchone()[0]
    runs: List[Dict[str, Any]] = [_public(r) for r in rows]
    return {
        "counts": counts, "since": since, "runs": runs, "empty_summaries": empty,
        "last_reported_model": dict(reported) if reported else None,
    }
