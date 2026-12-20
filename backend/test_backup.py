"""Backup and restore: what goes in, what is refused, and that a failed restore changes nothing."""
import json
import shutil
import sqlite3
import threading
from contextlib import closing
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

import backup
import history_store
import main
import notifications
import summaries
import summary_runs
import workbench


@pytest.fixture
def home(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setenv("TOKENTELEMETRY_DATA_DIR", str(data))
    monkeypatch.setattr(backup.harness_config, "HARNESS_DIR", data)
    monkeypatch.setattr(backup.harness_config, "VERSION_FILE", data / "VERSION")
    monkeypatch.setattr(notifications, "_DB_PATH", data / "notifications.db")
    workbench.add_work_item("first", "")
    with closing(history_store._connect()) as con, con:
        con.execute("INSERT INTO sessions (agent, id, total) VALUES ('claude', 's1', 5)")
    (data / "summarizer.json").write_text(json.dumps({"model": "a", "openai_compat": {"api_key": "sk-one", "max_tokens": 9}}))
    (data / "recall_secrets.json").write_text('{"api_key": "sk-two"}')
    return data


def titles():
    return [i["title"] for i in workbench.work_items()]


def make():
    backup.start_backup("abc").join()
    state = backup.report()
    assert state["last_backup"]["error"] is None
    return state["last_good_backup"]["path"]


def restore(path):
    backup.start_restore(path).join()
    return backup.report()["last_restore"]


def test_a_backup_comes_back_while_the_app_keeps_its_files_open(home):
    path = make()
    assert not list((home / "backups" / path).glob("*-wal"))
    workbench.add_work_item("second", "")
    (home / "billing.json").write_text("{}")  # did not exist at backup time
    (home / "summarizer.json").write_text(json.dumps({"model": "b", "openai_compat": {"api_key": "sk-new"}}))
    with closing(history_store._connect()) as reader:
        reader.execute("BEGIN")
        reader.execute("SELECT * FROM sessions").fetchall()
        result = restore(path)
    assert result["error"] is None and result["left_alone"] == ["billing.json"]
    assert titles() == ["first"]
    assert json.loads((home / "summarizer.json").read_text()) == {"model": "a", "openai_compat": {"api_key": "sk-new", "max_tokens": 9}}
    # What was there before can be brought back the same way.
    assert restore(result["safety_copy"])["error"] is None
    assert sorted(titles()) == ["first", "second"]


def test_no_key_is_in_a_backup(home):
    path = make()
    everything = b"".join(p.read_bytes() for p in (home / "backups").rglob("*") if p.is_file())
    assert b"sk-one" not in everything and b"sk-two" not in everything
    assert path in [b["path"] for b in backup.found()]


def test_a_project_name_survives_whatever_its_folder_is_called(home):
    names = {"/home/dev/design-tokens": "Design", "/home/dev/keyboard": "Keys"}
    (home / "aliases.json").write_text(json.dumps(names))
    path = make()
    (home / "aliases.json").write_text("{}")
    assert restore(path)["error"] is None
    assert json.loads((home / "aliases.json").read_text()) == names


def test_damaged_newer_and_unlisted_backups_are_refused(home, tmp_path):
    from pathlib import Path
    path = Path(make())
    manifest = json.loads((path / "backup.json").read_text())
    with open(path / "workbench.db", "r+b") as f:
        f.seek(5000)
        f.write(b"x" * 50)
    assert "changed after" in restore(str(path))["error"]
    newer = {**manifest, "files": [{**f, **({"version": 99} if f["name"] == "history.db" else {})} for f in manifest["files"]]}
    (path / "backup.json").write_text(json.dumps(newer))
    with pytest.raises(backup.BackupError, match="newer version"):
        backup.start_restore(str(path))
    (path / "backup.json").write_text(json.dumps({**manifest, "files": [{"name": "../../evil.json"}]}))
    with pytest.raises(backup.BackupError, match="list of contents"):
        backup.start_restore(str(path))
    elsewhere = tmp_path / path.name
    shutil.copytree(path, elsewhere)
    with pytest.raises(backup.BackupError, match="not in the backup folder"):
        backup.start_restore(str(elsewhere))
    assert titles() == ["first"] and not list((home / "backups").glob("*before-restore*"))


def test_a_restore_that_fails_halfway_is_undone(home, monkeypatch):
    path = make()
    workbench.add_work_item("second", "")
    real, calls = backup._copy_database, []

    def fail_on_the_third(source, target, step, finished=False):
        if target.parent == home and finished:
            calls.append(target.name)
            if len(calls) == 2:
                raise OSError("disk gone")
        return real(source, target, step, finished)

    monkeypatch.setattr(backup, "_copy_database", fail_on_the_third)
    result = restore(path)
    assert "put back as it was" in result["error"] and "disk gone" in result["error"]
    assert sorted(titles()) == ["first", "second"]
    assert backup.report()["unfinished_restore"] is None


def test_only_one_at_a_time_and_nothing_half_finished_is_left(home, monkeypatch):
    gate = threading.Event()
    monkeypatch.setattr(backup, "_copy_database", lambda *a, **k: gate.wait(10) and (_ for _ in ()).throw(OSError("no room")))
    thread = backup.start_backup()
    assert backup.report()["running"]["kind"] == "backup"
    with pytest.raises(backup.BackupError, match="already running"):
        backup.start_backup()
    gate.set()
    thread.join()
    state = backup.report()
    assert "no room" in state["last_backup"]["error"] and state["last_good_backup"] is None and state["running"] is None
    assert list((home / "backups").iterdir()) == []


def test_the_folder_must_be_a_real_one_outside_the_data(home, tmp_path):
    for bad in ("backups", r"\\server\share", str(tmp_path / "missing"), str(home)):
        with pytest.raises(backup.BackupError):
            backup.choose_folder(bad)
    other = tmp_path / "other drive"
    other.mkdir()
    backup.choose_folder(f'"{other}"')
    assert make().startswith(str(other.resolve()))
    other.rename(tmp_path / "unplugged")
    backup.start_backup().join()
    assert "not there" in backup.report()["last_backup"]["error"] and not other.exists()
    backup.choose_folder("")
    assert backup.folder() == home / "backups"


@pytest.mark.parametrize("undone", [False, True])
def test_the_running_app_forgets_what_it_knew_about_the_old_files(home, monkeypatch, undone):
    monkeypatch.setattr(summaries, "_DB_PATH", home / "summaries.db")
    monkeypatch.setattr(summary_runs, "_PROCESS", "before")
    monkeypatch.setitem(main._sessions_cache, "data", ["old"])
    store = SimpleNamespace(set_acceleration=lambda on: used.append(on))
    used = []
    monkeypatch.setattr(main, "_recall_store", store)
    monkeypatch.setattr(main._recall_index, "load_settings", lambda: {"semantic": {"accelerate": True}})
    run = summary_runs.queue("s1", "claude", "summary", "fake", None)  # summaries.db from before custom summaries
    path = make()
    summary_runs.finish(run, None)
    summaries.store_custom("s1", "old question", "h", "fake", None, "old answer")
    if undone:
        copy, calls = backup._copy_database, []

        def fail_after_summaries(source, target, *args, **kw):
            calls.append(target.name)
            if kw.get("finished") and "summaries.db" in calls and target.name == "workbench.db" and "failed" not in calls:
                calls.append("failed")
                raise OSError("no room")
            return copy(source, target, *args, **kw)
        monkeypatch.setattr(backup, "_copy_database", fail_after_summaries)

    request = SimpleNamespace(client=SimpleNamespace(host="127.0.0.1"), headers={}, url=SimpleNamespace(hostname="localhost"))
    main.restore_backup(main.RestoreIn(path=path), request)
    for t in threading.enumerate():
        if t.name == "tt-restore":
            t.join()
    assert bool(backup.report()["last_restore"]["error"]) is undone

    assert [a["answer"] for a in summaries.list_custom("s1")] == (["old answer"] if undone else [])
    phash = summaries.store_custom("s1", "new question", "h", "fake", None, "new answer")["prompt_hash"]
    assert summaries.get_custom("s1", phash)["answer"] == "new answer"
    assert summary_runs.latest("s1")["status"] == ("completed" if undone else "interrupted")
    assert main._sessions_cache["data"] is None and used == [True]


@pytest.mark.parametrize("client, host, headers", [
    ("203.0.113.7", "127.0.0.1", {}), ("127.0.0.1", "127.0.0.1", {"x-forwarded-for": "203.0.113.7"}),
    ("127.0.0.1", "evil.example", {}), (None, "localhost", {}),
])
def test_only_this_pc_may_use_it(home, client, host, headers):
    request = SimpleNamespace(client=client and SimpleNamespace(host=client), headers=headers, url=SimpleNamespace(hostname=host))
    for call in (lambda: main.get_backup(request), lambda: main.make_backup(main.BackupIn(), request),
                 lambda: main.set_backup_folder(main.BackupFolderIn(), request), lambda: main.restore_backup(main.RestoreIn(path="x"), request)):
        with pytest.raises(HTTPException) as refused:
            call()
        assert refused.value.status_code == 403
