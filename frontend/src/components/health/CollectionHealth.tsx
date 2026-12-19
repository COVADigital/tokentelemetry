"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Loader2, RefreshCw, TriangleAlert } from "lucide-react";
import { format } from "date-fns";

import {
  AgentBadge, Badge, Button, Card, EmptyState, Section, Skeleton,
  Table, TBody, TD, TH, THead, TR,
} from "@/components/ui";
import { useResource } from "@/lib/api";
import { ALL_AGENT_KEYS } from "@/lib/agents";
import {
  foundText, healthText, refreshCollection, SOURCE_STATUS,
  type CollectionHealth as Health, type CollectionSource,
} from "@/lib/collection";

const when = (iso: string | null) => (iso ? format(new Date(iso), "MMM d, HH:mm:ss") : "Not recorded");

export default function CollectionHealth() {
  const { data: polled, error, refetch } = useResource<Health>("/collection/health", { pollMs: 10_000 });
  const [refreshing, setRefreshing] = useState(false);
  const [refreshError, setRefreshError] = useState(false);

  const refresh = useCallback(async () => {
    setRefreshing(true);
    setRefreshError(false);
    try {
      await refreshCollection();
    } catch {
      setRefreshError(true);
    } finally {
      setRefreshing(false);
      refetch();
    }
  }, [refetch]);

  // Nothing has been read yet when this is the first page opened after a start.
  const started = useRef(false);
  useEffect(() => {
    if (polled?.status !== "not_checked" || polled.checking || started.current) return;
    started.current = true;
    void refresh();
  }, [polled, refresh]);

  const busy = refreshing || !!polled?.checking;

  return (
    <Section
      title="Agent logs"
      description="TokenTelemetry reads the logs your agents save. It checks them while a page that shows sessions is open."
      actions={
        <Button variant="secondary" size="sm" className="shrink-0 whitespace-nowrap" onClick={refresh} disabled={busy}>
          {busy ? <Loader2 size={12} className="animate-spin" /> : <RefreshCw size={12} />}
          {busy ? "Checking…" : "Check now"}
        </Button>
      }
    >
      {!polled ? (
        error ? (
          <Card>
            <EmptyState
              icon={<TriangleAlert size={20} />}
              title="Could not reach the backend"
              description="Log health will show here once the dashboard's backend answers again."
              action={<Button size="sm" onClick={refetch}>Try again</Button>}
            />
          </Card>
        ) : <Skeleton className="h-48 w-full" />
      ) : (
        <>
          <Card padding="md" aria-live="polite">
            <p className="text-[14px] font-medium text-[var(--tt-fg)]">{healthText(polled)}</p>
            {polled.last_error && (
              <p className="mt-1 text-[13px] text-[var(--tt-danger-fg)]">
                {polled.last_error} Tried {when(polled.last_attempt_at)}.
              </p>
            )}
            {refreshError && (
              <p className="mt-1 text-[13px] text-[var(--tt-danger-fg)]">
                The check could not be started because the backend did not answer.
              </p>
            )}
            <dl className="mt-4 flex flex-wrap gap-x-10 gap-y-3">
              <Fact label="Last successful check" value={polled.last_success_at ? when(polled.last_success_at) : "None since the app started"} />
              <Fact label="Took" value={polled.duration_ms === null ? "Not recorded" : `${(polled.duration_ms / 1000).toFixed(1)} s`} />
              <Fact label="Sessions read" value={polled.last_success_at ? polled.sessions.toLocaleString() : "Not recorded"} />
              <Fact label="Logs not read" value={polled.last_success_at ? polled.error_count.toLocaleString() : "Not recorded"} />
            </dl>
          </Card>

          {polled.sources.length > 0 ? (
            <Card padding="none" className="overflow-hidden">
              <Table>
                <THead>
                  <TR>
                    <TH className="pl-5">Agent</TH>
                    <TH>Status</TH>
                    <TH>Last check found</TH>
                    <TH className="text-right">Sessions</TH>
                    <TH className="pr-5 text-right">Newest activity</TH>
                  </TR>
                </THead>
                <TBody>{polled.sources.map((s) => <SourceRow key={s.source} source={s} />)}</TBody>
              </Table>
            </Card>
          ) : polled.last_success_at && (
            <Card>
              <EmptyState
                title="No agents found on this computer"
                description="Use Claude Code, Codex or another supported agent once, then check again."
              />
            </Card>
          )}
        </>
      )}
    </Section>
  );
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-[12px] text-[var(--tt-fg-dim)]">{label}</dt>
      <dd className="tabular mt-0.5 text-[13px] text-[var(--tt-fg)]">{value}</dd>
    </div>
  );
}

function SourceRow({ source: s }: { source: CollectionSource }) {
  const status = SOURCE_STATUS[s.status];
  const unread = s.status === "failed"; // unknown, not zero
  const known = (ALL_AGENT_KEYS as readonly string[]).includes(s.source);
  return (
    <>
      <TR>
        <TD className="pl-5">{known ? <AgentBadge agent={s.source} className="whitespace-nowrap" /> : s.source}</TD>
        <TD><Badge variant={status.tone} size="sm" className="whitespace-nowrap">{status.label}</Badge></TD>
        <TD className="whitespace-nowrap text-[var(--tt-fg-muted)]">{unread ? "Nothing could be read" : s.sessions ? foundText(s) : "No sessions yet"}</TD>
        <TD className="tabular text-right">{unread ? "Unknown" : s.sessions.toLocaleString()}</TD>
        <TD className="tabular whitespace-nowrap pr-5 text-right text-[var(--tt-fg-muted)]">
          {s.newest_event ? when(s.newest_event) : "None recorded"}
        </TD>
      </TR>
      {s.error_count > 0 && (
        <TR>
          <TD colSpan={5} className="bg-[var(--tt-sunken)] px-5">
            <details>
              <summary className="cursor-pointer text-[12px] font-medium text-[var(--tt-warn-fg)]">
                {s.error_count === 1 ? "1 log could not be read" : `${s.error_count.toLocaleString()} logs could not be read`}
              </summary>
              <ul className="mt-2 space-y-2">
                {s.errors.map((e, i) => (
                  <li key={i}>
                    <div className="break-all font-mono text-[12px] text-[var(--tt-fg)]">{e.path}</div>
                    <div className="text-[12px] text-[var(--tt-fg-muted)]">{e.error}</div>
                  </li>
                ))}
              </ul>
              {s.error_count > s.errors.length && (
                <p className="mt-2 text-[12px] text-[var(--tt-fg-muted)]">
                  And {(s.error_count - s.errors.length).toLocaleString()} more.
                </p>
              )}
            </details>
          </TD>
        </TR>
      )}
    </>
  );
}
