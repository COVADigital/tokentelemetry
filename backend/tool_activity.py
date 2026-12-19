"""Commands an agent ran, and what the log shows about how they ended.

Reads the events ``/sessions/{id}`` already returns, so it works on the same
record the trace shows. Only what was recorded counts: what the agent wrote
about a command is never used as its result.
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any, Dict, Iterator, List, Optional

# Agents whose logs pair a call with its result by id.
SUPPORTED = ("claude", "codex", "dsh", "grok")

_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
_SHELL_TOOLS = {"bash", "powershell", "shell", "exec_command", "shell_command", "local_shell", "run_terminal_command"}

# A check only counts where a command can start, so `grep pytest` isn't a test run.
_START = (r"(?:^|[;&|(\n{]|\bthen\b|\bdo\b)\s*(?:\w+=\S+\s+|[&.]\s+)*"
          r"(?:(?:npx|bunx|pnpm\s+exec|uv\s+run|poetry\s+run|pipenv\s+run|dotnet\s+tool\s+run)\s+(?:-\S+\s+)*)?"
          r"(?:\S*python(?:\d[\d.]*)?(?:\.exe)?[\"']?\s+(?:-\w\s+)*-m\s+)?(?:[\"']?[^\s;&|\"']*[\\/])?")
_RUN = r"(?:npm|pnpm|yarn|bun)(?:\.cmd)?\s+(?:(?:--\S+|-\w)\s+(?:(?!run\b|test\b)\S+\s+)?)*(?:run\s+|run-script\s+)?"
_CHECKS = [(kind, re.compile(_START + f"(?:{body})(?!\\s+--(?:version|help)\\b)", re.I)) for kind, body in (
    ("test", r"(?:pytest|vitest|jest|rspec|phpunit|ctest|unittest)(?:\.exe)?\b|playwright\s+test\b|node\s+(?:--\S+\s+)*--test\b|"
             r"(?:go|cargo|dotnet|deno|mvn|make)\s+test\b|(?:\./)?gradlew?\s+test\b|" + _RUN + r"(?:test|t|e2e)\b"),
    ("types", r"(?:tsc|mypy|pyright)\b|" + _RUN + r"type-?check\b"),
    ("lint", r"(?:eslint|flake8|pylint|biome|golangci-lint|stylelint)\b|ruff\s+check\b|cargo\s+clippy\b|"
             r"(?:prettier|black)\s+(?:\S+\s+)*--check\b|next\s+lint\b|" + _RUN + r"lint\b"),
    ("build", r"(?:next|vite|cargo|go|dotnet|turbo|docker(?:\s+compose)?)\s+build\b|msbuild\b|mvn\s+package\b|"
              r"(?:\./)?gradlew?\s+(?:build|assemble)\b|" + _RUN + r"build\b"),
)]

# (failed, passed) patterns for the runners that print a total.
_FAILED = re.compile(r"(?:^|[\s=,(])(\d+)\s+(?:tests?\s+|specs?\s+)?(?:failed|failing|failures?|errors?)\b|^\S*\s*fail\s+(\d+)\s*$", re.I | re.M)
_PASSED = re.compile(r"(?:^|[\s=,(])(\d+)\s+(?:tests?\s+|specs?\s+)?(?:passed|passing)\b|^\S*\s*pass\s+(\d+)\s*$", re.I | re.M)
_BROKEN = re.compile(r"error TS\d+:|^FAILED\b|^test result: FAILED|^--- FAIL|^Build failed|^Failed to compile|^npm error\b|^npm ERR!", re.M)
_LOCATION = re.compile(r"(?<![\w/\\.:])((?:[A-Za-z]:)?[\w.@~\-\[\]()/\\]*[\w\])]\.[A-Za-z][A-Za-z0-9]{0,5})(?::(\d+)|\((\d+),\d+\))")

# A script fed to a command is its input, not more commands.
_HEREDOC = re.compile(r"<<-?\s*([\"']?)(\w+)\1([^\n]*)\n.*?(?:\n\s*\2(?=\s|$)|$)|@(['\"])\r?\n.*?\n\4@", re.S)

# Text in quotes is something a command is given, unless a shell is told to run it or it holds `$(...)`.
_QUOTED = re.compile(r"(\s-\w*c(?:ommand)?\s+)?('[^']*'|\"(?:\\[\"\\$`]|[^\"])*\")", re.I)

_COMMAND_MAX = 2000
_TAIL = 20_000


def _text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(str(b.get("text") or "") if isinstance(b, dict) else str(b) for b in value)
    return ""


def _args(value: Any) -> Dict[str, Any]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    return value if isinstance(value, dict) else {}


def _seconds(start: Optional[str], end: Optional[str]) -> Optional[float]:
    try:
        a, b = (datetime.fromisoformat(str(x).replace("Z", "+00:00")) for x in (start, end))
        return round(max(0.0, (b - a).total_seconds()), 1)
    except (TypeError, ValueError):
        return None


def calls(events: List[Dict[str, Any]]) -> Iterator[Dict[str, Any]]:
    """Every recorded tool call with its result, in order. ``ref`` is the id the
    agent itself gave the call, so it stays the same when the log is read again."""
    by_ref: Dict[str, Dict[str, Any]] = {}
    out: List[Dict[str, Any]] = []
    latest: Optional[Dict[str, Any]] = None

    def add(ref: Any, tool: Any, args: Any, at: Any, cwd: Any = None) -> Dict[str, Any]:
        # Claude also saves copies of whole requests, so a call can appear twice.
        if str(ref) in by_ref:
            return by_ref[str(ref)]
        call = {"ref": str(ref), "tool": str(tool or ""), "input": args, "at": at, "ended": None,
                "output": None, "error": False, "meta": None, "items": [], "cwd": cwd, "codex": False}
        by_ref[call["ref"]] = call
        out.append(call)
        return call

    def close(ref: Any, output: Any, error: bool, at: Any, meta: Any = None) -> None:
        call = by_ref.get(str(ref))
        if call and call["output"] is None:
            call.update(output=_text(output), error=error, ended=at, meta=meta)

    for e in events:
        if not isinstance(e, dict):
            continue
        at = e.get("timestamp")
        p = e.get("payload")
        if isinstance(p, dict):  # Codex
            kind = p.get("type")
            if kind in ("function_call", "custom_tool_call", "local_shell_call") and p.get("call_id"):
                latest = add(p["call_id"], p.get("name") or kind, p.get("arguments") or p.get("input") or p.get("action"), at)
                latest["codex"] = True
            elif kind in ("function_call_output", "custom_tool_call_output"):
                close(p.get("call_id"), p.get("output"), False, at)
            elif kind == "item_completed" and latest and isinstance(p.get("item"), dict):
                latest["items"].append({**p["item"], "_at": at})
            continue
        content = (e.get("message") or {}).get("content") if isinstance(e.get("message"), dict) else None
        for b in content if isinstance(content, list) else []:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use" and b.get("id"):
                add(b["id"], b.get("name"), b.get("input"), at, e.get("cwd"))
            elif b.get("type") == "tool_result":
                close(b.get("tool_use_id"), b.get("content"), bool(b.get("is_error")), at, e.get("toolUseResult"))
    yield from out


def _found(command: str) -> List[tuple]:
    command = _QUOTED.sub(lambda m: m[0] if m[1] or "$(" in m[0] else re.sub(r"[;&|({\n]", ",", m[0]), command)
    return sorted((m.start(), kind, m.end()) for kind, rx in _CHECKS if (m := rx.search(command)))


def _without_scripts(command: str) -> str:
    return _HEREDOC.sub(lambda m: m.group(3) or "", command)


def check_kinds(command: str) -> List[str]:
    """Which of test, types, lint and build a command runs, in order. Empty for
    anything else, including a runner started in a way this doesn't recognise."""
    return [kind for _, kind, _ in _found(_without_scripts(command))]


def _title(command: str) -> str:
    """The command from its first check on, without the `cd` and setup before it."""
    plain = _without_scripts(command)
    found = _found(plain)
    if not found:
        return ""
    return plain[found[0][0]:].lstrip("; \t\r\n&|({").split("\n")[0].strip()[:300]


def _hides_exit(command: str) -> bool:
    """True when the recorded exit code can belong to something after the check,
    as in `pytest | tail` or `npm test; echo done`."""
    command = _without_scripts(command)
    found = _found(command)
    if not found:
        return False
    before = command[:found[0][0]]
    rest = re.sub(r"'[^']*'|\"[^\"]*\"", "", command[found[0][2]:]).strip().replace("||", ";")
    pipe = "|" in rest and "pipefail" not in before
    later = re.search(r"[;\n]", rest) and not re.search(r"\bset -\w*e", before)
    return bool(pipe or later)


def result_counts(output: str) -> Optional[Dict[str, int]]:
    """The last pass/fail totals a test runner printed, if any."""
    tail = output[-_TAIL:]

    def last(rx: "re.Pattern[str]") -> Optional[int]:
        hits = rx.findall(tail)
        return int(next(x for x in hits[-1] if x)) if hits else None
    failed, passed = last(_FAILED), last(_PASSED)
    if passed is None and failed is None:
        return None
    return {k: v for k, v in (("failed", failed), ("passed", passed)) if v is not None}


def _judge(kinds: List[str], command: str, code: Optional[int], errored: bool, output: str) -> str:
    """How the log shows it ended. Doubt about a check is "unclear", never a pass."""
    if errored or (code is not None and code != 0):
        return "failed"
    if not kinds:
        return "finished"
    counts = (result_counts(output) if "test" in kinds else None) or {}
    if counts.get("failed") or _BROKEN.search(output[-_TAIL:]):
        return "failed"
    if _hides_exit(command) and not (kinds == ["test"] and counts.get("passed")):
        return "unclear"
    return "passed"


def _locations(output: str, limit: int = 12) -> List[Dict[str, Any]]:
    seen: Dict[tuple, None] = {}
    for path, a, b in _LOCATION.findall(output[-_TAIL:]):
        if "://" not in path and not re.search(r"node_modules|site-packages", path) and not re.fullmatch(r"[\d.]+", path):
            seen.setdefault((path, int(a or b)))
        if len(seen) >= limit:
            break
    return [{"path": p, "line": n} for p, n in seen]


def _record(ref: str, at: Any, command: str, cwd: Any, state: Optional[str], code: Optional[int],
            errored: bool, output: str, seconds: Optional[float], keep_text: bool = False) -> Dict[str, Any]:
    output = _ANSI.sub("", output or "")
    kinds = check_kinds(command)
    state = state or _judge(kinds, command, code, errored, output)
    done = state in ("passed", "failed", "unclear")
    return {
        "ref": ref, "at": at, "checks": kinds, "cwd": cwd, "state": state,
        # The trace already holds the text of everything else.
        "command": command[:_COMMAND_MAX] if kinds or keep_text else "",
        "title": _title(command),
        "exit_code": code, "seconds": None if state in ("background", "no_result") else seconds,
        "counts": result_counts(output) if "test" in kinds and done else None,
        "locations": _locations(output) if kinds and state in ("failed", "unclear") else [],
    }


def _codex_commands(call: Dict[str, Any], keep_text: bool) -> Iterator[Dict[str, Any]]:
    """Newer Codex logs record each command it ran, with its own exit code."""
    for it in call["items"]:
        if it.get("type") != "CommandExecution":
            continue
        cmd = it.get("command")
        if isinstance(cmd, list):
            # [shell, flag, script]: only the script says what ran.
            cmd = cmd[-1] if len(cmd) >= 3 else " ".join(map(str, cmd))
        code = it.get("exit_code") if isinstance(it.get("exit_code"), int) else None
        d = it.get("duration") if isinstance(it.get("duration"), dict) else {}
        secs = round(d.get("secs", 0) + d.get("nanos", 0) / 1e9, 1) if d else None
        state = "no_result" if code is None and it.get("status") not in ("completed", "failed") else None
        cwd = re.sub(r"^file:///(?=[A-Za-z]:)|^file://", "", str(it.get("cwd") or "")) or None
        yield _record(call["ref"], it["_at"], str(cmd or ""), cwd, state, code,
                      it.get("status") == "failed", str(it.get("aggregated_output") or ""), secs, keep_text)


def commands(events: List[Dict[str, Any]], keep_text: bool = False) -> List[Dict[str, Any]]:
    """``keep_text`` keeps the text of every command, not only of the checks."""
    out: List[Dict[str, Any]] = []
    for call in calls(events):
        ran = list(_codex_commands(call, keep_text))
        if ran:
            out.extend(ran)
            continue
        if call["tool"].lower() not in _SHELL_TOOLS:
            continue
        args = _args(call["input"])
        cmd = args.get("command") or args.get("cmd") or ""
        if isinstance(cmd, list):
            cmd = cmd[-1] if len(cmd) >= 3 and cmd[1] in ("-c", "-lc", "-Command") else " ".join(map(str, cmd))
        text = call["output"]
        meta = call["meta"] if isinstance(call["meta"], dict) else {}
        state = code = None
        if text is None:
            state = "no_result"
        else:
            # Only the agent's own header counts. A program can print the same words.
            m = (re.match(r"Exit code:? (-?\d+)", text) if call["error"] or not call["codex"] else None) or (
                re.search(r"Process exited with code (-?\d+)|^Exit code: (-?\d+)|\"exit_code\":\s*(-?\d+)", text[:300], re.M)
                if call["codex"] else None)
            if m:
                code = int(next(x for x in m.groups() if x is not None))
            if meta.get("interrupted") or text.startswith("[Tool call interrupted"):
                state = "stopped"
            elif args.get("run_in_background") or meta.get("backgroundTaskId") or re.match(r"Command (running in|was moved to) ", text):
                state = "background"
            elif call["error"] and code is None:
                # Refused, blocked or cancelled before the shell returned a code.
                state = "not_run"
            elif "Process running with session ID" in text[:400]:
                state = "background"
        out.append(_record(call["ref"], call["at"], str(cmd), args.get("workdir") or args.get("cwd") or call["cwd"], state, code,
                           call["error"], text or "", _seconds(call["at"], call["ended"]), keep_text))
    return out
