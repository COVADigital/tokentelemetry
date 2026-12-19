"""Recorded folder and branch, kept apart from what is on disk now."""
import session_folder as sf


def test_claude_records_branch_and_folder_per_event_codex_once():
    claude = [{"cwd": "/w/app", "gitBranch": "main"}, {"cwd": "/w/app/web", "gitBranch": "feat/a"}, {"cwd": "/w/app", "gitBranch": "main"}]
    assert sf.recorded(claude) == {"folders": ["/w/app", "/w/app/web"], "branches": ["main", "feat/a"], "commit": None, "at_start_only": False}
    codex = [{"type": "session_meta", "payload": {"cwd": "/w/app", "git": {"branch": "dev", "commit_hash": "abc", "repository_url": "https://secret@host/x"}}},
             {"type": "turn_context", "payload": {"cwd": "/w/other"}}]
    got = sf.recorded(codex)
    assert (got["folders"], got["branches"], got["commit"], got["at_start_only"]) == (["/w/app", "/w/other"], ["dev"], "abc", True)
    assert "secret" not in str(got)


def test_a_missing_worktree_is_missing_not_replaced(tmp_path):
    repo = tmp_path / "app"
    gone = repo / ".claude" / "worktrees" / "fix"
    (repo / ".git").mkdir(parents=True)
    got = sf.look(str(gone))
    assert (got["status"], got["path"], got["branch_now"]) == ("missing", str(gone), None)
    assert (got["worktree_of"], got["by_path"]) == (str(repo), True)
    assert sf.look(str(tmp_path / "nowhere"))["worktree_of"] is None


def test_branch_now_for_a_checkout_a_worktree_and_a_detached_head(tmp_path):
    repo = tmp_path / "app"
    gitdir = repo / ".git" / "worktrees" / "wt"
    gitdir.mkdir(parents=True)
    (repo / "sub").mkdir()
    (repo / ".git" / "HEAD").write_text("ref: refs/heads/main\n")
    (gitdir / "HEAD").write_text("ref: refs/heads/feat/x\n")
    wt = tmp_path / "wt"
    wt.mkdir()
    (wt / ".git").write_text(f"gitdir: {gitdir}\n")
    assert (sf.look(str(repo / "sub"))["branch_now"], sf.look(str(repo))["worktree_of"]) == ("main", None)
    got = sf.look(str(wt))
    assert (got["branch_now"], got["worktree_of"], got["by_path"]) == ("feat/x", str(repo), False)
    (gitdir / "HEAD").write_text("0123456789abcdef\n")
    assert sf.look(str(wt))["branch_now"] == "HEAD"


def test_a_path_from_elsewhere_is_unknown_not_missing(monkeypatch):
    monkeypatch.setattr(sf.os, "name", "nt")
    assert sf.look("/home/dev/app")["status"] == "unknown"
    assert sf.look(r"\\server\share\app")["status"] == "unknown"
