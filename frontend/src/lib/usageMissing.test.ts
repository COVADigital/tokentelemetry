import { test } from "node:test";
import assert from "node:assert/strict";
import { knownTotal, missingUsageNote } from "./usageMissing";

const f = (n: number) => `${n}t`;

test("unknown usage never reads as zero, and a real zero still does", () => {
  assert.equal(knownTotal(0, 2, f), "—");
  assert.equal(knownTotal(5, 2, f), "5t+");
  assert.equal(knownTotal(0, 0, f), "0t");
  assert.equal(knownTotal(5, undefined, f), "5t");
});

test("the note appears only when something is missing", () => {
  assert.equal(missingUsageNote(0), null);
  assert.equal(missingUsageNote(undefined), null);
  assert.match(missingUsageNote(1) ?? "", /^1 session has /);
  assert.match(missingUsageNote(214) ?? "", /^214 sessions have /);
});
