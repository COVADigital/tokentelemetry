// Commands an agent ran, as GET /sessions/{id}/commands reads them from the log.

export type CheckKind = "test" | "types" | "lint" | "build";
export type CommandState =
  | "passed" | "failed"
  /** A check whose own result isn't in the log, e.g. `pytest | tail`. */
  | "unclear"
  /** Not a check; it ended without an error. */
  | "finished"
  | "background" | "stopped" | "not_run" | "no_result";

export interface SessionCommand {
  /** The agent's own id for the call. The same after the log is read again. */
  ref: string;
  at: string | null;
  checks: CheckKind[];
  command: string;
  /** The command from its first check on. */
  title: string;
  cwd: string | null;
  state: CommandState;
  exit_code: number | null;
  seconds: number | null;
  counts: { passed?: number; failed?: number } | null;
  locations: Array<{ path: string; line: number }>;
  /** Claude subagent that ran it. */
  subagent?: string;
}

export interface SessionCommands { session_id: string; supported: boolean; commands: SessionCommand[] }

export const CHECK_LABEL: Record<CheckKind, string> = { test: "Tests", types: "Type check", lint: "Lint", build: "Build" };

export const STATE: Record<CommandState, { label: string; tone: "success" | "danger" | "warn" | "neutral"; note?: string }> = {
  passed: { label: "Passed", tone: "success" },
  failed: { label: "Failed", tone: "danger" },
  unclear: { label: "Unclear", tone: "warn", note: "The command ran more than one step or cut its output, so the log does not show whether the check itself passed." },
  finished: { label: "Finished", tone: "neutral" },
  background: { label: "In background", tone: "neutral", note: "Started in the background. Its result is not recorded with this call." },
  stopped: { label: "Stopped", tone: "warn", note: "Stopped before it finished." },
  not_run: { label: "Not run", tone: "neutral", note: "Refused or blocked before it ran." },
  no_result: { label: "No result", tone: "warn", note: "The log has no result. It may still be running, or the session ended first." },
};

/** "exit code 1 · 2 failed, 5 passed · 12 s", leaving out what isn't recorded. */
export function commandFacts(c: Pick<SessionCommand, "exit_code" | "counts" | "seconds">): string {
  const parts = [];
  if (c.exit_code !== null) parts.push(`exit code ${c.exit_code}`);
  if (c.counts) {
    const n = [];
    if (c.counts.failed) n.push(`${c.counts.failed.toLocaleString()} failed`);
    if (c.counts.passed !== undefined) n.push(`${c.counts.passed.toLocaleString()} passed`);
    if (n.length) parts.push(n.join(", "));
  }
  if (c.seconds !== null) parts.push(c.seconds < 60 ? `${c.seconds} s` : `${Math.floor(c.seconds / 60)} min ${Math.round(c.seconds % 60)} s`);
  return parts.join(" · ");
}

/** Opens a place in VS Code. Null when the log does not say which folder a relative path is in. */
export function editorUrl(path: string, line: number, cwd: string | null): string | null {
  const slashed = (s: string) => s.replace(/\\/g, "/");
  const absolute = (s: string) => /^([A-Za-z]:)?\//.test(s);
  const p = slashed(path), dir = slashed(cwd ?? "").replace(/\/+$/, "");
  const full = absolute(p) ? p : cwd && absolute(`${dir}/`) ? `${dir}/${p.replace(/^\.\//, "")}` : null;
  return full && `vscode://file/${encodeURI(full.replace(/^\//, "")).replace(/#/g, "%23").replace(/\?/g, "%3F")}:${line}`;
}

/** URL `span` value for a record named by the agent's own id. */
export const refSpan = (ref: string) => `ref:${ref}`;
