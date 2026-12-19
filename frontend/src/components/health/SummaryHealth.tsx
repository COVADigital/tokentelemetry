"use client";

import { useState } from "react";
import Link from "next/link";
import { format } from "date-fns";
import { Loader2, RefreshCw, RotateCw, Settings2 } from "lucide-react";

import {
  Badge, Button, Card, EmptyState, Section, Skeleton,
  Table, TBody, TD, TH, THead, TR,
} from "@/components/ui";
import { SummaryErrorCard } from "@/components/summarizer/SummaryPanel";
import { useResource } from "@/lib/api";
import { generateSummary, type SummarizerHealth, type SummaryRun, type SummaryRunReport } from "@/lib/summarizer";
import { modelNote, runFacts } from "@/lib/summaryRuns";

interface SessionName { id: string; agent: string; display?: string | null; text?: string | null }

const STATUS: Record<SummaryRun["status"], { label: string; tone: "neutral" | "info" | "success" | "danger" | "warn" }> = {
  queued: { label: "Waiting", tone: "neutral" },
  running: { label: "Running", tone: "info" },
  completed: { label: "Completed", tone: "success" },
  failed: { label: "Failed", tone: "danger" },
  interrupted: { label: "Interrupted", tone: "warn" },
};

export default function SummaryHealth() {
  const health = useResource<SummarizerHealth>("/summarizer/health");
  const runs = useResource<SummaryRunReport>("/summarizer/runs", { pollMs: 5_000 });
  const sessions = useResource<SessionName[]>("/sessions");
  const names = new Map((sessions.data ?? []).map((s) => [s.id, s.display || s.text]));

  return (
    <Section
      title="AI summaries"
      description="The model that writes session summaries, and how its recent attempts went. Checking never starts a summary."
      actions={
        <Button size="sm" className="shrink-0 whitespace-nowrap" onClick={health.refetch}>
          <RefreshCw size={12} /> Check server
        </Button>
      }
    >
      <Server state={health} lastReported={runs.data?.last_reported_model ?? null} />
      <Runs state={runs} names={names} />
    </Section>
  );
}

function Server({ state: { data: h, error, refetch }, lastReported }: {
  state: ReturnType<typeof useResource<SummarizerHealth>>;
  lastReported: SummaryRunReport["last_reported_model"];
}) {
  if (!h) {
    return error
      ? <Card><Problem text="The dashboard's backend did not answer, so the server could not be checked." onRetry={refetch} /></Card>
      : <Skeleton className="h-36 w-full" />;
  }
  if (!h.enabled) {
    return (
      <Card>
        <EmptyState
          className="py-10"
          title="AI summaries are off"
          description="Choose a model in Settings to get written summaries of your sessions."
          action={<SettingsLink />}
        />
      </Card>
    );
  }
  const badge = h.reachable === null
    ? <Badge size="sm">Can&apos;t be checked</Badge>
    : h.reachable ? <Badge variant="success" size="sm">Reachable</Badge> : <Badge variant="danger" size="sm">Not reachable</Badge>;
  return (
    <Card className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        {badge}
        <span className="min-w-0 break-all font-mono text-[13px] text-[var(--tt-fg-muted)]">{h.endpoint ?? h.backend}</span>
      </div>
      {h.error_info && <SummaryErrorCard info={h.error_info} />}
      {h.reachable === null && (
        <p className="text-[13px] text-[var(--tt-fg-muted)]">
          This backend is installed. Whether it works can only be told by running a summary.
        </p>
      )}
      <dl className="flex flex-wrap gap-x-10 gap-y-3">
        <Fact label="Model in Settings" value={h.configured_model ?? "None chosen"} mono={!!h.configured_model} />
        <Fact
          label="Loaded now"
          value={h.loaded_models ? h.loaded_models.join(", ") || "None" : "The server does not say"}
          mono={!!h.loaded_models?.length}
        />
        <Fact
          label="Used for the last summary"
          value={lastReported?.reported_model ?? "Not reported yet"}
          mono={!!lastReported}
        />
      </dl>
      {h.reachable && <p className="text-[13px] text-[var(--tt-fg-muted)]">{modelNote(h)}</p>}
    </Card>
  );
}

function Runs({ state: { data, error, refetch }, names }: {
  state: ReturnType<typeof useResource<SummaryRunReport>>;
  names: Map<string, string | null | undefined>;
}) {
  if (!data) {
    return error
      ? <Card><Problem text="The list of attempts could not be read." onRetry={refetch} /></Card>
      : <Skeleton className="h-40 w-full" />;
  }
  const c = data.counts;
  const pending = c.queued + c.running;
  // Only the newest attempt for a session can be retried. Runs are newest first.
  const latest = new Map<string, number>();
  for (const r of data.runs) if (r.kind === "summary" && !latest.has(r.session_id)) latest.set(r.session_id, r.id);
  return (
    <>
      {data.empty_summaries > 0 && (
        <p className="text-[13px] text-[var(--tt-fg-muted)]">
          {data.empty_summaries === 1 ? "1 session has" : `${data.empty_summaries.toLocaleString()} sessions have`} facts from
          the log but no written summary, because the model never returned one.
        </p>
      )}
      <Card padding="none" className="overflow-hidden">
        <div className="flex flex-wrap items-center gap-x-5 gap-y-1 border-b border-[var(--tt-border)] px-5 py-3 text-[13px] text-[var(--tt-fg-muted)]">
          <Count n={pending} label="pending" />
          <Count n={c.completed} label="completed" />
          <Count n={c.failed} label="failed" />
          {c.interrupted > 0 && <Count n={c.interrupted} label="interrupted" />}
          {data.since && <span className="text-[12px] text-[var(--tt-fg-dim)]">since {format(new Date(data.since), "MMM d")}</span>}
        </div>
        {data.runs.length === 0 ? (
          <EmptyState
            className="py-10"
            title="No attempts recorded yet"
            description="Open a session and choose Generate summary. Each attempt will be listed here, including the ones that fail."
          />
        ) : (
          <Table>
            <THead>
              <TR>
                <TH className="pl-5">Session</TH>
                <TH>Status</TH>
                <TH>Started</TH>
                <TH className="pr-5"><span className="sr-only">Retry</span></TH>
              </TR>
            </THead>
            <TBody>
              {data.runs.map((r) => <RunRow key={r.id} run={r} isLatest={latest.get(r.session_id) === r.id} name={names.get(r.session_id)} onDone={refetch} />)}
            </TBody>
          </Table>
        )}
      </Card>
    </>
  );
}

function RunRow({ run: r, isLatest, name, onDone }: { run: SummaryRun; isLatest: boolean; name?: string | null; onDone: () => void }) {
  const [retrying, setRetrying] = useState(false);
  const [unanswered, setUnanswered] = useState(false);
  const status = STATUS[r.status];
  const canRetry = isLatest && r.agent && (r.status === "failed" || r.status === "interrupted");

  const retry = async () => {
    setRetrying(true);
    setUnanswered(false);
    try {
      await generateSummary(r.session_id, r.agent!, true);
    } catch {
      setUnanswered(true);
    } finally {
      setRetrying(false);
      onDone();
    }
  };

  return (
    <TR>
      <TD className="min-w-[220px] pl-5 align-top">
        <Link
          href={`/sessions/${r.session_id}?agent=${r.agent ?? ""}&from=/health`}
          className="line-clamp-2 font-medium hover:text-[var(--tt-brand)]"
        >
          {name || `Session ${r.session_id.slice(0, 8)}`}
        </Link>
        <div className="mt-0.5 text-[12px] text-[var(--tt-fg-dim)]">
          {r.kind === "question" ? "A question you asked" : r.kind === "project" ? "Project draft" : "Summary"}
          {runFacts(r) && <> · {runFacts(r)}</>}
        </div>
        {r.error_info && (
          <details className="mt-1.5">
            <summary className="cursor-pointer text-[12px] text-[var(--tt-danger-fg)]">{r.error_info.title}</summary>
            <div className="mt-2 max-w-[60ch]"><SummaryErrorCard info={r.error_info} /></div>
          </details>
        )}
        {r.status === "interrupted" && (
          <p className="mt-1 text-[12px] text-[var(--tt-fg-muted)]">The app closed before this finished.</p>
        )}
        {unanswered && (
          <p className="mt-1 text-[12px] text-[var(--tt-danger-fg)]">The retry could not start. The session&apos;s log may be gone.</p>
        )}
      </TD>
      <TD className="align-top"><Badge variant={status.tone} size="sm">{status.label}</Badge></TD>
      <TD className="tabular whitespace-nowrap align-top text-[var(--tt-fg-muted)]">
        {format(new Date(r.started_at ?? r.queued_at), "MMM d, HH:mm")}
      </TD>
      <TD className="pr-5 text-right align-top">
        {canRetry && (
          <Button size="sm" onClick={retry} disabled={retrying}>
            {retrying ? <Loader2 size={12} className="animate-spin" /> : <RotateCw size={12} />}
            {retrying ? "Retrying…" : "Retry"}
          </Button>
        )}
      </TD>
    </TR>
  );
}

function Count({ n, label }: { n: number; label: string }) {
  return <span><span className="tabular font-semibold text-[var(--tt-fg)]">{n.toLocaleString()}</span> {label}</span>;
}

function Fact({ label, value, mono }: { label: string; value: string; mono?: boolean }) {
  return (
    <div className="min-w-0">
      <dt className="text-[12px] text-[var(--tt-fg-dim)]">{label}</dt>
      <dd className={`mt-0.5 break-all text-[13px] text-[var(--tt-fg)] ${mono ? "font-mono" : ""}`}>{value}</dd>
    </div>
  );
}

function Problem({ text, onRetry }: { text: string; onRetry: () => void }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <p className="text-[13px] text-[var(--tt-danger-fg)]">{text}</p>
      <Button size="sm" onClick={onRetry}>Try again</Button>
    </div>
  );
}

function SettingsLink() {
  return (
    <Link href="/settings" className="inline-flex items-center gap-1.5 text-[13px] font-medium text-[var(--tt-brand)] hover:underline">
      <Settings2 size={13} /> Open Settings
    </Link>
  );
}
