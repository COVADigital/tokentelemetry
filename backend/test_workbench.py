"""Bookmarks: stable references, and an honest answer when one is gone."""
import asyncio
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
