"""Following a session that is still running: only what its log gained is read and sent."""
import asyncio
import json

import pytest
from fastapi import HTTPException

import main

SID = "0a1b2c3d-1111-2222-3333-444455556666"


def line(n, **kw):
    return json.dumps({"type": "user", "uuid": f"u{n}", "timestamp": f"2026-01-01T00:00:{n:02d}Z", "message": {"content": f"caf\u00e9 {n}"}, **kw}, ensure_ascii=False)


@pytest.fixture
def log(tmp_path, monkeypatch):
    path = tmp_path / "projects" / "app" / f"{SID}.jsonl"
    path.parent.mkdir(parents=True)
    monkeypatch.setattr(main, "CLAUDE_DIR", tmp_path)
    monkeypatch.setattr(main, "_SESSION_DETAIL_CACHE", {})
    return path


def write(path, text, mode="ab"):
    with open(path, mode) as f:
        f.write(text.encode("utf-8"))


def ids(after):
    got = asyncio.run(main.get_new_records(SID, "claude", after))
    return got["total"], [e["uuid"] for e in got["events"]]


def test_only_what_the_log_gained_is_parsed_and_sent(log, monkeypatch):
    write(log, line(1) + "\n" + line(2) + "\n")
    assert ids(0) == (2, ["u1", "u2"])
    parsed = []
    loads = json.loads
    monkeypatch.setattr(main.json, "loads", lambda s, *a, **k: (parsed.append(s), loads(s, *a, **k))[1])
    assert ids(2) == (2, []) and parsed == []
    write(log, line(3) + "\r\n" + line(4) + "\n")
    assert ids(2) == (4, ["u3", "u4"]) and len(parsed) == 2
    monkeypatch.undo()


@pytest.mark.parametrize("split", [5, -1, None])
def test_a_line_still_being_written_comes_once_and_whole(log, split):
    write(log, line(1) + "\n")
    assert ids(0)[0] == 1
    half = line(2).encode("utf-8")
    with open(log, "ab") as f:
        f.write(half[:split])
    seen = ids(1)[1]
    assert seen == ([] if split else ["u2"])  # a whole record may lack only its line end
    with open(log, "ab") as f:
        f.write((b"" if split is None else half[split:]) + b"\n")
    write(log, line(3) + "\n")
    assert ids(0) == (3, ["u1", "u2", "u3"])
    assert main._parse_session_jsonl_cached(log)[1]["message"]["content"] == "caf\u00e9 2"


def test_a_rewritten_log_is_read_again_from_the_start(log):
    write(log, line(1) + "\n" + line(2) + "\n")
    assert ids(0)[0] == 2
    write(log, "".join(line(n) + "\n" for n in (7, 8, 9)), "wb")
    assert ids(0) == (3, ["u7", "u8", "u9"])
    write(log, line(5) + "\n", "wb")
    assert ids(3) == (1, [])


def test_other_agents_and_unknown_sessions_are_refused(log):
    for sid, agent in ((SID, "gemini"), (SID, "claude")):
        with pytest.raises(HTTPException) as e:
            asyncio.run(main.get_new_records(sid, agent, 0))
        assert e.value.status_code == 404
