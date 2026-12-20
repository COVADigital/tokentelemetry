"""Which agent sessions are open on this computer right now, read without touching them.

Claude Code keeps ``sessions/<process id>.json`` for every open session and writes its
status there. Codex records nothing like it, so a Codex session only counts as recent.
"""
import json
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

#: A Codex session shows while its log was written to this recently.
RECENT_SECONDS = 600

_STATUS = {"busy": "busy", "shell": "busy", "idle": "idle", "waiting": "waiting"}


def process_start(pid: int) -> Optional[int]:
    """Windows: when a running process started, as Claude Code notes it. None once it ended."""
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32")
    kernel.OpenProcess.restype = wintypes.HANDLE
    handle = wintypes.HANDLE(kernel.OpenProcess(0x1000, False, pid))  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return None
    try:
        code = wintypes.DWORD()
        times = [wintypes.FILETIME() for _ in range(4)]
        if not kernel.GetExitCodeProcess(handle, ctypes.byref(code)) or code.value != 259:  # STILL_ACTIVE
            return None
        if not kernel.GetProcessTimes(handle, *map(ctypes.byref, times)):
            return None
        return times[0].dwHighDateTime << 32 | times[0].dwLowDateTime
    finally:
        kernel.CloseHandle(handle)


def is_open(pid: int, started: Any = None) -> bool:
    """Whether the process still runs. A crash leaves the file behind and Windows soon gives
    the number to another program, so there the start time has to match as well."""
    if os.name == "nt":
        start = process_start(pid)
        return start is not None and (not started or str(start) == str(started))
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except (OSError, OverflowError):
        return False
    return True


def claude_sessions(claude_dir: Path, now: Optional[float] = None) -> Tuple[List[Dict[str, Any]], int]:
    """Open Claude Code sessions, and how many more are open but could not be read."""
    now = time.time() if now is None else now
    found: List[Dict[str, Any]] = []
    unreadable = 0
    for f in (claude_dir / "sessions").glob("*.json"):
        if not f.stem.isdigit() or not int(f.stem):
            continue
        try:
            # It is rewritten in place, so the end of a longer, older version can follow.
            d = json.JSONDecoder().raw_decode(f.read_text(encoding="utf-8"))[0]
            sid, cwd = d["sessionId"], d["cwd"]
        except (OSError, ValueError, KeyError, TypeError):
            unreadable += is_open(int(f.stem))
            continue
        if not is_open(int(f.stem), d.get("procStart")):
            continue
        status = _STATUS.get(d.get("status"), "open")
        if status == "waiting" and d.get("waitingFor") == "permission prompt":
            status = "approval"
        since = d.get("statusUpdatedAt") if status != "open" else None
        found.append({
            "id": sid, "agent": "claude", "cwd": cwd, "name": d.get("name"), "status": status,
            "seconds": max(0, int(now - since / 1000)) if isinstance(since, (int, float)) else None,
            "since": since, "background": d.get("kind", "interactive") != "interactive",
        })
    return found, unreadable
