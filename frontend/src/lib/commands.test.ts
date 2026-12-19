import assert from "node:assert/strict";
import test from "node:test";
import { commandFacts } from "./commands";

test("facts show a recorded zero and leave out what is unknown", () => {
  assert.equal(commandFacts({ exit_code: null, counts: null, seconds: null }), "");
  assert.equal(commandFacts({ exit_code: 0, counts: { failed: 0, passed: 1200 }, seconds: 75 }), "exit code 0 · 1,200 passed · 1 min 15 s");
  assert.equal(commandFacts({ exit_code: 1, counts: { failed: 2 }, seconds: null }), "exit code 1 · 2 failed");
});
