"""Token totals that used to be wrong: Codex compaction, copied fork history,
threads split over two files, and Claude subagent usage in the totals.

Run: pytest backend/test_codex_usage_records.py
"""
import asyncio
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import main  # noqa: E402
from test_codex_sites import scan_env  # noqa: E402,F401

SID = "019fd28e-0000-7000-8000-000000000001"
PART = "019fd31b-0000-7000-8000-000000000002"


def _jl(type_, ts, **payload):
    return json.dumps({"type": type_, "timestamp": ts, "payload": payload}) + "\n"


def _u(gross, cached, out):
    return {"input_tokens": gross, "cached_input_tokens": cached, "output_tokens": out, "total_tokens": gross + out}


def _meta(ts="2026-08-05T10:00:00Z", **extra):
    return _jl("session_meta", ts, id=SID, cwd="/Users/dev/code/app", model="gpt-5", **extra)


def _total(ts, total, last):
    return _jl("event_msg", ts, type="token_count", info={"total_token_usage": _u(*total), "last_token_usage": _u(*last)})


def _record(ts, *usage):
    return _jl("token_usage_record", ts, thread_id=SID, usage=_u(*usage))


def _write(env, text, name=SID):
    day = env / ".codex" / "sessions" / "2026" / "08" / "05"
    day.mkdir(parents=True, exist_ok=True)
    (day / f"rollout-2026-08-05T10-00-0{len(list(day.iterdir()))}-{name}.jsonl").write_text(text, encoding="utf-8")


def _scan():
    return [s for s in main._scan_sessions_sync() if s["agent"] == "codex"]


def test_the_reply_that_compacts_a_chat_is_counted(scan_env):
    _write(scan_env, _meta()
           + _record("2026-08-05T10:00:01Z", 100, 40, 5) + _total("2026-08-05T10:00:01Z", (100, 40, 5), (100, 40, 5))
           # Codex leaves the compacting reply out of its running total.
           + _record("2026-08-05T10:00:02Z", 110, 100, 20) + _jl("compacted", "2026-08-05T10:00:02Z")
           + _total("2026-08-05T10:00:02Z", (100, 40, 5), (0, 0, 0))
           + _record("2026-08-06T12:00:03Z", 30, 0, 3) + _total("2026-08-06T12:00:03Z", (130, 40, 8), (30, 0, 3)))
    (s,) = _scan()
    assert s["tokens"] == {"input": 100, "cached": 140, "output": 28, "total": 268}
    assert sum(d["total"] for d in s["tokens_by_day"].values()) == 268
    assert s["tokens_by_day"]["2026-08-06"]["total"] == 33


def test_turns_from_before_codex_kept_records_still_count(scan_env):
    _write(scan_env, _meta()
           + _total("2026-08-05T10:00:01Z", (100, 40, 5), (100, 40, 5))
           + _record("2026-08-05T10:00:02Z", 30, 0, 3) + _total("2026-08-05T10:00:02Z", (130, 40, 8), (30, 0, 3)))
    assert _scan()[0]["tokens"]["total"] == 138


def test_a_fork_does_not_count_any_of_its_parents_history(scan_env):
    _write(scan_env, _meta(forked_from_id=PART, thread_source="subagent")
           + _total("2026-08-05T10:00:00Z", (5000, 0, 50), (0, 0, 0))
           + _total("2026-08-05T10:00:00Z", (6000, 0, 60), (1000, 0, 10))
           + _total("2026-08-05T10:00:00Z", (7000, 0, 70), (1000, 0, 10))
           + _record("2026-08-05T10:00:05Z", 300, 200, 40) + _total("2026-08-05T10:00:05Z", (7300, 200, 110), (300, 200, 40)))
    (s,) = _scan()
    assert s["tokens"] == {"input": 100, "cached": 200, "output": 40, "total": 340}
    assert sum(d["total"] for d in s["tokens_by_day"].values()) == 340


@pytest.mark.parametrize("compressed", [False, True])
def test_a_thread_split_over_two_files_is_one_session(scan_env, compressed):
    _write(scan_env, _meta() + _total("2026-08-05T10:00:01Z", (100, 40, 5), (100, 40, 5)))
    # The second file carries the running total on.
    _write(scan_env, _meta("2026-08-05T11:00:00Z") + _total("2026-08-05T11:00:01Z", (130, 40, 8), (30, 0, 3)), f"{SID}_{PART}")
    if compressed:   # Codex has compressed the finished part, not the live one
        zstandard = pytest.importorskip("zstandard")
        first = min((scan_env / ".codex" / "sessions").rglob("*.jsonl"))
        first.with_name(first.name + ".zst").write_bytes(zstandard.ZstdCompressor().compress(first.read_bytes()))
        first.unlink()
    (s,) = _scan()
    assert (s["id"], s["tokens"]["total"]) == (SID, 138)
    detail = main._load_session_detail(SID, "codex", raw=True)
    assert [e["timestamp"] for e in detail if e["type"] == "session_meta"] == ["2026-08-05T10:00:00Z", "2026-08-05T11:00:00Z"]


def test_part_of_an_id_does_not_open_someone_elses_thread(scan_env):
    _write(scan_env, _meta())
    assert main._load_session_detail(SID[-4:], "codex") == {"error": "Not found"}


def test_the_stray_session_of_a_split_thread_leaves_the_history(tmp_path, monkeypatch):
    monkeypatch.setenv("TOKENTELEMETRY_DATA_DIR", str(tmp_path))
    import history_store

    def row(sid, agent="codex", **kw):
        return {"id": sid, "agent": agent, "timestamp": "2026-08-05T10:00:00Z", "tokens": {"total": 1}, **kw}

    stray, other = f"{SID[-12:]}_{PART}", f"000000000009_{PART}"
    history_store.upsert_sessions([row(stray), row(stray, "claude"), row(other)])
    history_store.upsert_sessions([row(SID, stub=True)])
    assert len(history_store.query()) == 4, "an unread thread must not remove anything"
    history_store.upsert_sessions([row(SID)])
    assert {(s["agent"], s["id"]) for s in history_store.query()} == {("codex", SID), ("codex", other), ("claude", stray)}


def test_totals_include_subagent_tokens_and_their_cache_writes(tmp_path, monkeypatch):
    monkeypatch.setenv("TOKENTELEMETRY_DATA_DIR", str(tmp_path))
    import history_store
    session = {"id": "s1", "agent": "claude", "project": "/p", "model": "claude-opus-4-8", "timestamp": main._now(), "cost": 0.0,
               "tokens": {"input": 1, "output": 2, "cached": 3, "total": 10, "delegated_input": 10, "delegated_output": 20,
                          "delegated_cached": 30, "delegated_total": 100},
               "delegation": {"supported": True, "tokens_recorded": True, "spawn_count": 1, "delegated_total": 100}}

    async def live():
        return [session]
    monkeypatch.setattr(main, "get_sessions_cached", live)

    def analytics_total():
        return asyncio.run(main.get_analytics(from_=None, to=None, granularity="day", agents=[], models=[], projects=[]))["total"]["total"]

    assert analytics_total() == 110
    project = next(p for p in asyncio.run(main.get_projects()) if p["path"] == "/p")
    assert project["tokens"]["total"] == 110

    history_store.upsert_sessions([session])

    async def nothing():
        return []
    monkeypatch.setattr(main, "get_sessions_cached", nothing)
    assert analytics_total() == 110, "the saved history must agree with the live scan"
