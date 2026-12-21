"use client";

import { useState } from "react";
import Link from "next/link";
import { format } from "date-fns";
import { Bookmark as BookmarkIcon, Pencil, Search } from "lucide-react";
import { AgentBadge, Badge, Button, Card, EmptyState, PageHeader, Skeleton, fieldClass } from "@/components/ui";
import BookmarkDialog from "@/components/saved/BookmarkDialog";
import { useResource } from "@/lib/api";
import { KIND, TAGS, bookmarkHref, type Bookmark } from "@/lib/bookmarks";

const MISSING: Partial<Record<NonNullable<Bookmark["status"]>, string>> = {
  not_found: "This record is no longer in the session's log. The text below was copied when you saved it.",
  log_gone: "The agent has deleted this session's log. The text below was copied when you saved it.",
};

export default function SavedPage() {
  const { data, error, refetch } = useResource<Bookmark[]>("/bookmarks?check=true");
  const [search, setSearch] = useState("");
  const [tag, setTag] = useState("");
  const [editing, setEditing] = useState<Bookmark | null>(null);

  const q = search.trim().toLowerCase();
  const shown = (data ?? []).filter((b) =>
    (!tag || b.tag === tag) &&
    (!q || [b.label, b.note, b.excerpt, b.project, b.session_title].some((t) => t?.toLowerCase().includes(q))));

  return (
    <div className="mx-auto w-full max-w-[1000px] space-y-8 px-8 py-8 pb-20">
      <PageHeader
        eyebrow="Bookmarks"
        title="Saved"
        description="Messages, tool calls and sessions you bookmarked, with your notes."
        icon={<BookmarkIcon size={20} strokeWidth={2.25} />}
      />
      {!data ? (
        error ? (
          <Card>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p className="text-[13px] text-[var(--tt-danger-fg)]">Your saved items could not be loaded. Nothing was lost.</p>
              <Button size="sm" onClick={refetch}>Try again</Button>
            </div>
          </Card>
        ) : <Skeleton className="h-64 w-full" />
      ) : data.length === 0 ? (
        <Card>
          <EmptyState
            title="Nothing saved yet"
            description="Open a session and select the bookmark icon on a message or tool call, or save the whole session from its header."
            action={<Link href="/recall" className="text-[13px] font-medium text-[var(--tt-brand)] hover:underline">Find a session</Link>}
          />
        </Card>
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-3">
            <div className="relative min-w-[220px] flex-1">
              <Search size={14} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[var(--tt-fg-dim)]" />
              <input type="search" aria-label="Search saved items" placeholder="Search labels, notes and text" value={search} onChange={(e) => setSearch(e.target.value)} className={`${fieldClass} pl-9`} />
            </div>
            <div>
              <select aria-label="Type" value={tag} onChange={(e) => setTag(e.target.value)} className={fieldClass}>
                <option value="">All types</option>
                {Object.entries(TAGS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
            </div>
          </div>
          {shown.length === 0 ? (
            <Card><EmptyState className="py-10" title="No saved items match" description="Try another word or type." /></Card>
          ) : (
            <ul className="space-y-3">
              {shown.map((b) => <li key={b.id}><Item b={b} onEdit={() => setEditing(b)} /></li>)}
            </ul>
          )}
        </>
      )}
      {editing && (
        <BookmarkDialog target={editing} saved={editing} onClose={() => setEditing(null)} onChange={refetch} />
      )}
    </div>
  );
}

function Item({ b, onEdit }: { b: Bookmark; onEdit: () => void }) {
  const problem = b.status && MISSING[b.status];
  return (
    <Card className="space-y-3">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          {b.status === "log_gone" ? (
            <span className="break-words text-[15px] font-semibold text-[var(--tt-fg)]">{b.label}</span>
          ) : (
            <Link href={bookmarkHref(b)} className="break-words text-[15px] font-semibold text-[var(--tt-fg)] hover:text-[var(--tt-brand)]">{b.label}</Link>
          )}
          <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-[12px] text-[var(--tt-fg-dim)]">
            <AgentBadge agent={b.agent} />
            {b.tag && <Badge size="sm">{TAGS[b.tag]}</Badge>}
            <span>{KIND[b.kind] ?? "Record"}{b.recorded_at && ` from ${format(new Date(b.recorded_at), "MMM d yyyy, HH:mm")}`}</span>
          </div>
        </div>
        <Button size="sm" variant="ghost" onClick={onEdit} aria-label={`Edit ${b.label}`}><Pencil size={13} /> Edit</Button>
      </div>
      {b.note && <p className="max-w-[75ch] whitespace-pre-wrap break-words text-[14px] leading-6 text-[var(--tt-fg)]">{b.note}</p>}
      {problem && <p className="text-[13px] text-[var(--tt-warn-fg)]">{problem}</p>}
      {b.excerpt && b.excerpt !== b.label && (
        <blockquote className="line-clamp-3 whitespace-pre-wrap break-words rounded-md bg-[var(--tt-sunken)] px-3 py-2 text-[12px] leading-5 text-[var(--tt-fg-muted)]">{b.excerpt}</blockquote>
      )}
      {(b.session_title || b.project) && (
        <p className="truncate text-[12px] text-[var(--tt-fg-dim)]" title={b.project ?? undefined}>
          {b.ref && b.session_title ? `In "${b.session_title}"` : "Session"}{b.project && ` · ${b.project}`}
        </p>
      )}
    </Card>
  );
}
