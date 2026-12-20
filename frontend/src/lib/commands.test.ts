import assert from "node:assert/strict";
import test from "node:test";
import { commandFacts, editorUrl } from "./commands";

test("facts show a recorded zero and leave out what is unknown", () => {
  assert.equal(commandFacts({ exit_code: null, counts: null, seconds: null }), "");
  assert.equal(commandFacts({ exit_code: 0, counts: { failed: 0, passed: 1200 }, seconds: 75 }), "exit code 0 · 1,200 passed · 1 min 15 s");
  assert.equal(commandFacts({ exit_code: 1, counts: { failed: 2 }, seconds: null }), "exit code 1 · 2 failed");
});

test("a place opens in the folder the command ran in", () => {
  assert.equal(editorUrl("src\\a b.ts", 12, "D:\\My Work\\"), "vscode://file/D:/My%20Work/src/a%20b.ts:12");
  assert.equal(editorUrl("./src/a#1.ts", 3, "/home/me/app"), "vscode://file/home/me/app/src/a%231.ts:3");
  assert.equal(editorUrl("C:\\x\\a.py", 1, null), "vscode://file/C:/x/a.py:1");
  assert.equal(editorUrl("src/a.ts", 1, null), null);
  assert.equal(editorUrl("src/a.ts", 1, "Project 5"), null);
});
