"use client";

/* Screenshot privacy: hides project names, local paths, usernames and written
 * text on screen while it is on.
 *
 * It works on the answers from the backend, before any component sees them, so
 * every page, tooltip, chart and drawer gets the hidden version without knowing
 * about it. Nothing stored is touched: hidden paths are turned back into real
 * ones in request URLs, and changes are refused while it is on, because a form
 * would save the hidden text over the real one.
 *
 * Unknown text is hidden rather than shown: a new field with written text in it
 * stays private until somebody decides otherwise.
 */

const ON_KEY = "tt-privacy";
const PROJECTS_KEY = "tt-privacy-projects";
export const HIDDEN = "Hidden text";
export const HIDDEN_COMMAND = "Hidden command";

type Json = unknown;
type Mode = "app" | "mixed" | "record";

// ---------------------------------------------------------------- what is hidden

/** Written by a person or an agent, or naming their things: hidden whatever it looks like. */
const PRIVATE = new Set([
  "title", "display", "text", "prompt", "prompt_preview", "preview", "content", "note", "excerpt", "body", "message",
  "snippet", "request", "reply", "summary", "intent", "intent_outcome", "final_text", "description", "label", "raw",
  "branch", "branch_now", "branches", "gitBranch", "git_branch", "host", "hostname", "email", "user", "account", "goal", "objective",
]);

/** In a session's own records everything is hidden except what the trace is built from. */
const STRUCTURE = new Set([
  "type", "subtype", "role", "kind", "status", "state", "phase", "level", "name", "namespace", "model", "modelID", "model_id",
  "modelId", "resolvedModel", "model_provider", "provider", "providerID", "timestamp", "normalized_timestamp", "created_at", "started_at",
  "ended_at", "stop_reason", "stopReason", "finish_reason", "reason", "effort", "reasoning_effort", "perTurnEffort", "reasoningEffort",
  "subagent_type", "agentType", "agent_type", "agent_role", "agent_nickname", "nickname", "skill", "skillName", "commandName",
  "tool_name", "mcp_tool_name", "tool", "toolName", "agent", "source", "origin", "promptSource", "turnOrigin", "media_type", "mimeType",
  "service_tier", "speed", "permissionMode", "approval_policy", "sandbox_policy", "entrypoint", "version", "cli_version", "originator",
  "trigger", "operation", "hookEvent", "hookName", "unit", "category", "currency", "plan_type", "limit_id", "collaboration_mode_kind",
]);
const ID = /^(?:[0-9a-f]{8}-[0-9a-f-]{27,}|[a-z]{2,12}_[\w-]{8,}|a?[0-9a-f]{16,}|\d{4}-\d\d-\d\d(?:[T ][\d:.]+(?:Z|[+-][\d:]+)?)?|[\d.,:+-]+|gAAAAA[\w=-]{40,}|)$/i;

/** Names too ordinary to search for inside other words. */
const ORDINARY = new Set([
  "app", "apps", "web", "website", "src", "test", "tests", "main", "docs", "home", "user", "users", "project", "projects", "desktop",
  "downloads", "documents", "server", "client", "frontend", "backend", "workspace", "temp", "code", "agent", "agents", "claude",
  "codex", "gemini", "session", "sessions", "skills", "tools", "design", "build", "scratchpad", "hidden", "text",
]);

const DRIVE = /^(?:[A-Za-z]:[\\/]|\\\\|~[\\/]|file:\/\/)/;
const isPath = (s: string) => s.length < 500 && !/[\r\n]/.test(s) && (DRIVE.test(s) || /^\/[^\s/]+\/\S/.test(s));
const PATH_IN_TEXT = /(?:\b[A-Za-z]:[\\/]|\\\\|~[\\/]|\/(?:home|Users|mnt|root|private|var|tmp|[a-z])\/)(?:[^\\/:*?"'<>|\r\n`]+[\\/])*[^\s\\/:*?"'<>|`,)]*/g;
const USER_IN_PATH = /(?:^|[\\/])(?:Users|home)[\\/]([^\\/]+)/i;
const ADDRESS = /\b(?!127\.0\.0\.1\b|0\.0\.0\.0\b)(?:\d{1,3}\.){3}\d{1,3}\b/g;
const EMAIL = /[\w.+-]+@[\w-]+\.[\w.-]+/g;

// ---------------------------------------------------------------- stand-ins

const projects: string[] = []; // position + 1 is the number shown
const files: string[] = [];
const fileNumbers = new Map<string, number>();
const users = new Set<string>();
let names: { re: RegExp; number: Map<string, number> } | null = null;

const slashes = (p: string) => p.replace(/^file:\/\/\/?(?=[A-Za-z]:)/i, "").replace(/^file:\/\//i, "").replace(/\\/g, "/").replace(/(?<=.)\/+$/, "");
const basename = (p: string) => slashes(p).split("/").pop() ?? "";

/** The number a project is shown by; the same project always gets the same one in this browser. */
export function addProject(path: string): number {
  const p = slashes(path);
  let at = projects.indexOf(p);
  if (at < 0) {
    at = projects.push(p) - 1;
    names = null;
    const user = USER_IN_PATH.exec(p)?.[1];
    if (user) users.add(user);
  }
  return at + 1;
}

function projectOf(path: string): { n: number; root: string } | null {
  const p = slashes(path).toLowerCase();
  let best: { n: number; root: string } | null = null;
  projects.forEach((root, i) => {
    const r = root.toLowerCase();
    if ((p === r || p.startsWith(`${r}/`)) && (!best || r.length > best.root.length)) best = { n: i + 1, root };
  });
  return best;
}

export function maskPath(path: string): string {
  if (!path || /^\/(?:Project \d+|Hidden folder)(?:\/|$)/.test(path)) return path;
  const p = slashes(path);
  const exact = projects.indexOf(p);
  if (exact >= 0) return `/Project ${exact + 1}`;
  const user = USER_IN_PATH.exec(p)?.[1];
  if (user && !users.has(user)) { users.add(user); names = null; }
  const project = projectOf(p);
  if (project && project.root.length === p.length) return `/Project ${project.n}`;
  let n = fileNumbers.get(p);
  if (!n) { n = files.push(path); fileNumbers.set(p, n); }
  const extension = /\.[a-z0-9]{1,5}$/i.exec(p)?.[0] ?? "";
  return `${project ? `/Project ${project.n}` : "/Hidden folder"}/File ${n}${extension}`;
}

/** Put the real project or file back into a request or page address. */
export function unmask(text: string): string {
  return text
    .replace(/\/(?:Project \d+|Hidden folder)\/File (\d+)(?:\.[a-z0-9]{1,5})?/gi, (all, n) => files[Number(n) - 1] ?? all)
    .replace(/\/Project (\d+)/g, (all, n) => projects[Number(n) - 1] ?? all);
}

const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

function knownNames() {
  if (names) return names;
  const number = new Map<string, number>();
  projects.forEach((p, i) => { const b = basename(p).toLowerCase(); if (b && !number.has(b)) number.set(b, i + 1); });
  const find = [...number.keys()].filter((b) => b.length > 3 && !ORDINARY.has(b)).sort((a, b) => b.length - a.length).map(escape);
  const people = [...users].filter((u) => u.length > 1).map((u) => `\\b${escape(u)}\\b`);
  names = { number, re: new RegExp([...find, ...people].join("|") || "(?!)", "gi") };
  return names;
}

/** Keep the text but take names, paths and addresses out of it. */
export function scrub(text: string): string {
  const { re, number } = knownNames();
  return text
    .replace(PATH_IN_TEXT, (p) => maskPath(p))
    .replace(re, (found) => { const n = number.get(found.toLowerCase()); return n ? `Project ${n}` : "user"; })
    .replace(EMAIL, "hidden email")
    .replace(ADDRESS, "hidden address");
}

/* The trace merges neighbouring records that say the same thing, and lists use
   titles as keys, so two different hidden texts must not be equal. The
   difference is written in characters that take no space on screen. */
function hidden(text: string, shown = HIDDEN): string {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) h = Math.imul(h ^ text.charCodeAt(i), 16777619);
  let mark = "";
  for (let i = 0; i < 32; i += 2) mark += "\u200b\u200c\u200d\u2060"[(h >>> i) & 3];
  return shown + mark;
}

/** Hidden, but with the markers the trace reads: whether it is a command, a notice from an agent, or a failure. */
function hiddenRecord(text: string): string {
  const t = text.trimStart();
  if (/^[{[]/.test(t)) {
    try { return JSON.stringify(walk(JSON.parse(t), "", "record", true)); } catch { /* ordinary text */ }
  }
  const command = /^<command-name>([^<]+)<\/command-name>/.exec(t)?.[0];
  if (command) return `${scrub(command)}${/<command-args>\s*\S[\s\S]*?<\/command-args>/.test(t) ? `<command-args>${hidden(text)}</command-args>` : ""}`;
  const from = /<agent-message[^>]*?from="(a[0-9a-f]{16})"/.exec(t)?.[1];
  if (from) return `<agent-message from="${from}">${hidden(text)}</agent-message>`;
  const start = /^(?:<[a-z][a-z-]*>|Base directory for this skill|# AGENTS\.md|The TodoWrite tool hasn't been used recently|Script failed|collab spawn failed)/.exec(t)?.[0];
  const facts = t.slice(0, 20_000).match(/started subagent \S+|exit_code\\?"?\s*:\s*-?\d+|exited with code -?\d+|\ba[0-9a-f]{16}\b/gi);
  return [start, hidden(text), ...new Set(start || (facts && facts.length < 4) ? facts ?? [] : [])].filter(Boolean).join(" ");
}

const GREY_PIXEL = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNsaGioBwAFgQJ/Xq1ZVwAAAABJRU5ErkJggg==";

function maskString(value: string, key: string, mode: Mode, inInput: boolean): string {
  if (!value) return value;
  if (mode === "app") return isPath(value) ? maskPath(value) : scrub(value);
  if (key === "url" || key === "endpoint") return "https://hidden.invalid/";
  if (key === "command" || key === "cmd") return hidden(value, HIDDEN_COMMAND);
  if (mode === "record") {
    if (value.length > 400 && (key === "data" || key === "base64")) return GREY_PIXEL;
    if (/^data:image\//.test(value)) return `data:image/png;base64,${GREY_PIXEL}`;
    if (ID.test(value) && !PRIVATE.has(key)) return value;
    if (isPath(value)) return maskPath(value);
    if (STRUCTURE.has(key) && (!inInput || /^(?:skill|subagent_type|agent_type|model)$/.test(key)) && value.length < 200) return scrub(value);
    return hiddenRecord(value);
  }
  if (PRIVATE.has(key)) return isPath(value) ? maskPath(value) : hidden(value);
  if (isPath(value) || key === "path") return maskPath(value); // "path" can be relative to the project
  if (ID.test(value)) return value;
  const own = knownNames().number.get(value.toLowerCase());
  if (own && !STRUCTURE.has(key)) return `Project ${own}`;
  return /\s/.test(value) ? hidden(value) : scrub(value);
}

const INPUTS = new Set(["input", "arguments", "args", "toolUseResult", "tool_input", "functionCall", "output", "result"]);

function walk(value: Json, key: string, mode: Mode, inInput: boolean): Json {
  if (typeof value === "string") return maskString(value, key, mode, inInput);
  if (Array.isArray(value)) return value.map((v) => walk(v, key, mode, inInput));
  if (!value || typeof value !== "object") return value;
  const source = value as Record<string, Json>;
  const out: Record<string, Json> = {};
  for (const [k, v] of Object.entries(source)) {
    const shown = /^\w{1,40}$/.test(k) && !knownNames().number.has(k.toLowerCase()) ? k : isPath(k) ? maskPath(k) : scrub(k);
    // Why a summary failed is the app's own wording.
    out[shown] = walk(v, k, k === "error_info" ? "app" : mode, inInput || (mode === "record" && INPUTS.has(k)));
  }
  // A project is called by its own number, also when another folder has the same name.
  const home = [source.path, source.project, source.key].find((p): p is string => typeof p === "string" && isPath(p));
  const own = home ? projectOf(home) : null;
  // A worktree is named by its folders below the main one, such as "wt/new-idea".
  for (const k of ["name", "worktree_name"]) {
    const name = source[k];
    if (own && typeof name === "string" && name && slashes(own.root).endsWith(`/${slashes(name)}`)) out[k] = `Project ${own.n}`;
  }
  return out;
}

/** The app's own wording, where only names, paths and addresses have to go. */
const APP_TEXT = /^\/(?:version|backup|agents|quotas|collection|summarizer|telemetry|remote-access|config\/|recall\/(?:settings|capability|acceleration|index\/status|setup))/;
const RECORDS = /^\/sessions\/[^/?]+(?:\?|$|\/(?!summary|commands|folder|delegation|links))/;

export function mask(data: Json, path: string): Json {
  return walk(data, "", APP_TEXT.test(path) ? "app" : RECORDS.test(path) ? "record" : "mixed", false);
}

// ---------------------------------------------------------------- on and off

export function privacyOn(): boolean {
  if (typeof window === "undefined") return false;
  try { return window.localStorage.getItem(ON_KEY) === "on"; } catch { return false; }
}

/** Requests that change nothing a person wrote, so they still work while it is on. */
const HARMLESS = /^\/(?:telemetry\/|config\/telemetry\/ack|collection\/refresh|quotas\/refresh|notifications\/)/;
export const isHarmless = (path: string) => HARMLESS.test(path);

export class PrivacyBlockedError extends Error {
  constructor() {
    super("Nothing was changed: turn off screenshot privacy to make changes.");
    this.name = "PrivacyBlockedError";
  }
}

function saveProjects(): void {
  try { window.localStorage.setItem(PROJECTS_KEY, JSON.stringify(projects)); } catch { /* numbers may differ next time */ }
}

let ready: Promise<void> | null = null;

/** Learn the project names before anything else is shown, so they can be found inside other text. */
export function learnProjects(load: () => Promise<Json>): Promise<void> {
  ready ??= (async () => {
    try { (JSON.parse(window.localStorage.getItem(PROJECTS_KEY) || "[]") as string[]).forEach(addProject); } catch { /* start again at 1 */ }
    try {
      for (const p of (await load()) as Record<string, unknown>[]) {
        for (const path of [p.path, p.parent_path, p.canonical_repo]) if (typeof path === "string" && path) addProject(path);
      }
      saveProjects();
    } catch {
      ready = null; // ask again with the next request; paths are still hidden by their shape
    }
  })();
  return ready;
}

/** A project path from the page address, as the rest of the page shows it. */
export function privateProjectPath(path: string): string {
  if (!/^\/Project \d+$/.test(path)) addProject(path);
  return maskPath(path);
}

/** Turn it on or off and load the page again, so nothing already on screen stays behind. */
export async function setPrivacy(on: boolean, load: () => Promise<Json>): Promise<void> {
  await learnProjects(load);
  const swap = (text: string) => {
    try { return encodeURIComponent(on ? privateProjectPath(decodeURIComponent(text)) : unmask(decodeURIComponent(text))); } catch { return text; }
  };
  const url = new URL(window.location.href);
  url.pathname = url.pathname.replace(/(?<=^\/projects\/)[^/]+/, swap);
  for (const [k, v] of [...url.searchParams]) url.searchParams.set(k, on ? v : unmask(v));
  if (on) url.searchParams.delete("from");
  saveProjects();
  try {
    window.localStorage.setItem(ON_KEY, on ? "on" : "off");
    window.sessionStorage.clear(); // remembered filters and searches
  } catch { return; }
  window.history.replaceState(null, "", url);
  window.location.reload();
}

/** Shown in place of a picture or file, which cannot be hidden piece by piece. */
export const HIDDEN_FILE = `data:image/svg+xml,${encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 180"><rect width="320" height="180" fill="#808080" fill-opacity=".2"/><text x="160" y="95" text-anchor="middle" font-family="sans-serif" font-size="14" fill="#808080">Hidden file</text></svg>')}`;

/** A request address with the real paths in it. */
export function unmaskUrl(path: string): string {
  const space = "(?:%20|\\+)";
  return path.replace(new RegExp(`%2F(?:Project${space}\\d+|Hidden${space}folder)(?:%2F[^&?#/]*)?`, "gi"),
    (token) => encodeURIComponent(unmask(decodeURIComponent(token.replace(/\+/g, " ")))));
}
