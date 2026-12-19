"""Where a project was left: the last request, and checks that still fail.

Everything here is read from the logs and is only a guess at what matters, so
each item says what it came from. The user's corrections live in ``workbench``.
"""
from __future__ import annotations

import re
from itertools import islice
from typing import Any, Dict, Iterable, List

import summaries

CHECK_NAME = {"test": "tests", "types": "the type check", "lint": "lint", "build": "the build"}


def _is_request(event: Dict[str, Any], text: str) -> bool:
    """A message the user typed, not a tool result, notification or command echo."""
    return bool(text) and not event.get("isMeta") and not event.get("isCompactSummary") \
        and not text.startswith(("<", "Caveat:", "# AGENTS.md", "[Request interrupted", "Another Claude session sent a message"))


def last_exchange(events: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """The last request and whatever the agent last said after it."""
    out: Dict[str, Any] = {"request": None, "request_at": None, "request_ref": None, "request_link": None, "reply": None, "reply_at": None, "reply_ref": None}
    for ev in events:
        if ev.get("type") == "api-request-blob":  # Claude's copy of a request it sent
            continue
        payload = ev.get("payload") if isinstance(ev.get("payload"), dict) else {}
        role, content = summaries._content_of(ev)
        # What the user types while Claude works is logged as an attachment, like notices from programs.
        typed = ev.get("attachment") if isinstance(ev.get("attachment"), dict) else {}
        typed = typed if typed.get("type") == "queued_command" and typed.get("humanTurn") is True else {}
        if typed:
            role, content = "user", typed.get("prompt")
        if payload.get("type") == "message":  # Codex keeps the role inside
            role = payload.get("role")
        if role not in ("user", "assistant"):
            continue
        text = summaries._text_blocks(content).strip() or _codex_text(content)
        ref = ev.get("uuid") if role == "user" else (ev.get("message") or {}).get("id")
        ref, at = ref or payload.get("id"), ev.get("timestamp") or ev.get("normalized_timestamp")
        if role == "user" and (text if typed else _is_request(ev, text)):
            # The session page has no record of a message typed meanwhile, so link to the reply it came after.
            link = out["reply_ref"] or out["request_link"] if typed else ref
            out = {"request": text, "request_at": at, "request_ref": ref, "request_link": link, "reply": None, "reply_at": None, "reply_ref": None}
        elif role == "assistant" and text:
            out.update(reply=text, reply_at=at, reply_ref=ref)
    return out


def _codex_text(content: Any) -> str:
    if not isinstance(content, list):
        return ""
    return "\n".join(str(b.get("text") or "") for b in content
                     if isinstance(b, dict) and b.get("type") in ("input_text", "output_text")).strip()


def started_by_program(events: Iterable[Dict[str, Any]]) -> bool:
    """True for a run a script or another agent started, going by what the agent recorded."""
    for ev in islice(events, 40):
        payload = ev.get("payload") if isinstance(ev.get("payload"), dict) else {}
        if ev.get("type") == "session_meta":
            return payload.get("source") == "exec" or isinstance(payload.get("source"), dict)
        if ev.get("entrypoint"):
            return str(ev["entrypoint"]).startswith("sdk")
    return False


def failing_checks(sessions: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Checks whose latest clear result, newest session first, is a failure."""
    out, settled = [], set()
    for s in sessions:
        for c in reversed(s["commands"]):
            if c["state"] not in ("passed", "failed"):
                continue
            new = [k for k in c["checks"] if k not in settled]
            settled.update(new)
            if new and c["state"] == "failed":
                names = [CHECK_NAME[k] for k in new]
                # One command can run several checks, and the log only says the command failed.
                text = f"The last run of {names[0]} failed" if len(c["checks"]) == 1 else \
                    f"The last command that ran {', '.join(names[:-1])}{' and ' if names[1:] else ''}{names[-1]} failed"
                ref = f"{c['subagent']}/{c['ref']}" if c.get("subagent") else c["ref"]
                out.append({"key": f"check:{s['id']}:{c['ref']}", "kind": "issue", "source": "check", "text": text,
                            "session_id": s["id"], "agent": s["agent"], "ref": ref, "at": c["at"]})
    return out


def first_lines(text: str, limit: int = 280) -> str:
    text = " ".join(re.sub(r"\*\*|`+|^#+ ", "", text, flags=re.M).split())  # plain text, not Markdown
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


def merge(found: List[Dict[str, Any]], stored: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """What the logs suggest, with the user's edits and decisions on top."""
    by_key = {r["key"]: r for r in stored if r["key"]}
    out = []
    for f in found:
        r = by_key.pop(f["key"], None)
        out.append({"id": None, "edited": False, "resolved_at": None, **f,
                    **({k: r[k] for k in ("id", "text", "edited", "resolved_at")} if r else {})})
    for r in stored:
        # An edited guess stays once the logs move on. An untouched one goes.
        if not r["key"] or (r["key"] in by_key and r["edited"]):
            out.append({**r, "at": r["recorded_at"]})
    return out


DRAFT_PROMPT = """Work out where this project was left, for the developer returning to it.
Reply with ONLY a JSON object, no markdown fence, exactly this shape:
{"task": "<one sentence: what was being worked on last>",
 "issues": ["<something the material says is broken, blocked or undecided>"],
 "next": ["<a next step the material supports>"]}
Use at most 4 issues and 4 next steps, one short sentence each. Use an empty
list when the material does not support any. Do not claim that something is
finished or works unless the material says it was checked."""


def parse_draft(raw: str) -> List[Dict[str, str]]:
    """The model's answer as items, or ValueError when it isn't the JSON asked for."""
    import json
    start, end = raw.find("{"), raw.rfind("}")
    data = json.loads(raw[start:end + 1] if start != -1 else raw)
    if not isinstance(data, dict):
        raise ValueError("not an object")
    items = [("task", [data.get("task")]), ("issue", data.get("issues")), ("next", data.get("next"))]
    out = [{"kind": kind, "text": first_lines(t, 400)} for kind, texts in items
           for t in (texts if isinstance(texts, list) else [])[:4] if isinstance(t, str) and t.strip()]
    if not out:
        raise ValueError("no items")
    return out
