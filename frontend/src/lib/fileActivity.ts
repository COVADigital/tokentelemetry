// What agents' logs say about a project's files, from GET /projects/files and /projects/file-activity.

import { refSpan, type CheckKind, type CommandState } from "./commands";

export interface Coverage {
  checked: number;
  /** Sessions whose logs can be read for this. */
  total: number;
  unreadable: number;
  log_gone: number;
  /** Sessions by agents whose logs are not read for files. */
  other_agents: Record<string, number>;
}

export interface ProjectFile {
  path: string;
  changed: number;
  /** Changes the log has no result for. */
  unconfirmed: number;
  read: number;
  sessions: number;
  last_at: string | null;
  last_changed_at: string | null;
}

/** Another working copy of the same repo, with files of its own. */
export interface WorkingCopy { project: string; session_count: number }

export interface ProjectFiles { project: string; files: ProjectFile[]; file_count: number; coverage: Coverage; copies?: WorkingCopy[] }

export type FileLink =
  /** The log names this exact file. */
  | "recorded" | "named" | "reported"
  /** It only fits by name, or by time. */
  | "same_name" | "after_change";

export interface FileItem {
  ref: string;
  subagent: string | null;
  at: string | null;
  tool: string | null;
  action: "changed" | "read" | "command" | "check";
  state: CommandState | "done";
  link: FileLink;
  line?: number | null;
  checks?: CheckKind[];
  counts?: { passed?: number; failed?: number } | null;
  text?: string;
}

export interface FileSession {
  id: string;
  agent: string;
  title: string | null;
  timestamp: string | null;
  items: FileItem[];
  item_count: number;
}

export interface FileActivity { project: string; path: string; sessions: FileSession[]; coverage: Coverage; copies?: WorkingCopy[] }

/** Rows that are here without the log naming this exact file. */
export const UNCERTAIN: Partial<Record<FileLink, { label: string; note: string }>> = {
  after_change: { label: "Uncertain: by time", note: "the first check of its kind after a change to this file. It may be about other files." },
  same_name: { label: "Uncertain: same name", note: "a command that names a file like this one, but not clearly this one." },
};

/** Page for one file. `file` can be a full path or one inside the project. */
export const fileHref = (project: string, file: string) =>
  `/projects/${encodeURIComponent(project)}/files?file=${encodeURIComponent(file)}`;

export const itemHref = (s: FileSession, i: FileItem, from: string) =>
  `/sessions/${encodeURIComponent(s.id)}?agent=${encodeURIComponent(s.agent)}&span=${encodeURIComponent(refSpan(i.subagent ? `${i.subagent}/${i.ref}` : i.ref))}&from=${encodeURIComponent(from)}`;

export function insideProject(project: string, path: string): string {
  const root = project.replace(/\\/g, "/").replace(/\/$/, "") + "/";
  return path.toLowerCase().startsWith(root.toLowerCase()) ? path.slice(root.length) : path;
}

const sessions = (n: number) => `${n.toLocaleString()} ${n === 1 ? "session" : "sessions"}`;

/** What was and wasn't looked at, so an empty result is never read as "nothing happened". */
export function coverageNotes(c: Coverage): string[] {
  const other = Object.entries(c.other_agents);
  const notes = [c.checked + c.unreadable < c.total
    ? `Looked at the newest ${c.checked.toLocaleString()} of ${sessions(c.total)}.`
    : `Looked at ${sessions(c.checked)}.`];
  if (c.unreadable) notes.push(`${sessions(c.unreadable)} could not be read.`);
  if (c.log_gone) notes.push(`${sessions(c.log_gone)} left out because the agent deleted the log.`);
  if (other.length) notes.push(`Not read for files: ${other.map(([agent, n]) => `${sessions(n)} by ${agent}`).join(", ")}.`);
  return notes;
}
