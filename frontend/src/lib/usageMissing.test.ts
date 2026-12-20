import { test } from "node:test";
import assert from "node:assert/strict";
import { guessedPriceNote, knownTotal, missingUsageNote } from "./usageMissing";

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
  assert.equal(missingUsageNote(0, 10), null);
  assert.match(missingUsageNote(2, 10) ?? "", /^Token counts are complete for 8 of 10 sessions, /);
  assert.match(missingUsageNote(3, 3) ?? "", /^3 sessions have /);
});

test("a guessed price names its models", () => {
  assert.equal(guessedPriceNote([]), null);
  assert.equal(guessedPriceNote(undefined), null);
  assert.match(guessedPriceNote(["new-one"]) ?? "", /for new-one, so the cost shown for it /);
  assert.match(guessedPriceNote(["a", "b", "c", "d", "e"]) ?? "", /for a, b, c and 2 more, so the cost shown for them /);
});
