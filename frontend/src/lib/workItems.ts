// Work items: sessions the user grouped under one task, with combined usage.

import { api } from "./api";
import type { Coverage, ProjectFile } from "./fileActivity";
import { formatCost, formatTokens } from "./format";
import { knownTotal } from "./usageMissing";

export interface WorkUsage {
  total: number;
  cost: number;
  session_count: number;
  usage_missing_count: number;
  /** Sessions whose cost is unknown: no token counts, or no known price. */
  cost_missing_count: number;
}

export interface WorkSession {
  id: string;
  agent: string;
  project: string | null;
  title: string | null;
  timestamp: string | null;
  model: string | null;
  log_gone: boolean;
  /** Subagents that are sessions of their own. Their usage is included. */
  subagent_sessions: number;
  usage: WorkUsage;
}

export interface WorkItem {
  id: number;
  title: string;
  note: string;
  done_at: string | null;
  created_at: string;
  updated_at: string;
  sessions: WorkSession[];
  usage: WorkUsage;
}

/** Files the item's sessions changed, from GET /work-items/{id}/files. `project` is null for files in none of the known projects. */
export interface WorkFiles { projects: { project: string | null; files: ProjectFile[]; file_count: number }[]; coverage: Coverage }

const send = <T>(path: string, method: string, body?: unknown) =>
  api<T>(path, { method, ...(body ? { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {}) });

export const createWorkItem = (title: string) => send<{ id: number }>("/work-items", "POST", { title });
export const updateWorkItem = (id: number, change: { title?: string; note?: string; done?: boolean }) => send(`/work-items/${id}`, "PATCH", change);
export const deleteWorkItem = (id: number) => send(`/work-items/${id}`, "DELETE");
export const addSession = (id: number, s: { id: string; agent: string }) => send(`/work-items/${id}/sessions`, "POST", { session_id: s.id, agent: s.agent });
export const removeSession = (id: number, sessionId: string) => send(`/work-items/${id}/sessions/${encodeURIComponent(sessionId)}`, "DELETE");

/** "12M tokens · $3.40 API equiv.", or that nothing is known. */
export const usageText = (u: WorkUsage) =>
  u.usage_missing_count && !u.total ? "Usage unknown" : `${tokensText(u)} tokens · ${costText(u)} API equiv.`;

export const tokensText = (u: WorkUsage) => knownTotal(u.total, u.usage_missing_count, formatTokens);
export const costText = (u: WorkUsage) => knownTotal(u.cost, u.cost_missing_count, formatCost);

const sessions = (n: number) => `${n.toLocaleString()} ${n === 1 ? "session" : "sessions"}`;

/** How complete the totals are, in one or two sentences. `added` is how many of the sessions the user added. */
export function completeness(u: WorkUsage, added = u.session_count): string {
  if (!u.session_count) return "No sessions yet.";
  const unpriced = u.cost_missing_count - u.usage_missing_count;
  const subagents = u.session_count > added ? ` (${(u.session_count - added).toLocaleString()} run by subagents)` : "";
  const counted = u.session_count - u.usage_missing_count;
  const tokens = u.usage_missing_count
    ? `Token counts are saved for ${counted.toLocaleString()} of ${sessions(u.session_count)}${subagents}, so the real totals are higher.`
    : "Every session has saved token counts.";
  return unpriced > 0 ? `${tokens} The price is not known for ${sessions(unpriced)}.` : tokens;
}
