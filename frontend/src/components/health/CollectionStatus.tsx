"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { RefreshCw, TriangleAlert } from "lucide-react";

import { useResource } from "@/lib/api";
import { cn } from "@/lib/cn";
import { healthText, type CollectionHealth } from "@/lib/collection";
import { timeAgo } from "@/lib/notifications";

/** Sidebar row: how old the sessions on screen are, and whether the last check had trouble. */
export default function CollectionStatus({ collapsed }: { collapsed: boolean }) {
  const pathname = usePathname();
  const { data, error } = useResource<CollectionHealth>("/collection/health", { pollMs: 15_000 });
  const trouble = !!error || data?.status === "failed";
  const age = data?.last_success_at ? timeAgo(data.last_success_at) : "";
  const skipped = data?.status === "partial" ? `, ${data.error_count} skipped` : "";
  const reading = error ? "offline" : trouble ? "failed" : `${age === "just now" ? "now" : age || "not yet"}${skipped}`;
  const summary = error ? "The dashboard's backend is not answering." : data ? healthText(data) : "Loading";
  const Icon = trouble ? TriangleAlert : RefreshCw;

  return (
    <Link
      href="/health"
      aria-label={`Data health, logs checked: ${reading}. ${summary}`}
      aria-current={pathname === "/health" ? "page" : undefined}
      title={summary}
      className={cn(
        "w-full flex items-center rounded-[var(--tt-radius)] border border-transparent transition-colors h-9",
        "text-[var(--tt-fg-dim)] hover:text-[var(--tt-fg)] hover:border-[var(--tt-border)] hover:tt-tint-1",
        collapsed ? "justify-center" : "justify-between gap-2 px-2",
        pathname === "/health" && "tt-tint-1 text-[var(--tt-fg)]",
      )}
    >
      <span className="flex min-w-0 items-center gap-2">
        <Icon size={collapsed ? 16 : 14} className={trouble ? "text-[var(--tt-warn-fg)]" : pathname === "/health" ? "text-[var(--tt-brand)]" : undefined} />
        {!collapsed && <span className="truncate text-[10px] uppercase tracking-[0.18em]">Logs checked</span>}
      </span>
      {!collapsed && (
        <span className={cn("tabular shrink-0 text-[11px]", trouble ? "text-[var(--tt-warn-fg)]" : "text-[var(--tt-fg-muted)]")}>
          {reading}
        </span>
      )}
    </Link>
  );
}
