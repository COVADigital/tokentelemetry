"use client";

import { useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { format } from "date-fns";
import { Plus, X } from "lucide-react";
import { AgentBadge, Badge, Button, Card, Dialog, EmptyState, PageHeader, Section, Skeleton, StatTile, fieldClass } from "@/components/ui";
import SessionPicker from "@/components/work/SessionPicker";
import { useResource } from "@/lib/api";
import { bookmarkHref, type Bookmark } from "@/lib/bookmarks";
import { CHECK_LABEL, STATE, commandFacts, refSpan, type SessionCommands } from "@/lib/commands";
import { projectBasename } from "@/lib/paths";
import { completeness, costText, deleteWorkItem, removeSession, tokensText, updateWorkItem, usageText, type WorkItem, type WorkSession } from "@/lib/workItems";

export default function WorkItemPage() {
  const id = Number(useParams().id);
  const router = useRouter();
  const { data, error, refetch } = useResource<WorkItem[]>("/work-items");
  const { data: bookmarks } = useResource<Bookmark[]>("/bookmarks");
  const [dialog, setDialog] = useState<"sessions" | "edit" | "delete" | null>(null);
  const [failed, setFailed] = useState(false);
  const item = data?.find((w) => w.id === id);

  const run = async (work: () => Promise<unknown>, then: () => void = refetch) => {
    setFailed(false);
    try {
      await work();
      setDialog(null);
      then();
    } catch {
      setFailed(true);
    }
  };

  if (!item) {
    return (
      <div className="mx-auto w-full max-w-[1000px] space-y-6 px-8 py-8">
        {!data && !error ? <Skeleton className="h-64 w-full" /> : (
          <Card>
            <EmptyState
              title={data ? "This work item does not exist" : "This work item could not be loaded"}
              description={data ? "It may have been deleted." : "Nothing was lost. Check that the dashboard is still running."}
              action={data ? <Link href="/work-items" className="text-[13px] text-[var(--tt-brand)] hover:underline">All work items</Link> : <Button size="sm" onClick={refetch}>Try again</Button>}
            />
          </Card>
        )}
      </div>
    );
  }

  const members = new Set(item.sessions.map((s) => s.id));
  const saved = (bookmarks ?? []).filter((b) => members.has(b.session_id));
  const projects = new Set(item.sessions.map((s) => s.project).filter(Boolean));

  return (
    <div className="mx-auto w-full max-w-[1000px] space-y-8 px-8 py-8 pb-20">
      <PageHeader
        backHref="/work-items"
        title={<span className="whitespace-normal break-words">{item.title}</span>}
        description={item.done_at ? `Marked done ${format(new Date(item.done_at), "MMM d yyyy")}` : undefined}
        actions={<>
          <Button onClick={() => run(() => updateWorkItem(id, { done: !item.done_at }))}>{item.done_at ? "Reopen" : "Mark done"}</Button>
          <Button onClick={() => setDialog("edit")}>Edit</Button>
          <Button variant="ghost" onClick={() => setDialog("delete")}>Delete</Button>
        </>}
      />
      {failed && <p role="alert" className="text-[13px] text-[var(--tt-danger-fg)]">That change was not saved. Try again.</p>}
      {item.note && <p className="max-w-[75ch] whitespace-pre-wrap break-words text-[14px] leading-6 text-[var(--tt-fg)]">{item.note}</p>}

      <div className="space-y-3">
        <div className="grid gap-3 sm:grid-cols-3">
          <StatTile label="Tokens" value={item.sessions.length ? tokensText(item.usage) : "—"} />
          <StatTile label="API equiv." value={item.sessions.length ? costText(item.usage) : "—"} />
          <StatTile label={projects.size === 1 ? "Project" : "Projects"} value={projects.size === 1 ? projectBasename([...projects][0]) : projects.size || "—"} />
        </div>
        <p className="text-[12px] leading-5 text-[var(--tt-fg-muted)]">
          {completeness(item.usage, item.sessions.length)}{item.sessions.length > 0 && " The cost is what this usage would cost at API prices, not what you paid."}
        </p>
      </div>

      <Section title="Sessions" actions={<Button size="sm" onClick={() => setDialog("sessions")}><Plus size={14} /> Add sessions</Button>}>
        {item.sessions.length === 0 ? (
          <Card><EmptyState className="py-10" title="No sessions yet" description="Add the sessions that belong to this task." /></Card>
        ) : (
          <Card padding="none">
            <ul className="divide-y divide-[var(--tt-border)]">
              {item.sessions.map((s) => <SessionItem key={s.id} s={s} from={`/work-items/${id}`} onRemove={() => run(() => removeSession(id, s.id))} />)}
            </ul>
          </Card>
        )}
      </Section>

      {saved.length > 0 && (
        <Section title="Saved from these sessions">
          <Card padding="none">
            <ul className="divide-y divide-[var(--tt-border)]">
              {saved.map((b) => (
                <li key={b.id} className="px-5 py-3">
                  <Link href={bookmarkHref(b)} className="break-words text-[13px] font-medium text-[var(--tt-fg)] hover:text-[var(--tt-brand)]">{b.label}</Link>
                  {b.note && <p className="mt-1 line-clamp-3 whitespace-pre-wrap break-words text-[13px] leading-5 text-[var(--tt-fg-muted)]">{b.note}</p>}
                </li>
              ))}
            </ul>
          </Card>
        </Section>
      )}

      {dialog === "sessions" && <SessionPicker item={item} onClose={() => setDialog(null)} onAdded={refetch} />}
      {dialog === "edit" && <EditDialog item={item} onClose={() => setDialog(null)} onSave={(change) => run(() => updateWorkItem(id, change))} failed={failed} />}
      {dialog === "delete" && (
        <Dialog title="Delete this work item?" onClose={() => setDialog(null)}>
          <p className="text-[13px] leading-6 text-[var(--tt-fg-muted)]">This removes the group and its note. The sessions and anything you saved from them stay.</p>
          <div className="mt-5 flex justify-end gap-2">
            <Button onClick={() => setDialog(null)}>Cancel</Button>
            <Button variant="danger" onClick={() => run(() => deleteWorkItem(id), () => router.push("/work-items"))}>Delete</Button>
          </div>
        </Dialog>
      )}
    </div>
  );
}

function SessionItem({ s, from, onRemove }: { s: WorkSession; from: string; onRemove: () => void }) {
  const { data } = useResource<SessionCommands>(s.log_gone ? null : `/sessions/${encodeURIComponent(s.id)}/commands?agent=${encodeURIComponent(s.agent)}`);
  const check = data?.commands.filter((c) => c.checks.length).at(-1);
  const href = `/sessions/${encodeURIComponent(s.id)}?agent=${encodeURIComponent(s.agent)}&from=${encodeURIComponent(from)}`;
  const title = s.title || "Untitled session";
  const facts = check && commandFacts(check);
  return (
    <li className="flex items-start gap-4 px-5 py-4">
      <div className="min-w-0 flex-1 space-y-1.5">
        <Link href={href} className="block truncate text-[14px] font-medium text-[var(--tt-fg)] hover:text-[var(--tt-brand)]" title={title}>{title}</Link>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[12px] text-[var(--tt-fg-dim)]">
          <AgentBadge agent={s.agent} />
          {s.project && <span className="max-w-[220px] truncate" title={s.project}>{projectBasename(s.project)}</span>}
          {s.timestamp && <span>{format(new Date(s.timestamp), "MMM d yyyy, HH:mm")}</span>}
          <span className="tabular">{usageText(s.usage)}</span>
          {s.subagent_sessions > 0 && <span>Includes {s.subagent_sessions} subagent {s.subagent_sessions === 1 ? "session" : "sessions"}</span>}
        </div>
        {s.log_gone && <p className="text-[12px] text-[var(--tt-warn-fg)]">The agent has deleted this session&apos;s log.</p>}
        {check && (
          <p className="flex flex-wrap items-center gap-2 text-[12px] text-[var(--tt-fg-muted)]">
            <span>Last check in the log</span>
            <Badge size="sm" variant={STATE[check.state].tone}>{STATE[check.state].label}</Badge>
            <Link href={`${href}&span=${encodeURIComponent(refSpan(check.subagent ? `${check.subagent}/${check.ref}` : check.ref))}`} className="hover:text-[var(--tt-brand)]">
              {check.checks.map((k) => CHECK_LABEL[k]).join(", ")}{facts && ` · ${facts}`}
            </Link>
          </p>
        )}
      </div>
      <button type="button" onClick={onRemove} aria-label={`Remove ${title} from this work item`} title="Remove from this work item" className="shrink-0 rounded p-1.5 text-[var(--tt-fg-dim)] hover:bg-[var(--tt-raised)] hover:text-[var(--tt-fg)]">
        <X size={14} />
      </button>
    </li>
  );
}

function EditDialog({ item, onClose, onSave, failed }: { item: WorkItem; onClose: () => void; onSave: (change: { title: string; note: string }) => void; failed: boolean }) {
  const [title, setTitle] = useState(item.title);
  const [note, setNote] = useState(item.note);
  return (
    <Dialog title="Edit work item" onClose={onClose}>
      <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); onSave({ title, note }); }}>
        <label className="block space-y-1.5">
          <span className="text-[12px] font-medium text-[var(--tt-fg-muted)]">Title</span>
          <input required maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} className={fieldClass} />
        </label>
        <label className="block space-y-1.5">
          <span className="text-[12px] font-medium text-[var(--tt-fg-muted)]">Your note</span>
          <textarea rows={5} maxLength={10000} value={note} onChange={(e) => setNote(e.target.value)} className={fieldClass} />
        </label>
        {failed && <p role="alert" className="text-[13px] text-[var(--tt-danger-fg)]">That change was not saved. Try again.</p>}
        <div className="flex justify-end gap-2">
          <Button type="button" onClick={onClose}>Cancel</Button>
          <Button type="submit" variant="primary" disabled={!title.trim()}>Save</Button>
        </div>
      </form>
    </Dialog>
  );
}
