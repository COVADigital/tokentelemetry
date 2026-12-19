// What the latest check of the agents' logs read, found and missed.

import { api } from "./api";

export type CollectionState =
  | "not_checked" | "failed" | "partial" | "waiting" | "new" | "checked" | "quiet";

export interface CollectionSource {
  source: string;
  status: Exclude<CollectionState, "not_checked">;
  sessions: number;
  /** null on the first check since the app started: nothing to compare with. */
  new: number | null;
  updated: number | null;
  newest_event: string | null;
  error_count: number;
  errors: { path: string; error: string }[];
}

export interface CollectionHealth {
  status: CollectionState;
  checking: boolean;
  last_attempt_at: string | null;
  last_success_at: string | null;
  duration_ms: number | null;
  last_error: string | null;
  sessions: number;
  error_count: number;
  sources: CollectionSource[];
}

export const refreshCollection = () =>
  api<CollectionHealth>("/collection/refresh", { method: "POST" });

const plural = (n: number, one: string, many = `${one}s`) => `${n.toLocaleString()} ${n === 1 ? one : many}`;

/** What the latest check found, e.g. "2 new, 1 updated". */
export function foundText(s: Pick<CollectionSource, "new" | "updated">): string {
  if (s.new === null || s.updated === null) return "First check since the app started";
  const parts = [];
  if (s.new) parts.push(`${s.new.toLocaleString()} new`);
  if (s.updated) parts.push(`${s.updated.toLocaleString()} updated`);
  return parts.length ? parts.join(", ") : "Nothing new";
}

export function healthText(h: CollectionHealth): string {
  switch (h.status) {
    case "not_checked": return "The logs have not been checked since the app started.";
    case "failed":
      return h.last_success_at
        ? "The last check failed, so the sessions shown are from the check before it."
        : "The check failed, so no sessions could be loaded.";
    case "partial": return `${plural(h.error_count, "log")} could not be read. Everything else is up to date.`;
    case "waiting": return "The logs could be read, but no agent has recorded a session yet.";
    case "new": return "The last check worked and found new activity.";
    case "quiet": return "The last check worked. There is no new activity since the check before it.";
    case "checked": return "The last check worked.";
  }
}

export const SOURCE_STATUS: Record<CollectionSource["status"], { label: string; tone: "success" | "neutral" | "warn" | "danger" }> = {
  failed: { label: "Could not read", tone: "danger" },
  partial: { label: "Partly read", tone: "warn" },
  waiting: { label: "Waiting for logs", tone: "neutral" },
  new: { label: "New activity", tone: "success" },
  checked: { label: "Read", tone: "success" },
  quiet: { label: "No new activity", tone: "neutral" },
};
