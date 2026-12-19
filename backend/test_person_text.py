"""Summaries, chat, Recall and "Where you left off" read the same messages from a log."""
import project_resume
import summaries

PASTE = '<pasted_content id="a1">\n<div>It broke</div>\n</pasted_content id="a1">\nWhat happened?'


def said(text, **kw):
    return {"type": "user", "uuid": "u", "message": {"role": "user", "content": text}, **kw}


def queued(prompt, **kw):
    return {"type": "attachment", "uuid": "q", "attachment": {"type": "queued_command", "prompt": prompt, **kw}}


CALL = {"role": "assistant", "content": [{"type": "text", "text": "On it."}, {"type": "tool_use", "name": "Bash", "input": {"command": "ls"}}]}
LOG = [
    said("First"),
    {"type": "assistant", "message": CALL},
    {"type": "api-request-blob", "message": {"role": "user", "content": "First"}},
    {"type": "api-request-blob", "message": CALL},
    queued("Also this", humanTurn=True),
    queued([{"type": "text", "text": "With a picture"}, {"type": "image"}], humanTurn=True),
    queued("<task-notification>done</task-notification>"),
    queued("From another agent", origin={"kind": "peer"}),
    said("<command-name>/clear</command-name>"),
    said(PASTE),
]
MINE = ["First", "Also this", "With a picture", "<div>It broke</div>\n\nWhat happened?"]


def test_chunks_hold_every_message_once():
    chunks = summaries.build_chunks(LOG)
    assert [c["text"] for c in chunks if c["kind"] == "user"] == MINE
    assert [c["turn"] for c in chunks if c["kind"] == "user"] == [1, 2, 3, 4]
    assert len([c for c in chunks if c["kind"] == "tool"]) == len([c for c in chunks if c["kind"] == "assistant"]) == 1


def test_a_brief_counts_turns_and_tools_once():
    brief = summaries.condense_for_focus(LOG, {})
    assert (brief["user_turns"], brief["tools"], brief["intent"]) == (4, {"Bash": 1}, "First")
    assert brief["user_messages"] == MINE


def test_a_message_that_starts_with_a_paste_is_the_last_request():
    assert project_resume.last_exchange(LOG)["request"] == MINE[-1]
    assert project_resume.last_exchange(LOG[:-1])["request"] == "With a picture"
