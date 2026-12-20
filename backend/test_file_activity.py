"""Per-file activity: what counts as this file, and which links stay uncertain."""
import asyncio
import json

import pytest
from fastapi import HTTPException

import file_activity as fa
import main

ROOT = r"C:\Users\dev\Documents\my-shop"
CART = "C:/Users/dev/Documents/my-shop/src/cart.ts"


def use(ref, name, at, **args):
    return {"type": "assistant", "timestamp": at, "cwd": ROOT, "message": {"content": [{"type": "tool_use", "id": ref, "name": name, "input": args}]}}


def result(ref, at, text="ok", error=False):
    return {"type": "user", "timestamp": at, "message": {"content": [{"type": "tool_result", "tool_use_id": ref, "content": text, "is_error": error}]}}


def rows(events, target=CART):
    return [(r["ref"], r["action"], r["state"], r["link"]) for r in fa.for_file(fa.collect(events), target)]


def test_changes_reads_and_the_check_after_them():
    events = [
        use("r1", "Read", "01", file_path=ROOT + r"\src\cart.ts"), result("r1", "01"),
        use("t0", "Bash", "02", command="npm test"), result("t0", "02", "3 passed"),  # before any change
        use("e1", "Edit", "03", file_path="/c/Users/dev/Documents/my-shop/src/cart.ts"), result("e1", "03"),
        use("e2", "Edit", "04", file_path=ROOT + r"\src\cart.ts"), result("e2", "04", "no match", True),
        use("e3", "Edit", "05", file_path=ROOT + r"\src\other.ts"), result("e3", "05"),
        use("t1", "Bash", "06", command="npm test"), result("t1", "06", "1 failed"),
        use("t2", "Bash", "07", command="npm test"), result("t2", "07", "3 passed"),  # nothing changed since t1
        use("w1", "Write", "08", file_path=ROOT + r"\src\cart.ts"),  # the log ends here
    ]
    assert rows(events) == [
        ("r1", "read", "done", "recorded"), ("e1", "changed", "done", "recorded"), ("e2", "changed", "failed", "recorded"),
        ("t1", "check", "failed", "after_change"), ("w1", "changed", "no_result", "recorded"),
    ]


def test_commands_name_the_file_exactly_or_only_maybe():
    def link(command):
        found = rows([use("b", "Bash", "01", command=command), result("b", "01")])
        return found[0][3] if found else None
    assert link("git diff src/cart.ts") == "named"
    assert link(r'type "C:\Users\dev\Documents\my-shop\src\cart.ts"') == "named"
    assert link("sed -n 1,5p /c/Users/dev/Documents/my-shop/src/cart.ts") == "named"
    long = fa.for_file(fa.collect([use("b", "Bash", "01", command="cd src\ncat cart.ts")]), CART)[0]
    assert (long["text"], long["state"]) == ("cat cart.ts", "no_result")
    assert link("cd src && cat cart.ts") == "same_name"
    assert link("cat src/shopping-cart.ts old/cart.ts E:/copy/src/cart.ts") is None


def test_a_failing_check_that_reports_the_file_is_exact():
    events = [use("t", "Bash", "01", command="npx tsc --noEmit"), result("t", "01", "Exit code 2\nsrc/cart.ts(14,3): error TS2322: no", True)]
    row = fa.for_file(fa.collect(events), CART)[0]
    assert (row["link"], row["line"], row["state"]) == ("reported", 14, "failed")


def test_codex_patches_old_and_new():
    meta = {"type": "session_meta", "payload": {"cwd": ROOT}}
    call = {"timestamp": "01", "payload": {"type": "custom_tool_call", "call_id": "c1", "name": "apply_patch",
                                           "input": "*** Begin Patch\n*** Update File: src/cart.ts\n@@\n-a\n+b\n*** End Patch"}}
    assert rows([meta, call]) == [("c1", "changed", "no_result", "recorded")]
    done = {"timestamp": "02", "payload": {"type": "item_completed", "item": {"type": "FileChange", "status": "completed", "changes": {ROOT + r"\src\cart.ts": {"type": "update"}}}}}
    assert rows([meta, call, done]) == [("c1", "changed", "done", "recorded")]


def test_only_files_in_the_project_are_accepted():
    assert fa.inside(ROOT, "src/cart.ts") == CART
    assert fa.inside(ROOT, r"c:\users\DEV\documents\my-shop\src\cart.ts")
    for outside in ("../secrets.txt", "src/../../x", r"C:\Windows\win.ini", "/etc/passwd", ".", r"C:\Users\dev\Documents\my-shop-2\a.ts", r"\\server\share\a"):
        assert fa.inside(ROOT, outside) is None
    assert fa.inside("/home/dev/app", "/home/dev/app/a.py") == "/home/dev/app/a.py"
    assert fa.inside("/home/dev/app", "/home/dev/App/a.py") is None


def test_the_list_counts_files_once_and_skips_failed_changes():
    log = fa.collect([
        use("e1", "Edit", "01", file_path=ROOT + r"\src\cart.ts"), result("e1", "01"),
        use("r1", "Read", "02", file_path="c:/users/dev/documents/my-shop/src/cart.ts"), result("r1", "02"),
        use("e2", "Edit", "03", file_path=ROOT + r"\src\b.ts"), result("e2", "03", "no", True),
        use("e3", "Edit", "04", file_path=r"C:\elsewhere\c.ts"), result("e3", "04"),
    ])
    assert fa.files([("s1", log), ("s2", log)], ROOT) == [
        {"path": CART, "changed": 2, "unconfirmed": 0, "read": 2, "last_at": "02", "last_changed_at": "01", "sessions": 2}]


def test_the_endpoint_refuses_other_places_and_says_what_it_could_not_read(monkeypatch):
    project = "C:/Users/dev/Documents/my-shop"
    sessions = [{"id": "s1", "agent": "claude", "project": project, "timestamp": "2026-01-02"}, {"id": "s2", "agent": "claude", "project": project, "timestamp": "2026-01-01"},
                {"id": "s3", "agent": "gemini", "project": project}, {"id": "s4", "agent": "claude", "project": project, "usage_missing": "transcript_gone"}]

    async def known():
        return sessions

    def log(session_id, _agent):
        if session_id == "s2":
            raise OSError("locked")
        return fa.collect([use("e1", "Edit", "01", file_path=ROOT + r"\src\cart.ts"), result("e1", "01")])

    monkeypatch.setattr(main, "_known_sessions", known)
    monkeypatch.setattr(main, "_file_log", log)
    got = asyncio.run(main.project_file_activity(ROOT, "src/cart.ts", 40))
    assert [(s["id"], s["item_count"]) for s in got["sessions"]] == [("s1", 1)]
    assert got["coverage"] == {"checked": 1, "total": 2, "unreadable": 1, "log_gone": 1, "other_agents": {"gemini": 1}}
    for project_path, path, status in ((ROOT, "../x", 400), (ROOT, "a\0b", 400), (r"C:\other", "a.ts", 404)):
        with pytest.raises(HTTPException) as refused:
            asyncio.run(main.project_file_activity(project_path, path, 40))
        assert refused.value.status_code == status


def test_work_from_a_folder_above_counts_when_it_names_the_file(monkeypatch):
    sessions = [{"id": "own", "agent": "claude", "project": "C:/Users/dev/Documents/my-shop", "timestamp": "2026-01-01"},
                {"id": "above", "agent": "claude", "project": "C:/Users/dev/Documents", "timestamp": "2026-01-02"},
                {"id": "maybe", "agent": "claude", "project": "C:/", "timestamp": "2026-01-03"},
                {"id": "beside", "agent": "claude", "project": "C:/Users/dev/Doc", "timestamp": "2026-01-04"}]

    async def known():
        return sessions

    def log(session_id, _agent):
        if session_id == "maybe":  # only a file of the same name
            return fa.collect([use("m1", "Bash", "01", command="cat src/cart.ts") | {"cwd": "C:/other"}, result("m1", "01")])
        return fa.collect([use("e1", "Edit", "01", file_path=ROOT + r"\src\cart.ts"), result("e1", "01")])

    monkeypatch.setattr(main, "_known_sessions", known)
    monkeypatch.setattr(main, "_file_log", log)
    got = asyncio.run(main.project_file_activity(ROOT, "src/cart.ts", 40))
    assert [s["id"] for s in got["sessions"]] == ["own", "above"]
    assert got["coverage"]["checked"] == got["coverage"]["total"] == 3
    assert asyncio.run(main.project_files(ROOT, 40))["files"][0]["sessions"] == 2
    sessions.pop(0)  # nobody started in the project itself
    assert [s["id"] for s in asyncio.run(main.project_file_activity(ROOT, "src/cart.ts", 40))["sessions"]] == ["above"]


def test_the_other_working_copies_are_named_not_mixed_in(tmp_path, monkeypatch):
    repo, beside = tmp_path / "shop", tmp_path / "shop-next"
    (repo / ".git" / "worktrees" / "next").mkdir(parents=True)
    (repo / "web").mkdir()
    (beside / "web").mkdir(parents=True)
    (beside / ".git").write_text(f"gitdir: {repo / '.git' / 'worktrees' / 'next'}")
    (tmp_path / "other" / ".git").mkdir(parents=True)
    path = {k: main.canonical_project(str(v)) for k, v in {
        "repo": repo, "web": repo / "web", "beside": beside, "beside_web": beside / "web", "other": tmp_path / "other",
        "gone": repo / ".claude" / "worktrees" / "gone"}.items()}
    sessions = [{"id": k, "agent": "claude", "project": path.get(k, k), "timestamp": "2026-01-01"} for k in (*path, "unknown")]

    async def known():
        return sessions
    monkeypatch.setattr(main, "_known_sessions", known)
    monkeypatch.setattr(main, "_file_log", lambda session_id, _agent: fa.collect(
        [use("e1", "Edit", "01", file_path=str(beside / "a.ts")), result("e1", "01")] if session_id == "beside" else []))

    def copies(project, name="a.ts"):
        got = asyncio.run(main.project_file_activity(project, name, 40))
        return len(got["sessions"]), [(c["project"], c["session_count"]) for c in got["copies"]]
    assert copies(path["repo"]) == (0, [(path["beside"], 2), (path["gone"], 1)])
    assert copies(path["beside"]) == (1, [(path["repo"], 2), (path["gone"], 1)])
    assert copies(path["web"]) == (0, []) and copies(path["other"]) == (0, [])
    sessions[:] = [s for s in sessions if s["id"] == "beside"]  # nobody worked in the main folder
    assert asyncio.run(main.project_files(path["repo"], 40))["copies"] == [{"project": path["beside"], "session_count": 1}]


def test_a_windows_path_in_a_codex_patch_is_not_cut_at_a_folder_starting_with_n():
    path = r"C:\Users\dev\new\next.md"
    plain = f"*** Begin Patch\n*** Update File: {path}\n@@\n-a\n+b\n*** End Patch"
    script = f"const patch = {json.dumps(plain)}; await tools.apply_patch(patch);"
    for text in (plain, script, json.dumps({"command": ["apply_patch", plain]})):
        assert fa._patched(text) == [path]
    assert fa._patched("*** Begin Patch\r\n*** Add File: src/a.ts\r\n+x\r\n*** Delete File: src/b.ts\r\n") == ["src/a.ts", "src/b.ts"]
