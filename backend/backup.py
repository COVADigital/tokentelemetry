"""Back up and restore what TokenTelemetry keeps about your work.

A backup is an ordinary folder: a copy of each database and settings file plus
``backup.json``, which lists them with their size and checksum. Databases are
copied with SQLite's own backup, so a copy made while the app is running is
consistent, and a restore goes back in the same way, one transaction per
database. A backup is written under a temporary name and only gets its real one
after it has been checked, so a folder that looks like a backup is complete.

API keys never go into a backup; a restore keeps the ones already in place.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import threading
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import harness_config
import history_store
import notifications
from tt_paths import data_dir

FORMAT = 1
MANIFEST = "backup.json"
_NAME = re.compile(r"^tokentelemetry-(backup|before-restore)-\d{8}-\d{6}$")
_SECRET = re.compile(r"key|token|secret|password|authorization", re.I)
_PAGES = 4096  # per step: often enough to report progress, big enough to stay fast

#: file, what it holds, newest layout this version can read
DATABASES = (
    ("history.db", "Session history and archived transcripts", history_store.SCHEMA_VERSION),
    ("summaries.db", "AI summaries and the record of summary runs", 0),
    ("workbench.db", "Bookmarks, notes, work items and project notes", 0),
    ("recall_conversations.db", "Saved Recall conversations", 0),
    ("notifications.db", "Notifications", 0),
    ("local_usage.db", "Local model use read from LM Studio and Ollama", 0),
)
SETTINGS = (
    ("preferences.json", "Update check and usage statistics choices"),
    ("summarizer.json", "Summary model settings, without API keys"),
    ("recall.json", "Recall settings, without API keys"),
    ("billing.json", "Billing mode per agent"),
    ("billing_plans.json", "Plan per agent"),
    ("budgets.json", "Budgets"),
    ("power.json", "Electricity and local model cost settings"),
    ("retention.json", "Transcript archiving choices"),
    ("aliases.json", "Renamed project folders"),
    ("hidden.json", "Hidden projects"),
    ("dsh_lifecycle.jsonl", "DSH plugin events"),
)
NOT_INCLUDED = (
    "API keys and access tokens. Enter them again if you restore on another PC; on this PC the current ones stay.",
    "Your coding agents' own logs. Only the transcripts you chose to archive are in the backup.",
    "The Recall search index, caches and plan limits. The app builds these again by itself.",
    "Notes or settings of another program you open the dashboard in, such as a separate desktop window.",
    "Choices saved in the browser, such as theme, text size and shortcuts.",
)


class BackupError(Exception):
    """Something the user can act on; the message is shown as it is."""


_lock = threading.Lock()
_running: Optional[Dict[str, Any]] = None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def live_path(name: str) -> Path:
    return Path(notifications._DB_PATH) if name == "notifications.db" else data_dir() / name


def default_folder() -> Path:
    return data_dir() / "backups"


# ---------------------------------------------------------------- remembered choices and results

def _state_file() -> Path:
    return data_dir() / "backups.json"


def _state() -> Dict[str, Any]:
    try:
        state = json.loads(_state_file().read_text(encoding="utf-8"))
        return state if isinstance(state, dict) else {}
    except (OSError, ValueError):
        return {}


def _remember(**values: Any) -> None:
    harness_config._atomic_write_json(_state_file(), {**_state(), **values})


def folder() -> Path:
    chosen = _state().get("folder")
    return Path(chosen) if isinstance(chosen, str) and chosen else default_folder()


def choose_folder(path: str) -> None:
    """Remember where backups go. '' is the default folder. Only an existing folder on this PC."""
    path = path.strip().strip('"')
    if not path:
        return _remember(folder=None)
    p = Path(path)
    if path.startswith(("\\\\", "//")) or not p.is_absolute():
        raise BackupError("Give the full path of a folder on this PC.")
    if not p.is_dir():
        raise BackupError("That folder does not exist. Create it first, then choose it here.")
    p = p.resolve()
    if p != default_folder().resolve() and p.is_relative_to(data_dir().resolve()):
        raise BackupError("That is TokenTelemetry's own data folder. Choose a folder outside it, best on another drive.")
    _remember(folder=str(p))


# ---------------------------------------------------------------- pieces

def _without_secrets(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: "" if isinstance(v, str) and _SECRET.search(k) else _without_secrets(v) for k, v in value.items()}
    return [_without_secrets(v) for v in value] if isinstance(value, list) else value


def _keep_secrets(value: Any, current: Any) -> Any:
    """Fill the blanks a backup has for secrets with the ones in use now."""
    if not (isinstance(value, dict) and isinstance(current, dict)):
        return value
    return {k: current.get(k, v) if v == "" and _SECRET.search(k) else _keep_secrets(v, current.get(k)) for k, v in value.items()}


def _checksum(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def _read_only(path: Path, finished: bool = False) -> sqlite3.Connection:
    """``finished`` is for a backup's own copy: nothing else writes it, and no side files may appear next to it."""
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro{'&immutable=1' if finished else ''}", uri=True, timeout=10)


def _copy_database(source: Path, target: Path, step: Callable[[int], None], finished: bool = False) -> None:
    with closing(_read_only(source, finished)) as src, closing(sqlite3.connect(target, timeout=30)) as dst:
        size = src.execute("PRAGMA page_size").fetchone()[0]
        # Holding one read transaction keeps the copy at a single moment and stops
        # SQLite from starting again whenever the app writes something.
        src.execute("BEGIN")
        src.execute("SELECT count(*) FROM sqlite_master").fetchone()
        waiting_since = [time.monotonic(), -1]

        def progress(_status: int, remaining: int, total: int) -> None:
            if remaining != waiting_since[1]:
                waiting_since[:] = [time.monotonic(), remaining]
            elif time.monotonic() - waiting_since[0] > 60:
                raise BackupError(f"{target.name} stayed in use for a minute.")
            step((total - remaining) * size)

        src.backup(dst, pages=_PAGES, progress=progress, sleep=0.1)


def _check_database(path: Path, newest: int) -> int:
    """Returns the layout version; raises when the file is damaged or too new."""
    try:
        with closing(_read_only(path, finished=True)) as con:
            version = con.execute("PRAGMA user_version").fetchone()[0]
            if version > newest:
                raise BackupError("It was made by a newer version of TokenTelemetry. Update the app first, then restore.")
            result = con.execute("PRAGMA quick_check(1)").fetchone()[0]
    except sqlite3.DatabaseError as e:
        raise BackupError(f"{path.name} is damaged.") from e
    if result != "ok":
        raise BackupError(f"{path.name} is damaged.")
    return version


def _need_space(where: Path, size: int) -> None:
    free = shutil.disk_usage(where).free
    if free < size * 1.05 + 50_000_000:
        raise BackupError(f"Not enough free space: about {size / 1e9:.1f} GB is needed and {free / 1e9:.1f} GB is free.")


def _size(names: Optional[List[str]] = None) -> int:
    total = 0
    for name in names or [n for n, *_ in DATABASES + SETTINGS]:
        for p in (live_path(name), live_path(name + "-wal")):
            try:
                total += p.stat().st_size
            except OSError:
                pass
    return total


# ---------------------------------------------------------------- making one

def _write_backup(place: Path, kind: str, made_with: Optional[str], step: Callable[[str, int], None]) -> Path:
    if place == default_folder():
        place.mkdir(parents=True, exist_ok=True)
    elif not place.is_dir():
        raise BackupError("The backup folder is not there. Connect the drive, or choose another folder.")
    _need_space(place, _size())
    while (place / (name := f"tokentelemetry-{kind}-{datetime.now():%Y%m%d-%H%M%S}")).exists():
        time.sleep(0.2)
    target, partial = place / name, place / f"{name}.partial"
    for left in place.glob("tokentelemetry-*.partial"):  # the app was stopped halfway
        if _NAME.match(left.stem) and time.time() - left.stat().st_mtime > 86400:
            shutil.rmtree(left, ignore_errors=True)
    partial.mkdir()
    try:
        files, done = [], 0
        for file, _about, newest in DATABASES:
            source = live_path(file)
            if not source.is_file():
                continue
            _copy_database(source, partial / file, lambda n: step(f"Copying {file}", done + n))
            done += (partial / file).stat().st_size
            step(f"Checking {file}", done)
            files.append({"name": file, "version": _check_database(partial / file, newest)})
        for file, _about in SETTINGS:
            source = live_path(file)
            if not source.is_file():
                continue
            if file.endswith(".json"):
                try:
                    value = json.loads(source.read_text(encoding="utf-8"))
                except ValueError as e:
                    raise BackupError(f"{file} cannot be read, so the backup would be incomplete.") from e
                # aliases.json maps folders to names: a folder with "token" in its path is no secret.
                (partial / file).write_text(json.dumps(value if file == "aliases.json" else _without_secrets(value), indent=2), encoding="utf-8")
            else:
                shutil.copyfile(source, partial / file)
            files.append({"name": file})
        if not files:
            raise BackupError("There is nothing to back up yet.")
        for f in files:
            f["size"] = (partial / f["name"]).stat().st_size
            f["sha256"] = _checksum(partial / f["name"])
        (partial / MANIFEST).write_text(json.dumps({
            "format": FORMAT, "kind": kind, "created_at": _now(), "made_with": made_with,
            "settings_version": harness_config.SCHEMA_VERSION, "files": files,
        }, indent=2), encoding="utf-8")
        for attempt in range(20):
            try:
                os.replace(partial, target)
                break
            except PermissionError:  # Windows: a virus scanner still has one of the new files open
                if attempt == 19:
                    raise
                time.sleep(0.5)
    except BaseException:
        shutil.rmtree(partial, ignore_errors=True)
        raise
    return target


# ---------------------------------------------------------------- reading and checking one

def _manifest(path: Path) -> Dict[str, Any]:
    """The list of contents, with only names this app knows: a backup never decides where a file goes."""
    try:
        m = json.loads((path / MANIFEST).read_text(encoding="utf-8"))
        known = {n for n, *_ in DATABASES + SETTINGS}
        if not isinstance(m["format"], int) or not m["files"] or any(f["name"] not in known for f in m["files"]):
            raise ValueError
        datetime.fromisoformat(m["created_at"])
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise BackupError("Its list of contents is missing or cannot be read.") from e
    return m


def _too_new(m: Dict[str, Any]) -> bool:
    newest = {n: v for n, _a, v in DATABASES}
    return (m["format"] > FORMAT or (m.get("settings_version") or 0) > harness_config.SCHEMA_VERSION
            or any((f.get("version") or 0) > newest.get(f["name"], 0) for f in m["files"]))


def _verify(path: Path) -> Dict[str, Any]:
    m = _manifest(path)
    if _too_new(m):
        raise BackupError("It was made by a newer version of TokenTelemetry. Update the app first, then restore.")
    newest = {n: v for n, _a, v in DATABASES}
    for f in m["files"]:
        file = path / f["name"]
        if not file.is_file() or file.stat().st_size != f.get("size") or _checksum(file) != f.get("sha256"):
            raise BackupError(f"{f['name']} is missing or was changed after the backup was made.")
        if f["name"] in newest:
            _check_database(file, newest[f["name"]])
        elif f["name"].endswith(".json"):
            try:
                json.loads(file.read_text(encoding="utf-8"))
            except ValueError as e:
                raise BackupError(f"{f['name']} is damaged.") from e
    return m


def found() -> List[Dict[str, Any]]:
    """Backups in the chosen and the default folder, newest first."""
    out = []
    for place in {folder(), default_folder()}:
        try:
            entries = [p for p in place.iterdir() if _NAME.match(p.name) and p.is_dir()]
        except OSError:
            continue
        for p in entries:
            row: Dict[str, Any] = {"path": str(p), "before_restore": "before-restore" in p.name, "created_at": None, "size": None, "problem": None}
            try:
                m = _manifest(p)
                row.update(created_at=m["created_at"], size=sum(f.get("size") or 0 for f in m["files"]),
                           files=[f["name"] for f in m["files"]])
                if _too_new(m):
                    row["problem"] = "It was made by a newer version of TokenTelemetry. Update the app first."
            except BackupError as e:
                row["problem"] = str(e)
            out.append(row)
    return sorted(out, key=lambda r: Path(r["path"]).name[-15:], reverse=True)


# ---------------------------------------------------------------- putting one back

def _apply(path: Path, m: Dict[str, Any], step: Callable[[str, int], None]) -> None:
    done = 0
    databases = {n for n, *_ in DATABASES}
    for f in m["files"]:
        name, target = f["name"], live_path(f["name"])
        step(f"Restoring {name}", done)
        target.parent.mkdir(parents=True, exist_ok=True)
        if name in databases:
            _copy_database(path / name, target, lambda n: step(f"Restoring {name}", done + n), finished=True)
        elif name.endswith(".json"):
            try:
                current = json.loads(target.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                current = None
            harness_config._atomic_write_json(target, _keep_secrets(json.loads((path / name).read_text(encoding="utf-8")), current))
        else:
            temporary = target.with_name(target.name + ".restoring")
            shutil.copyfile(path / name, temporary)
            os.replace(temporary, target)
        done += f.get("size") or 0


def _restore(path: Path, made_with: Optional[str], step: Callable[[str, int], None]) -> Dict[str, Any]:
    step("Checking the backup", 0)
    m = _verify(path)
    size = sum(f.get("size") or 0 for f in m["files"])
    default_folder().mkdir(parents=True, exist_ok=True)
    # The safety copy, and the new contents waiting in SQLite's write-ahead file.
    _need_space(default_folder(), _size() + size)
    step("Copying what is there now", 0)
    safety = _write_backup(default_folder(), "before-restore", made_with, lambda _s, n: step("Copying what is there now", n))
    _remember(restoring={"started_at": _now(), "safety_copy": str(safety)})
    try:
        _apply(path, m, step)
    except BaseException as e:
        step("Putting everything back as it was", 0)
        try:
            before = _manifest(safety)
            _apply(safety, before, lambda *_: None)
            for f in {f["name"] for f in m["files"]} - {f["name"] for f in before["files"]}:
                live_path(f).unlink(missing_ok=True)  # it did not exist before the restore
        except Exception as undo:
            raise BackupError(f"The restore failed ({e}) and so did undoing it ({undo}). Everything from before is in the safety copy: {safety}") from e
        _remember(restoring=None)
        raise BackupError(f"The restore failed and everything was put back as it was. {e}") from e
    _remember(restoring=None)
    restored = {f["name"] for f in m["files"]}
    return {"safety_copy": str(safety),
            "left_alone": [n for n, *_ in DATABASES + SETTINGS if n not in restored and live_path(n).is_file()]}


# ---------------------------------------------------------------- running

def _start(kind: str, total: int, work: Callable[[Callable[[str, int], None]], Dict[str, Any]]) -> threading.Thread:
    global _running
    with _lock:
        if _running:
            raise BackupError("A backup or restore is already running.")
        _running = {"kind": kind, "step": "Starting", "done": 0, "total": total, "started_at": _now()}

    def step(text: str, done: int) -> None:
        _running.update(step=text, done=done)

    def run() -> None:
        global _running
        result: Dict[str, Any] = {"at": None, "error": None}
        try:
            result.update(work(step))
        except BackupError as e:
            result["error"] = str(e)
        except Exception as e:  # shown to the user, who otherwise would never know
            result["error"] = f"It stopped unexpectedly: {type(e).__name__}: {e}"
        result["at"] = _now()
        try:
            _remember(**{f"last_{kind}": result}, **({"last_good_backup": result} if kind == "backup" and not result["error"] else {}))
        finally:
            with _lock:
                _running = None

    thread = threading.Thread(target=run, name=f"tt-{kind}", daemon=True)
    thread.start()
    return thread


def start_backup(made_with: Optional[str] = None) -> threading.Thread:
    def work(step):
        path = _write_backup(folder(), "backup", made_with, step)
        return {"path": str(path), "size": sum(f["size"] for f in _manifest(path)["files"])}
    return _start("backup", _size(), work)


def start_restore(path: str, made_with: Optional[str] = None, after: Callable[[], None] = lambda: None) -> threading.Thread:
    """``path`` has to be one of the backups in ``found()``, so no other folder is ever read.
    ``after`` runs once the files are in place, also when the restore failed and was undone."""
    chosen = next((b for b in found() if b["path"] == path), None)
    if not chosen:
        raise BackupError("That backup is not in the backup folder any more.")
    if chosen["problem"]:
        raise BackupError(chosen["problem"])

    def work(step):
        try:
            return {"path": path, **_restore(Path(path), made_with, step)}
        finally:
            after()
    return _start("restore", max(chosen["size"], _size()), work)


def report() -> Dict[str, Any]:
    state, place = _state(), folder()
    try:
        free: Optional[int] = shutil.disk_usage(place if place.is_dir() else data_dir()).free
    except OSError:
        free = None
    running = dict(_running) if _running else None
    return {
        "running": running,
        "folder": str(place), "default_folder": str(default_folder()), "folder_missing": place != default_folder() and not place.is_dir(),
        "free": free, "size": _size(),
        "last_good_backup": state.get("last_good_backup"), "last_backup": state.get("last_backup"), "last_restore": state.get("last_restore"),
        # Set while a restore writes; still set afterwards only if the app was stopped halfway.
        "unfinished_restore": state.get("restoring") if not running else None,
        "included": [{"name": n, "about": about, "size": _size([n])} for n, about, *_ in DATABASES + SETTINGS if live_path(n).is_file()],
        "not_included": list(NOT_INCLUDED),
        "backups": found(),
    }
