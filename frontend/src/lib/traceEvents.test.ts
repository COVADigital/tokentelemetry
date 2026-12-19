import { test } from "node:test";
import assert from "node:assert/strict";
import { normalizeTraceEvents } from "./traceEvents";
import { traceAdapter } from "./traceTree";

test("Codex step usage enrichment leaves API records untouched for the event log", () => {
  const response = { type: "response_item", payload: { type: "message", role: "assistant", content: [{ type: "output_text", text: "Done" }] } };
  const raw = [response, { type: "event_msg", payload: { type: "token_count", info: { last_token_usage: { input_tokens: 7, output_tokens: 2 } } } }];
  const before = JSON.stringify(raw);
  const normalized = normalizeTraceEvents("codex", raw);
  assert.equal(JSON.stringify(raw), before);
  assert.equal(normalized.length, 1);
  assert.notEqual(normalized[0], response);
  assert.equal((normalized[0] as unknown as { _tt_tokens: { output_tokens: number } })._tt_tokens.output_tokens, 2);
});

test("a message typed while Claude works is a user message; notices logged the same way are not", () => {
  const queued = (uuid: string, attachment: object) => ({ type: "attachment", uuid, timestamp: "2026-01-01T00:00:00Z", attachment: { type: "queued_command", ...attachment } });
  const raw = [
    { type: "user", uuid: "a", message: { role: "user", content: "First" } },
    queued("b", { prompt: "And also this", humanTurn: true }),
    queued("c", { prompt: [{ type: "text", text: "With a picture" }], humanTurn: true }),
    queued("d", { prompt: "<task-notification>done</task-notification>" }),
    queued("e", { prompt: "From another agent", origin: { kind: "peer" } }),
    { type: "attachment", uuid: "f", attachment: { type: "file" } },
  ];
  const before = JSON.stringify(raw);
  const got = normalizeTraceEvents("claude", raw);
  assert.equal(JSON.stringify(raw), before);
  assert.deepEqual(got.map((e) => [e.uuid, e.type, e.message?.content]), [
    ["a", "user", "First"], ["b", "user", "And also this"], ["c", "user", [{ type: "text", text: "With a picture" }]],
  ]);
  const turns = traceAdapter("claude")!.build(got, null);
  assert.deepEqual(turns.map((t) => [t.ref, t.turnKind, t.content?.input]), [["a", "prompt", "First"], ["b", "prompt", "And also this"], ["c", "prompt", "With a picture"]]);
});
