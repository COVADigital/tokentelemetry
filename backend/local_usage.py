"""Local model use recorded by the model server itself (LM Studio, Ollama).

Agent logs miss a lot of local use: apps TokenTelemetry has no reader for,
scripts that keep no transcript, and chats in the server's own window. The
server's log has all of it. Those logs can also hold whole prompts, so only
numbers, times, the model, the app's name and the end of a session id leave
the parsers. No text from a request is stored or returned.

Each finished request becomes one row in local_usage.db, so the history stays
after the server deletes old logs. What a log does not say stays None and is
shown as not recorded, never as zero.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from contextlib import closing
from datetime import datetime, timedelta
from itertools import chain
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Tuple

from tt_paths import data_dir

_log = logging.getLogger("tokentelemetry.local_usage")

# Change when a parser starts reading something differently: files are read again.
PARSER = 3
RECHECK_SEC = 60.0

# Who sent a request, from where the app itself writes it: how its instructions
# start, or the name of a tool only it offers. Words inside a conversation never
# count, since a prompt or a web page can mention any of these apps.
_APPS = (
    ("TokenTelemetry summaries", ("You are summarizing one coding-agent", "You are answering a question about one coding-",
                                  "You are answering questions about one coding-")),
    ("Claude Code", ("You are Claude Code",)),
    ("Codex", ("You are Codex",)),
    ("OpenCode", ("You are opencode", "You are OpenCode")),
    ("Cline", ("You are Cline",)),
    ("OpenClaw", ("<!-- openclaw:",)),
    ("AnythingLLM", ("Given the following conversation, relevant context",)),
    # Forks of one another that send the same tools, so the name can't be narrowed further.
    ("Roo Code or a fork of it", ("You are Roo",)),
)
_SAYS = re.compile(r'\s*"(?:content|text|system|instructions)": "(.{1,60})')
_TOOLS = (
    ("Roo Code or a fork of it", ('"name": "update_todo_list"', '"name": "access_mcp_resource"')),
    ("AnythingLLM", ('"name": "rag-memory"',)),
)
# Claude Code puts its session id at the end of this field, which LM Studio shortens in the middle.
_CLAUDE_ID = re.compile(r'\s*"user_id": "(?:.*?([0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\W+cc_entrypoint|user_.*?([0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})")')
_GENERATES = re.compile(r"^/(?:api/(?:v\d/)?|v1/)(?:chat/completions|completions|messages|responses|chat|generate)$")

# llama.cpp's own lines, printed by both servers.
_SLOT = re.compile(r"id +(\d+) \| task (\d+) \|")
_TIMING = re.compile(r"(prompt )?eval time = +([\d.]+) ms / +(\d+) (?:tokens|runs)")
_RELEASE = re.compile(r"release: id +(\d+) \| task (\d+) \| stop processing: n_tokens = (\d+)")

_LMS_STAMP = re.compile(r"\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\]")
_LMS_POST = re.compile(r"Received request: ?POST to (\S+)")
_LMS_ASKED = re.compile(r'  "model": "([^"]+)"')
_LMS_MODEL = re.compile(r"\]\[INFO\]\[([^\]=]+)\] (Running|Streaming|Finished|Generated|Prompt processing)")

_OLL_STAMP = re.compile(r"\btime=(\S+)")
_OLL_CALL = re.compile(r"\[GIN\] (\d{4}/\d\d/\d\d) - (\d\d:\d\d:\d\d) \| +(\d+) \|.*?\| +POST +\"([^\"?]+)")
_OLL_START = re.compile(r'msg="(using llama-server for model|starting runner|starting mlx runner subprocess)"')
_OLL_SIZE = re.compile(r'msg="starting llama-server" .* -c (\d+) -np (\d+)')
_OLL_PROMPT = re.compile(r"id +(\d+) \| task (\d+) \| new prompt, n_ctx_slot = (\d+)")
_OLL_MODEL = re.compile(r"(?:model=|--model )\"?([^\s\"]+)")


def _record(ended: Optional[float], model: Optional[str], app: Optional[str] = None,
            session: Optional[str] = None, run: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    rec: Dict[str, Any] = {"ended": ended, "model": model, "app": app, "session": session,
                           "seconds": None, "input": None, "cached": None, "output": None}
    if run and run.get("output") is not None:
        fresh = run.get("prompt", 0)
        # The engine times only the prompt tokens it had to process; the rest came
        # from its cache. The context holds both plus the reply, less its last token.
        whole = max(run["context"] - run["output"] + 1, fresh) if "context" in run else fresh
        rec.update(seconds=(run.get("prompt_ms", 0.0) + run["output_ms"]) / 1000,
                   input=whole, cached=whole - fresh, output=run["output"])
    return rec


class _Slots:
    """The generations in progress in llama.cpp's own lines."""

    def __init__(self) -> None:
        self.running: Dict[Tuple[str, str], Dict[str, Any]] = {}
        self.current: Tuple[str, str] = ("", "")

    def feed(self, line: str) -> Optional[Dict[str, Any]]:
        """Read one line; the generation, when this line ends it."""
        if "print_timing" in line and (slot := _SLOT.search(line)):
            self.current = slot.group(1, 2)
        if "eval time =" in line and (timing := _TIMING.search(line)):
            run = self.running.setdefault(self.current, {})
            kind = "prompt" if timing.group(1) else "output"
            run[kind], run[kind + "_ms"] = int(timing.group(3)), float(timing.group(2))
        elif "release: id" in line and (release := _RELEASE.search(line)):
            run = self.running.pop(release.group(1, 2), {})
            run["context"] = int(release.group(3))
            return run
        return None


def _copy_of(model: Optional[str]) -> Optional[str]:
    """LM Studio names a second loaded copy of a model "name:2"."""
    return re.sub(r":\d+$", "", model) if model else None


def parse_lmstudio(lines: Iterable[str], continued: bool = False, before: Iterable[str] = ()) -> Iterator[Dict[str, Any]]:
    """One record per generation in an LM Studio server log, local times without a zone.

    ``continued``: the file goes on from an earlier one, so the first generations
    may belong to requests printed there. ``before``: the end of that file, read
    only for those requests; what finished in it is that file's own.
    """
    records = _lmstudio_records(chain(before, [None], lines), continued)
    for _ in iter(lambda: next(records), None):
        pass
    yield from records


def _lmstudio_records(lines: Iterable[Optional[str]], continued: bool) -> Iterator[Optional[Dict[str, Any]]]:
    now: Optional[float] = None
    model: Optional[str] = None
    slots = _Slots()
    waiting: List[Dict[str, Any]] = []        # requests the engine has not started yet
    body: Optional[Dict[str, Any]] = None     # the request being printed
    held: Optional[Dict[str, Any]] = None     # finished; the next line may name its model
    timed = False                             # this engine logs its timings
    whole_prompt = 0

    def sender() -> Dict[str, Any]:
        nonlocal waiting
        # A request refused before it reached the engine never starts.
        late = [w for w in waiting if now - w["at"] >= 600]
        waiting = [w for w in waiting if now - w["at"] < 600]
        if not waiting:
            # No request came in over the server, so it started in LM Studio or its own tools.
            return {"app": None if late or continued else "LM Studio itself", "session": None, "model": None}
        who = dict(waiting[0])
        for key in ("app", "session", "model"):
            if len({w[key] for w in waiting}) > 1:
                who[key] = None   # several at once: which one this is can't be told
        waiting.pop(0)
        return who

    for line in lines:
        if line is None:   # the file itself starts here
            held = None
            yield None
            continue
        if stamp := _LMS_STAMP.match(line):
            now, body = datetime.strptime(stamp.group(1), "%Y-%m-%d %H:%M:%S").timestamp(), None
        elif body is not None:
            if '"user_id": ' in line and (found := _CLAUDE_ID.match(line)):
                body["app"], body["session"] = "Claude Code", found.group(1) or found.group(2)
            elif body["app"] is None:
                if says := _SAYS.match(line):
                    body["app"] = next((name for name, starts in _APPS if says.group(1).startswith(starts)), None)
                else:
                    body["app"] = next((name for name, tools in _TOOLS if line.lstrip().startswith(tools)), None)
            if body["model"] is None and (asked := _LMS_ASKED.match(line)):
                body["model"] = asked.group(1)
            continue
        if now is None:
            continue

        done = None
        if post := ("POST to" in line and _LMS_POST.search(line)):
            path = post.group(1).split("?")[0].rstrip("/")
            if _GENERATES.match(path):
                continued = False
                body = {"app": None, "session": None, "model": None, "at": now}
                waiting.append(body)
        elif "processing task" in line and (slot := _SLOT.search(line)):
            timed = True
            slots.running[slot.group(1, 2)] = {"who": sender()}
        elif "Total prompt tokens: " in line:
            whole_prompt = int(re.search(r"Total prompt tokens: (\d+)", line).group(1))
        elif "common_perf_print:" in line:   # LM Studio of 2025: one at a time, no slots
            timed, slots.current = True, ("perf", "")
            slots.feed(line)
            if "total time =" in line and (done := slots.running.pop(slots.current, None)):
                done.update(who=sender(), context=whole_prompt + done.get("output", 1) - 1)
        elif run := slots.feed(line):
            done = run
        elif named := ("][INFO][" in line and _LMS_MODEL.search(line)):
            model, ending = named.group(1), named.group(2) in ("Finished", "Generated")
            if ending and held:
                yield {**held, "model": _copy_of(model)}
                held = None
            elif ending and not timed and waiting:
                # An engine that logs no timings (MLX): the use is known, its size isn't.
                who = sender()
                yield _record(now, _copy_of(model), who["app"], who["session"])

        if done:
            if held:
                yield held
                held = None
            who = done.get("who") or {"app": None, "session": None, "model": None}
            held = _record(now, _copy_of(who["model"] or model), who["app"], who["session"], done)
    if held:
        yield held


def parse_ollama(lines: Iterable[str], names: Dict[str, str]) -> Iterator[Dict[str, Any]]:
    """One record per generation in an Ollama server log.

    Ollama 0.30 and later print each reply's tokens and time. Earlier versions,
    and MLX models, print only that a request was answered. No version says which
    app asked, and none names the model of a request. Each model runs with its own
    context size, which a request does print, so a model is given when only one
    fits, or while it is the only one the log shows starting.
    """
    slots = _Slots()
    finished: List[Dict[str, Any]] = []   # generations whose time is not known yet
    started: set = set()
    sizes: Dict[int, set] = {}            # context size -> the models started with it
    now: Optional[float] = None
    timed = False

    def model(run: Optional[Dict[str, Any]] = None) -> Optional[str]:
        fits = sizes.get(run.get("size")) if run else None
        fits = fits or started
        return next(iter(fits)) if len(fits) == 1 else None

    for line in lines:
        call = "[GIN]" in line and _OLL_CALL.search(line)
        if call:
            now = datetime.strptime(" ".join(call.group(1, 2)), "%Y/%m/%d %H:%M:%S").timestamp()
        elif stamp := _OLL_STAMP.search(line):
            try:
                now = datetime.fromisoformat(re.sub(r"\.\d+", "", stamp.group(1)).replace("Z", "+00:00")).timestamp()
            except ValueError:
                pass
        blob = "sha256-" in line and re.search(r"sha256-([0-9a-f]+)", line)
        if start := _OLL_START.search(line):
            if path := _OLL_MODEL.search(line):
                timed = "llama-server" in start.group(1)
                started.add(names.get(blob.group(1)) if blob else path.group(1))
        elif blob and "--embedding" not in line and (size := _OLL_SIZE.search(line)):
            sizes.setdefault(int(size.group(1)) // int(size.group(2)), set()).add(names.get(blob.group(1)))
        elif "new prompt, n_ctx_slot" in line and (prompt := _OLL_PROMPT.search(line)):
            # Two models can use the same numbers at once; then neither can be told.
            twin = prompt.group(1, 2) in slots.running
            slots.running[prompt.group(1, 2)] = {"size": None if twin else int(prompt.group(3))}
        elif run := slots.feed(line):
            if run.get("output") is not None:   # none for embeddings and cancelled requests
                finished.append(_record(None, model(run), run=run))
        elif call and call.group(3) == "200" and _GENERATES.match(call.group(4)):
            if finished:
                for rec in finished:
                    yield {**rec, "ended": now}
                finished = []
            elif started and not timed:
                # shortcut: a request that only loaded a model looks the same and is counted; Ollama logs no difference.
                yield _record(now, model())
    for rec in finished:
        if now is not None:
            yield {**rec, "ended": now}


# ---------------------------------------------------------------------------
# Where the logs are
# ---------------------------------------------------------------------------
def _lmstudio_logs() -> List[Path]:
    pointer = Path.home() / ".lmstudio-home-pointer"   # LM Studio's own record of a moved folder
    try:
        home = Path(pointer.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        home = Path.home() / ".lmstudio"
    return sorted((home / "server-logs").glob("*/*.log"))


def _read_lmstudio(log: Iterable[str], path: Path) -> Iterator[Dict[str, Any]]:
    """LM Studio starts a second and third file for a busy day: 2026-12-20.1.log, then .2.log."""
    day, part = path.name.split(".")[:2]
    if part == "1":
        return parse_lmstudio(log)
    try:
        with open(path.with_name(f"{day}.{int(part) - 1}.log"), "rb") as earlier:
            earlier.seek(max(0, earlier.seek(0, os.SEEK_END) - 1_000_000))
            before = earlier.read().decode("utf-8", "replace").splitlines()
    except (OSError, ValueError):   # deleted, or not named this way
        before = []
    return parse_lmstudio(log, True, before)


def _ollama_logs() -> List[Path]:
    folders = [Path.home() / ".ollama" / "logs"]
    if os.environ.get("LOCALAPPDATA"):
        folders.append(Path(os.environ["LOCALAPPDATA"]) / "Ollama")
    logs = [p for folder in folders for p in sorted(folder.glob("server*.log"))]
    return logs + [p for p in (Path("/opt/homebrew/var/log/ollama.log"), Path("/usr/local/var/log/ollama.log")) if p.exists()]


def _ollama_names() -> Dict[str, str]:
    """The model name behind each model file, from Ollama's own list of installed models."""
    names: Dict[str, str] = {}
    roots = [Path(p) for p in (os.environ.get("OLLAMA_MODELS"), "/usr/share/ollama/.ollama/models") if p]
    for root in [*roots, Path.home() / ".ollama" / "models"]:
        for manifest in root.glob("manifests*/*/*/*/*"):
            try:
                layers = json.loads(manifest.read_text(encoding="utf-8")).get("layers") or []
                blob = next(l["digest"] for l in layers if l.get("mediaType") == "application/vnd.ollama.image.model")
            except (OSError, ValueError, KeyError, StopIteration, AttributeError):
                continue
            space, name, tag = manifest.parts[-3:]
            names[blob.split(":")[-1]] = f"{'' if space == 'library' else space + '/'}{name}:{tag}"
    return names


# ---------------------------------------------------------------------------
# The saved history
# ---------------------------------------------------------------------------
_COLUMNS = ("ended", "seconds", "model", "app", "session", "input", "cached", "output")
_state_lock = threading.Lock()
_scan_lock = threading.Lock()
_state: Dict[str, Any] = {"at": None, "reading": False, "problems": {}, "found": set()}


def _connect() -> sqlite3.Connection:
    path = data_dir() / "local_usage.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """CREATE TABLE IF NOT EXISTS files (file TEXT PRIMARY KEY, size INTEGER NOT NULL, parser INTEGER NOT NULL);
           CREATE TABLE IF NOT EXISTS requests (
               file TEXT NOT NULL, server TEXT NOT NULL, ended REAL NOT NULL, seconds REAL,
               model TEXT, app TEXT, session TEXT, input INTEGER, cached INTEGER, output INTEGER);
           CREATE INDEX IF NOT EXISTS requests_file ON requests (file);""")
    return conn


def _save(conn: sqlite3.Connection, file: str, server: str, size: int, records: List[Dict[str, Any]],
          since: float = 0.0) -> None:
    with conn:
        conn.execute("DELETE FROM requests WHERE file = ? AND ended >= ?", (file, since))
        conn.executemany(
            f"INSERT INTO requests (file, server, {', '.join(_COLUMNS)}) VALUES (?, ?{', ?' * len(_COLUMNS)})",
            [(file, server, *(r[c] for c in _COLUMNS)) for r in records if r["ended"] >= since])
        conn.execute("INSERT OR REPLACE INTO files VALUES (?, ?, ?)", (file, size, PARSER))


def _read_file(conn: sqlite3.Connection, server: str, path: Path, parse) -> None:
    size = path.stat().st_size
    if not size:
        return
    with open(path, encoding="utf-8", errors="replace") as log:
        first = log.readline()
        # Ollama renames its logs at every start, so its files are known by their first
        # line. LM Studio names its files by date, and two can start with the same second.
        name = path.name if server == "lmstudio" else ""
        key = f"{server}:{name}:{hashlib.sha256(first.encode()).hexdigest()[:16]}"
        known = conn.execute("SELECT size, parser FROM files WHERE file = ?", (key,)).fetchone()
        if known and tuple(known) == (size, PARSER):
            return
        log.seek(0)
        _save(conn, key, server, size, list(parse(log, path)))


def _read_journal(conn: sqlite3.Connection, names: Dict[str, str]) -> bool:
    """Ollama as a Linux service writes to the system journal, not to a file."""
    if not sys.platform.startswith("linux") or not shutil.which("journalctl"):
        return False
    last = conn.execute("SELECT MAX(ended) FROM requests WHERE file = 'ollama:journal'").fetchone()[0]
    # Read from a day earlier, so the lines that name the running model are included.
    window = ["--since", f"@{int(last) - 86400}"] if last else []
    out = subprocess.run(["journalctl", "-u", "ollama", "-o", "cat", "--no-pager", *window],
                         capture_output=True, text=True, errors="replace", timeout=120)
    if "[GIN]" not in out.stdout:
        return False
    _save(conn, "ollama:journal", "ollama", len(out.stdout), list(parse_ollama(out.stdout.splitlines(), names)), last or 0.0)
    return True


def scan() -> None:
    """Read every server log that is new or has grown."""
    if not _scan_lock.acquire(blocking=False):
        return
    problems: Dict[str, str] = {}
    found = set()
    try:
        with closing(_connect()) as conn:
            names = _ollama_names()
            for server, paths, parse in (
                    ("lmstudio", _lmstudio_logs(), _read_lmstudio),
                    ("ollama", _ollama_logs(), lambda log, path: parse_ollama(log, names))):
                for path in paths:
                    found.add(server)
                    try:
                        _read_file(conn, server, path, parse)
                    except (OSError, ValueError) as e:
                        problems[server] = f"{path.name} could not be read ({type(e).__name__})."
            try:
                if _read_journal(conn, names):
                    found.add("ollama")
            except (OSError, subprocess.SubprocessError) as e:
                problems["ollama"] = f"The system journal could not be read ({type(e).__name__})."
    except Exception as e:
        _log.exception("could not read the model servers' logs")
        problems["all"] = f"The saved history could not be updated ({type(e).__name__})."
    finally:
        with _state_lock:
            _state.update(at=time.monotonic(), reading=False, problems=problems, found=found)
        _scan_lock.release()


def refresh() -> None:
    """Start reading in the background when the last check is old. The first read of a
    long history takes a while, so no page waits for it."""
    with _state_lock:
        if _state["reading"] or (_state["at"] is not None and time.monotonic() - _state["at"] < RECHECK_SEC):
            return
        _state["reading"] = True
    threading.Thread(target=scan, name="local-usage", daemon=True).start()


def _rows() -> List[sqlite3.Row]:
    if not (data_dir() / "local_usage.db").exists():
        return []
    with closing(_connect()) as conn:
        return conn.execute(f"SELECT server, {', '.join(_COLUMNS)} FROM requests ORDER BY ended").fetchall()


# ---------------------------------------------------------------------------
# Agent sessions
# ---------------------------------------------------------------------------
MATCH_SEC = 120


def mark_sessions(sessions: List[Dict[str, Any]]) -> None:
    """Give a session its local provider when its own log does not name one.

    The session id in the server's log is an exact match. Without one, the
    server must have finished a reply on the same model within two minutes of
    the session's last activity, no longer than the session's own output, and
    no other session may fit. Time alone is never enough.
    """
    from power_config import is_local_session
    from pricing import calculate_cost
    rows = _rows()
    if not rows:
        return
    by_id = {(r["session"], r["model"]): r["server"] for r in rows if r["session"]}
    by_model: Dict[str, List[sqlite3.Row]] = {}
    for r in rows:
        if r["model"] and r["output"] is not None and r["app"] not in ("LM Studio itself", "TokenTelemetry summaries"):
            by_model.setdefault(r["model"], []).append(r)

    found: Dict[int, Tuple[str, str]] = {}
    claims: Dict[int, List[int]] = {}   # server reply -> the sessions it could belong to
    for i, s in enumerate(sessions):
        model, output = s.get("model"), (s.get("tokens") or {}).get("output") or 0
        if not model or is_local_session(model, s.get("endpoint"), s.get("provider"), s.get("billing_mode")):
            continue
        if server := by_id.get((str(s.get("id"))[14:], model)):
            found[i] = (server, "session id")
        elif model in by_model and output and isinstance(s.get("timestamp"), datetime):
            last = s["timestamp"].timestamp()
            for r in by_model[model]:
                if abs(r["ended"] - last) <= MATCH_SEC and r["output"] <= output and not r["session"]:
                    claims.setdefault(id(r), []).append(i)
                    found.setdefault(i, (r["server"], "model and time"))
    shared = {i for owners in claims.values() if len(owners) > 1 for i in owners}
    for i, (server, how) in found.items():
        if how != "session id" and i in shared:
            continue
        s, tokens = sessions[i], sessions[i].get("tokens") or {}
        s["provider"], s["local_match"] = server, how
        s["cost"] = calculate_cost(s["model"], tokens.get("input") or 0, tokens.get("output") or 0,
                                   tokens.get("cached") or 0, provider=server, at=s.get("timestamp"))


def _own_rows(sessions: List[Dict[str, Any]], rows: List[sqlite3.Row], config: Dict[str, Any],
              local_agents: Iterable[str]) -> List[Dict[str, Any]]:
    """Local sessions only the agent's log knows about, such as vLLM, with estimated time."""
    from power_config import default_tok_per_sec_for_model, is_local_session
    since: Dict[str, float] = {}
    for r in rows:
        since.setdefault(r["server"], r["ended"])
    models = {r["model"] for r in rows if r["model"]}
    out = []
    for s in sessions:
        endpoint, provider = str(s.get("endpoint") or ""), str(s.get("provider") or "").lower().replace("-", "")
        mode = s.get("billing_mode") or ("local" if s.get("agent") in local_agents else None)
        tokens, when = s.get("tokens") or {}, s.get("timestamp")
        if not tokens.get("output") or not isinstance(when, datetime) \
                or not is_local_session(s.get("model"), endpoint, provider, mode, config):
            continue
        server = "lmstudio" if provider == "lmstudio" or ":1234" in endpoint else \
            "ollama" if provider == "ollama" or ":11434" in endpoint else None
        # Already counted from the server's own log.
        if s.get("model") in models or (server in since and since[server] <= when.timestamp()):
            continue
        rate = s.get("tok_per_sec") or default_tok_per_sec_for_model(s.get("model"))
        out.append({"server": server, "ended": when.timestamp(), "seconds": tokens["output"] / rate, "model": s.get("model"),
                    "app": s.get("agent"), "session": s.get("id"), "input": (tokens.get("input") or 0) + (tokens.get("cached") or 0),
                    "cached": tokens.get("cached") or 0, "output": tokens["output"], "estimated": True})
    return out


# ---------------------------------------------------------------------------
# The report
# ---------------------------------------------------------------------------
def _busy(rows: Iterable[Any]) -> float:
    """Seconds the machine was working. Requests that overlap share the same power."""
    total = end = 0.0
    for start, stop in sorted((r["ended"] - r["seconds"], r["ended"]) for r in rows if r["seconds"]):
        if stop > end:
            total += stop - max(start, end)
            end = stop
    return total


def _day(when: float) -> str:
    return datetime.fromtimestamp(when).strftime("%Y-%m-%d")


def report(sessions: Iterable[Dict[str, Any]] = (), local_agents: Iterable[str] = ()) -> Dict[str, Any]:
    from insights import cloud_equiv_cost
    from power_config import co2_grams, load_power_config
    config = load_power_config()
    saved = _rows()
    rows: List[Any] = [*saved, *_own_rows(list(sessions), saved, config, set(local_agents))]
    reference = config.get("referenceCloudModel", "claude-sonnet-4-6")

    def summed(group: List[Any]) -> Dict[str, Any]:
        known = [r for r in group if r["output"] is not None]
        busy = _busy(known)
        kwh = busy * config["loadWatts"] / 3_600_000
        size = {k: sum(r[k] or 0 for r in known) for k in ("input", "cached", "output")}
        cost = kwh * config["costPerKwh"]
        cloud = cloud_equiv_cost(reference, size["input"] - size["cached"], size["output"], size["cached"])
        return {"requests": len(group), "not_recorded": len(group) - len(known),
                "estimated": sum("estimated" in r.keys() for r in group),
                "sessions": len({r["session"] for r in group if r["session"]}),
                # None when nothing in the group was measured: unknown is not zero.
                **{k: v if known else None for k, v in {
                    **size, "seconds": busy, "energy_wh": kwh * 1000, "cost_usd": cost,
                    "savings_usd": max(0.0, cloud - cost),
                    "co2_g": co2_grams(kwh, intensity=config["gridCarbonIntensity"])}.items()},
                "first": _day(min(r["ended"] for r in group)), "last": _day(max(r["ended"] for r in group))}

    def grouped(key) -> List[Dict[str, Any]]:
        groups: Dict[Any, List[Any]] = {}
        for r in rows:
            groups.setdefault(key(r), []).append(r)
        return [{"name": name, **summed(g)} for name, g in groups.items()]

    size = lambda g: (g["output"] or 0, g["requests"])
    with _state_lock:
        state = dict(_state)
    servers = []
    for server in ("lmstudio", "ollama"):
        own = [r for r in saved if r["server"] == server]
        servers.append({"server": server, "found": server in state["found"], "problem": state["problems"].get(server),
                        **({"requests": len(own), "not_recorded": sum(r["output"] is None for r in own),
                            "first": _day(own[0]["ended"]), "last": _day(own[-1]["ended"])} if own else {"requests": 0})})
    return {"reading": state["reading"], "checked": state["at"] is not None, "problem": state["problems"].get("all"),
            "servers": servers, "total": summed(rows) if rows else None,
            "by_app": sorted(grouped(lambda r: r["app"]), key=size, reverse=True),
            "by_model": sorted(grouped(lambda r: r["model"]), key=size, reverse=True),
            "by_day": sorted(grouped(lambda r: _day(r["ended"])), key=lambda g: g["name"], reverse=True)[:31],
            "power": {"watts": config["loadWatts"], "cost_per_kwh": config["costPerKwh"], "reference_model": reference}}
