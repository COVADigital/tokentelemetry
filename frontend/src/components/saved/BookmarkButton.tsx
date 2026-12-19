"use client";

import { createContext, useContext } from "react";
import { Bookmark as Icon } from "lucide-react";
import type { TraceSpan } from "@/lib/traceTree/types";
import { KIND } from "@/lib/bookmarks";

export interface BookmarkActions {
  /** Where the record lives, or null when the agent gave it no id to point at. */
  refOf: (span: TraceSpan) => string | null;
  saved: ReadonlySet<string>;
  edit: (span: TraceSpan, ref: string) => void;
}

/** Set by the session page. Without it, records can't be saved. */
export const BookmarkContext = createContext<BookmarkActions | null>(null);

export default function BookmarkButton({ span, className = "" }: { span: TraceSpan; className?: string }) {
  const actions = useContext(BookmarkContext);
  const ref = actions?.refOf(span);
  if (!actions || !ref) return null;
  const on = actions.saved.has(ref);
  const label = on ? "Edit saved item" : `Save this ${(KIND[span.kind] ?? "record").toLowerCase()}`;
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      onClick={() => actions.edit(span, ref)}
      className={`shrink-0 rounded-md p-1.5 transition-colors hover:bg-[var(--tt-raised)] hover:text-[var(--tt-brand)] focus-visible:outline focus-visible:outline-[var(--tt-border-focus)] ${on ? "text-[var(--tt-brand)]" : "text-[var(--tt-fg-dim)]"} ${className}`}
    >
      <Icon size={14} fill={on ? "currentColor" : "none"} />
    </button>
  );
}
