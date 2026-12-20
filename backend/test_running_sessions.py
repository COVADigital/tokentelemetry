"""What counts as an open session. Every file is made up; the only real process is this test."""
import json
import os
import time

import pytest

import main
import running_sessions as rs
from test_file_access import ask

ME = os.getpid()
STARTED = str(rs.process_start(ME)) if os.name == "nt" else None
GONE = 999_999_999 if os.name != "nt" else 999_999_996


@pytest.fixture
def home(tmp_path, monkeypatch):
    (tmp_path / ".claude/sessions").mkdir(parents=True)
    (tmp_path / ".codex/sessions/2026/01/01").mkdir(parents=True)
    monkeypatch.setattr(main, "CLAUDE_DIR", tmp_path / ".claude")
    monkeypatch.setattr(main, "CODEX_DIR", tmp_path / ".codex")
    monkeypatch.setitem(main._sessions_cache, "data", [
        {"id": "known", "agent": "claude", "project": "C:/work/one", "display": "First request"},
        {"id": CHILD, "agent": "codex", "project": "C:/work/one", "parent_session_id": "x"},
    ])
    return tmp_path


def claude(home, pid=ME, tail="", **fields):
    d = {"pid": pid, "sessionId": "known", "cwd": "C:\\work\\one", "kind": "interactive", "procStart": STARTED,
         "status": "busy", "statusUpdatedAt": (time.time() - 65) * 1000, **fields}
    (home / f".claude/sessions/{pid}.json").write_text(json.dumps(d) + tail, encoding="utf-8")


def running():
    status, _, body = ask("/running")
    assert status == 200
    return json.loads(body)


def test_an_open_session(home):
    claude(home)
    out = running()
    assert out["checked"] and out["unreadable"] == 0
    (s,) = out["sessions"]
    assert 64 <= s.pop("seconds") <= 70 and s.pop("since")
    assert s == {"id": "known", "agent": "claude", "status": "busy", "background": False,
                 "title": "First request", "project": "C:/work/one", "has_page": True}


def test_claudes_own_name_is_the_title(home):
    claude(home, name="Fixing the login page")
    (s,) = running()["sessions"]
    assert s["title"] == "Fixing the login page" and "name" not in s


@pytest.mark.parametrize("fields,status", [
    ({"status": "idle"}, "idle"), ({"status": "shell"}, "busy"), ({"status": "waiting"}, "waiting"),
    ({"status": "waiting", "waitingFor": "permission prompt"}, "approval"),
    ({"status": "something new"}, "open"), ({"status": None, "statusUpdatedAt": None}, "open"),
])
def test_status_is_only_what_claude_says(home, fields, status):
    claude(home, **fields)
    (s,) = running()["sessions"]
    assert s["status"] == status and (s["seconds"] is None) == (status == "open")


def test_a_session_without_messages_has_no_page_yet(home):
    claude(home, sessionId="new", cwd=str(home), kind="bg")
    (s,) = running()["sessions"]
    assert (s["has_page"], s["title"], s["background"]) == (False, None, True)
    assert s["project"] == main.canonical_project(str(home))


def test_a_closed_session_is_left_out(home):
    claude(home, pid=GONE)
    assert running() == {"checked": True, "sessions": [], "unreadable": 0}


@pytest.mark.skipif(os.name != "nt", reason="start times are compared on Windows")
def test_a_process_number_used_again_is_not_the_session(home):
    claude(home, procStart="1")
    assert running()["sessions"] == []


def test_a_half_written_file(home):
    claude(home, tail='0}{"old": 1}')
    assert len(running()["sessions"]) == 1
    (home / f".claude/sessions/{ME}.json").write_text("")
    (home / f".claude/sessions/{GONE}.json").write_text("")
    (home / ".claude/sessions/other.json").write_text("{}")
    assert running() == {"checked": True, "sessions": [], "unreadable": 1}


MAIN, CHILD, HELPER, OLD = (f"0000000{n}-0000-4000-8000-000000000000" for n in range(1, 5))


def test_codex_is_only_ever_recent(home):
    def rollout(sid, age, **meta):
        f = home / f".codex/sessions/2026/01/01/rollout-2026-01-01T00-00-00-{sid}.jsonl"
        f.write_text(json.dumps({"type": "session_meta", "payload": {"id": sid, "cwd": "C:\\work\\two", **meta}}) + "\n")
        os.utime(f, (time.time() - age,) * 2)
    rollout(MAIN, 120), rollout(CHILD, 1), rollout(HELPER, 1, source={"subagent": "review"})
    rollout(OLD, rs.RECENT_SECONDS + 30)
    (s,) = running()["sessions"]
    assert (s["id"], s["status"], s["project"], s["has_page"]) == (MAIN, "recent", "C:/work/two", False)
    assert 119 <= s["seconds"] <= 125


def bell(tmp_path, monkeypatch):
    monkeypatch.setattr(main.notif, "TT_HOME", tmp_path)
    monkeypatch.setattr(main.notif, "_DB_PATH", tmp_path / "notifications.db")
    return lambda: [(n["title"], n["body"], n["href"]) for n in json.loads(ask("/notifications")[2])["notifications"]]


def test_the_bell_says_when_claude_waits_and_stops_when_answered(home, tmp_path, monkeypatch):
    seen = bell(tmp_path, monkeypatch)
    main.notif.emit("budget_alert", "budget:x", "Budget alert")
    waiting = {"status": "waiting", "waitingFor": "permission prompt"}
    claude(home, **waiting, statusUpdatedAt=time.time() * 1000)
    assert seen() == [("Budget alert", None, None)], "you are probably answering it right now"
    claude(home, **waiting, statusUpdatedAt=1_000)
    row = ("Claude needs your approval", "First request · one", "/sessions/known?agent=claude")
    assert seen() == seen() == [row, ("Budget alert", None, None)]
    main.notif.clear()
    assert seen() == [], "cleared stays cleared"
    claude(home, status="busy")
    assert seen() == []
    claude(home, status="waiting", statusUpdatedAt=2_000)
    assert seen() == [("Claude is waiting for your answer", *row[1:])], "the next question is news again"


def test_notifications_follow_the_data_folder():
    from tt_paths import data_dir
    assert main.notif._DB_PATH.parent == data_dir()
