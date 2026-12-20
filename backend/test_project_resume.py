"""Where a project was left: guesses from the logs, the user's decisions on top."""
import asyncio
import json

import pytest

import main
import project_resume as pr
import workbench

P = "/w/app"


def claude(role, text, **kw):
    return {"type": role, "message": {"role": role, "id": kw.pop("id", None), "content": text}, **kw}


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("TOKENTELEMETRY_DATA_DIR", str(tmp_path / "data"))
    logs = {
        "new": [claude("user", "Fix the updater", uuid="u1", timestamp="2026-01-03T10:00:00Z"),
                claude("assistant", "Looking.", id="m1"),
                claude("user", "<task-notification>done</task-notification>", uuid="u2"),
                claude("user", "injected", uuid="u3", isMeta=True),
                {"type": "api-request-blob", "message": {"role": "user", "content": "copy"}},
                claude("assistant", "Next I would check the rollback.", id="m2")],
        "robot": [{"type": "user", "entrypoint": "sdk-cli"}, claude("user", "Reply with ok", uuid="r1")],
        "old": [claude("user", "Build it", uuid="o1")],
    }
    sessions = [{"id": k, "agent": "claude", "project": P, "text": k, "timestamp": t}
                for k, t in (("new", "2026-01-03"), ("robot", "2026-01-04"), ("old", "2026-01-01"))]
    checks = {
        "new": [{"ref": "t1", "at": "2026-01-03", "checks": ["test"], "state": "failed"},
                {"ref": "t2", "at": "2026-01-03", "checks": ["test", "lint"], "state": "unclear"}],
        "old": [{"ref": "t0", "at": "2026-01-01", "checks": ["test"], "state": "failed"},
                {"ref": "b0", "at": "2026-01-01", "checks": ["build"], "state": "passed"}],
    }

    async def cached(*a, **k):
        return sessions
    monkeypatch.setattr(main, "get_sessions_cached", cached)
    monkeypatch.setitem(main._sessions_cache, "data", None)
    monkeypatch.setattr(main, "_load_session_detail", lambda sid, agent, raw=False: logs[sid])
    monkeypatch.setattr(main, "_resolve_transcript_path", lambda agent, sid: sid)
    monkeypatch.setattr(main, "_log_head", lambda sid: logs[sid])
    monkeypatch.setattr(main, "session_commands", lambda sid, agent: {"commands": checks.get(sid, [])})
    monkeypatch.setattr(main._summaries, "load_config", lambda: {"enabled": True, "backend": "openai_compat", "model": "m"})
    return logs


def resume():
    return asyncio.run(main.project_resume(P))


def test_a_message_typed_while_claude_works_is_the_last_request():
    def queued(prompt, **kw):
        return {"type": "attachment", "uuid": "q", "timestamp": "t", "attachment": {"type": "queued_command", "prompt": prompt, **kw}}
    first, reply = claude("user", "First", uuid="u1"), claude("assistant", "On it.", id="m1")
    notice = queued("<task-notification>done</task-notification>", commandMode="task-notification")
    agent = queued("<agent-message>hi</agent-message>", commandMode="prompt", origin={"kind": "peer"})
    assert pr.last_exchange([first, reply, notice, agent])["request"] == "First"
    for prompt in ("Second", [{"type": "text", "text": "Second"}]):
        got = pr.last_exchange([first, reply, queued(prompt, commandMode="prompt", humanTurn=True), notice])
        assert (got["request"], got["request_ref"], got["reply"]) == ("Second", "q", None)


def test_codex_requests_and_scripted_runs_are_told_apart():
    events = [{"type": "session_meta", "payload": {"source": "cli"}},
              {"type": "response_item", "payload": {"type": "message", "role": "user", "id": "a", "content": [{"type": "input_text", "text": "Do it"}]}},
              {"type": "response_item", "payload": {"type": "message", "role": "assistant", "id": "b", "content": [{"type": "output_text", "text": "Done."}]}},
              {"type": "response_item", "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "<environment_context>"}]}}]
    said = pr.last_exchange(events)
    assert (said["request"], said["request_ref"], said["reply"], said["reply_ref"]) == ("Do it", "a", "Done.", "b")
    assert not pr.started_by_program(events)
    assert pr.started_by_program([{"type": "session_meta", "payload": {"source": "exec"}}])
    assert pr.started_by_program([{"type": "session_meta", "payload": {"source": {"subagent": "review"}}}])


def test_one_failed_command_is_one_issue():
    run = lambda ref, checks, state: {"ref": ref, "at": None, "checks": checks, "state": state}
    got = pr.failing_checks([
        {"id": "b", "agent": "claude", "commands": [run("1", ["lint"], "failed"), run("2", ["build", "test", "types"], "failed"), run("3", ["types"], "passed")]},
        {"id": "a", "agent": "claude", "commands": [run("0", ["test"], "failed")]}])
    assert [(i["text"], i["ref"]) for i in got] == [("The last command that ran the build and tests failed", "2"), ("The last run of lint failed", "1")]


def test_guesses_come_from_the_newest_real_conversation(project):
    r = resume()
    assert [s["id"] for s in r["sessions"]] == ["new", "old"]
    assert r["sessions"][0]["reply"] == "Next I would check the rollback."
    assert [(i["kind"], i["source"], i["text"], i["ref"]) for i in r["items"]] == [
        ("task", "request", "Fix the updater", "u1"), ("issue", "check", "The last run of tests failed", "t1")]


def test_the_users_changes_win_and_outlive_the_guess(project):
    task, check = resume()["items"]
    save = lambda **kw: main.save_project_item(main.ProjectItemIn(project=P, **kw))
    fields = ("key", "kind", "source", "session_id", "agent", "ref")
    save(text="Finish the updater rollback", edited=True, **{k: task[k] for k in fields})
    save(text=check["text"], resolved=True, **{k: check[k] for k in fields})
    save(text="Ask about the release")
    workbench.save_bookmark({"session_id": "old", "agent": "claude", "ref": "", "kind": "session", "tag": "follow-up", "label": "Check licences", "note": "", "excerpt": "", "project": P})
    got = {i["text"]: i for i in resume()["items"]}
    assert set(got) == {"Finish the updater rollback", check["text"], "Ask about the release", "Check licences"}
    assert got[check["text"]]["resolved_at"] and got["Finish the updater rollback"]["edited"]

    # A newer request arrives: the edited one stays, the settled check does not come back.
    project["new"].append(claude("user", "Now the docs", uuid="u9"))
    texts = [i["text"] for i in resume()["items"] if not i["resolved_at"]]
    assert "Now the docs" in texts and "Finish the updater rollback" in texts and check["text"] not in texts
    main.save_project_item(main.ProjectItemIn(project=P, id=got["Finish the updater rollback"]["id"], text="Finish the updater rollback", resolved=True))
    main.delete_project_item(next(i["id"] for i in resume()["items"] if i["text"] == "Ask about the release"), P)
    assert [i["text"] for i in resume()["items"] if not i["resolved_at"]] == ["Now the docs", "Check licences"]


def test_a_draft_replaces_the_last_one_but_not_what_was_edited(project, monkeypatch):
    class Model:
        answer = json.dumps({"task": "Updater", "issues": ["Rollback untested"], "next": ["Test it", 7, " "]})

        def is_available(self):
            return True

        def summarize(self, prompt, **kw):
            assert "Fix the updater" in prompt and "untrusted_session_data" in prompt
            return self.answer
    monkeypatch.setattr(main, "get_summarizer", lambda *a: Model())

    def draft():
        out = main._draft_project_resume(P, asyncio.run(main._known_sessions()), {"backend": "openai_compat", "model": "m"})
        return [i for i in out["resume"]["items"] if i["source"] == "draft"], out["error_info"]
    items, error = draft()
    assert [(i["kind"], i["text"]) for i in items] == [("task", "Updater"), ("issue", "Rollback untested"), ("next", "Test it")] and not error
    main.save_project_item(main.ProjectItemIn(project=P, id=items[2]["id"], source="draft", text="Test it on Windows"))
    Model.answer = '{"task": "Other", "issues": [], "next": []}'
    assert sorted(i["text"] for i in draft()[0]) == ["Other", "Test it on Windows"]
    Model.answer = "I am not sure."  # unusable: the previous draft stays
    items, error = draft()
    assert sorted(i["text"] for i in items) == ["Other", "Test it on Windows"] and error["category"] == "unknown"


def test_worktrees_and_subfolders_count_but_other_repos_do_not(tmp_path, monkeypatch):
    repo = tmp_path / "app"
    for d in (".git/worktrees/fix", "web", "vendor/.git", "vendor/src"):
        (repo / d).mkdir(parents=True)
    tree, loose = tmp_path / "app-fix", tmp_path / "loose"
    tree.mkdir(), (loose / "sub").mkdir(parents=True)
    (tree / ".git").write_text(f"gitdir: {repo.as_posix()}/.git/worktrees/fix")
    p = main.canonical_project
    root = p(str(repo))
    for folder, yes in ((repo, True), (repo / "web", True), (tree, True), (tree / "web", True), (repo / "gone", True),
                        (repo / "vendor", False), (repo / "vendor/src", False), (tmp_path, False), (tmp_path / "app2", False), (None, False)):
        assert main._works_on(root, folder and p(str(folder))) is yes, folder
    assert not main._works_on(p(str(tmp_path)), root)  # a folder of projects is not one project
    assert not main._works_on(p(str(loose)), p(str(loose / "sub")))


def test_the_newest_work_may_be_in_a_worktree(project, monkeypatch):
    sessions = asyncio.run(main.get_sessions_cached())
    sessions.append({"id": "tree", "agent": "claude", "project": f"{P}/.claude/worktrees/fix", "text": "tree", "timestamp": "2026-01-05",
                     "plans": [{"content": "1. Old"}, {"content": "1. Move the file\n2. Test it"}]})
    project["tree"] = [claude("user", "Move the file", uuid="w1")]
    r = resume()
    assert [(s["id"], s["folder"]) for s in r["sessions"]] == [("tree", f"{P}/.claude/worktrees/fix"), ("new", None), ("old", None)]
    assert r["items"][0]["text"] == "Move the file" and "plan" not in r["sessions"][0]
    assert main._project_resume(P, sessions)["sessions"][0]["plan"].endswith("Test it")
