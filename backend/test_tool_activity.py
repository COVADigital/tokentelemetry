"""Checks read from session logs: only a recorded result counts as a pass."""
import pytest

import main
import tool_activity as ta

T0, T1 = "2026-01-01T10:00:00Z", "2026-01-01T10:00:12Z"


def claude(command, output=None, error=False, meta=None, **args):
    call = {"type": "assistant", "timestamp": T0, "cwd": "/work/app", "message": {"content": [
        {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": command, **args}}]}}
    copy = {"type": "api-request-blob", "message": call["message"]}
    result = {"type": "user", "timestamp": T1, "toolUseResult": meta, "message": {"content": [
        {"type": "tool_result", "tool_use_id": "t1", "content": output, "is_error": error}]}}
    got = ta.commands([call, copy] + ([result] if output is not None else []))
    assert len(got) == 1  # the saved request copy is not a second run
    return got[0]


@pytest.mark.parametrize("command,kinds", [
    ("npx tsc --noEmit", ["types"]),
    ("cd web && CI=1 npm run test:unit -- a.test.ts", ["test"]),
    ("./venv/Scripts/python.exe -m pytest backend -q", ["test"]),
    ("npm --prefix web run build && npm run lint", ["build", "lint"]),
    ("node --test out/a.test.js", ["test"]),
    ("grep -rn pytest docs", []),
    ("git commit -m 'npm test passes'", []),
    ("npx prettier --write src", []),
    ("grep -nE 'lint|pytest|npm (run|test)|tsc' README.md", []),
    ('rg "build|pytest" && npm test', ["test"]),
    ("bash -lc 'cd app && pytest -q'", ["test"]),
    ('powershell -Command "cd app; npm run lint"', ["lint"]),
    ('"C:\\Tools\\Python\\python.exe" -m pytest', ["test"]),
    ('echo "result: $(npm test)"', ["test"]),
    ("python -m pytest --version; ls", []),
    ("cat > run.sh <<'EOF'\nnpm test\nEOF\nls", []),
])
def test_what_counts_as_a_check(command, kinds):
    assert ta.check_kinds(command) == kinds


def test_the_title_starts_at_the_check():
    assert claude("cd /work/app; X=1\ncat > a <<'E'\npytest\nE\nnpm run build 2>&1 | tail -4\nls", "")["title"] == "npm run build 2>&1 | tail -4"


@pytest.mark.parametrize("command,output,state", [
    ("pytest -q", "5 passed in 1s", "passed"),
    ("npx tsc --noEmit", "", "passed"),
    ("pytest -q | tail -3", "2 failed, 5 passed in 1s", "failed"),
    ("pytest -q | tail -3", "5 passed in 1s", "passed"),
    ("pytest -q | head -3", "collecting", "unclear"),       # exit code is head's
    ("npx tsc --noEmit; echo done", "done", "unclear"),
    ("npx tsc --noEmit | tail", "src/a.ts(3,5): error TS2304: x", "failed"),
    ("npm run lint; npm test", "5 passed", "unclear"),      # tests passed, lint unknown
    ("set -o pipefail; pytest | tail -1", "ok", "passed"),
    ("npm test || true", "boom", "unclear"),
    ("ls", "a.txt", "finished"),
])
def test_exit_zero_is_not_always_a_pass(command, output, state):
    assert claude(command, output)["state"] == state


def test_claude_states():
    failed = claude("pytest", "Exit code 1\nFAILED tests/test_a.py:12: assert\n1 failed, 3 passed", error=True)
    assert (failed["state"], failed["exit_code"]) == ("failed", 1)
    assert failed["counts"] == {"failed": 1, "passed": 3}
    assert failed["locations"] == [{"path": "tests/test_a.py", "line": 12}]
    assert (failed["ref"], failed["cwd"], failed["seconds"]) == ("t1", "/work/app", 12.0)
    assert claude("pytest")["state"] == "no_result"
    assert claude("pytest", "Permission to use Bash was denied", error=True)["state"] == "not_run"
    assert claude("pytest", "Command running in background with ID: x", run_in_background=True)["state"] == "background"
    assert claude("pytest", "partial", meta={"interrupted": True})["state"] == "stopped"
    # A program printing these words is not an exit code.
    assert claude("docker logs x", "worker exited with code 3")["exit_code"] is None


def test_codex_uses_the_exit_code_it_recorded():
    def ev(**payload):
        return {"timestamp": T0, "payload": payload}
    item = {"type": "CommandExecution", "command": ["sh", "-c", "npm test"], "cwd": "file:///C:/work/app",
            "status": "failed", "exit_code": 2, "aggregated_output": "\x1b[31m1 failed\x1b[0m", "duration": {"secs": 3, "nanos": 0}}
    new = ta.commands([ev(type="custom_tool_call", call_id="c1", name="exec", input="js"),
                       ev(type="item_completed", item=item),
                       ev(type="custom_tool_call_output", call_id="c1", output="Script completed")])
    assert [(c["ref"], c["state"], c["exit_code"], c["seconds"], c["cwd"], c["counts"]) for c in new] == [
        ("c1", "failed", 2, 3.0, "C:/work/app", {"failed": 1})]
    old = ta.commands([ev(type="function_call", call_id="c2", name="shell", arguments='{"command":["bash","-lc","npm test"]}'),
                       ev(type="function_call_output", call_id="c2", output="Process exited with code 0\nOutput:\n3 passing")])
    assert (old[0]["state"], old[0]["exit_code"], old[0]["counts"]) == ("passed", 0, {"passed": 3})


def test_endpoint_includes_subagents_and_admits_unread_formats(tmp_path, monkeypatch):
    import json
    monkeypatch.setattr(main, "CLAUDE_DIR", tmp_path)
    proj = tmp_path / "projects" / "p"
    sub = proj / "s1" / "subagents"
    sub.mkdir(parents=True)
    def line(i, at, cmd):
        return json.dumps({"type": "assistant", "timestamp": at, "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": i, "name": "Bash", "input": {"command": cmd}}]}}) + "\n"
    (proj / "s1.jsonl").write_text(line("a", T1, "npm test"))
    (sub / "agent-abc.jsonl").write_text(line("b", T0, "npm run build"))
    got = main.session_commands("s1", "claude")["commands"]
    assert [(c["ref"], c.get("subagent")) for c in got] == [("b", "abc"), ("a", None)]
    assert main.session_commands("x", "copilot")["supported"] is False
