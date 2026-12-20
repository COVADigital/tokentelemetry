"use client";

import { useState } from "react";
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { format } from "date-fns";
import { ArrowLeft, FileText, Search } from "lucide-react";
import { AgentBadge, Badge, Button, Card, EmptyState, Skeleton, TBody, TD, TH, THead, TR, Table, fieldClass } from "@/components/ui";
import { useResource } from "@/lib/api";
import { CHECK_LABEL, STATE, commandFacts } from "@/lib/commands";
import {
  UNCERTAIN, coverageNotes, fileHref, insideProject, itemHref,
  type Coverage, type FileActivity, type FileItem, type FileSession, type ProjectFiles, type WorkingCopy,
} from "@/lib/fileActivity";
import { useProject } from "../_lib/project-context";

const when = (at: string | null) => (at ? format(new Date(at), "MMM d, HH:mm") : "No time");

export default function FilesPage() {
  const { decodedPath } = useProject();
  const file = useSearchParams().get("file");
  const [limit, setLimit] = useState(40);
  const all = () => setLimit(500);
  return file
    ? <OneFile key={`${file}:${limit}`} project={decodedPath} file={file} limit={limit} onAll={all} />
    : <FileList key={limit} project={decodedPath} limit={limit} onAll={all} />;
}

function CoverageNote({ c, onAll }: { c: Coverage; onAll: () => void }) {
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-2 text-[12px] leading-5 text-[var(--tt-fg-muted)]">
      <p>{coverageNotes(c).join(" ")}</p>
      {c.checked + c.unreadable < Math.min(c.total, 500) && <Button size="sm" onClick={onAll}>Look at older sessions too</Button>}
    </div>
  );
}

const COPIES = 6;

/** Work in a worktree is on files of its own, so it is linked to, never counted here. */
function Copies({ copies = [], file }: { copies?: WorkingCopy[]; file?: string }) {
  if (!copies.length) return null;
  return (
    <p className="max-w-[75ch] text-[12px] leading-5 text-[var(--tt-fg-muted)]">
      Agents also worked in {copies.length === 1 ? "another working copy" : `${copies.length.toLocaleString()} other working copies`} of this repository, not counted here.{" "}
      {file ? "See the same path in " : "See the files in "}
      {copies.slice(0, COPIES).map((c, n) => (
        <span key={c.project}>
          {n > 0 && ", "}
          <Link href={file ? fileHref(c.project, file) : `/projects/${encodeURIComponent(c.project)}/files`} title={c.project} className="text-[var(--tt-brand)] hover:underline">{c.project.split("/").pop()}</Link>
          {` (${c.session_count.toLocaleString()} ${c.session_count === 1 ? "session" : "sessions"})`}
        </span>
      ))}
      {copies.length > COPIES && ` and ${(copies.length - COPIES).toLocaleString()} more`}.
    </p>
  );
}

function Failed({ text, onRetry }: { text: string; onRetry?: () => void }) {
  return (
    <Card className="flex flex-wrap items-center justify-between gap-3">
      <p className="text-[13px] text-[var(--tt-danger-fg)]">{text}</p>
      {onRetry && <Button size="sm" onClick={onRetry}>Try again</Button>}
    </Card>
  );
}

const LIST_STEP = 100;

function FileList({ project, limit, onAll }: { project: string; limit: number; onAll: () => void }) {
  const { data, error, refetch } = useResource<ProjectFiles>(`/projects/files?project=${encodeURIComponent(project)}&limit=${limit}`);
  const [search, setSearch] = useState("");
  const [shown, setShown] = useState(LIST_STEP);
  if (!data) {
    if (!error) return <Loading />;
    return /\b404\b/.test(error.message)
      ? <Failed text="There are no sessions in this project." />
      : <Failed text="The files could not be worked out from the logs." onRetry={refetch} />;
  }
  const q = search.trim().toLowerCase().replace(/\\/g, "/");
  const found = data.files.filter((f) => insideProject(project, f.path).toLowerCase().includes(q));
  return (
    <div className="space-y-4">
      <p className="max-w-[75ch] text-[13px] leading-6 text-[var(--tt-fg-muted)]">
        Files that agents&apos; edit and read tools named, last changed first. Changes made by shell commands, by you or by other programs are not in this list.
      </p>
      <CoverageNote c={data.coverage} onAll={onAll} />
      <Copies copies={data.copies} />
      {data.files.length === 0 ? (
        <Card><EmptyState icon={<FileText size={20} />} title="No files recorded" description="No edit or read tool call in these sessions names a file in this project. Files may still have been changed by shell commands." /></Card>
      ) : (
        <>
          <div className="relative max-w-[420px]">
            <Search size={14} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[var(--tt-fg-dim)]" />
            <input type="search" aria-label="Find a file" placeholder="Find a file" value={search} onChange={(e) => { setSearch(e.target.value); setShown(LIST_STEP); }} className={`${fieldClass} pl-9`} />
          </div>
          {found.length === 0 ? (
            <Card><EmptyState title="No file matches" description="Search looks at the path inside the project." /></Card>
          ) : (
            <Card padding="none" className="overflow-hidden">
              <Table className="table-fixed">
                <THead>
                  <tr>
                    <TH>File</TH>
                    <TH className="w-[92px] text-right">Changes</TH>
                    <TH className="w-[72px] text-right">Reads</TH>
                    <TH className="w-[96px] text-right max-lg:hidden">Sessions</TH>
                    <TH className="w-[124px] text-right">Last changed</TH>
                  </tr>
                </THead>
                <TBody>
                  {found.slice(0, shown).map((f) => {
                    const path = insideProject(project, f.path);
                    const cut = path.lastIndexOf("/") + 1;
                    return (
                    <TR key={f.path} className="hover:bg-[var(--tt-raised)]">
                      <TD>
                        <Link href={fileHref(project, f.path)} title={path} className="group/link block font-mono text-[12px]">
                          <span className="block truncate text-[var(--tt-brand)] group-hover/link:underline">{path.slice(cut)}</span>
                          {cut > 0 && <span className="block truncate text-[var(--tt-fg-dim)]">{path.slice(0, cut)}</span>}
                        </Link>
                      </TD>
                      <TD className="tabular text-right">
                        {f.changed.toLocaleString()}
                        {f.unconfirmed > 0 && <span className="block text-[12px] text-[var(--tt-fg-muted)]">+{f.unconfirmed} unclear</span>}
                      </TD>
                      <TD className="tabular text-right">{f.read.toLocaleString()}</TD>
                      <TD className="tabular text-right max-lg:hidden">{f.sessions.toLocaleString()}</TD>
                      <TD className="tabular whitespace-nowrap text-right text-[12px] text-[var(--tt-fg-muted)]">{f.last_changed_at ? when(f.last_changed_at) : "Only read"}</TD>
                    </TR>
                    );
                  })}
                </TBody>
              </Table>
              {found.length > shown && (
                <div className="flex flex-wrap items-center gap-3 px-4 py-3">
                  <Button size="sm" onClick={() => setShown((n) => n + LIST_STEP)}>Show more</Button>
                  <span className="text-[12px] text-[var(--tt-fg-muted)]">{shown.toLocaleString()} of {found.length.toLocaleString()} shown</span>
                </div>
              )}
            </Card>
          )}
          {data.file_count > data.files.length && (
            <p className="text-[12px] text-[var(--tt-fg-muted)]">Only the {data.files.length.toLocaleString()} most recently changed of {data.file_count.toLocaleString()} files are listed.</p>
          )}
        </>
      )}
    </div>
  );
}

function OneFile({ project, file, limit, onAll }: { project: string; file: string; limit: number; onAll: () => void }) {
  const pathname = usePathname();
  const { data, error, refetch } = useResource<FileActivity>(`/projects/file-activity?project=${encodeURIComponent(project)}&path=${encodeURIComponent(file)}&limit=${limit}`);
  const back = <Link href={pathname} className="inline-flex items-center gap-1.5 text-[12px] text-[var(--tt-fg-muted)] hover:text-[var(--tt-fg)]"><ArrowLeft size={13} /> All files</Link>;
  if (!data) {
    return (
      <div className="space-y-4">
        {back}
        {!error ? <Loading />
          : /\b400\b/.test(error.message) ? <Failed text="That file is not in this project." />
          : /\b404\b/.test(error.message) ? <Failed text="There are no sessions in this project." />
          : <Failed text="This file's activity could not be worked out from the logs." onRetry={refetch} />}
      </div>
    );
  }
  const path = insideProject(project, data.path);
  const changes = data.sessions.flatMap((s) => s.items).filter((i) => i.action === "changed" && i.state === "done").length;
  const unsure = (["after_change", "same_name"] as const).filter((l) => data.sessions.some((s) => s.items.some((i) => i.link === l)));
  const from = `${pathname}?file=${encodeURIComponent(file)}`;
  return (
    <div className="space-y-4">
      {back}
      <div>
        <h2 className="break-all font-mono text-[15px] font-semibold leading-6 text-[var(--tt-fg)]">{path}</h2>
        <p className="mt-1 max-w-[75ch] text-[13px] leading-6 text-[var(--tt-fg-muted)]">
          {data.sessions.length > 0 && `${changes === 0 ? "No finished change" : changes === 1 ? "1 change" : `${changes.toLocaleString()} changes`} by agents' edit tools, found in ${data.sessions.length === 1 ? "1 session that names" : `${data.sessions.length.toLocaleString()} sessions that name`} it. `}
          Taken from the logs, not from the file. Changes made by shell commands, by you or by other programs do not show here as changes.
        </p>
      </div>
      <CoverageNote c={data.coverage} onAll={onAll} />
      <Copies copies={data.copies} file={path} />
      {unsure.length > 0 && (
        <dl className="space-y-1 text-[12px] leading-5 text-[var(--tt-fg-muted)]">
          {unsure.map((l) => <div key={l}><dt className="inline font-medium text-[var(--tt-warn-fg)]">{UNCERTAIN[l]!.label}</dt><dd className="inline"> means {UNCERTAIN[l]!.note}</dd></div>)}
        </dl>
      )}
      {data.sessions.length === 0 ? (
        <Card><EmptyState icon={<FileText size={20} />} title="Nothing recorded about this file" description="No tool call or command in these sessions names it. That does not prove it never changed." /></Card>
      ) : data.sessions.map((s) => <SessionCard key={`${s.agent}:${s.id}`} s={s} from={from} />)}
    </div>
  );
}

/** Changes and checks first; reads and other commands only on request, as there can be hundreds. */
function SessionCard({ s, from }: { s: FileSession; from: string }) {
  const [all, setAll] = useState(false);
  const main = s.items.filter((i) => i.action === "changed" || i.action === "check");
  const rest = s.items.length - main.length;
  const rows = all ? s.items : main;
  return (
    <Card padding="none" className="overflow-hidden">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 px-5 py-3">
        <AgentBadge agent={s.agent} />
        <h3 className="min-w-0 flex-1 truncate text-[13px] font-semibold text-[var(--tt-fg)]" title={s.title ?? undefined}>
          <Link href={`/sessions/${encodeURIComponent(s.id)}?agent=${encodeURIComponent(s.agent)}&from=${encodeURIComponent(from)}`} className="hover:underline">{s.title || "Untitled session"}</Link>
        </h3>
        <span className="tabular whitespace-nowrap text-[12px] text-[var(--tt-fg-dim)]">{when(s.timestamp)}</span>
      </div>
      {rows.length > 0 && (
        <ol className="divide-y divide-[var(--tt-border)] border-t border-[var(--tt-border)]">
          {rows.map((i, n) => <Row key={`${i.ref}-${n}`} i={i} href={itemHref(s, i, from)} />)}
        </ol>
      )}
      {(rest > 0 || s.item_count > s.items.length) && (
        <div className="flex flex-wrap items-center gap-3 border-t border-[var(--tt-border)] px-5 py-3">
          {rest > 0 && <Button size="sm" onClick={() => setAll((v) => !v)} aria-expanded={all}>{all ? "Show only changes and checks" : `Show ${rest.toLocaleString()} ${rest === 1 ? "read or command" : "reads and commands"}`}</Button>}
          {s.item_count > s.items.length && <span className="text-[12px] text-[var(--tt-fg-muted)]">Only the last {s.items.length.toLocaleString()} of {s.item_count.toLocaleString()} records are here. Open the session for the rest.</span>}
        </div>
      )}
    </Card>
  );
}

const FILE_STATE = {
  changed: { done: ["Changed", "success"], failed: ["Change failed", "danger"], no_result: ["No result", "warn"] },
  read: { done: ["Read", "neutral"], failed: ["Read failed", "neutral"], no_result: ["No result", "neutral"] },
} as const;

function Row({ i, href }: { i: FileItem; href: string }) {
  const tool = i.action === "changed" || i.action === "read";
  const [label, tone] = tool
    ? FILE_STATE[i.action as "changed" | "read"][i.state as "done" | "failed" | "no_result"]
    : [STATE[i.state as keyof typeof STATE].label, STATE[i.state as keyof typeof STATE].tone];
  const facts = i.action === "check" ? commandFacts({ exit_code: null, counts: i.counts ?? null, seconds: null }) : "";
  const unsure = UNCERTAIN[i.link];
  return (
    <li>
      <Link href={href} className="grid grid-cols-[112px_minmax(0,1fr)_auto] items-start gap-3 px-5 py-2.5 transition-colors hover:bg-[var(--tt-raised)] focus-visible:outline focus-visible:-outline-offset-2 focus-visible:outline-[var(--tt-border-focus)]">
        <Badge variant={tone} size="sm" className="justify-self-start whitespace-nowrap">{label}</Badge>
        <span className="min-w-0 text-[13px] text-[var(--tt-fg)]">
          <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
            {tool ? `${i.tool} tool` : i.action === "check" ? (i.checks ?? []).map((k) => CHECK_LABEL[k]).join(", ") : "Command"}
            {facts && <span className="text-[var(--tt-fg-muted)]">{facts}</span>}
            {unsure && <Badge variant="warn" size="sm">{unsure.label}</Badge>}
            {i.subagent && <span className="text-[12px] text-[var(--tt-fg-muted)]">by a subagent</span>}
          </span>
          {i.text && <code className="mt-0.5 block truncate font-mono text-[12px] text-[var(--tt-fg-dim)]" title={i.text}>{i.text}</code>}
          {i.link === "reported" && <span className="mt-0.5 block text-[12px] text-[var(--tt-fg-muted)]">Its output points to line {i.line} of this file.</span>}
        </span>
        <span className="tabular whitespace-nowrap text-[12px] text-[var(--tt-fg-dim)]">{when(i.at)}</span>
      </Link>
    </li>
  );
}

function Loading() {
  return (
    <div className="space-y-3" role="status">
      <p className="text-[12px] text-[var(--tt-fg-muted)]">Reading the logs. The first time can take a few seconds.</p>
      <Skeleton className="h-64 w-full" />
    </div>
  );
}
