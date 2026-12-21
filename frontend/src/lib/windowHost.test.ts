import test from "node:test";
import assert from "node:assert/strict";

const sent: string[] = [];
(globalThis as unknown as { window: unknown }).window = { ttWindow: 1, devicePixelRatio: 1, chrome: { webview: { postMessage: (m: string) => sent.push(m), addEventListener() {} } } };
const setActive = (isActive: boolean) => Object.defineProperty(globalThis, "navigator", { value: { userActivation: { isActive } }, configurable: true });

// eslint-disable-next-line @typescript-eslint/no-require-imports
const { receive, askWindow } = require("./windowHost") as typeof import("./windowHost");

test("only the window's own state messages are read, with numbers kept in range", () => {
  assert.equal(receive("not json").inWindow, false);
  assert.equal(receive(JSON.stringify({ running: 3 })).running, 0, "a message without the window's mark is ignored");
  const s = receive(JSON.stringify({ tt: 1, running: 2, need: 1, rail: true, wide: 1, strip: 99999, open: "yes" }));
  assert.equal(s.inWindow, true);
  assert.equal(s.running, 2);
  assert.equal(s.need, 1);
  assert.equal(s.rail, true);
  assert.equal(s.strip, 200, "clamped");
  assert.equal(s.open, false, "only a real true counts");
  assert.equal(s.wide, false);
});

test("view requests go out only right after a click or key press", () => {
  sent.length = 0;
  setActive(false);
  askWindow("workspace");
  askWindow("menu|10|20");
  askWindow("rail|wide");
  askWindow("side|256");
  assert.deepEqual(sent, ["side|256"], "layout facts may go any time, requests may not");
  setActive(true);
  askWindow("terminals");
  askWindow("menu|10|20");
  assert.deepEqual(sent, ["side|256", "terminals", "menu|10|20"]);
  assert.equal(receive("menuclosed").menu, false);
});
