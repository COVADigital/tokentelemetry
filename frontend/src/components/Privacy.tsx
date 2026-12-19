"use client";

import { useEffect, useState, useSyncExternalStore } from "react";
import { Eye, EyeOff } from "lucide-react";
import { Button } from "@/components/ui";
import { loadProjects } from "@/lib/api";
import { cn } from "@/lib/cn";
import { privacyOn, privateProjectPath, setPrivacy } from "@/lib/privacy";

// Another tab can switch it too; that tab's pages have to follow.
function subscribe() {
  const follow = (e: StorageEvent) => { if (e.key === "tt-privacy") window.location.reload(); };
  window.addEventListener("storage", follow);
  return () => window.removeEventListener("storage", follow);
}

const usePrivacy = () => useSyncExternalStore(subscribe, privacyOn, () => false);

/** The project path in the page address, hidden like everywhere else. */
export function useProjectPath(path: string): string {
  return usePrivacy() ? privateProjectPath(path) : path;
}

/** Show the page that the start-up script kept blank, two frames later so it has been drawn again with the hidden text. */
export function usePrivacyReveal() {
  useEffect(() => {
    requestAnimationFrame(() => requestAnimationFrame(() => document.documentElement.removeAttribute("data-privacy")));
  }, []);
}

export function PrivacyToggle({ collapsed }: { collapsed?: boolean }) {
  const on = usePrivacy();
  const [busy, setBusy] = useState(false);
  const Icon = on ? EyeOff : Eye;
  return (
    <button
      onClick={() => { setBusy(true); void setPrivacy(!on, loadProjects); }}
      disabled={busy}
      role="switch"
      aria-checked={on}
      aria-label="Screenshot privacy"
      title={on ? "Show real names and text again" : "Hide names, paths and messages for a screenshot"}
      className={cn(
        "w-full flex items-center rounded-[var(--tt-radius)] border border-transparent transition-colors",
        "text-[var(--tt-fg-dim)] hover:text-[var(--tt-fg)] hover:border-[var(--tt-border)] hover:tt-tint-1",
        collapsed ? "justify-center h-9" : "justify-between gap-2 px-2 h-9",
        on && "tt-tint-2 border-[var(--tt-border)] text-[var(--tt-fg)]",
      )}
    >
      {collapsed ? <Icon size={15} /> : (
        <>
          <span className="flex items-center gap-2 text-[10px] uppercase tracking-[0.18em]"><Icon size={13} />Privacy</span>
          <span className="relative inline-flex h-4 w-7 items-center rounded-full border border-[var(--tt-border)] tt-tint-1">
            <span className={cn("absolute h-3 w-3 rounded-full transition-transform", on ? "translate-x-3.5 bg-[var(--tt-brand)]" : "translate-x-0.5 bg-[var(--tt-fg-muted)]")} />
          </span>
        </>
      )}
    </button>
  );
}

export function PrivacyBanner() {
  const on = usePrivacy();
  const [blocked, setBlocked] = useState(false);

  useEffect(() => {
    const show = () => setBlocked(true);
    window.addEventListener("tt-privacy-blocked", show);
    return () => window.removeEventListener("tt-privacy-blocked", show);
  }, []);

  if (!on) return null;
  return (
    <div role="status" className="flex min-h-10 items-center justify-between gap-4 border-b border-[var(--tt-border)] bg-[var(--tt-panel)] px-4 py-1.5 text-[12px] text-[var(--tt-fg-muted)]">
      <span className="flex min-w-0 items-center gap-2">
        <EyeOff size={14} aria-hidden className="shrink-0 text-[var(--tt-brand)]" />
        {blocked
          ? <span><strong className="font-medium text-[var(--tt-fg)]">Nothing was changed.</strong> Turn off screenshot privacy to make changes.</span>
          : <span><strong className="font-medium text-[var(--tt-fg)]">Screenshot privacy is on.</strong> Names, paths and messages are hidden on screen only.</span>}
      </span>
      <Button size="sm" variant="ghost" className="shrink-0" onClick={() => void setPrivacy(false, loadProjects)}>Turn off</Button>
    </div>
  );
}
