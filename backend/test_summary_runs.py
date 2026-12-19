"""Summary health: failures are recorded as failures, and the server is probed
without generating. Uses a local fake server, never a real one."""
import asyncio
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

import main
import summaries
import summary_runs

GOOD = json.dumps({"intent_outcome": "Did the thing"})


class _Fake(BaseHTTPRequestHandler):
    content, delay, models, loaded, asked = GOOD, 0, ["m-a", "m-b"], None, None

    def _send(self, doc, code=200):
        body = json.dumps(doc).encode()
        self.send_response(code)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/v1/models":
            self._send({"data": [{"id": m} for m in self.models]})
        elif self.path == "/api/v0/models" and self.loaded is not None:
            self._send({"data": [{"id": m, "state": "loaded" if m in self.loaded else "not-loaded"} for m in self.models]})
        else:
            self._send({}, 404)

    def do_POST(self):
        type(self).asked += 1
        self.rfile.read(int(self.headers["Content-Length"]))
        time.sleep(self.delay)
        try:
            self._send({"model": "m-b", "usage": {"prompt_tokens": 120, "completion_tokens": 30},
                        "choices": [{"message": {"content": self.content}}]})
        except OSError:
            pass  # the client gave up, which is the point of the timeout test

    def log_message(self, *a):
        pass


@pytest.fixture
def fake(tmp_path, monkeypatch):
    handler = type("Fake", (_Fake,), {"asked": 0})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    cfg = {"enabled": True, "backend": "openai_compat", "model": "m-a",
           "openai_compat": {"endpoint": f"http://127.0.0.1:{server.server_port}/v1"}}
    monkeypatch.setattr(summaries, "_DB_PATH", tmp_path / "summaries.db")
    monkeypatch.setattr(summaries, "load_config", lambda: cfg)
    monkeypatch.setattr(main, "_load_session_detail", lambda *_: [{"type": "user", "timestamp": "2026-01-01T00:00:00Z"}])

    async def meta(*_):
        return {"agent": "claude"}
    monkeypatch.setattr(main, "_session_meta", meta)
    handler.cfg = cfg
    yield handler
    server.shutdown()
    server.server_close()


def _summarize(force=False):
    return asyncio.run(main.make_summary("s1", agent="claude", force=force))


def _health():
    return asyncio.run(main.summarizer_health())


def test_success_records_model_tokens_and_duration(fake):
    run = _summarize()["last_run"]
    assert run["status"] == "completed" and run["error_info"] is None
    assert (run["configured_model"], run["reported_model"]) == ("m-a", "m-b")
    assert (run["prompt_tokens"], run["completion_tokens"]) == (120, 30)
    assert run["duration_sec"] is not None
    assert main.summarizer_runs(25)["last_reported_model"]["reported_model"] == "m-b"


def test_timeout_is_a_failure_that_survives_a_reload_and_can_be_retried(fake, monkeypatch):
    monkeypatch.setattr("summarizers.openai_compat._DEFAULT_TIMEOUT", 0.2)
    fake.delay = 1
    res = _summarize()
    assert res["error_info"]["category"] == "timeout"
    saved = main.get_summary("s1")
    assert not saved["summary"]["narrative"]
    assert saved["last_run"]["status"] == "failed"
    assert saved["last_run"]["error_info"]["category"] == "timeout"
    assert saved["last_run"]["prompt_tokens"] is None  # unknown, not zero

    fake.delay = 0
    assert _summarize(force=True)["last_run"]["status"] == "completed"
    report = main.summarizer_runs(25)
    assert (report["counts"]["failed"], report["counts"]["completed"]) == (1, 1)
    assert report["empty_summaries"] == 0


@pytest.mark.parametrize("content", ["", '{"intent_outcome": "", "actions": []}'])
def test_blank_output_is_a_failure(fake, content):
    fake.content = content
    res = _summarize()
    assert res["error_info"]["category"] == "no_output"
    assert res["last_run"]["status"] == "failed"
    assert main.summarizer_runs(25)["empty_summaries"] == 1


def test_an_unneeded_queued_run_leaves_no_trace(fake):
    _summarize()
    run = summary_runs.queue("s1", "claude", "summary", "openai_compat", "m-a")
    cached = summaries.get_cached("s1")
    main._generate_summary("s1", "claude", [{}], cached["content_hash"], {"agent": "claude"}, False, run)
    assert main.summarizer_runs(25)["counts"]["queued"] == 0


def test_runs_left_open_by_an_earlier_process_are_interrupted(fake, monkeypatch):
    summary_runs.start(summary_runs.queue("s1", "claude", "summary", "b", None), "b", None)
    assert summary_runs.report()["counts"]["running"] == 1
    monkeypatch.setattr(summary_runs, "_PROCESS", "next start")
    assert summary_runs.report()["counts"] == {"queued": 0, "running": 0, "completed": 0, "failed": 0, "interrupted": 1}


def test_probe_never_generates_and_tells_listed_from_loaded(fake):
    h = _health()
    assert h["reachable"] is True and h["offered_models"] == ["m-a", "m-b"]
    assert h["loaded_models"] is None  # this server doesn't say
    fake.loaded = ["m-b"]
    assert _health()["loaded_models"] == ["m-b"]
    assert fake.asked == 0


def test_probe_reports_an_unreachable_server_and_an_off_switch(fake):
    fake.cfg["openai_compat"]["endpoint"] = "http://127.0.0.1:9/v1"
    h = _health()
    assert h["reachable"] is False and h["error_info"]["category"] in ("network", "timeout")
    fake.cfg["enabled"] = False
    assert _health()["reachable"] is None
