"use client";

import { useRef, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { format } from "date-fns";
import { Check, History, Pencil, Plus, Sparkles } from "lucide-react";
import { AgentBadge, Badge, Button, Card, CardTitle, Dialog, Skeleton, fieldClass } from "@/components/ui";
import { SummaryErrorCard } from "@/components/summarizer/SummaryPanel";
import { useResource } from "@/lib/api";
import { refSpan } from "@/lib/commands";
import { projectBasename } from "@/lib/paths";
import { draftResume, origin, removeItem, saveItem, type ItemKind, type ProjectResume, type ResumeItem } from "@/lib/projectResume";
import type { SummaryErrorInfo } from "@/lib/summarizer";

const GROUPS: Array<{ kind: ItemKind; title: string; empty: string }> = [
  { kind: "task", title: "Last task", empty: "No request found in the recent logs." },
  { kind: "issue", title: "Still open", empty: "No failing check or saved problem found. That does not prove there is none." },
  { kind: "next", title: "Next steps", empty: "Nothing noted yet." },
];

type Draft = { item?: ResumeItem; kind: ItemKind };

/** The project's most recent task, open problems and next steps, across agents. */
export default function WhereYouLeftOff({ project }: { project: string }) {
  const pathname = usePathname();
  const { data, error, refetch } = useResource<ProjectResume>(`/projects/resume?project=${encodeURIComponent(project)}`);
  const [editing, setEditing] = useState<Draft | null>(null);
  const [drafting, setDrafting] = useState(false);
  const [failed, setFailed] = useState(false);
  const [draftError, setDraftError] = useState<SummaryErrorInfo | null>(null);

  const top = useRef<HTMLDivElement>(null);

  const change = async (work: () => Promise<unknown>) => {
    setFailed(false);
    try {
      await work();
      setEditing(null);
      await refetch();
      return true;
    } catch {
      setFailed(true);
      return false;
    }
  };
  // The button that was pressed goes away with its item, so the keyboard goes on from the top of the card.
  const settle = async (work: () => Promise<unknown>) => { if (await change(work)) top.current?.focus(); };

  if (!data) {
    return error ? (
      <Card className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <p className="text-[13px] text-[var(--tt-danger-fg)]">Where you left off could not be worked out.</p>
        <Button size="sm" onClick={refetch}>Try again</Button>
      </Card>
    ) : <Skeleton className="mb-4 h-56 w-full" />;
  }

  const sessionHref = (id: string, agent: string, ref?: string | null) =>
    `/sessions/${encodeURIComponent(id)}?agent=${encodeURIComponent(agent)}${ref ? `&span=${encodeURIComponent(refSpan(ref))}` : ""}&from=${encodeURIComponent(pathname)}`;
  const resolved = data.items.filter((i) => i.resolved_at);

  return (
    <Card padding="none" className="mb-4">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--tt-border)] px-5 py-4">
        <div ref={top} tabIndex={-1} className="rounded-[var(--tt-radius)]"><CardTitle><History size={14} className="text-[var(--tt-brand)]" /> Where you left off</CardTitle></div>
        <div className="flex items-center gap-2">
          <Button size="sm" onClick={() => setEditing({ kind: "next" })}><Plus size={13} /> Add</Button>
          {data.drafts_with && data.sessions.length > 0 && (
            <Button
              size="sm"
              disabled={drafting}
              title={`Asks ${data.drafts_with} to read the last conversations and suggest open issues and next steps`}
              onClick={async () => {
                setDrafting(true);
                setDraftError(null);
                await change(async () => setDraftError((await draftResume(project)).error_info));
                setDrafting(false);
              }}
            >
              <Sparkles size={13} /> {drafting ? "Drafting…" : "Draft with AI"}
            </Button>
          )}
        </div>
      </div>

      <div className="space-y-5 px-5 py-5">
        {failed && !editing && <p role="alert" className="text-[13px] text-[var(--tt-danger-fg)]">That did not work. Try again.</p>}
        {data.unreadable > 0 && (
          <p className="text-[13px] text-[var(--tt-warn-fg)]">
            {data.unreadable === 1 ? "One recent session" : `${data.unreadable} recent sessions`} could not be read, so this may be out of date.
          </p>
        )}
        {draftError && <SummaryErrorCard info={draftError} />}
        {GROUPS.map((g) => {
          const items = data.items.filter((i) => i.kind === g.kind && !i.resolved_at);
          return (
            <section key={g.kind} aria-label={g.title} className="grid gap-x-6 gap-y-2 lg:grid-cols-[112px_minmax(0,1fr)]">
              <h3 className="pt-0.5 text-[13px] font-medium text-[var(--tt-fg-muted)]">{g.title}</h3>
              {items.length === 0 ? <p className="text-[13px] leading-6 text-[var(--tt-fg-dim)]">{g.empty}</p> : (
                <ul className="space-y-3">
                  {items.map((i) => {
                    const from = origin(i);
                    return (
                      <li key={i.key ?? i.id} className="flex items-start gap-3">
                        <div className="min-w-0 flex-1">
                          <p className="max-w-[75ch] whitespace-pre-wrap break-words text-[14px] leading-6 text-[var(--tt-fg)]">{i.text}</p>
                          <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-[12px] text-[var(--tt-fg-dim)]">
                            {from.inferred && <Badge size="sm">Inferred</Badge>}
                            <span>{from.label}{i.at && `, ${format(new Date(i.at), "MMM d, HH:mm")}`}</span>
                            {i.session_id && i.agent && <Link href={sessionHref(i.session_id, i.agent, i.ref)} className="text-[var(--tt-brand)] hover:underline">Show in session</Link>}
                          </p>
                        </div>
                        <div className="flex shrink-0 gap-1">
                          <Button size="sm" variant="ghost" title="Edit" aria-label={`Edit: ${i.text}`} onClick={() => setEditing({ item: i, kind: i.kind })}><Pencil size={13} /></Button>
                          <Button size="sm" variant="ghost" title="Mark resolved" aria-label={`Mark resolved: ${i.text}`} onClick={() => settle(() => saveItem(project, { ...i, resolved: true }))}><Check size={14} /></Button>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              )}
            </section>
          );
        })}
        {data.work_items.length > 0 && (
          <section aria-label="Work items" className="grid gap-x-6 gap-y-2 lg:grid-cols-[112px_minmax(0,1fr)]">
            <h3 className="pt-0.5 text-[13px] font-medium text-[var(--tt-fg-muted)]">Work items</h3>
            <p className="flex flex-wrap gap-x-4 gap-y-1 text-[13px] leading-6">
              {data.work_items.map((w) => <Link key={w.id} href={`/work-items/${w.id}`} className="text-[var(--tt-brand)] hover:underline">{w.title}</Link>)}
            </p>
          </section>
        )}
        {resolved.length > 0 && (
          <details>
            <summary className="cursor-pointer text-[13px] text-[var(--tt-fg-muted)] hover:text-[var(--tt-fg)]">Resolved ({resolved.length})</summary>
            <ul className="mt-2 space-y-1">
              {resolved.map((i) => (
                <li key={i.key ?? i.id} className="flex items-center gap-3">
                  <span className="min-w-0 flex-1 truncate text-[13px] text-[var(--tt-fg-dim)]" title={i.text}>{i.text}</span>
                  <Button size="sm" variant="ghost" aria-label={`Reopen: ${i.text}`} onClick={() => settle(() => saveItem(project, { ...i, resolved: false }))}>Reopen</Button>
                </li>
              ))}
            </ul>
          </details>
        )}
      </div>

      {data.sessions.length > 0 && (
        <div className="border-t border-[var(--tt-border)] px-5 py-4">
          <h3 className="text-[13px] font-medium text-[var(--tt-fg-muted)]">Based on your last {data.sessions.length === 1 ? "conversation" : `${data.sessions.length} conversations`}</h3>
          <ul className="mt-3 space-y-3">
            {data.sessions.map((s) => (
              <li key={s.id} className="min-w-0">
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                  <Link href={sessionHref(s.id, s.agent, s.reply_ref)} className="max-w-full truncate text-[13px] font-medium text-[var(--tt-fg)] hover:text-[var(--tt-brand)]">{s.title || "Untitled session"}</Link>
                  <AgentBadge agent={s.agent} />
                  {s.timestamp && <span className="text-[12px] text-[var(--tt-fg-dim)]">{format(new Date(s.timestamp), "MMM d, HH:mm")}</span>}
                  {s.folder && <span className="max-w-full truncate text-[12px] text-[var(--tt-fg-dim)]" title={s.folder}>in {s.folder.startsWith(`${project}/`) ? s.folder.slice(project.length + 1) : projectBasename(s.folder)}</span>}
                  {s.has_plan && <Link href={`/projects/${encodeURIComponent(project)}/plans`} className="text-[12px] text-[var(--tt-brand)] hover:underline">Plan</Link>}
                </div>
                <p className="mt-1 line-clamp-2 max-w-[90ch] break-words text-[13px] leading-5 text-[var(--tt-fg-muted)]">
                  {s.summary ? `Summary: ${s.summary}` : s.reply ? `Last reply: ${s.reply}` : "No reply found in the log."}
                </p>
              </li>
            ))}
          </ul>
        </div>
      )}

      {editing && (
        <ItemDialog
          draft={editing}
          failed={failed}
          onClose={() => { setEditing(null); setFailed(false); }}
          onSave={(text, kind) => change(() => saveItem(project, editing.item ? { ...editing.item, text, edited: true } : { text, kind, source: "you" }))}
          onRemove={editing.item?.id && !editing.item.key ? () => settle(() => removeItem(project, editing.item!.id!)) : undefined}
        />
      )}
    </Card>
  );
}

function ItemDialog({ draft, failed, onClose, onSave, onRemove }: {
  draft: Draft; failed: boolean; onClose: () => void; onSave: (text: string, kind: ItemKind) => void; onRemove?: () => void;
}) {
  const [text, setText] = useState(draft.item?.text ?? "");
  const [kind, setKind] = useState(draft.kind);
  return (
    <Dialog title={draft.item ? "Edit" : "Add to where you left off"} onClose={onClose}>
      <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); onSave(text, kind); }}>
        <label className="block space-y-1.5">
          <span className="text-[12px] font-medium text-[var(--tt-fg-muted)]">Text</span>
          <textarea required rows={4} maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} className={fieldClass} />
        </label>
        {!draft.item && (
          <label className="block space-y-1.5">
            <span className="text-[12px] font-medium text-[var(--tt-fg-muted)]">Where it belongs</span>
            <select value={kind} onChange={(e) => setKind(e.target.value as ItemKind)} className={fieldClass}>
              {GROUPS.map((g) => <option key={g.kind} value={g.kind}>{g.title}</option>)}
            </select>
          </label>
        )}
        {failed && <p role="alert" className="text-[13px] text-[var(--tt-danger-fg)]">That change was not saved. Try again.</p>}
        <div className="flex items-center justify-between gap-3">
          {onRemove ? <Button type="button" variant="ghost" onClick={onRemove}>Remove</Button> : <span />}
          <div className="flex gap-2">
            <Button type="button" onClick={onClose}>Cancel</Button>
            <Button type="submit" variant="primary" disabled={!text.trim()}>Save</Button>
          </div>
        </div>
      </form>
    </Dialog>
  );
}
