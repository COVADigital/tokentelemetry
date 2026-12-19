// Saved records and sessions, with the user's own label and note.

import { api } from "./api";

export const TAGS = { decision: "Decision", fix: "Fix", failure: "Failure", "follow-up": "Follow-up" } as const;
export type Tag = keyof typeof TAGS;

export interface BookmarkTarget {
  session_id: string;
  agent: string;
  /** The agent's own id for the record, "<subagent>/<id>" inside a subagent, or "" for the whole session. */
  ref: string;
  kind: string;
  excerpt: string;
  recorded_at: string | null;
}

export interface Bookmark extends BookmarkTarget {
  id: number;
  tag: Tag | "";
  label: string;
  note: string;
  project: string | null;
  session_title: string | null;
  created_at: string;
  updated_at: string;
  /** Only when the list was asked to check the logs. */
  status?: "found" | "not_found" | "log_gone" | "unchecked";
}

export const KIND: Record<string, string> = {
  session: "Session", turn: "Request", llm: "Response", tool: "Tool call", agent: "Subagent", skill: "Skill",
};

export const saveBookmark = (b: BookmarkTarget & Pick<Bookmark, "label" | "note" | "tag">) =>
  api<Bookmark>("/bookmarks", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) });

export const deleteBookmark = (id: number) => api<{ ok: boolean }>(`/bookmarks/${id}`, { method: "DELETE" });

export const bookmarkHref = (b: Pick<Bookmark, "session_id" | "agent" | "ref">) =>
  `/sessions/${encodeURIComponent(b.session_id)}?agent=${encodeURIComponent(b.agent)}${b.ref ? `&span=${encodeURIComponent(`ref:${b.ref}`)}` : ""}&from=/saved`;
