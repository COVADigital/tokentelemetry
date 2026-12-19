"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { ChevronRight } from "lucide-react";
import { AgentBadge, Badge, Button, Card, Section, Skeleton } from "@/components/ui";
import { useResource } from "@/lib/api";
import { projectBasename } from "@/lib/paths";
import { STATUS_TEXT, howLong, type Running, type RunningSession } from "@/lib/running";

const VARIANT = { approval: "warn", waiting: "warn", busy: "info", open: "neutral", idle: "neutral", recent: "outline" } as const;

/** Sessions open on this computer now, of one project or of all. Reading only: nothing here reaches an agent. */
export default function RunningNow({ project }: { project?: string }) {
  const pathname = usePathname();
  const { data, error, refetch } = useResource<Running>("/running", { pollMs: 10_000 });
  const sessions = (data?.sessions ?? []).filter((s) => !project || s.project === project);

  // A project page only has room for it when there is something to show.
  if (data ? !data.checked || (project && !sessions.length) : project) return null;

  const row = (s: RunningSession) => (
    <>
      <span className="flex min-w-0 flex-1 flex-col gap-2 sm:flex-row sm:items-center sm:gap-3">
        <span className="min-w-0 flex-1">
          <span className="line-clamp-2 break-words text-[14px] leading-5 text-[var(--tt-fg)] sm:line-clamp-1">
            {s.title || (s.has_page ? "No message content" : "No messages saved yet")}
          </span>
          <span className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-[12px] text-[var(--tt-fg-muted)]">
            <AgentBadge agent={s.agent} />
            {!project && <span className="min-w-0 truncate" title={s.project ?? undefined}>{projectBasename(s.project) || "Unknown folder"}</span>}
            {s.background && <span>Background</span>}
          </span>
        </span>
        <span className="flex shrink-0 items-center gap-2">
          <Badge size="sm" variant={VARIANT[s.status]}>{STATUS_TEXT[s.status]}</Badge>
          <span className="tabular text-[12px] text-[var(--tt-fg-muted)] sm:w-24">{howLong(s)}</span>
        </span>
      </span>
      <ChevronRight size={14} aria-hidden className={s.has_page ? "shrink-0 text-[var(--tt-fg-dim)]" : "invisible shrink-0"} />
    </>
  );
  const rowClass = "flex items-center gap-3 px-5 py-3";

  return (
    <Section
      className={project ? "mb-6" : undefined}
      title="Running now"
      description="Open a session to watch it without disturbing it. To reply, use the terminal it runs in."
    >
      {!data ? (
        error ? (
          <Card className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-[13px] text-[var(--tt-danger-fg)]">Could not check which sessions are running.</p>
            <Button size="sm" onClick={refetch}>Try again</Button>
          </Card>
        ) : <Skeleton className="h-24 w-full" />
      ) : (
        <Card padding="none" className="overflow-hidden">
          {sessions.length > 0 ? (
            <ul className="divide-y divide-[var(--tt-border)]">
              {sessions.map((s) => (
                <li key={`${s.agent}-${s.id}`}>
                  {s.has_page ? (
                    <Link
                      href={`/sessions/${encodeURIComponent(s.id)}?agent=${s.agent}&from=${encodeURIComponent(pathname)}`}
                      className={`${rowClass} transition-colors hover:bg-[var(--tt-raised)] focus-visible:-outline-offset-2!`}
                    >
                      {row(s)}
                    </Link>
                  ) : <div className={rowClass}>{row(s)}</div>}
                </li>
              ))}
            </ul>
          ) : <p className="px-5 py-4 text-[13px] text-[var(--tt-fg-muted)]">No Claude or Codex session is running.</p>}
          <p className="border-t border-[var(--tt-border)] px-5 py-3 text-[12px] text-[var(--tt-fg-muted)]">
            {error && "This list could not be updated just now. "}
            {data.unreadable > 0 && `${data.unreadable} more Claude ${data.unreadable === 1 ? "session is" : "sessions are"} open but could not be read. `}
            Codex does not say whether it is open, so it shows here for 10 minutes after its last activity. Other agents are not listed.
          </p>
        </Card>
      )}
    </Section>
  );
}
