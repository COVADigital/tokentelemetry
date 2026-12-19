import assert from "node:assert/strict";
import test from "node:test";
import { addProject, mask, maskPath, scrub, unmask, unmaskUrl } from "./privacy";

// Characters that take no space mark two hidden texts as different.
const visible = (v: unknown) => JSON.parse(JSON.stringify(v).replace(/[\u200b-\u200d\u2060]/g, ""));

addProject("C:\\Users\\dev\\Documents\\my-shop");
addProject("/home/dev/code/app");

test("paths become numbered stand-ins that requests turn back", () => {
  assert.equal(maskPath("C:/Users/dev/Documents/my-shop"), "/Project 1");
  const file = maskPath("C:\\Users\\dev\\Documents\\my-shop\\src\\cart.ts");
  assert.match(file, /^\/Project 1\/File \d+\.ts$/);
  assert.equal(unmask(file), "C:\\Users\\dev\\Documents\\my-shop\\src\\cart.ts");
  assert.equal(maskPath(file), file);
  assert.equal(unmaskUrl(`/projects/resume?project=${encodeURIComponent("/Project 2")}&limit=5`), `/projects/resume?project=${encodeURIComponent("/home/dev/code/app")}&limit=5`);
  assert.equal(unmaskUrl(`/x?${new URLSearchParams({ project: "/Project 2" })}`), `/x?project=${encodeURIComponent("/home/dev/code/app")}`);
  assert.match(maskPath("/etc/secret/key.pem"), /^\/Hidden folder\/File \d+\.pem$/);
});

test("a path relative to its project is hidden too, and turns back", () => {
  const { path, line } = mask({ path: "src/billing/cart.ts", line: 3 }, "/sessions/abc/commands") as { path: string; line: number };
  assert.match(path, /^\/Hidden folder\/File \d+\.ts$/);
  assert.equal(unmask(path), "src/billing/cart.ts");
  assert.equal(line, 3);
  assert.match((mask([{ path: "Makefile" }], "/sessions/abc/commands") as { path: string }[])[0].path, /^\/Hidden folder\/File \d+$/);
});

test("names, people and addresses leave the app's own sentences", () => {
  assert.equal(scrub("No logs in C:\\Users\\dev\\Documents\\my-shop, see My-Shop-helper"), "No logs in /Project 1, see Project 1-helper");
  assert.equal(scrub("dev@example.com ran it as dev on 192.168.1.5, not 127.0.0.1"), "hidden email ran it as user on hidden address, not 127.0.0.1");
});

test("a session keeps its numbers and ids and loses its words", () => {
  const session = { id: "0a1b2c3d-1111-2222-3333-444455556666", agent: "codex", project: "/home/dev/code/app", display: "fix", branch: "feat/my-idea",
    tokens: { total: 12 }, cost: null, model: "gpt-6", unexpected: "some new written field", by_skill: { "my-shop-review": 2 } };
  assert.deepEqual(visible(mask([session], "/sessions")), [{ id: session.id, agent: "codex", project: "/Project 2", display: "Hidden text", branch: "Hidden text",
    tokens: { total: 12 }, cost: null, model: "gpt-6", unexpected: "Hidden text", by_skill: { "Project 1-review": 2 } }]);
  assert.deepEqual(mask({ path: "/home/dev/code/app", name: "app" }, "/projects"), { path: "/Project 2", name: "Project 2" });
  assert.deepEqual(mask({ path: "/home/dev/code/app", worktree_name: "code/app" }, "/projects"), { path: "/Project 2", worktree_name: "Project 2" });
});

test("a session's records keep only what the trace is built from", () => {
  const event = { type: "assistant", uuid: "0a1b2c3d-1111-2222-3333-444455556666", message: { role: "assistant", content: [
    { type: "tool_use", id: "toolu_0123456789", name: "Bash", input: { command: "deploy my-shop", name: "Ann" } }, { type: "text", text: "yes" }] } };
  assert.deepEqual(visible(mask([event], "/sessions/abc?agent=claude")), [{ type: "assistant", uuid: event.uuid, message: { role: "assistant", content: [
    { type: "tool_use", id: "toolu_0123456789", name: "Bash", input: { command: "Hidden command", name: "Hidden text" } }, { type: "text", text: "Hidden text" }] } }]);
  const notice = mask({ text: "<task-notification>\n<task-id>a0123456789abcdef</task-id> it found the bug" }, "/sessions/abc") as { text: string };
  assert.match(notice.text, /^<task-notification> Hidden text\S* a0123456789abcdef$/);
  assert.notEqual((mask({ text: "one" }, "/sessions/abc") as { text: string }).text, (mask({ text: "two" }, "/sessions/abc") as { text: string }).text);
});

test("new records of an open session are hidden the same way as the first ones", () => {
  const events = [{ type: "user", uuid: "u1", cwd: "/home/dev/code/app", message: { role: "user", content: "Fix /home/dev/code/app/a.ts for dev@example.com" } }];
  assert.deepEqual(mask({ total: 1, events }, "/sessions/x/new?agent=claude&after=0"), { total: 1, events: mask(events, "/sessions/x?agent=claude") });
});
