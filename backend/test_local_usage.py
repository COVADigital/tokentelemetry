"""Reading local model use from LM Studio's and Ollama's own logs."""
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import local_usage as lu

SID = "0f0f0f0f-1111-4222-8333-abcdefabcdef"


def at(text):
    return datetime.strptime(text, "%Y-%m-%d %H:%M:%S").timestamp()


def lms(second, text):
    return f"[2026-12-20 10:00:{second:02d}]{text}"


def request(second, *body, path="/v1/chat/completions"):
    return [lms(second, f"[DEBUG] Received request: POST to {path} with body {{"), '  "model": "qwen/qwen4",', *body, "}"]


def generation(second, task, fresh=100, output=50, context=1049, slot=0, model="qwen/qwen4"):
    head = f"9.1 I slot print_timing: id  {slot} | task {task} | "
    return [
        lms(second, f"[DEBUG] {head}prompt eval time =    1000.00 ms /   {fresh} tokens (    1.00 ms per token)"),
        f"{head}       eval time =    2000.00 ms /    {output} tokens (    1.00 ms per token)",
        f"{head}      total time =    3000.00 ms /   {fresh + output} tokens",
        lms(second, f"[DEBUG] 9.1 I slot      release: id  {slot} | task {task} | stop processing: n_tokens = {context}, truncated = 0"),
        lms(second, f"[INFO][{model}] Finished streaming response"),
    ]


def launch(second, task, slot=0):
    return [lms(second, f"[DEBUG] 9.1 I slot launch_slot_: id  {slot} | task {task} | processing task, is_child = 0")]


# --- LM Studio --------------------------------------------------------------
def test_lmstudio_request_has_numbers_app_and_session_but_no_text():
    log = [
        *request(1, '  "system": "You are Claude Code, secret prompt text",',
                 '  "metadata": {', '    "user_id": "{\\"device_id\\":\\"ab... <Truncated in logs> ...4222-8333-abcdefabcdef\\",\\"cc_entrypoint\\":\\"cli\\"}"',
                 path="/v1/messages?beta=true"),
        *launch(2, 7), *generation(9, 7),
    ]
    (rec,) = lu.parse_lmstudio(log)
    assert rec == {"ended": at("2026-12-20 10:00:09"), "model": "qwen/qwen4", "app": "Claude Code",
                   "session": SID[14:], "seconds": 3.0, "input": 1000, "cached": 900, "output": 50}


def test_lmstudio_spring_2026_format_has_the_slot_on_its_own_line():
    log = [
        *launch(1, 14, slot=3),
        lms(2, "[DEBUG] slot print_timing: id  3 | task 14 | "),
        "prompt eval time =     964.39 ms /    70 tokens (   13.78 ms per token,    72.58 tokens per second)",
        "       eval time =     373.84 ms /     9 tokens (   41.54 ms per token,    24.07 tokens per second)",
        "slot      release: id  3 | task 14 | stop processing: n_tokens = 99, truncated = 0",
    ]
    (rec,) = lu.parse_lmstudio(log)
    assert (rec["input"], rec["cached"], rec["output"], rec["app"]) == (91, 21, 9, "LM Studio itself")


def test_lmstudio_2025_format_without_slots():
    log = [
        *request(1), lms(2, "[DEBUG] Total prompt tokens: 2539"), "Prompt tokens to decode: 39",
        "common_perf_print:    samplers time =    1251.67 ms /  4609 tokens",
        "common_perf_print: prompt eval time =     341.59 ms /    39 tokens (    0.13 ms per token)",
        "common_perf_print:        eval time =    6942.59 ms /  2069 runs   (    3.36 ms per token)",
        "common_perf_print:       total time =    8888.55 ms /  4608 tokens",
    ]
    (rec,) = lu.parse_lmstudio(log)
    assert (rec["input"], rec["cached"], rec["output"], rec["model"]) == (2539, 2500, 2069, "qwen/qwen4")


def test_lmstudio_without_timings_is_not_recorded_rather_than_zero():
    log = [*request(1), lms(5, "[INFO][mlx/model] Finished streaming response")]
    (rec,) = lu.parse_lmstudio(log)
    assert rec["model"] == "mlx/model" and rec["output"] is None and rec["seconds"] is None


def test_two_different_apps_at_once_are_not_guessed():
    log = [*request(1, '  "system": "You are Claude Code"'), *request(1, '  "system": "You are Cline"'),
           *launch(2, 1), *launch(2, 2, slot=1), *generation(5, 2, slot=1), *generation(6, 1)]
    apps = [r["app"] for r in lu.parse_lmstudio(log)]
    assert None in apps and len(apps) == 2


def test_an_app_is_never_named_from_words_in_a_conversation():
    log = [*request(1, '  "content": "<!-- openclaw:attempt -->\\nYou are a helper"', '  "content": "a page about it. You are Cline, You are Codex"'),
           *launch(2, 1), *generation(5, 1),
           *request(6, '  "content": "Is it true that You are Cline?"'), *launch(7, 2), *generation(9, 2)]
    assert [r["app"] for r in lu.parse_lmstudio(log)] == ["OpenClaw", None]


def test_a_request_printed_in_the_previous_file_is_not_the_app_itself():
    log = [*launch(1, 1), *generation(5, 1)]
    assert next(lu.parse_lmstudio(log, continued=True))["app"] is None
    assert next(lu.parse_lmstudio(log))["app"] == "LM Studio itself"


def test_a_request_goes_on_in_the_next_file(tmp_path):
    first = [*request(1, '  "system": "You are Cline"'), *launch(2, 1), *generation(3, 1),
             *request(4, '  "tools": [', '        "name": "rag-memory",'), *launch(5, 2)]
    second = [*generation(9, 2), *launch(10, 3), *generation(12, 3)]
    (tmp_path / "2026-12-20.1.log").write_text("\n".join(first))
    path = tmp_path / "2026-12-20.2.log"
    assert [r["app"] for r in lu._read_lmstudio(first, path.with_name("2026-12-20.1.log"))] == ["Cline"]
    assert [r["app"] for r in lu._read_lmstudio(second, path)] == ["AnythingLLM", "LM Studio itself"]
    (tmp_path / "2026-12-20.1.log").unlink()
    assert [r["app"] for r in lu._read_lmstudio(second, path)] == [None, None]


def test_embeddings_and_second_copies():
    log = [*request(1, path="/v1/embeddings"), *request(2, '  "system": "You are Cline"'),
           *launch(3, 1), *generation(5, 1, model="qwen/qwen4:2")]
    (rec,) = lu.parse_lmstudio(log)
    assert rec["app"] == "Cline" and rec["model"] == "qwen/qwen4"


# --- Ollama -----------------------------------------------------------------
NEW = """time=2026-12-20T09:15:01.120-05:00 level=INFO source=server.go:108 msg="using llama-server for model" model=/models/blobs/sha256-aaaa
slot   operator(): id  0 | task 12 | new prompt, n_ctx_slot = 4096, n_keep = 4, task.n_tokens = 69
slot print_timing: id  0 | task 12 | prompt eval time =      23.60 ms /     5 tokens (    4.72 ms per token,   211.86 tokens per second)
slot print_timing: id  0 | task 12 |        eval time =     217.72 ms /    38 tokens (    5.73 ms per token,   174.54 tokens per second)
slot print_timing: id  0 | task 12 |       total time =     241.32 ms /    43 tokens
slot      release: id  0 | task 12 | stop processing: n_tokens = 106, truncated = 0
[GIN] 2026/12/20 - 09:15:04 | 200 |    3.01s |       127.0.0.1 | POST     "/v1/chat/completions"
[GIN] 2026/12/20 - 09:15:10 | 200 |  619.88µs |       127.0.0.1 | GET      "/api/tags"
[GIN] 2026/12/20 - 09:15:11 | 200 |  2.1ms |       127.0.0.1 | POST      "/api/show"
[GIN] 2026/12/20 - 09:15:12 | 200 |  2.1s |       127.0.0.1 | POST      "/api/chat"
""".splitlines()
OLD = """time=2025-12-20T10:00:00.539-05:00 level=INFO source=server.go:429 msg="starting runner" cmd="/usr/bin/ollama runner --ollama-engine --model /models/blobs/sha256-bbbb --port 34529"
[GIN] 2025/12/20 - 10:00:09 | 200 |  852.120881ms |       127.0.0.1 | POST     "/api/chat"
[GIN] 2025/12/20 - 10:01:00 | 500 |  1.2s |       127.0.0.1 | POST     "/api/chat"
[GIN] 2025/12/20 - 10:02:00 | 200 |  1.2s |       127.0.0.1 | POST     "/api/embed"
[GIN] 2025/12/20 - 10:02:30 | 200 |         1m22s |       127.0.0.1 | POST     "/api/generate"
""".splitlines()


def test_ollama_with_token_counts():
    (rec,) = lu.parse_ollama(NEW, {"aaaa": "qwen3:8b"})   # the last chat went to a cloud model: no local work
    assert rec["ended"] == at("2026-12-20 09:15:04")
    assert (rec["model"], rec["input"], rec["cached"], rec["output"]) == ("qwen3:8b", 69, 64, 38)
    assert rec["seconds"] == pytest.approx(0.24132) and rec["app"] is None


def test_older_ollama_counts_requests_only():
    recs = list(lu.parse_ollama(OLD, {"bbbb": "llama3:8b"}))
    assert [r["model"] for r in recs] == ["llama3:8b"] * 2
    assert all(r["output"] is None and r["seconds"] is None for r in recs)


def test_ollama_model_is_unknown_once_several_have_started():
    second = NEW[0].replace("aaaa", "cccc")
    (rec,) = lu.parse_ollama([second, *NEW], {"aaaa": "a", "cccc": "c"})
    assert rec["model"] is None


def ollama_start(blob, size, more=""):
    path = f'"C:\\\\Users\\\\A User\\\\.ollama\\\\models\\\\blobs\\\\sha256-{blob}"'
    return [f'time=2026-12-20T09:15:00.1-05:00 level=INFO source=server.go:108 msg="using llama-server for model" model={path}',
            f'time=2026-12-20T09:15:00.2-05:00 level=INFO source=llama_server.go:580 msg="starting llama-server" '
            f'cmd="llama-server.exe --model \\{path[:-1]}\\" --port 54905 --offline -c {size * 4} -np 4 --flash-attn auto{more} --keep 4"']


def ollama_run(task, size, output):
    head = f"id  0 | task {task} | "
    return [f"slot   operator(): {head}new prompt, n_ctx_slot = {size}, n_keep = 4, task.n_tokens = 17"], [
        f"slot print_timing: {head}prompt eval time =      15.02 ms /    14 tokens (    1.07 ms per token,   932.15 tokens per second)",
        f"slot print_timing: {head}       eval time =      99.86 ms /    {output} tokens (    2.38 ms per token,   420.60 tokens per second)",
        f"slot      release: {head}stop processing: n_tokens = {16 + output}, truncated = 0",
        '[GIN] 2026/12/20 - 09:15:45 | 200 | 126.63ms |       127.0.0.1 | POST     "/api/chat"']


def test_ollama_models_are_told_apart_by_their_context_size():
    names = {"aaaa": "a", "bbbb": "b", "eeee": "embedder"}
    log = [*ollama_start("aaaa", 32768), *ollama_start("bbbb", 8192), *ollama_start("eeee", 8192, " --embedding")]
    (a, a_ends), (b, b_ends) = ollama_run(31, 32768, 41), ollama_run(31, 8192, 42)
    assert [(r["model"], r["output"]) for r in lu.parse_ollama([*log, *a, *a_ends, *b, *b_ends], names)] == [("a", 41), ("b", 42)]
    # Both at once under the same numbers: the lines don't say whose they are.
    assert [r["model"] for r in lu.parse_ollama([*log, *a, *b, *a_ends, *b_ends], names)] == [None, None]
    # The same size twice.
    assert [r["model"] for r in lu.parse_ollama([*log, *ollama_start("cccc", 8192), *b, *b_ends], {**names, "cccc": "c"})] == [None]


# --- saved history and report ----------------------------------------------
@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("TOKENTELEMETRY_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.delenv("OLLAMA_MODELS", raising=False)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setattr(lu, "_read_journal", lambda conn, names: False)
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "power.json").write_text('{"loadWatts": 100, "costPerKwh": 0.2, "gridCarbonIntensity": 400}')
    logs = tmp_path / ".lmstudio" / "server-logs" / "2026-12"
    logs.mkdir(parents=True)
    return tmp_path


def test_history_survives_deleted_and_renamed_logs(home):
    log = home / ".lmstudio" / "server-logs" / "2026-12" / "2026-12-20.1.log"
    log.write_text("\n".join([*launch(1, 1), *generation(9, 1)]))
    ollama = home / "local" / "Ollama" / "server.log"
    ollama.parent.mkdir(parents=True)
    ollama.write_text("\n".join(NEW), encoding="utf-8")
    manifest = home / ".ollama" / "models" / "manifests" / "registry.ollama.ai" / "library" / "qwen3" / "8b"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(json.dumps({"layers": [{"mediaType": "application/vnd.ollama.image.model", "digest": "sha256:aaaa"}]}))
    lu.scan()
    assert lu.report()["total"]["requests"] == 2

    with open(log, "a") as f:   # the log grows
        f.write("\n" + "\n".join([*launch(20, 2), *generation(29, 2)]))
    ollama.rename(ollama.with_name("server-1.log"))   # Ollama does this at every start
    lu.scan()
    log.unlink()
    lu.scan()
    out = lu.report()
    assert out["total"]["requests"] == 3 and out["total"]["output"] == 138
    assert {m["name"] for m in out["by_model"]} == {"qwen/qwen4", "qwen3:8b"}
    assert [s["requests"] for s in out["servers"]] == [2, 1]
    text = (home / "data" / "local_usage.db").read_bytes()
    assert b"127.0.0.1" not in text


def rows(home, *records):
    with lu.closing(lu._connect()) as conn:
        lu._save(conn, "f", "lmstudio", 1, [{**lu._record(None, "qwen/qwen4"), **r} for r in records])


def test_overlapping_requests_share_the_power(home):
    rows(home, {"ended": 5000.0, "seconds": 3600.0, "input": 10, "cached": 0, "output": 10},
         {"ended": 5000.0, "seconds": 1800.0, "input": 10, "cached": 0, "output": 10}, {"ended": 5000.0})
    total = lu.report()["total"]
    assert total["seconds"] == 3600 and total["energy_wh"] == pytest.approx(100)
    assert total["cost_usd"] == pytest.approx(0.02) and total["co2_g"] == pytest.approx(40)
    assert total["not_recorded"] == 1


def test_a_group_without_sizes_is_unknown_not_zero(home):
    rows(home, {"ended": 5000.0})
    assert lu.report()["total"]["output"] is None and lu.report()["total"]["energy_wh"] is None


def session(sid, when, output=500, **more):
    return {"id": sid, "agent": "claude", "model": "qwen/qwen4", "timestamp": when, "cost": 9.0,
            "tokens": {"input": 10, "output": output, "cached": 0}, **more}


def test_sessions_are_matched_by_id_then_by_model_and_time(home):
    when = datetime(2026, 12, 20, 15, 0, tzinfo=timezone.utc)
    rows(home, {"ended": when.timestamp() - 9000, "session": SID[14:], "output": 5, "seconds": 1.0},
         {"ended": when.timestamp() + 30, "output": 40, "seconds": 1.0})
    by_id, by_time = session(SID, when - timedelta(hours=9)), session("other", when)
    cloud = session("cloud", when, model="claude-opus")
    short = session("short", when, output=10)      # the reply is longer than the whole session
    late = session("late", when + timedelta(minutes=9))
    lu.mark_sessions([by_id, by_time, cloud, short, late])
    assert (by_id["provider"], by_id["local_match"]) == ("lmstudio", "session id")
    assert (by_time["provider"], by_time["local_match"]) == ("lmstudio", "model and time")
    assert by_id["cost"] < 0.01
    assert not any("provider" in s for s in (cloud, short, late))


def test_two_sessions_that_fit_the_same_reply_are_left_alone(home):
    when = datetime(2026, 12, 20, 15, 0, tzinfo=timezone.utc)
    rows(home, {"ended": when.timestamp(), "output": 40, "seconds": 1.0})
    a, b = session("a", when), session("b", when)
    lu.mark_sessions([a, b])
    assert "provider" not in a and "provider" not in b


def test_local_sessions_are_counted_once(home):
    when = datetime(2026, 12, 20, 15, 0, tzinfo=timezone.utc)
    rows(home, {"ended": when.timestamp() - 60, "output": 40, "seconds": 1.0})
    logged = session("a", when, provider="lmstudio")
    other = session("b", when, model="llama-70b", provider="vllm")
    out = lu.report([logged, other])
    assert out["total"]["requests"] == 2 and out["total"]["estimated"] == 1
    # An agent set to local under Billing, on a model its own log does not call local.
    assert lu.report([session("c", when, model="mine")], ["claude"])["total"]["estimated"] == 1
