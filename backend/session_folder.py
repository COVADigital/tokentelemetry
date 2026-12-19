"""Which folder and Git branch a session's log recorded, and what is there now.

The recorded values and today's state are kept apart. A missing folder is
reported as missing; the main repository is never put in its place. Git itself
is not run: the branch comes from the folder's own ``HEAD`` file.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_WORKTREE_PATH = re.compile(r"^(.+?)[/\\]\.(?:claude|grok)[/\\]worktrees[/\\][^/\\]+")
_MAX_FOLDERS = 20


def recorded(events: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Folders and branches in the order the log first names them."""
    folders: List[str] = []
    branches: List[str] = []
    commit = None
    per_event = False
    for e in events:
        if not isinstance(e, dict):
            continue
        p = e.get("payload") if isinstance(e.get("payload"), dict) else None
        if p is None:  # Claude puts both on every record
            cwd, branch = e.get("cwd"), e.get("gitBranch")
            per_event = per_event or bool(branch)
        elif e.get("type") == "session_meta":  # Codex notes Git once, at the start
            git = p.get("git") if isinstance(p.get("git"), dict) else {}
            cwd, branch = p.get("cwd"), git.get("branch")
            commit = commit or git.get("commit_hash")
        elif e.get("type") == "turn_context":
            cwd, branch = p.get("cwd"), None
        else:
            continue
        if isinstance(cwd, str) and cwd and cwd not in folders:
            folders.append(cwd)
        if isinstance(branch, str) and branch and branch not in branches:
            branches.append(branch)
    return {"folders": folders, "branches": branches, "commit": commit, "at_start_only": not per_event}


def _git(folder: Path) -> Tuple[Optional[Path], Optional[str]]:
    """(git dir, main repo when ``folder`` is in a linked worktree)."""
    for d in (folder, *folder.parents):
        git = d / ".git"
        if git.is_dir():
            return git, None
        if git.is_file():
            m = re.match(r"gitdir:\s*(.+)", git.read_text("utf-8", errors="replace").strip())
            if not m:
                return None, None
            target = Path(m.group(1))
            target = target if target.is_absolute() else d / target
            linked = target.parent.name == "worktrees" and target.parent.parent.name == ".git"
            return target, str(target.parent.parent.parent) if linked else None
    return None, None


def look(path: str) -> Dict[str, Any]:
    """The folder as it is now. ``status`` is unknown when it can't be checked
    from this computer, which is different from missing."""
    out: Dict[str, Any] = {"path": path, "status": "unknown", "branch_now": None, "worktree_of": None, "by_path": False}
    if os.name == "nt" and not re.match(r"[A-Za-z]:[/\\]", path):
        return out  # a WSL or network path: looking could start a machine or hang
    p = Path(path)
    try:
        if not p.is_dir():
            if os.name == "nt" and not Path(p.anchor).exists():
                return out  # the drive isn't connected
            m = _WORKTREE_PATH.match(path)
            return {**out, "status": "missing", "worktree_of": m.group(1) if m else None, "by_path": bool(m)}
        out["status"] = "exists"
        git, out["worktree_of"] = _git(p)
        if git:
            head = (git / "HEAD").read_text("utf-8", errors="replace").strip()
            out["branch_now"] = head.removeprefix("ref: refs/heads/") if head.startswith("ref: ") else "HEAD"
    except OSError:
        pass
    return out


def describe(events: List[Dict[str, Any]], project: Optional[str] = None) -> Dict[str, Any]:
    """``project`` stands in when the agent's log names no folder itself."""
    r = recorded(events)
    folders = r.pop("folders") or ([project] if project and project != "Unknown" else [])
    return {**r, "folders": [look(f) for f in folders[:_MAX_FOLDERS]], "more_folders": max(0, len(folders) - _MAX_FOLDERS)}
