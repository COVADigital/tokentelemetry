// Backups of TokenTelemetry's own data, made and restored by the backend.

import { apiFetch } from "./api";

interface BackupResult { at: string; error: string | null; path?: string; size?: number; safety_copy?: string; left_alone?: string[] }

export interface BackupReport {
  running: { kind: "backup" | "restore"; step: string; done: number; total: number; started_at: string } | null;
  folder: string;
  default_folder: string;
  folder_missing: boolean;
  free: number | null;
  size: number;
  last_good_backup: BackupResult | null;
  last_backup: BackupResult | null;
  last_restore: BackupResult | null;
  unfinished_restore: { started_at: string; safety_copy: string } | null;
  included: { name: string; about: string; size: number }[];
  not_included: string[];
  backups: { path: string; before_restore: boolean; created_at: string | null; size: number | null; problem: string | null }[];
}

/** Sends a change and returns the new state, or throws the backend's own explanation. */
async function send(method: string, path: string, body: object): Promise<BackupReport> {
  const res = await apiFetch(path, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new Error(typeof data?.detail === "string" ? data.detail : "That did not work. Try again.");
  return data;
}

export const makeBackup = () => send("POST", "/backup", {});
export const restoreBackup = (path: string) => send("POST", "/backup/restore", { path });
export const setBackupFolder = (folder: string) => send("PUT", "/backup/folder", { folder });

export function formatBytes(n: number): string {
  const units = ["bytes", "KB", "MB", "GB", "TB"];
  let i = 0;
  while (n >= 1000 && i < units.length - 1) { n /= 1000; i++; }
  return `${i && n < 10 ? n.toFixed(1) : Math.round(n)} ${units[i]}`;
}
