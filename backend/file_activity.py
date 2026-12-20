"""What agents' logs say about one file: changes, reads, commands that name it
and checks that ran after it changed.

Only the logs are read, never the file. A link is exact when the log names this
very file, and marked uncertain when it only fits by name or by time. Changes
made by a shell command, an editor or a person are not in the logs as changes.
"""
from __future__ import annotations

import posixpath
import re
from typing import Any, Dict, Iterable, List, Optional

import tool_activity

_CHANGES = {"edit", "multiedit", "write", "notebookedit", "str_replace", "create_file", "write_file", "replace", "search_replace"}
_READS = {"read", "read_file"}
_KEYS = ("file_path", "notebook_path", "path", "filename", "file", "target_file")
_PATCHED = re.compile(r"\*\*\* (?:Add|Update|Delete) File: ([^\r\n]+)")
# Inside a script or JSON, line ends and backslashes are written out, so the "\\n" in "C:\\\\new" is not a line end.
_QUOTED = re.compile(r"\*\*\* (?:Add|Update|Delete) File: ((?:\\[^nr\r\n]|[^\\\r\n])+)")
_WORD = re.compile(r"[^\s\"'`<>|;,()=*?]+")

MAX_ROWS = 400


def normal(path: str, cwd: Optional[str] = None) -> str:
    """One spelling for one file: forward slashes, no ``..``, and Windows drives
    the same whether written as ``C:\\``, ``/c/`` or ``/mnt/c/``."""
    path = re.sub(r"^file:///(?=[A-Za-z]:)|^file://", "", path.strip())
    if re.match(r"[A-Za-z]:[\\/]", path) or re.match(r"[A-Za-z]:[\\/]", cwd or "") or path.startswith("\\\\"):
        path = path.replace("\\", "/")
        path = re.sub(r"^/(?:mnt/)?([A-Za-z])/", lambda m: f"{m.group(1).upper()}:/", path)
    if cwd and not re.match(r"[A-Za-z]:/|/|~", path):
        path = posixpath.join(normal(cwd), path)
    return posixpath.normpath(path) if path else ""


def _patched(text: str) -> List[str]:
    quoted = re.search(r"\*\*\* Begin Patch\\[nr]", text)
    found = (_QUOTED if quoted else _PATCHED).findall(text)
    return [re.sub(r"\\\\", r"\\", path).strip() if quoted or re.match(r"[A-Za-z]:\\\\", path) else path.strip() for path in found]


def _same(path: str) -> str:
    return path.casefold() if re.match(r"[A-Za-z]:/", path) else path


def inside(project: str, path: str) -> Optional[str]:
    """The full path of a file in the project, or None when it points anywhere else."""
    root, full = normal(project), normal(path, project)
    return full if _same(full).startswith(_same(root).rstrip("/") + "/") else None


def collect(events: List[Dict[str, Any]], subagent: Optional[str] = None) -> Dict[str, List[Dict[str, Any]]]:
    """Every file a tool call names, and every command, from one log."""
    touched: List[Dict[str, Any]] = []
    cwd = next((c for e in events if isinstance(e, dict) for p in [e.get("payload")] if isinstance(p, dict)
                for c in [p.get("cwd")] if isinstance(c, str)), None)  # Codex names it once, at the start

    def add(call: Dict[str, Any], path: Any, action: str, state: str, at: Any = None) -> None:
        if isinstance(path, str) and path and len(path) < 1000:
            touched.append({"ref": call["ref"], "subagent": subagent, "at": at or call["at"], "tool": call["tool"],
                            "path": normal(path, call["cwd"] or cwd), "action": action, "state": state})

    for call in tool_activity.calls(events):
        patched = [i for i in call["items"] if i.get("type") == "FileChange" and isinstance(i.get("changes"), dict)]
        for item in patched:
            state = {"completed": "done", "failed": "failed"}.get(str(item.get("status")), "no_result")
            for path in item["changes"]:
                add(call, path, "changed", state, item.get("_at"))
        ran = [i for i in call["items"] if i.get("type") == "CommandExecution"]
        for item in ran:
            for part in item.get("parsed_cmd") or []:
                if isinstance(part, dict) and part.get("type") == "read":
                    add(call, part.get("path"), "read", "done" if item.get("exit_code") == 0 else "failed", item.get("_at"))
        if call["codex"]:
            if not patched and not ran and "*** Begin Patch" in str(call["input"]):
                # Older logs: the patch is there, but not whether it was applied.
                for path in dict.fromkeys(_patched(str(call["input"]))):
                    add(call, path, "changed", "no_result")
            continue
        tool, args = call["tool"].lower(), tool_activity._args(call["input"])
        action = "changed" if tool in _CHANGES else "read" if tool in _READS else None
        if action:
            state = "failed" if call["error"] else "no_result" if call["output"] is None else "done"
            add(call, next((args[k] for k in _KEYS if args.get(k)), None), action, state)
    commands = [{**c, "subagent": subagent, "cwd": c["cwd"] or cwd} for c in tool_activity.commands(events, keep_text=True)]
    return {"touched": touched, "commands": commands}


def _named(text: str, target: str, cwd: Optional[str]) -> Optional[str]:
    """``named`` when a path in the text is this file, ``same_name`` when it only could be."""
    name, windows = posixpath.basename(target).lower(), bool(re.match(r"[A-Za-z]:/", target))
    if name not in text.lower():
        return None
    found = None
    for word in _WORD.findall(text):
        word = re.sub(r":\d+(?::\d+)?$|[:.]+$", "", word.replace("\\", "/") if windows else word)
        if posixpath.basename(word).lower() != name:
            continue
        if _same(normal(word, cwd)) == _same(target):
            return "named"
        # The command may have changed folder first, so a matching end is only a maybe.
        end = "/" + re.sub(r"^(?:\.\.?/)+", "", word)
        if _same(target).endswith(end.casefold() if windows else end):
            found = "same_name"
    return found


def _line_naming(command: str, target: str) -> str:
    lines = command.strip().split("\n")
    name = posixpath.basename(target).lower()
    return next((x for x in lines if name in x.lower()), lines[0]).strip()[:300]


def for_file(log: Dict[str, List[Dict[str, Any]]], target: str) -> List[Dict[str, Any]]:
    """Rows about one file in one session, oldest first."""
    rows = [{**{k: t[k] for k in ("ref", "subagent", "at", "tool", "action", "state")}, "link": "recorded"}
            for t in log["touched"] if _same(t["path"]) == _same(target)]
    changed_at = sorted(str(r["at"]) for r in rows if r["action"] == "changed" and r["state"] != "failed" and r["at"])
    after: Dict[str, int] = {}
    for c in sorted(log["commands"], key=lambda c: str(c["at"] or "")):
        link = _named(c["command"], target, c["cwd"])
        line = None
        for place in c["locations"]:
            if _same(normal(place["path"], c["cwd"])) == _same(target):
                link, line = "reported", place["line"]
                break
        if not link and c["checks"] and c["at"]:
            # The first check of its kind after each change; by time alone, so uncertain.
            changes = sum(at <= str(c["at"]) for at in changed_at)
            new = [k for k in c["checks"] if changes > after.get(k, 0)]
            if new:
                link = "after_change"
            if c["state"] not in ("not_run", "stopped", "no_result"):
                for k in c["checks"]:
                    after[k] = changes
        if link:
            rows.append({"ref": c["ref"], "subagent": c["subagent"], "at": c["at"], "tool": None, "action": "check" if c["checks"] else "command",
                         "state": c["state"], "link": link, "line": line, "checks": c["checks"], "counts": c["counts"],
                         "text": c["title"] or _line_naming(c["command"], target)})
    return sorted(rows, key=lambda r: str(r["at"] or ""))


def files(logs: Iterable[tuple], project: Optional[str] = None) -> List[Dict[str, Any]]:
    """Files that tool calls changed or read, last touched first: those in the
    project, or every one without it.
    ``logs`` is (session id, collected log). A change without a recorded result
    is counted as unconfirmed."""
    out: Dict[str, Dict[str, Any]] = {}
    for session_id, log in logs:
        for t in log["touched"]:
            if t["state"] == "failed" or (project and not inside(project, t["path"])):
                continue
            f = out.setdefault(_same(t["path"]), {"path": t["path"], "changed": 0, "unconfirmed": 0, "read": 0, "last_at": None, "last_changed_at": None, "ids": set()})
            f["unconfirmed" if t["state"] != "done" and t["action"] == "changed" else t["action"]] += 1
            f["ids"].add(session_id)
            f["last_at"] = max(filter(None, (f["last_at"], t["at"])), default=None, key=str)
            if t["action"] == "changed":
                f["last_changed_at"] = max(filter(None, (f["last_changed_at"], t["at"])), default=None, key=str)
    rows = sorted(out.values(), key=lambda f: str(f["last_changed_at"] or ""), reverse=True)
    return [{**{k: v for k, v in f.items() if k != "ids"}, "sessions": len(f["ids"])} for f in rows]


def home(path: str, *projects: Iterable[str]) -> Optional[str]:
    """The project a file is in: the closest folder from the first list that has one."""
    for some in projects:
        found = [p for p in some if p and inside(p, path)]
        if found:
            return max(found, key=len)
    return None
