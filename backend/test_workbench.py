"""Bookmarks: stable references, and an honest answer when one is gone."""
import asyncio
import contextlib
import json

import pytest
from fastapi import HTTPException

import main
import workbench


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("TOKENTELEMETRY_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(main, "CLAUDE_DIR", tmp_path / "claude")
    (tmp_path / "claude" / "projects" / "p" / "s1" / "subagents").mkdir(parents=True)

    async def sessions(*a, **k):
        return [{"id": "s1", "agent": "claude", "project": "/w/app", "text": "First prompt", "display": "New title"}]
    monkeypatch.setattr(main, "get_sessions_cached", sessions)
    monkeypatch.setitem(main._sessions_cache, "data", None)
    return tmp_path / "claude" / "projects" / "p"


def save(**kw):
    base = {"session_id": "s1", "agent": "claude", "label": "x"}
    return asyncio.run(main.save_bookmark(main.BookmarkIn(**{**base, **kw})))


def listed(**kw):
    return asyncio.run(main.list_bookmarks(**kw))


def test_saving_twice_updates_and_keeps_the_first_copy(home):
    a = save(ref="u1", kind="message", label="Why", excerpt="the original words", tag="decision")
    b = save(ref="u1", kind="message", label="Why we chose it", note="n", excerpt="other words")
    assert a["id"] == b["id"]
    assert (b["label"], b["note"], b["tag"], b["excerpt"]) == ("Why we chose it", "n", "", "the original words")
    assert (b["project"], b["session_title"]) == ("/w/app", "New title")
    save(ref="", label="Whole session")
    assert len(listed(session_id="s1")) == 2 and listed(session_id="other") == []
    main.delete_bookmark(a["id"])
    with pytest.raises(HTTPException):
        main.delete_bookmark(a["id"])


def test_references_survive_rereading_and_say_when_they_do_not(home):
    log = home / "s1.jsonl"
    log.write_text(json.dumps({"type": "user", "uuid": "u1"}) + "\n")
    (home / "s1" / "subagents" / "agent-abc.jsonl").write_text(json.dumps({"id": "toolu_9"}) + "\n")
    for ref in ("u1", "abc/toolu_9", "u", "gone", ""):
        save(ref=ref)

    def status():
        return {b["ref"]: b["status"] for b in listed(check=True)}
    first = {"u1": "found", "abc/toolu_9": "found", "u": "not_found", "gone": "not_found", "": "found"}
    assert status() == first
    # The log grows and is read again: the same records are still found.
    with open(log, "a") as f:
        f.write(json.dumps({"type": "user", "uuid": "u2"}) + "\n")
    assert status() == first
    log.unlink()
    assert set(status().values()) == {"log_gone"}


def test_bad_input_is_refused(home):
    for kw in ({"label": "   "}, {"tag": "nope"}):
        with pytest.raises(HTTPException):
            save(**kw)
    with pytest.raises(ValueError):
        main.BookmarkIn(session_id="s1", agent="claude", label="x" * 201)


def test_work_item_adds_up_what_is_known_and_counts_what_is_not(home, monkeypatch):
    import history_store
    live = [
        {"id": "a", "agent": "claude", "project": "/w/app", "text": "A", "timestamp": "2026-01-02T00:00:00Z",
         "tokens": {"total": 100, "delegated_total": 20}, "cost": 1.0, "delegated_cost": 0.5},
        {"id": "b", "agent": "codex", "project": "/w/app", "text": "B", "timestamp": "2026-01-03T00:00:00Z", "tokens": {"total": 10}, "cost": None},
        {"id": "b1", "agent": "codex", "parent_session_id": "b", "tokens": {"total": 5}, "cost": 0.25},
        {"id": "b2", "agent": "codex", "parent_session_id": "b1", "tokens": {"total": 1}, "cost": 0.25},
        {"id": "c", "agent": "claude", "project": "/w/app", "text": "C", "tokens": {"total": 0}, "usage_missing": "transcript_gone"},
        {"id": "other", "agent": "claude", "tokens": {"total": 999}, "cost": 9.0},
    ]

    async def sessions(*a, **k):
        return live
    monkeypatch.setattr(main, "get_sessions_cached", sessions)
    monkeypatch.setattr(history_store, "query", lambda **k: [])
    item = main.create_work_item(main.WorkItemIn(title=" Fix the updater "))["id"]
    for sid, agent in (("a", "claude"), ("b", "codex"), ("b1", "codex"), ("c", "claude")):
        asyncio.run(main.add_work_item_session(item, main.WorkItemSessionIn(session_id=sid, agent=agent)))

    def got():
        return asyncio.run(main.list_work_items())[0]
    g = got()
    assert g["title"] == "Fix the updater" and [s["id"] for s in g["sessions"]][:2] == ["b", "a"]
    # b2 came from b1, which is a member itself: counted once.
    assert g["usage"] == {"total": 136, "cost": 2.0, "session_count": 5, "usage_missing_count": 1, "cost_missing_count": 2}
    assert {s["id"]: s["subagent_sessions"] for s in g["sessions"]} == {"a": 0, "b": 0, "b1": 1, "c": 0}

    # The log of b disappears: unknown, unless the history kept its counts.
    live[:] = [s for s in live if s["id"] != "b"]
    assert (got()["usage"]["total"], got()["usage"]["usage_missing_count"]) == (126, 2)
    monkeypatch.setattr(history_store, "query", lambda **k: [{"id": "b", "tokens": {"total": 10}, "cost": 0.0, "from_history": True}])
    g = got()
    assert (g["usage"]["total"], g["usage"]["usage_missing_count"], g["usage"]["cost_missing_count"]) == (136, 1, 2)
    b = next(s for s in g["sessions"] if s["id"] == "b")
    assert b["log_gone"] and b["title"] == "B"

    main.remove_work_item_session(item, "a")
    main.update_work_item(item, main.WorkItemIn(done=True))
    assert got()["done_at"] and got()["title"] == "Fix the updater" and len(got()["sessions"]) == 3
    main.delete_work_item(item)
    assert workbench.work_items() == []
    with closing_members() as left:
        assert left == 0
    for call in (lambda: main.delete_work_item(item), lambda: main.update_work_item(item, main.WorkItemIn(note="x")),
                 lambda: main.create_work_item(main.WorkItemIn(title=" "))):
        with pytest.raises(HTTPException):
            call()


@contextlib.contextmanager
def closing_members():
    conn = workbench.connect()
    try:
        yield conn.execute("SELECT count(*) FROM work_item_sessions").fetchone()[0]
    finally:
        conn.close()


def test_work_item_files_are_grouped_by_project(home, monkeypatch):
    import file_activity
    live = [{"id": "a", "agent": "codex", "project": "C:/w/app", "timestamp": "2"}, {"id": "a1", "agent": "codex", "project": "C:/w/app", "parent_session_id": "a", "timestamp": "3"},
            {"id": "g", "agent": "gemini", "project": "C:/w/app"}, {"id": "elsewhere", "agent": "claude", "project": "C:/w/api"}, {"id": "root", "agent": "claude", "project": "C:/w"}]

    async def sessions(*a, **k):
        return live
    monkeypatch.setattr(main, "get_sessions_cached", sessions)

    def touched(path, action="changed", state="done"):
        return {"path": path, "action": action, "state": state, "at": "2026"}
    logs = {"a": [touched("C:/w/app/x.ts"), touched("C:/w/app/read.ts", "read"), touched("C:/w/api/y.py"), touched("C:/w/app/no.ts", state="failed")],
            "a1": [touched("C:/w/app/x.ts"), touched("D:/tmp/z.txt", state="no_result")]}
    monkeypatch.setattr(main, "_file_log", lambda i, agent: {"touched": logs[i], "commands": []})
    item = main.create_work_item(main.WorkItemIn(title="t"))["id"]
    for sid, agent in (("a", "codex"), ("g", "gemini")):
        asyncio.run(main.add_work_item_session(item, main.WorkItemSessionIn(session_id=sid, agent=agent)))
    got = asyncio.run(main.work_item_files(item))
    assert [(p["project"], [(f["path"], f["changed"], f["unconfirmed"], f["sessions"]) for f in p["files"]]) for p in got["projects"]] == [
        ("C:/w/app", [("C:/w/app/x.ts", 2, 0, 2)]), ("C:/w/api", [("C:/w/api/y.py", 1, 0, 1)]), (None, [("D:/tmp/z.txt", 0, 1, 1)])]
    assert got["coverage"] == {"checked": 2, "total": 2, "unreadable": 0, "log_gone": 0, "other_agents": {"gemini": 1}}
    live.pop(0)  # the agent deleted its log
    assert asyncio.run(main.work_item_files(item))["coverage"]["log_gone"] == 1
    with pytest.raises(HTTPException):
        asyncio.run(main.work_item_files(item + 1))
