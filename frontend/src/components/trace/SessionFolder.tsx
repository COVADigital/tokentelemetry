"use client";

import { Badge } from "@/components/ui";

export interface FolderNow {
  path: string;
  /** unknown: can't be checked from this computer, such as a WSL path or an unplugged drive. */
  status: "exists" | "missing" | "unknown";
  /** "HEAD" when no branch is checked out. null when there is no Git here. */
  branch_now: string | null;
  worktree_of: string | null;
  /** The worktree link is read from the path's shape, because the folder is gone. */
  by_path: boolean;
}

export interface SessionFolderInfo {
  session_id: string;
  folders: FolderNow[];
  more_folders: number;
  branches: string[];
  commit: string | null;
  at_start_only: boolean;
}

const STATUS = {
  exists: null,
  missing: { label: "Missing", tone: "warn" },
  unknown: { label: "Can't check", tone: "neutral" },
} as const;

/** Where the session ran: what its log recorded, and what is there now. */
export default function SessionFolder({ info }: { info: SessionFolderInfo }) {
  const [first, ...others] = info.folders;
  const named = info.branches.filter((b) => b !== "HEAD");
  const label = "text-xs font-medium text-[var(--tt-fg-dim)]";
  const note = "text-xs leading-5 text-[var(--tt-fg-muted)]";
  return (
    <div className="space-y-4">
      {first && (
        <div className="space-y-1">
          <div className={label}>Working directory</div>
          <Path f={first} />
          {first.status === "missing" && <p className={note}>This folder was deleted, moved or renamed since the session ran.</p>}
          {first.status === "unknown" && <p className={note}>This path can&apos;t be checked from this computer.</p>}
          {first.worktree_of && (
            <p className={note}>
              {first.by_path ? "From its path, a Git worktree of " : "A Git worktree of "}
              <span className="break-all font-mono">{first.worktree_of}</span>
            </p>
          )}
        </div>
      )}
      <div className="space-y-1">
        <div className={label}>{named.length > 1 ? `Git branches recorded (${named.length})` : "Git branch recorded"}</div>
        {named.length > 0
          ? <div className="space-y-0.5">{named.map((b) => <div key={b} className="break-all font-mono text-xs leading-6 text-[var(--tt-fg)]">{b}</div>)}</div>
          : <div className="text-[13px] text-[var(--tt-fg)]">{info.branches.length ? "None. No branch was checked out." : "Not recorded"}</div>}
        {info.at_start_only && named.length > 0 && <p className={note}>Recorded once, when the session started.</p>}
        {first?.branch_now && named.length > 0 && first.branch_now !== named.at(-1) && (
          <p className={note}>
            The folder is now on {first.branch_now === "HEAD" ? "no branch" : <span className="break-all font-mono">{first.branch_now}</span>}.
          </p>
        )}
      </div>
      {others.length > 0 && (
        <details>
          <summary className="cursor-pointer text-xs text-[var(--tt-fg-muted)] hover:text-[var(--tt-fg)]">
            Also worked in {(others.length + info.more_folders).toLocaleString()} other {others.length + info.more_folders === 1 ? "folder" : "folders"}
          </summary>
          <ul className="mt-2 space-y-1.5">{others.map((f) => <li key={f.path}><Path f={f} /></li>)}</ul>
          {info.more_folders > 0 && <p className={`${note} mt-1.5`}>{info.more_folders.toLocaleString()} more not listed.</p>}
        </details>
      )}
    </div>
  );
}

function Path({ f }: { f: FolderNow }) {
  const s = STATUS[f.status];
  return (
    <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
      <span className="min-w-0 break-all font-mono text-xs leading-6 text-[var(--tt-fg)]">{f.path}</span>
      {s && <Badge variant={s.tone} size="xs">{s.label}</Badge>}
    </div>
  );
}
