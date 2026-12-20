import { useEffect, useRef, useState } from "react";
import { apiFetch } from "./api";
import type { TraceValue } from "./traceEvents";

/** Agents whose log only ever grows, so an open page can ask for what is new. */
const FOLLOWED = new Set(["claude", "codex"]);
const OFTEN = 5_000, SELDOM = 30_000, QUIET = 10 * 60_000;

export interface LiveState { updatedAt: number | null; failed: boolean }

/**
 * Follows the log of the session that is open, while the page is visible.
 * `count` is how many records the page has, or null until they are loaded.
 * `onNew` gets the added ones; `onReplaced` runs when the log became shorter.
 */
export function useNewRecords(id: string, agent: string | null, count: number | null, onNew: (events: TraceValue[]) => Promise<void>, onReplaced: () => void): LiveState {
  const [state, setState] = useState<LiveState & { id: string }>({ id, updatedAt: null, failed: false });
  const latest = useRef({ count, onNew, onReplaced });
  useEffect(() => { latest.current = { count, onNew, onReplaced }; });
  const ready = count !== null && FOLLOWED.has(agent ?? "");

  useEffect(() => {
    if (!ready) return;
    let stopped = false, busy = false, timer = 0, lastNew = Date.now();
    const next = () => { window.clearTimeout(timer); if (!stopped) timer = window.setTimeout(look, Date.now() - lastNew < QUIET ? OFTEN : SELDOM); };
    const look = async () => {
      if (stopped || busy || document.hidden) return;
      busy = true;
      try {
        const { count, onNew, onReplaced } = latest.current;   // one render's, so the new ones go after what it counted
        const after = count ?? 0;
        const res = await apiFetch(`/sessions/${encodeURIComponent(id)}/new?agent=${agent}&after=${after}`);
        if (res.status === 404 && after === 0) return;   // nothing logged yet
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const { total, events } = await res.json();
        if (stopped) return;
        if (total < after) onReplaced();
        else if (events.length) {
          await onNew(events);
          lastNew = Date.now();
        }
        if (!stopped) setState((s) => events.length ? { id, updatedAt: Date.now(), failed: false } : s.failed || s.id !== id ? { ...s, id, failed: false } : s);
      } catch {
        if (!stopped) setState((s) => ({ id, updatedAt: s.id === id ? s.updatedAt : null, failed: true }));
      } finally {
        busy = false;
        next();
      }
    };
    const onVisible = () => { if (!document.hidden) { window.clearTimeout(timer); look(); } };
    document.addEventListener("visibilitychange", onVisible);
    next();
    return () => { stopped = true; window.clearTimeout(timer); document.removeEventListener("visibilitychange", onVisible); };
  }, [id, agent, ready]);

  return state.id === id ? state : { updatedAt: null, failed: false };
}
