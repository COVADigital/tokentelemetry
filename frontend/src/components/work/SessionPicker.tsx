"use client";

import { useState } from "react";
import { format } from "date-fns";
import { AgentBadge, Button, Dialog, Skeleton, fieldClass } from "@/components/ui";
import { useResource } from "@/lib/api";
import { projectBasename } from "@/lib/paths";
import { addSession, type WorkItem } from "@/lib/workItems";

interface SessionRow { id: string; agent: string; project: string; timestamp: string; display?: string; text?: string; parent_session_id?: string | null }

const SHOWN = 50;

/** Find sessions and add them to a work item. */
export default function SessionPicker({ item, onClose, onAdded }: { item: WorkItem; onClose: () => void; onAdded: () => void }) {
  const { data, error } = useResource<SessionRow[]>("/sessions");
  const [search, setSearch] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  const added = new Set(item.sessions.map((s) => s.id));
  const words = search.toLowerCase().split(/\s+/).filter(Boolean);
  // A subagent's session comes along with its parent.
  const matches = (data ?? []).filter((s) => {
    if (s.parent_session_id) return false;
    const text = `${s.display ?? ""} ${s.text ?? ""} ${s.project} ${s.agent} ${s.id}`.toLowerCase();
    return words.every((w) => text.includes(w));
  });

  const add = async (s: SessionRow) => {
    setBusy(s.id);
    setFailed(false);
    try {
      await addSession(item.id, s);
      onAdded();
    } catch {
      setFailed(true);
    }
    setBusy(null);
  };

  return (
    <Dialog title="Add sessions" onClose={onClose}>
      <input type="search" aria-label="Find a session" placeholder="Title, project, agent or session ID" value={search} onChange={(e) => setSearch(e.target.value)} className={fieldClass} />
      {failed && <p role="alert" className="mt-3 text-[13px] text-[var(--tt-danger-fg)]">That session was not added. Try again.</p>}
      <div className="mt-4">
        {!data ? (
          error ? <p className="text-[13px] text-[var(--tt-danger-fg)]">Sessions could not be loaded.</p> : <Skeleton className="h-40 w-full" />
        ) : matches.length === 0 ? (
          <p className="text-[13px] text-[var(--tt-fg-muted)]">No sessions match.</p>
        ) : (
          <ul className="divide-y divide-[var(--tt-border)]">
            {matches.slice(0, SHOWN).map((s) => {
              const title = s.display || s.text || "Untitled session";
              return (
                <li key={s.id} className="flex items-center gap-3 py-2.5">
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-[13px] font-medium text-[var(--tt-fg)]" title={title}>{title}</p>
                    <p className="mt-1 flex items-center gap-2 text-[12px] text-[var(--tt-fg-dim)]">
                      <AgentBadge agent={s.agent} />
                      <span className="truncate" title={s.project}>{projectBasename(s.project)}</span>
                      <span className="shrink-0">{format(new Date(s.timestamp), "MMM d yyyy")}</span>
                    </p>
                  </div>
                  <Button size="sm" disabled={added.has(s.id) || busy === s.id} onClick={() => add(s)} aria-label={`Add ${title}`}>
                    {added.has(s.id) ? "Added" : "Add"}
                  </Button>
                </li>
              );
            })}
          </ul>
        )}
        {matches.length > SHOWN && (
          <p className="mt-3 text-[12px] text-[var(--tt-fg-dim)]">Showing the {SHOWN} most recent of {matches.length.toLocaleString()}. Search to narrow it down.</p>
        )}
      </div>
    </Dialog>
  );
}
