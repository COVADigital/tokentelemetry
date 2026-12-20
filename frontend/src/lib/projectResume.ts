// "Where you left off" for a project: GET /projects/resume and the user's changes to it.

import { api } from "./api";
import type { SummaryErrorInfo } from "./summarizer";

export type ItemKind = "task" | "issue" | "next";

export interface ResumeItem {
  /** Null until a guess from the log is first edited or resolved. */
  id: number | null;
  key: string | null;
  kind: ItemKind;
  text: string;
  source: "request" | "check" | "saved" | "draft" | "you";
  edited: boolean;
  session_id: string | null;
  agent: string | null;
  ref: string | null;
  at: string | null;
  model?: string | null;
  resolved_at: string | null;
}

export interface ResumeSession {
  id: string;
  agent: string;
  title: string | null;
  timestamp: string | null;
  has_plan: boolean;
  /** Where it ran, when that is a worktree or a folder inside the project. */
  folder: string | null;
  request: string | null;
  reply: string | null;
  reply_ref: string | null;
  summary: string | null;
}

export interface ProjectResume {
  project: string;
  sessions: ResumeSession[];
  /** Newer sessions that were left out because their log could not be read. */
  unreadable: number;
  items: ResumeItem[];
  work_items: Array<{ id: number; title: string }>;
  /** The model a draft would be asked from, or null when AI summaries are off. */
  drafts_with: string | null;
}

const post = <T>(path: string, body: unknown) =>
  api<T>(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

export const saveItem = (project: string, item: Partial<ResumeItem> & { text: string; resolved?: boolean }) => post("/projects/resume/items", { ...item, project });
export const removeItem = (project: string, id: number) => api(`/projects/resume/items/${id}?project=${encodeURIComponent(project)}`, { method: "DELETE" });
export const draftResume = (project: string) => post<{ resume: ProjectResume; error_info: SummaryErrorInfo | null }>("/projects/resume/draft", { project });

/** Where an item came from, and whether that makes it a guess. */
export function origin(i: Pick<ResumeItem, "source" | "edited" | "model">): { label: string; inferred: boolean } {
  if (i.edited) return { label: "Edited by you", inferred: false };
  switch (i.source) {
    case "request": return { label: "Your last request in the log", inferred: true };
    case "check": return { label: "The last result in the log", inferred: true };
    case "draft": return { label: `Drafted by ${i.model ?? "a model"}`, inferred: true };
    case "saved": return { label: "You saved this", inferred: false };
    default: return { label: "Added by you", inferred: false };
  }
}
