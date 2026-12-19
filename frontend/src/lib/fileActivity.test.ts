import test from "node:test";
import assert from "node:assert/strict";
import { coverageNotes, insideProject, itemHref } from "./fileActivity";

test("what was not looked at is always said", () => {
  assert.deepEqual(coverageNotes({ checked: 3, total: 3, unreadable: 0, log_gone: 0, other_agents: {} }), ["Looked at 3 sessions."]);
  assert.deepEqual(coverageNotes({ checked: 39, total: 60, unreadable: 1, log_gone: 2, other_agents: { gemini: 1 } }), [
    "Looked at the newest 39 of 60 sessions.", "1 session could not be read.",
    "2 sessions left out because the agent deleted the log.", "Not read for files: 1 session by gemini.",
  ]);
});

test("paths are shown inside the project, on either separator", () => {
  assert.equal(insideProject("C:\\Users\\dev\\app", "C:/Users/dev/app/src/a.ts"), "src/a.ts");
  assert.equal(insideProject("/home/dev/app", "/home/dev/app-2/a.ts"), "/home/dev/app-2/a.ts");
});

test("a call inside a subagent links into that subagent", () => {
  const href = itemHref({ id: "s", agent: "claude" } as never, { ref: "t1", subagent: "a1" } as never, "/projects/p/files?file=a");
  const url = new URL(href, "http://x");
  assert.equal(url.searchParams.get("span"), "ref:a1/t1");
  assert.equal(url.searchParams.get("from"), "/projects/p/files?file=a");
});
