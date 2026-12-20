"""OpenCode 2 stores sessions in new tables; they must list, trace and count like before."""

import asyncio
import json
import sqlite3
from contextlib import closing

import pytest

import main
from test_delegation import _make_opencode_db, scan_env  # noqa: F401  (hermetic scan fixture)

MODEL = {"id": "gpt-5.5", "providerID": "openai"}
TOOL = {"type": "tool", "id": "call_1", "name": "shell", "time": {"created": 1030}, "state": {
    "status": "completed", "input": {"command": "ls"}, "content": [{"type": "text", "text": "a.txt"}, {"type": "text", "text": "b.txt"}]}}
FAILED = {"type": "tool", "id": "call_2", "name": "read", "time": {"created": 1031}, "state": {
    "status": "error", "input": {"path": "c"}, "error": {"type": "unknown", "message": "No such file"}}}


def _assistant(content=()):
    return {"agent": "build", "model": MODEL, "content": list(content), "time": {"created": 1010, "completed": 1050},
            "tokens": {"input": 100, "output": 10, "reasoning": 5, "cache": {"read": 40, "write": 3}}}


def _make(path, rows=True):
    with closing(sqlite3.connect(path)) as c, c:
        c.executescript("""
            CREATE TABLE session_v2 (id TEXT, directory TEXT, title TEXT, parent_id TEXT, model TEXT, time_created INT, time_updated INT,
                tokens_input INT, tokens_output INT, tokens_reasoning INT, tokens_cache_read INT, tokens_cache_write INT);
            CREATE TABLE session_message (id TEXT, session_id TEXT, type TEXT, seq INT, time_created INT, time_updated INT, data TEXT);""")
        if rows:
            c.execute("CREATE TABLE session_part (message_id TEXT, session_id TEXT, ordinal INT, type TEXT, call_id TEXT, time_created INT, time_updated INT, data TEXT)")
        # The title request is in the session's own sums only; the fork copied the messages and spent nothing.
        for sid, parent, used in (("main", None, (120, 12, 5, 44, 3)), ("fork", None, (0, 0, 0, 0, 0)), ("child", "main", (1, 1, 0, 0, 0))):
            c.execute("INSERT INTO session_v2 VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (sid, "/home/dev/app", "A title", parent, json.dumps(MODEL), 1000, 2000, *used))
            pieces = [{"type": "reasoning", "text": "Hmm", "time": {"created": 1020}}, TOOL, FAILED, {"type": "text", "text": "Done"}]
            c.execute("INSERT INTO session_message VALUES (?,?,'user',1,1000,1000,?)", (sid + "u", sid, json.dumps({"text": "List the files"})))
            c.execute("INSERT INTO session_message VALUES (?,?,'idle',3,1060,1060,'{}')", (sid + "i", sid))
            c.execute("INSERT INTO session_message VALUES (?,?,'assistant',2,1010,1050,?)", (sid + "a", sid, json.dumps(_assistant(() if rows else pieces))))
            for n, piece in enumerate(pieces if rows else ()):
                c.execute("INSERT INTO session_part VALUES (?,?,?,?,NULL,?,?,?)", (sid + "a", sid, n, piece["type"], 1020 + n * 10, 1045, json.dumps(piece)))


def _scan():
    return {s["id"]: s for s in main._scan_sessions_sync() if s["agent"] == "opencode"}


@pytest.mark.parametrize("rows", [True, False], ids=["replies in rows", "replies inside the message"])
def test_sessions_and_trace(scan_env, rows):  # noqa: F811
    _make(scan_env / "opencode.db", rows)
    found = _scan()
    s = found["main"]
    assert (s["display"], s["model"], s["provider"], s["mcp_tools"]) == ("List the files", "gpt-5.5", "openai", ["shell", "read"])
    assert {k: s["tokens"][k] for k in ("input", "output", "cached", "cache_creation", "total")} == {
        "input": 120, "output": 17, "cached": 44, "cache_creation": 3, "total": 181}
    assert found["fork"]["tokens"]["total"] == 0
    assert found["child"]["parent_session_id"] == "main" and s["child_session_ids"] == ["child"]
    assert asyncio.run(main.session_delegation("main", "opencode"))["child_session_ids"] == ["child"]

    trace = asyncio.run(main.get_session_detail("main", "opencode", raw=True))
    assert [e["type"] for e in trace][0] == "user" and sorted(e["type"] for e in trace) == [
        "assistant", "assistant_thinking", "tool_call", "tool_call", "user"]
    calls = {e["payload"]["callID"]: e["payload"] for e in trace if e["type"] == "tool_call"}
    assert calls["call_1"]["tool"] == "shell" and calls["call_1"]["state"] == {"status": "completed", "input": {"command": "ls"}, "output": "a.txt\nb.txt"}
    assert calls["call_2"]["state"]["error"] == "No such file"
    assert [e["tokens"]["input"] for e in trace if e.get("tokens")] == [100]


def test_old_and_new_tables_side_by_side_while_upgrading(scan_env):  # noqa: F811
    db = scan_env / "opencode.db"
    _make_opencode_db(db)
    with closing(sqlite3.connect(db)) as c, c:
        c.execute("ALTER TABLE message ADD COLUMN id TEXT")
        c.execute("ALTER TABLE part ADD COLUMN message_id TEXT")
    before = _scan()
    with closing(sqlite3.connect(db)) as c, c:
        c.execute("INSERT INTO session (id, directory, title, time_created, time_updated) VALUES ('main', '/home/dev/app', 'Old copy', 1, 2)")
    _make(db)
    after = _scan()
    assert set(after) == set(before) | {"main", "fork", "child"}
    assert all(after[k]["tokens"] == before[k]["tokens"] for k in before)
    assert after["main"]["tokens"]["total"] == 181
