import { test } from "node:test";
import assert from "node:assert/strict";
import { howLong } from "./running";

test("how long a session has been like this", () => {
  const busy = (seconds: number | null) => howLong({ status: "busy", seconds });
  assert.equal(busy(null), "");
  assert.equal(busy(0), "for under 1 min");
  assert.equal(busy(60), "for 1 min");
  assert.equal(busy(3599), "for 59 min");
  assert.equal(busy(3600), "for 1 h");
  assert.equal(busy(172_800), "for 2 days");
  assert.equal(howLong({ status: "recent", seconds: 185 }), "3 min ago");
});
