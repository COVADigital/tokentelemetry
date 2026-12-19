"use client";

import { createContext, useContext } from "react";
import Link from "next/link";
import { History } from "lucide-react";
import { fileHref } from "@/lib/fileActivity";

/** The session's project, set by the session page. Without it there is no file page to link to. */
export const FileProjectContext = createContext<string | null>(null);

/** From a tool call that names a file to everything the logs say about that file. */
export default function FileHistoryLink({ input }: { input: unknown }) {
  const project = useContext(FileProjectContext);
  let args = input;
  if (typeof input === "string") {
    try { args = JSON.parse(input); } catch { return null; }
  }
  const file = args && typeof args === "object" ? (args as Record<string, unknown>).file_path : null;
  const plain = (p: string) => p.replace(/\\/g, "/").toLowerCase();
  if (!project || typeof file !== "string" || !plain(file).startsWith(`${plain(project).replace(/\/$/, "")}/`)) return null;
  return (
    <Link href={fileHref(project, file)} className="inline-flex items-center gap-1.5 text-xs font-medium text-[var(--tt-brand)] hover:underline">
      <History size={12} aria-hidden /> Everything recorded about this file
    </Link>
  );
}
