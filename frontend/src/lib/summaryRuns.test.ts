import assert from "node:assert/strict";
import test from "node:test";
import { modelNote, runFacts } from "./summaryRuns";

const none = { waited_sec: null, duration_sec: null, prompt_tokens: null, completion_tokens: null, reported_model: null };

test("run facts leave out what was not recorded", () => {
  assert.equal(runFacts(none), "");
  assert.equal(runFacts({ ...none, duration_sec: 75 }), "took 1 min 15 s");
  assert.equal(
    runFacts({ waited_sec: 4, duration_sec: 35.2, prompt_tokens: 1200, completion_tokens: 0, reported_model: "m" }),
    "took 35 s · waited 4 s first · 1,200 tokens in, 0 out · m",
  );
});

test("the configured model is never assumed to be loaded", () => {
  const h = { configured_model: "a", offered_models: ["a", "b"], loaded_models: null };
  assert.match(modelNote(h), /does not say whether it is loaded/);
  assert.match(modelNote({ ...h, loaded_models: ["b"] }), /is not loaded/);
  assert.match(modelNote({ ...h, loaded_models: ["a"] }), /is loaded\.$/);
  assert.match(modelNote({ ...h, offered_models: ["b"] }), /does not list/);
});
