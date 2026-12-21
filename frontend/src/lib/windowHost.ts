/**
 * The TokenTelemetry desktop window (WebView2) can host this dashboard. When it does, it says so before the page
 * runs (window.ttWindow), and from then on sends its state as JSON messages. Anywhere else this is all inert.
 *
 * The page may ask the window for a few harmless things only: open the window's menu, show or leave the workspace,
 * show the terminals, widen the menu beside the workspace, and tell it the sidebar's width and the theme. The window checks each request; nothing in it
 * starts, stops or updates anything without a click in the window's own menu.
 */
import { useSyncExternalStore } from "react";

export interface WindowState {
  inWindow: boolean;
  /** Terminals: running, ended, needing an answer, and kept from last time. */
  running: number;
  ended: number;
  need: number;
  last: number;
  /** The terminals panel is on show. */
  open: boolean;
  /** The workspace is open and the dashboard is only its narrow menu. */
  rail: boolean;
  /** That menu shows its words, as the sidebar does. */
  wide: boolean;
  /** Height of the window's strip over the content, in CSS pixels; 0 when there is none. */
  strip: number;
  /** The window's menu is open. */
  menu: boolean;
}

type Bridge = { postMessage(msg: string): void; addEventListener(t: "message", f: (e: { data: unknown }) => void): void };
const OUTSIDE: WindowState = { inWindow: false, running: 0, ended: 0, need: 0, last: 0, open: false, rail: false, wide: false, strip: 0, menu: false };

let state: WindowState = OUTSIDE;
const listeners = new Set<() => void>();
let started = false;

function bridge(): Bridge | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as { ttWindow?: unknown; chrome?: { webview?: Bridge } };
  return w.ttWindow === 1 && w.chrome?.webview ? w.chrome.webview : null;
}

const num = (v: unknown, max: number) => (typeof v === "number" && Number.isFinite(v) ? Math.max(0, Math.min(max, Math.round(v))) : 0);

/** Applies one message from the window. Exported for the test only. */
export function receive(data: unknown): WindowState {
  if (data === "menuclosed") return set({ ...state, menu: false });
  if (typeof data !== "string" || !data.startsWith("{")) return state;
  let m: Record<string, unknown>;
  try { m = JSON.parse(data); } catch { return state; }
  if (m.tt !== 1) return state;
  const next: WindowState = {
    inWindow: true,
    running: num(m.running, 999), ended: num(m.ended, 999), need: num(m.need, 999), last: num(m.last, 999),
    open: m.open === true, rail: m.rail === true, wide: m.wide === true, strip: num(m.strip, 200), menu: state.menu,
  };
  set(next);
  const main = m.focus === "main" && !next.rail ? document.getElementById("main") : null;
  // Beside the workspace the page is inert, and the browser won't focus it until that is off.
  if (main) { main.inert = false; main.focus({ preventScroll: true }); }
  return state;
}

function set(next: WindowState) {
  state = next;
  listeners.forEach((f) => f());
  return state;
}

function start() {
  if (started) return;
  started = true;
  const b = bridge();
  if (!b) return;
  state = { ...state, inWindow: true };
  b.addEventListener("message", (e) => receive(e.data));
  b.postMessage("hello");
}

/** Sends one request to the window. Asks that act on a view only go out right after a real click or key press. */
export function askWindow(msg: "workspace" | "dashboard" | "terminals" | "rail|wide" | "rail|narrow" | `menu|${number}|${number}` | `side|${number}` | `theme|${"light" | "dark"}`) {
  const b = bridge();
  if (!b) return;
  const gesture = /^(workspace|dashboard|terminals|menu\||rail\|)/.test(msg);
  const active = (navigator as Navigator & { userActivation?: { isActive: boolean } }).userActivation?.isActive;
  if (gesture && active === false) return;
  if (msg.startsWith("menu|")) set({ ...state, menu: true });
  b.postMessage(msg);
}

export function useWindowHost(): WindowState {
  return useSyncExternalStore(
    (f) => { start(); listeners.add(f); return () => listeners.delete(f); },
    () => state,
    () => OUTSIDE,
  );
}
