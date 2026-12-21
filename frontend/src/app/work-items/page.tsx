"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ListTodo } from "lucide-react";
import { AgentBadge, Badge, Button, Card, EmptyState, PageHeader, Skeleton, fieldClass } from "@/components/ui";
import { useResource } from "@/lib/api";
import { completeness, createWorkItem, usageText, type WorkItem } from "@/lib/workItems";

export default function WorkItemsPage() {
  const router = useRouter();
  const { data, error, refetch } = useResource<WorkItem[]>("/work-items");
  const [title, setTitle] = useState("");
  const [failed, setFailed] = useState(false);

  return (
    <div className="mx-auto w-full max-w-[1000px] space-y-8 px-8 py-8 pb-20">
      <PageHeader
        eyebrow="Tasks"
        title="Work items"
        description="Sessions you grouped under one task, across agents, with their combined usage."
        icon={<ListTodo size={20} strokeWidth={2.25} />}
      />
      <form
        className="flex items-end gap-2"
        onSubmit={async (e) => {
          e.preventDefault();
          setFailed(false);
          try {
            router.push(`/work-items/${(await createWorkItem(title)).id}`);
          } catch {
            setFailed(true);
          }
        }}
      >
        <label className="block flex-1 space-y-1.5">
          <span className="text-[12px] font-medium text-[var(--tt-fg-muted)]">New work item</span>
          <input maxLength={200} placeholder="What you are working on" value={title} onChange={(e) => setTitle(e.target.value)} className={fieldClass} />
        </label>
        <Button type="submit" variant="primary" disabled={!title.trim()}>Create</Button>
      </form>
      {failed && <p role="alert" className="text-[13px] text-[var(--tt-danger-fg)]">The work item was not created. Try again.</p>}
      {!data ? (
        error ? (
          <Card>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p className="text-[13px] text-[var(--tt-danger-fg)]">Your work items could not be loaded. Nothing was lost.</p>
              <Button size="sm" onClick={refetch}>Try again</Button>
            </div>
          </Card>
        ) : <Skeleton className="h-48 w-full" />
      ) : data.length === 0 ? (
        <Card><EmptyState title="No work items yet" description="Create one above, then add the sessions that belong to it. You can also add a session from its own page." /></Card>
      ) : (
        <ul className="space-y-3">
          {data.map((w) => (
            <li key={w.id}>
              <Card className="space-y-2">
                <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-2">
                  <div className="min-w-0 flex-1">
                    <Link href={`/work-items/${w.id}`} className="break-words text-[15px] font-semibold text-[var(--tt-fg)] hover:text-[var(--tt-brand)]">{w.title}</Link>
                    {w.done_at && <Badge size="sm" variant="success" className="ml-2">Done</Badge>}
                  </div>
                  <p className="tabular text-[13px] text-[var(--tt-fg-muted)]">
                    {w.sessions.length} {w.sessions.length === 1 ? "session" : "sessions"}
                    {w.sessions.length > 0 && ` · ${usageText(w.usage)}`}
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2 text-[12px] text-[var(--tt-fg-dim)]">
                  {[...new Set(w.sessions.map((s) => s.agent))].map((a) => <AgentBadge key={a} agent={a} />)}
                  {(w.usage.cost_missing_count > 0 || !w.sessions.length) && <span>{completeness(w.usage, w.sessions.length)}</span>}
                </div>
              </Card>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
