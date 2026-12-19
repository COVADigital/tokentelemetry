"use client";

import { useState } from "react";
import { ClipboardCheck } from "lucide-react";
import { format } from "date-fns";
import { Badge, Button, Card } from "@/components/ui";
import { CHECK_LABEL, STATE, commandFacts, type SessionCommand, type SessionCommands } from "@/lib/commands";

const SHOWN = 5;

/** Tests, builds and other checks this session ran, with the results the log shows. */
export default function SessionChecks({ data, onOpen }: { data: SessionCommands; onOpen: (c: SessionCommand) => void }) {
  const [all, setAll] = useState(false);
  const checks = data.commands.filter((c) => c.checks.length).reverse();
  if (!data.supported || !checks.length) return null;
  const shown = all ? checks : checks.slice(0, SHOWN);
  return (
    <Card padding="none" className="mb-4 overflow-hidden">
      <div className="flex items-start gap-3 border-b border-[var(--tt-border)] px-5 py-4">
        <ClipboardCheck size={16} className="mt-0.5 shrink-0 text-[var(--tt-brand)]" />
        <div className="min-w-0">
          <h3 className="text-sm font-semibold text-[var(--tt-fg)]">Checks it ran</h3>
          <p className="mt-0.5 text-[12px] leading-5 text-[var(--tt-fg-muted)]">
            Tests, builds, type checks and lint found in the log, newest first. Results come from the commands, not from what the agent said.
          </p>
        </div>
      </div>
      <ul className="divide-y divide-[var(--tt-border)]">
        {shown.map((c, i) => <CheckRow key={`${c.ref}-${i}`} c={c} onOpen={onOpen} />)}
      </ul>
      {checks.length > SHOWN && (
        <div className="border-t border-[var(--tt-border)] px-5 py-3">
          <Button size="sm" onClick={() => setAll((v) => !v)} aria-expanded={all}>
            {all ? "Show fewer" : `Show all ${checks.length}`}
          </Button>
        </div>
      )}
    </Card>
  );
}

function CheckRow({ c, onOpen }: { c: SessionCommand; onOpen: (c: SessionCommand) => void }) {
  const state = STATE[c.state];
  const facts = commandFacts(c);
  return (
    <li>
      <button
        type="button"
        onClick={() => onOpen(c)}
        className="grid w-full grid-cols-[108px_minmax(0,1fr)_auto] items-start gap-3 px-5 py-3 text-left transition-colors hover:bg-[var(--tt-raised)] focus-visible:outline focus-visible:-outline-offset-2 focus-visible:outline-[var(--tt-border-focus)]"
      >
        <Badge variant={state.tone} size="sm" className="justify-self-start whitespace-nowrap">{state.label}</Badge>
        <span className="min-w-0">
          <span className="block text-[13px] font-medium text-[var(--tt-fg)]">
            {c.checks.map((k) => CHECK_LABEL[k]).join(", ")}
            {facts && <span className="font-normal text-[var(--tt-fg-muted)]"> · {facts}</span>}
          </span>
          <code className="mt-0.5 block truncate font-mono text-[12px] text-[var(--tt-fg-dim)]" title={c.command}>{c.title}</code>
          {state.note && <span className="mt-0.5 block text-[12px] leading-5 text-[var(--tt-fg-muted)]">{state.note}</span>}
          {c.subagent && <span className="mt-0.5 block text-[12px] text-[var(--tt-fg-muted)]">Run by a subagent</span>}
        </span>
        <span className="tabular whitespace-nowrap text-[12px] text-[var(--tt-fg-dim)]">{c.at ? format(new Date(c.at), "MMM d, HH:mm") : "No time"}</span>
      </button>
    </li>
  );
}
