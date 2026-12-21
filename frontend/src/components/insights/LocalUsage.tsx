"use client";

import { useState } from "react";
import { Cpu, Hash, Leaf, Loader2, PiggyBank, TriangleAlert, Zap } from "lucide-react";
import { format } from "date-fns";
import {
  Badge, Button, Card, EmptyState, Section, Skeleton, StatTile,
  Table, TBody, TD, TH, THead, TR,
} from "@/components/ui";
import { useResource } from "@/lib/api";
import { AGENTS } from "@/lib/agents";
import { formatCost, formatTokens } from "@/lib/format";

/** null means the server's log did not say, which is not the same as zero. */
interface Usage {
  requests: number;
  not_recorded: number;
  estimated: number;
  sessions: number;
  input: number | null;
  output: number | null;
  seconds: number | null;
  energy_wh: number | null;
  cost_usd: number | null;
  savings_usd: number | null;
  first: string;
  last: string;
}
type Row = Usage & { name: string | null };
interface Server {
  server: "lmstudio" | "ollama";
  found: boolean;
  problem: string | null;
  requests: number;
  not_recorded?: number;
  first?: string;
}
interface Report {
  reading: boolean;
  checked: boolean;
  problem: string | null;
  servers: Server[];
  total: Usage | null;
  by_app: Row[];
  by_model: Row[];
  by_day: Row[];
  power: { watts: number; cost_per_kwh: number; reference_model: string };
}

const SERVER = { lmstudio: "LM Studio", ollama: "Ollama" };
const VIEWS = [["by_app", "App"], ["by_model", "Model"], ["by_day", "Day"]] as const;
type View = (typeof VIEWS)[number][0];

const GREEN_ICON = "-my-1.5 block rounded-md bg-[var(--tt-success-bg)] p-1.5 text-[var(--tt-success-fg)]";
const NOT_RECORDED = <span className="text-[var(--tt-fg-dim)]">Not recorded</span>;

// Built from its parts: a bare "YYYY-MM-DD" would be read as UTC and can show the day before.
function day(key: string) {
  const [y, m, d] = key.split("-").map(Number);
  return format(new Date(y, m - 1, d), "MMM d, yyyy");
}

function worked(seconds: number) {
  if (seconds < 60) return `${Math.round(seconds)} s`;
  const minutes = Math.round(seconds / 60);
  return minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
}

const energy = (wh: number) => (wh >= 1000 ? `${(wh / 1000).toFixed(2)} kWh` : `${wh.toFixed(wh < 10 ? 2 : 0)} Wh`);

function label(view: View, name: string | null) {
  if (view === "by_day") return day(name!);
  if (view === "by_model") return name ?? "Unknown model";
  if (name === null) return "Unknown app";
  return name in AGENTS ? AGENTS[name as keyof typeof AGENTS].label : name;
}

/** Local model use from LM Studio's and Ollama's own logs, whichever app asked. */
export default function LocalUsage() {
  const { data, error, refetch } = useResource<Report>("/local-usage", { pollMs: 10_000 });
  const [view, setView] = useState<View>("by_app");
  const total = data?.total;

  return (
    <Section
      title="Local & Power Insights"
      description="What your local models did, from the logs LM Studio and Ollama keep. Any app that used them counts."
      actions={<Badge variant="success" size="sm"><Leaf size={12} /> Local Mode</Badge>}
    >
      {!data ? (
        error ? (
          <Card>
            <EmptyState
              icon={<TriangleAlert size={20} />}
              title="Could not reach the backend"
              description="Local use will show here once the dashboard's backend answers again."
              action={<Button size="sm" onClick={refetch}>Try again</Button>}
            />
          </Card>
        ) : <Skeleton className="h-64 w-full" />
      ) : !total ? (
        <Card aria-live="polite">
          {data.reading || !data.checked ? (
            <EmptyState
              icon={<Loader2 size={20} className="animate-spin" />}
              title="Reading the logs for the first time"
              description="This can take a minute when there is a long history."
            />
          ) : (
            <EmptyState
              icon={<Cpu size={20} />}
              title="No local use found yet"
              description="LM Studio logs a request when an app uses its server. Ollama logs every request. Neither has a log with use in it on this computer."
            />
          )}
        </Card>
      ) : (
        <>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatTile label="Requests" icon={<Hash size={16} />} value={total.requests.toLocaleString()} hint={`Since ${day(total.first)}`} />
            <StatTile
              label="Tokens written" icon={<Cpu size={16} />}
              value={total.output === null ? "—" : formatTokens(total.output)}
              hint={total.input === null ? "Not recorded" : `${formatTokens(total.input)} read, repeats included`}
            />
            <StatTile
              label="Electricity" icon={<span className={GREEN_ICON}><Zap size={16} /></span>}
              value={total.energy_wh === null ? "—" : energy(total.energy_wh)}
              hint={total.seconds === null ? "Not recorded" : `${formatCost(total.cost_usd)}, ${worked(total.seconds)} at ${data.power.watts} W`}
            />
            <StatTile
              label="Cloud savings" icon={<span className={GREEN_ICON}><PiggyBank size={16} /></span>}
              className="border-[var(--tt-success-bd)] hover:border-[var(--tt-success-fg)]"
              value={total.savings_usd === null ? "—" : <span className="text-[var(--tt-success-fg)]">{formatCost(total.savings_usd)}</span>}
              hint={`Same tokens on ${data.power.reference_model}, list price`}
            />
          </div>

          <Card padding="none">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--tt-border)] px-4 py-3">
              <div role="group" aria-label="Group local use by" className="inline-flex rounded-md border border-[var(--tt-border)] bg-[var(--tt-canvas)] p-0.5">
                {VIEWS.map(([key, text]) => (
                  <button
                    key={key} type="button" aria-pressed={view === key} onClick={() => setView(key)}
                    className={`rounded px-3 py-1.5 text-xs ${view === key ? "bg-[var(--tt-raised)] text-[var(--tt-fg)]" : "text-[var(--tt-fg-muted)] hover:text-[var(--tt-fg)]"}`}
                  >
                    {text}
                  </button>
                ))}
              </div>
              {data.reading && (
                <span className="inline-flex items-center gap-1.5 text-[12px] text-[var(--tt-fg-muted)]">
                  <Loader2 size={12} className="animate-spin" /> Reading new entries
                </span>
              )}
            </div>
            <div className="max-h-[420px] overflow-y-auto">
              <Table>
                <THead>
                  <TR>
                    <TH>{VIEWS.find(([key]) => key === view)![1]}</TH>
                    <TH className="text-right">Requests</TH>
                    <TH className="text-right">Tokens read</TH>
                    <TH className="text-right">Tokens written</TH>
                    <TH className="text-right">Time working</TH>
                    <TH className="text-right">Electricity</TH>
                  </TR>
                </THead>
                <TBody>
                  {data[view].map((row) => (
                    <TR key={row.name ?? ""}>
                      <TD className="max-w-[280px] truncate" title={label(view, row.name)}>
                        {label(view, row.name)}
                        {row.estimated > 0 && <Badge className="ml-2">Estimated time</Badge>}
                      </TD>
                      <TD className="text-right tabular">{row.requests.toLocaleString()}</TD>
                      <TD className="text-right tabular">{row.input === null ? NOT_RECORDED : formatTokens(row.input)}</TD>
                      <TD className="text-right tabular">{row.output === null ? NOT_RECORDED : formatTokens(row.output)}</TD>
                      <TD className="whitespace-nowrap text-right tabular">{row.seconds === null ? NOT_RECORDED : worked(row.seconds)}</TD>
                      <TD className="whitespace-nowrap text-right tabular">{row.energy_wh === null ? NOT_RECORDED : energy(row.energy_wh)}</TD>
                    </TR>
                  ))}
                </TBody>
              </Table>
            </div>
          </Card>
        </>
      )}

      {data && (
        <div className="space-y-1 px-0.5 text-[12px] leading-relaxed text-[var(--tt-fg-muted)]">
          {data.servers.map((s) => (
            <p key={s.server}>
              <span className="font-medium text-[var(--tt-fg)]">{SERVER[s.server]}:</span>{" "}
              {s.requests > 0
                ? `${s.requests.toLocaleString()} requests since ${day(s.first!)}.`
                : s.found ? "its log has no requests yet." : data.checked ? "no logs found on this computer." : "not checked yet."}
              {!!s.not_recorded && ` ${s.not_recorded.toLocaleString()} have no size in the log, mostly stopped early, and are left out of the token and power figures.`}
              {s.problem && <span className="text-[var(--tt-danger-fg)]"> {s.problem}</span>}
            </p>
          ))}
          {data.problem && <p className="text-[var(--tt-danger-fg)]">{data.problem}</p>}
          <p>Only the numbers, the model and the app&apos;s name are taken from these logs. No prompts are saved or shown.</p>
        </div>
      )}
    </Section>
  );
}
