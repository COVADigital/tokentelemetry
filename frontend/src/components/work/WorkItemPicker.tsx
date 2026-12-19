"use client";

import { useState } from "react";
import Link from "next/link";
import { Button, Dialog, Skeleton, fieldClass } from "@/components/ui";
import { useResource } from "@/lib/api";
import { addSession, createWorkItem, removeSession, type WorkItem } from "@/lib/workItems";

/** Put one session in, or take it out of, the user's work items. */
export default function WorkItemPicker({ session, onClose }: { session: { id: string; agent: string }; onClose: () => void }) {
  const { data, error, refetch } = useResource<WorkItem[]>("/work-items");
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  const run = async (work: () => Promise<unknown>) => {
    setBusy(true);
    setFailed(false);
    try {
      await work();
      await refetch();
    } catch {
      setFailed(true);
    }
    setBusy(false);
  };

  return (
    <Dialog title="Add to a work item" onClose={onClose}>
      <form
        className="flex items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          void run(async () => {
            const { id } = await createWorkItem(title);
            setTitle("");
            await addSession(id, session);
          });
        }}
      >
        <label className="block flex-1 space-y-1.5">
          <span className="text-[12px] font-medium text-[var(--tt-fg-muted)]">New work item</span>
          <input maxLength={200} placeholder="What you are working on" value={title} onChange={(e) => setTitle(e.target.value)} className={fieldClass} />
        </label>
        <Button type="submit" variant="primary" disabled={busy || !title.trim()}>Create</Button>
      </form>
      {failed && <p role="alert" className="mt-3 text-[13px] text-[var(--tt-danger-fg)]">That change was not saved. Try again.</p>}
      <div className="mt-5">
        {!data ? (
          error ? <p className="text-[13px] text-[var(--tt-danger-fg)]">Your work items could not be loaded.</p> : <Skeleton className="h-16 w-full" />
        ) : data.length === 0 ? (
          <p className="text-[13px] text-[var(--tt-fg-muted)]">You have no work items yet.</p>
        ) : (
          <ul className="space-y-1">
            {data.map((w) => {
              const on = w.sessions.some((s) => s.id === session.id);
              return (
                <li key={w.id} className="flex items-center gap-3 rounded-md px-2 py-2 hover:bg-[var(--tt-raised)]">
                  <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-3 text-[13px] text-[var(--tt-fg)]">
                    <input
                      type="checkbox"
                      checked={on}
                      disabled={busy}
                      onChange={() => run(() => (on ? removeSession(w.id, session.id) : addSession(w.id, session)))}
                      className="h-4 w-4 shrink-0 accent-[var(--tt-brand)]"
                    />
                    <span className="truncate" title={w.title}>{w.title}</span>
                    {w.done_at && <span className="shrink-0 text-[12px] text-[var(--tt-fg-dim)]">Done</span>}
                  </label>
                  <Link href={`/work-items/${w.id}`} className="shrink-0 text-[12px] text-[var(--tt-brand)] hover:underline">Open</Link>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </Dialog>
  );
}
