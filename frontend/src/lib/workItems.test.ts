import { test } from "node:test";
import assert from "node:assert/strict";
import { completeness, costText, tokensText, usageText, type WorkUsage } from "./workItems";

const u = (o: Partial<WorkUsage>): WorkUsage => ({ total: 0, cost: 0, session_count: 1, usage_missing_count: 0, cost_missing_count: 0, ...o });

test("totals say when part of the usage is unknown", () => {
  const partial = u({ total: 1500, cost: 2, session_count: 3, usage_missing_count: 1, cost_missing_count: 2 });
  assert.equal(tokensText(partial), "1.5k+");
  assert.equal(costText(partial), "$2.00+");
  assert.equal(completeness(partial), "Token counts are saved for 2 of 3 sessions, so the real totals are higher. The price is not known for 1 session.");
  assert.equal(tokensText(u({ usage_missing_count: 1, cost_missing_count: 1 })), "—");
  assert.equal(usageText(partial), "1.5k+ tokens · $2.00+ API equiv.");
  assert.equal(usageText(u({ usage_missing_count: 1, cost_missing_count: 1 })), "Usage unknown");
  assert.match(completeness(partial, 2), /2 of 3 sessions \(1 run by subagents\), so/);
  assert.equal(completeness(u({ total: 5 })), "Every session has saved token counts.");
  assert.equal(completeness(u({ session_count: 0 })), "No sessions yet.");
});
