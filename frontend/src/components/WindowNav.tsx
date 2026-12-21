"use client";

/**
 * What the TokenTelemetry desktop window adds to the sidebar when it hosts the dashboard: its menu on the logo,
 * and Workspace and Terminals as places. Renders exactly what it wraps, and nothing more, anywhere else.
 */
import { useEffect, type MouseEvent, type ReactNode } from "react";
import { ChevronDown, FolderCode, SquareTerminal } from "lucide-react";
import { cn } from "@/lib/cn";
import { askWindow, useWindowHost } from "@/lib/windowHost";

const CSS = `
html[data-tt-strip] #main { margin-top: var(--tt-strip); height: calc(100vh - var(--tt-strip)); }
nav[aria-label="Main"] { transition: none; } /* the window's strip starts where the sidebar ends: both at once */
html[data-tt-rail] a[href="#main"] { display: none; }
html[data-tt-rail] div.fixed:has(> button[aria-label*="feedback"]) { display: none; }
`;

const dpr = () => window.devicePixelRatio || 1;

export function WindowBrand({ collapsed, className, children }: { collapsed: boolean; className: string; children: ReactNode }) {
  const host = useWindowHost();
  if (!host.inWindow) return <div className={className}>{children}</div>;
  const open = (e: MouseEvent<HTMLButtonElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    askWindow(`menu|${Math.round(r.left * dpr())}|${Math.round(r.bottom * dpr())}`);
  };
  return (
    <button
      type="button"
      onClick={open}
      aria-haspopup="menu"
      aria-expanded={host.menu}
      aria-label="TokenTelemetry on this PC"
      title="TokenTelemetry on this PC: reload, updates, open sessions, stop"
      className={cn(className, "w-full text-left rounded-[var(--tt-radius)] transition-colors hover:tt-tint-1")}
    >
      {children}
      {!collapsed && <ChevronDown size={14} aria-hidden className="ml-auto shrink-0 text-[var(--tt-fg-dim)]" />}
    </button>
  );
}

export function WindowLinks({ collapsed }: { collapsed: boolean }) {
  const host = useWindowHost();
  const { inWindow, rail, strip } = host;

  // Tell the window how wide the sidebar is (its strip starts there) and which theme is on.
  useEffect(() => {
    if (!inWindow) return;
    const nav = document.querySelector<HTMLElement>('nav[aria-label="Main"]');
    const theme = () => askWindow(`theme|${document.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark"}`);
    const size = new ResizeObserver(() => { if (nav) askWindow(`side|${Math.round(nav.getBoundingClientRect().width * dpr())}`); });
    const look = new MutationObserver(theme);
    if (nav) size.observe(nav);
    look.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    theme();
    // Beside the workspace, a click on any page link leaves it, even for the page already shown.
    const leave = (e: Event) => { if (host.rail && (e.target as Element | null)?.closest?.("a[href]")) askWindow("dashboard"); };
    nav?.addEventListener("click", leave, true);
    return () => { size.disconnect(); look.disconnect(); nav?.removeEventListener("click", leave, true); };
  }, [inWindow, host.rail]);

  // Room for the window's strip over the content, and the page behind the narrow menu switched off.
  useEffect(() => {
    if (!inWindow) return;
    const html = document.documentElement, main = document.getElementById("main");
    const px = Math.round(strip / dpr());
    if (px > 0) { html.setAttribute("data-tt-strip", ""); html.style.setProperty("--tt-strip", `${px}px`); }
    else { html.removeAttribute("data-tt-strip"); html.style.removeProperty("--tt-strip"); }
    html.toggleAttribute("data-tt-rail", rail);
    if (main) main.inert = rail;
  }, [inWindow, rail, strip]);

  if (!inWindow) return null;

  const said = host.need
    ? `${host.need} need${host.need === 1 ? "s" : ""} you`
    : [host.running && `${host.running} running`, host.ended && `${host.ended} ended`, !host.running && !host.ended && host.last && `${host.last} from last time`]
        .filter(Boolean).join(", ");
  const count = host.need || host.running || 0;
  const row = (active: boolean) => cn(
    "relative w-full flex items-center gap-3 rounded-[var(--tt-radius)] px-2.5 py-2 text-[13px] font-medium transition-colors text-left",
    active ? "tt-tint-1 text-[var(--tt-fg)]" : "text-[var(--tt-fg-muted)] hover:text-[var(--tt-fg)] hover:tt-tint-1",
    collapsed && "justify-center",
  );
  const bar = <span aria-hidden className="absolute left-0 top-1.5 bottom-1.5 w-[2px] rounded-r-full bg-[var(--tt-brand)] shadow-[0_0_10px_var(--tt-brand-glow)]" />;

  return (
    <>
      <style>{CSS}</style>
      <div aria-hidden className={cn("my-2 h-px bg-[var(--tt-border)]", collapsed ? "mx-3" : "mx-2.5")} />
      <div className="space-y-0.5" role="group" aria-label="This window">
        <button
          type="button"
          className={row(rail)}
          aria-current={rail ? "page" : undefined}
          aria-label={collapsed ? "Workspace" : undefined}
          title={collapsed ? "Workspace: files, preview and notes for a folder" : "Files, preview and notes for a folder"}
          onClick={() => { if (!rail) askWindow("workspace"); }}
        >
          {rail && bar}
          <FolderCode size={16} strokeWidth={rail ? 2.25 : 1.75} className={rail ? "text-[var(--tt-brand)]" : ""} />
          {!collapsed && <span>Workspace</span>}
        </button>
        <button
          type="button"
          className={row(host.open)}
          aria-keyshortcuts="Control+`"
          aria-label={`Terminals${said ? `, ${said}` : ""}`}
          title={`Terminals${said ? `: ${said}` : ""} (Ctrl+\`)`}
          onClick={() => askWindow("terminals")}
        >
          {host.open && bar}
          <SquareTerminal size={16} strokeWidth={host.open ? 2.25 : 1.75} className={host.open ? "text-[var(--tt-brand)]" : ""} />
          {!collapsed && <span>Terminals</span>}
          {count > 0 && !collapsed && (
            <span aria-hidden className={cn("ml-auto tabular text-[12px]", host.need ? "text-[var(--tt-warn-fg)]" : "text-[var(--tt-fg-dim)]")}>{count}</span>
          )}
          {count > 0 && collapsed && (
            <span aria-hidden className={cn(
              "absolute right-1.5 top-1 h-4 min-w-4 px-1 rounded-full border border-[var(--tt-border)] bg-[var(--tt-raised)] text-[10px] tabular grid place-items-center",
              host.need ? "text-[var(--tt-warn-fg)]" : "text-[var(--tt-fg-dim)]",
            )}>{count}</span>
          )}
        </button>
        <span className="sr-only" aria-live="polite">{host.need ? said : ""}</span>
      </div>
    </>
  );
}
