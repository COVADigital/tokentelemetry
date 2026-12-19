"""Log-check health: skipped logs are reported, and a failed check never looks
like a quiet one."""
import asyncio
import json
import sqlite3
from datetime import datetime, timezone

import pytest

import collection_health as ch
import main
from test_codex_sites import scan_env  # noqa: F401

NOW = datetime(2026, 1, 2, 3, 4, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    ch.reset()
    monkeypatch.setattr(main, "_sessions_cache", {"data": None, "at": 0.0, "building": False})
    monkeypatch.setattr(main, "_sessions_lock", None)
    monkeypatch.setattr(main, "_persist_history_async", lambda *a, **k: None)
    monkeypatch.setattr(main, "_report_harness_scan", lambda *a, **k: None)
    yield
    ch.reset()


def _run(coro):
    main._sessions_lock = None  # each asyncio.run() is a new loop
    return asyncio.run(coro)


def _sess(sid, total=1, agent="claude", **extra):
    return {"id": sid, "agent": agent, "timestamp": NOW, "tokens": {"total": total}, **extra}


def _check(monkeypatch, data, detected=("claude",), note=None):
    def scan():
        if note:
            ch.note(*note)
        return data
    monkeypatch.setattr(main, "_scan_sessions_sync", scan)
    monkeypatch.setattr(main, "_list_available_agents", lambda: list(detected))
    return _run(main.refresh_collection())


def _source(report, name="claude"):
    return next(s for s in report["sources"] if s["source"] == name)


def test_not_checked_until_a_check_runs():
    r = _run(main.get_collection_health())
    assert r["status"] == "not_checked" and r["last_success_at"] is None


def test_first_check_then_new_updated_and_quiet(monkeypatch):
    first = _check(monkeypatch, [_sess("a")])
    assert first["status"] == "checked" and _source(first)["new"] is None
    second = _check(monkeypatch, [_sess("a", total=2), _sess("b")])
    assert second["status"] == "new"
    assert (_source(second)["new"], _source(second)["updated"]) == (1, 1)
    third = _check(monkeypatch, [_sess("a", total=2), _sess("b")])
    assert third["status"] == "quiet" and _source(third)["newest_event"] == NOW.isoformat()


def test_detected_agent_without_sessions_is_waiting(monkeypatch):
    r = _check(monkeypatch, [])
    assert r["status"] == "waiting" and _source(r)["status"] == "waiting"


def test_skipped_log_is_partial_and_nothing_readable_is_failed(monkeypatch):
    bad = ("claude", "x.jsonl", PermissionError(13, "denied"))
    r = _check(monkeypatch, [_sess("a")], note=bad)
    assert r["status"] == "partial" and _source(r)["errors"][0]["path"] == "x.jsonl"
    assert _source(_check(monkeypatch, [], note=bad))["status"] == "failed"


def test_failed_check_keeps_the_last_success_and_fills_last_error(monkeypatch):
    ok = _check(monkeypatch, [_sess("a")])
    monkeypatch.setattr(main, "_scan_sessions_sync", lambda: 1 / 0)
    r = _run(main.refresh_collection())
    assert r["status"] == "failed" and r["last_error"]
    assert r["last_success_at"] == ok["last_success_at"] and r["sessions"] == 1
    assert _run(main.cache_status())["last_error"] == r["last_error"]
    assert _check(monkeypatch, [_sess("a")])["last_error"] is None
    assert _run(main.cache_status())["last_error"] is None


def test_stub_time_is_not_an_event(monkeypatch):
    assert _source(_check(monkeypatch, [_sess("a", stub=True)]))["newest_event"] is None


def test_notes_outside_a_scan_and_vanished_files_are_ignored():
    ch.note("claude", "x", ValueError("x"))
    ch.begin()
    ch.note("claude", "x", FileNotFoundError())
    assert ch.take() == []


def test_reasons_are_sentences_not_tracebacks():
    for exc in (sqlite3.OperationalError("database is locked"), sqlite3.OperationalError("no such table: t"),
                sqlite3.DatabaseError("x"), json.JSONDecodeError("x", "", 0), OSError(5, "I/O error"), KeyError("k")):
        assert ch.reason(exc).startswith(("The ", "Windows ")) and "\n" not in ch.reason(exc)


def test_unreadable_claude_transcript_is_reported_and_not_zero_usage(monkeypatch, scan_env):  # noqa: F811
    folder = scan_env / ".claude" / "projects" / "demo"
    folder.mkdir(parents=True)
    monkeypatch.setattr(main, "CLAUDE_DIR", scan_env / ".claude")
    bad = folder / "s1.jsonl"
    bad.write_text(json.dumps({"type": "user", "cwd": "/home/dev/app", "message": {"content": "hi"}}) + "\n")
    real_open = open

    def guarded(path, *a, **k):
        if str(path) == str(bad):
            raise PermissionError(13, "denied")
        return real_open(path, *a, **k)
    monkeypatch.setattr("builtins.open", guarded)
    data, issues, _ = main._scan_sessions_reporting()
    s = next(s for s in data if s["id"] == "s1")
    assert s["usage_missing"] == "unreadable" and s["stub"] is True
    assert [i for i in issues if i["source"] == "claude"][0]["path"].endswith("s1.jsonl")
