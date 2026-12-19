"""What the latest log check could read, found and missed.

The session scan skips any file it can't read and carries on, so one bad file
never empties the dashboard. Nothing said so, which made "no new activity" and
"that log could not be read" look the same. The scan now reports each skipped
file here with ``note()``, and the result is served by ``/collection/health``.

Kept in memory only: it describes this run of the app, and a check happens as
soon as a page asks for sessions.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

# Issues belong to the thread running the scan, so the same readers used by a
# session page never add to them.
_scan = threading.local()
_lock = threading.Lock()


def _fresh_state() -> Dict[str, Any]:
    return {"last_attempt_at": None, "last_success_at": None, "duration_ms": None,
            "last_error": None, "sources": [], "seen": None}


_state: Dict[str, Any] = _fresh_state()

MAX_LISTED_ERRORS = 20


def reset() -> None:
    """Forget everything (tests)."""
    with _lock:
        _state.clear()
        _state.update(_fresh_state())


def short_path(path: Any) -> str:
    """The path with the home folder as ``~``."""
    p = Path(str(path))
    try:
        return str(Path("~") / p.relative_to(Path.home()))
    except ValueError:
        return str(p)


def reason(exc: BaseException) -> str:
    """One plain sentence for a read failure."""
    if isinstance(exc, PermissionError):
        return "Windows or the file's permissions blocked reading it."
    if isinstance(exc, sqlite3.OperationalError) and "locked" in str(exc).lower():
        return "The agent's database was busy. It is read again on the next check."
    if isinstance(exc, sqlite3.OperationalError) and "no such" in str(exc).lower():
        return f"The agent's database has a layout this version can't read ({exc})."
    if isinstance(exc, sqlite3.Error):
        return f"The agent's database could not be read: {exc}"
    if isinstance(exc, json.JSONDecodeError):
        return "The file is not complete JSON. The agent may still be writing it."
    if isinstance(exc, OSError):
        return f"The file could not be read: {exc.strerror or type(exc).__name__}"
    return f"The file is in a form this version can't read ({type(exc).__name__})."


def begin() -> None:
    _scan.issues = []


def note(source: str, path: Any, exc: BaseException) -> None:
    """Record a log the running scan had to skip. Does nothing outside a scan."""
    issues: Optional[List[Dict[str, str]]] = getattr(_scan, "issues", None)
    # Agents prune and rename their own logs while we read, so a file that is
    # simply gone is not a failure.
    if issues is None or isinstance(exc, FileNotFoundError):
        return
    issues.append({"source": source, "path": short_path(path), "error": reason(exc)})


def take() -> List[Dict[str, str]]:
    """The issues noted since ``begin()``, ending the recording."""
    issues = getattr(_scan, "issues", None) or []
    _scan.issues = None
    return issues


def _iso(value: Any) -> Optional[str]:
    return value.astimezone(timezone.utc).isoformat() if isinstance(value, datetime) and value.tzinfo else None


def _status(found: int, changed: Optional[int], errors: int) -> str:
    if errors:
        return "partial" if found else "failed"
    if not found:
        return "waiting"
    if changed is None:
        return "checked"
    return "new" if changed else "quiet"


def succeeded(data: List[Dict[str, Any]], detected: Iterable[str], issues: List[Dict[str, str]],
              attempted_at: datetime, duration_ms: float) -> None:
    """Record a finished check."""
    seen = {
        (s.get("agent"), s.get("id")): (str(s.get("timestamp")), (s.get("tokens") or {}).get("total"))
        for s in data
    }
    by_source: Dict[str, List[Dict[str, Any]]] = {a: [] for a in detected}
    for s in data:
        by_source.setdefault(str(s.get("agent")), []).append(s)
    for issue in issues:
        by_source.setdefault(issue["source"], [])

    with _lock:
        before = _state["seen"]
        sources = []
        for source, sessions in sorted(by_source.items()):
            errors = [{"path": i["path"], "error": i["error"]} for i in issues if i["source"] == source]
            new = updated = None
            if before is not None:
                keys = [(s.get("agent"), s.get("id")) for s in sessions]
                new = sum(k not in before for k in keys)
                updated = sum(k in before and before[k] != seen[k] for k in keys)
            # A stub's time is the log file's own, not an event's.
            times = [s["timestamp"] for s in sessions
                     if isinstance(s.get("timestamp"), datetime) and not s.get("stub")]
            changed = None if new is None else new + updated
            sources.append({
                "source": source,
                "status": _status(len(sessions), changed, len(errors)),
                "sessions": len(sessions),
                "new": new,
                "updated": updated,
                "newest_event": _iso(max(times)) if times else None,
                "error_count": len(errors),
                "errors": errors[:MAX_LISTED_ERRORS],
            })
        _state.update(
            last_attempt_at=_iso(attempted_at), last_success_at=_iso(datetime.now(timezone.utc)),
            duration_ms=round(duration_ms), last_error=None, sources=sources, seen=seen)


def failed(exc: BaseException, attempted_at: datetime) -> str:
    """Record a check that stopped part-way. Earlier results stay, now older."""
    message = reason(exc)
    with _lock:
        _state.update(last_attempt_at=_iso(attempted_at), last_error=message)
    return message


def report(building: bool = False) -> Dict[str, Any]:
    with _lock:
        out = {k: v for k, v in _state.items() if k != "seen"}
    sources = out["sources"]
    if out["last_error"]:
        status = "failed"
    elif out["last_success_at"] is None:
        status = "not_checked"
    elif any(s["error_count"] for s in sources):
        status = "partial"
    elif not any(s["sessions"] for s in sources):
        status = "waiting"
    elif any(s["status"] == "new" for s in sources):
        status = "new"
    elif any(s["status"] == "checked" for s in sources):
        status = "checked"
    else:
        status = "quiet"
    return {
        **out,
        "status": status,
        "checking": building,
        "sessions": sum(s["sessions"] for s in sources),
        "error_count": sum(s["error_count"] for s in sources),
    }
