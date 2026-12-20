"""A session whose usage is unknown must never be reported as zero tokens.

Run: pytest backend/test_usage_missing.py
"""
import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
import main  # noqa: E402
import scan_cache  # noqa: E402
from test_codex_sites import SID, _write_codex_session, scan_env  # noqa: E402,F401

TS = "2026-07-20T10:00:00Z"


def _jl(type_, **payload):
    return json.dumps({"type": type_, "timestamp": TS, "payload": payload}) + "\n"


META = _jl("session_meta", id=SID, cwd="/Users/dev/code/app", model="gpt-5")
REPLY = _jl("response_item", type="message", role="assistant", content=[])
PROMPT = _jl("response_item", type="message", role="user", content=[])


def _usage(**kw):
    return {"input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0, "total_tokens": 0, **kw}


def _count(**kw):
    return _jl("event_msg", type="token_count", info={"total_token_usage": _usage(**kw)})


def _scan(env, *records):
    _write_codex_session(env / ".codex", records)
    return next(s for s in main._scan_sessions_sync() if s["agent"] == "codex")


def test_context_estimate_is_unknown_usage(scan_env):
    # Imported threads log only an estimated context size in total_tokens.
    s = _scan(scan_env, META, REPLY, _count(total_tokens=9661))
    assert (s["usage_missing"], s["cost"], s["tokens"]["total"]) == ("not_recorded", None, 0)
    again = next(s for s in main._scan_sessions_sync() if s["agent"] == "codex")
    assert again["usage_missing"] == "not_recorded", "must survive the scan cache"


def test_reply_without_any_usage_event_is_unknown(scan_env):
    assert _scan(scan_env, META, REPLY)["usage_missing"] == "not_recorded"


def test_no_reply_is_a_real_zero(scan_env):
    assert _scan(scan_env, META, PROMPT)["usage_missing"] is None


def test_recorded_usage_is_untouched(scan_env):
    s = _scan(scan_env, META, REPLY, _count(input_tokens=100, cached_input_tokens=40, output_tokens=5, total_tokens=105))
    assert (s["usage_missing"], s["tokens"]["total"]) == (None, 105)


def test_interrupted_turn_uses_its_own_response_records(scan_env):
    own = _jl("token_usage_record", thread_id=SID, response_id="a",
              usage=_usage(input_tokens=100, cached_input_tokens=40, output_tokens=5, total_tokens=105))
    other = _jl("token_usage_record", thread_id="other", response_id="b",
                usage=_usage(input_tokens=900, output_tokens=9, total_tokens=909))
    s = _scan(scan_env, META, REPLY, own, other)
    assert s["usage_missing"] is None
    assert s["tokens"] == {"input": 60, "cached": 40, "output": 5, "total": 105}
    assert s["tokens_by_day"]["2026-07-20"]["total"] == 105


def test_cache_entry_counted_the_old_way_is_reparsed(scan_env):
    _scan(scan_env, META, REPLY)
    path = scan_cache.cache_path("codex", SID)
    entry = json.loads(path.read_text(encoding="utf-8"))
    del entry["usage_missing"], entry["usage_rule"]
    path.write_text(json.dumps(entry), encoding="utf-8")
    s = next(s for s in main._scan_sessions_sync() if s["agent"] == "codex")
    assert s["usage_missing"] == "not_recorded"


def test_claude_session_without_transcript_and_the_counts(scan_env, monkeypatch):
    claude = scan_env / ".claude"
    claude.mkdir()
    (claude / "history.jsonl").write_text(json.dumps(
        {"sessionId": "gone", "project": "/Users/dev/code/app", "display": "hi", "timestamp": 1784541600000}) + "\n",
        encoding="utf-8")
    monkeypatch.setattr(main, "CLAUDE_DIR", claude)
    _write_codex_session(scan_env / ".codex", [META, PROMPT])
    sessions = main._scan_sessions_sync()
    assert next(s for s in sessions if s["id"] == "gone")["usage_missing"] == "transcript_gone"

    async def cached(fresh=False):
        return sessions
    monkeypatch.setattr(main, "get_sessions_cached", cached)
    project = asyncio.run(main.get_projects())[0]
    assert (project["session_count"], project["usage_missing_count"]) == (2, 1)


def test_analytics_counts_partly_read_sessions_per_agent(monkeypatch):
    from datetime import datetime, timezone
    import history_store
    row = {"project": "/p", "timestamp": datetime.now(timezone.utc), "model": "m", "cost": 1.0, "tokens": {"input": 5, "output": 5, "cached": 0, "total": 10}}
    sessions = [{**row, "agent": "claude", "id": "ok"}, {**row, "agent": "claude", "id": "part", "usage_missing": "unreadable"},
                {**row, "agent": "codex", "id": "x"}]

    async def cached(fresh=False):
        return sessions
    monkeypatch.setattr(main, "get_sessions_cached", cached)
    monkeypatch.setattr(history_store, "query", lambda *a: [])
    data = asyncio.run(main.get_analytics(from_=None, to=None, granularity="day", agents=[], models=[], projects=[]))
    assert data["usage_missing_count"] == 1
    assert {a: v["usage_missing_count"] for a, v in data["by_agent"].items()} == {"claude": 1, "codex": 0}


def _cursor(env, *rows):
    log = env / ".cursor" / "projects" / "p" / "agent-transcripts" / "c1" / "c1.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("".join(json.dumps({"role": role, "message": message}) + "\n" for role, message in rows), encoding="utf-8")
    return next(s for s in main._scan_sessions_sync() if s["agent"] == "cursor")


def test_an_agent_that_answers_without_counts_is_unknown(scan_env):
    # Cursor never writes token counts.
    asked, answered = ("user", {"content": "hi"}), ("assistant", {"content": [{"type": "text", "text": "hello"}]})
    s = _cursor(scan_env, asked, answered)
    assert (s["usage_missing"], s["cost"], s["tokens"]["total"]) == ("not_recorded", None, 0)
    assert "_replied" not in s
    s = _cursor(scan_env, asked)
    assert (s.get("usage_missing"), s["cost"]) == (None, 0.0), "no answer yet is a real zero"
    s = _cursor(scan_env, asked, ("assistant", {"model": "gpt-5", "usage": {"input_tokens": 9}, "content": []}))
    assert (s.get("usage_missing"), s["tokens"]["total"]) == (None, 9)
