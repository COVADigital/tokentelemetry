"""Session titles: what was asked, not the setup around it or the first command.

Run: pytest backend/test_session_titles.py
"""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import main  # noqa: E402
from test_codex_sites import scan_env  # noqa: E402,F401
from test_codex_usage_records import _jl, _meta, _scan, _write  # noqa: E402

TS = "2026-08-05T10:00:01Z"


def _user(*texts):
    return _jl("response_item", TS, type="message", role="user",
               content=[{"type": "input_text", "text": t} for t in texts])


SETUP = _user("# AGENTS.md instructions for /Users/dev/code/app", "<environment_context>\n  <cwd>/Users/dev</cwd>")


@pytest.mark.parametrize("lines, title", [
    (SETUP + _user("Fix the\nheader") + _user("Now the footer"), "Fix the header"),
    (SETUP + _user('<image name=[Image #1] path="a.png">', "</image>", "[Image #1] What colour is this?"), "[Image #1] What colour is this?"),
    (_user("<user_action>\n  <action>review</action>\n  <results>Fine.</results>"), "Code review"),
    (_jl("event_msg", TS, type="user_message", message="Older Codex") + _user("Older Codex"), "Older Codex"),
    (SETUP, None),
])
def test_codex_title_is_the_first_thing_asked(scan_env, lines, title):
    _write(scan_env, _meta() + lines)
    assert _scan()[0]["text"] == title
    assert _scan()[0]["text"] == title  # and the same from the cache


def test_claude_title_is_not_the_first_command(scan_env, monkeypatch):
    claude = scan_env / ".claude"
    monkeypatch.setattr(main, "CLAUDE_DIR", claude)
    (claude / "projects" / "app").mkdir(parents=True)
    paste = "[Pasted text #1 +46 lines]"
    typed = [("e", paste), ("e", "approve"), ("f", paste), ("f", "Now the footer"), ("g", paste), ("a", "/resume"), ("a", "Fix the header"), ("b", "/usage"), ("c", "/resume"), ("d", "/review the header")]
    (claude / "history.jsonl").write_text("".join(
        json.dumps({"sessionId": s, "display": d, "timestamp": 1786000000000, "project": "/Users/dev/code/app"}) + "\n" for s, d in typed), encoding="utf-8")
    (claude / "projects" / "app" / "c.jsonl").write_text(json.dumps(
        {"type": "user", "cwd": "/Users/dev/code/app", "message": {"role": "user", "content": "From the transcript"}}) + "\n", encoding="utf-8")
    (claude / "projects" / "app" / "e.jsonl").write_text(json.dumps(
        {"type": "user", "cwd": "/Users/dev/code/app", "message": {"role": "user", "content": '<pasted_content id="1">\nFinish the\nlinks page\n</pasted_content>'}}) + "\n", encoding="utf-8")
    titles = {s["id"]: s["display"] for s in main._scan_sessions_sync() if s["agent"] == "claude"}
    assert titles == {"a": "Fix the header", "b": "/usage", "c": "From the transcript", "d": "/review the header",
                      "e": "Finish the links page", "f": "Now the footer", "g": paste}
