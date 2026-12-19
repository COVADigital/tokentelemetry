"use client";

import { useId, useLayoutEffect, useRef, type ReactNode } from "react";
import { X } from "lucide-react";

/** Shared look for text fields inside dialogs and forms. */
export const fieldClass =
  "w-full rounded-[var(--tt-radius)] border border-[var(--tt-border)] bg-[var(--tt-sunken)] px-3 py-2 text-[13px] text-[var(--tt-fg)] placeholder:text-[var(--tt-fg-dim)] hover:border-[var(--tt-border-strong)] focus:border-[var(--tt-border-focus)] focus:outline-none focus:ring-1 focus:ring-[var(--tt-border-focus)]";

/** Centred modal. Mount it to open it. Escape, the close button and the backdrop all call onClose. */
export function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  // Layout effect: close() must run while the element is still in the page, so
  // the browser can give focus back to whatever opened it.
  useLayoutEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    // React's autoFocus runs before showModal, which would move focus to the close button.
    dialog?.querySelector<HTMLElement>("input, textarea, select")?.focus();
    return () => dialog?.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      onCancel={(e) => { e.preventDefault(); onClose(); }}
      onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}
      className="m-auto w-[calc(100vw-2rem)] max-w-lg rounded-xl border border-[var(--tt-border-strong)] bg-[var(--tt-panel)] p-0 text-[var(--tt-fg)] shadow-xl backdrop:bg-black/50"
    >
      <div className="flex items-center justify-between border-b border-[var(--tt-border)] px-5 py-4">
        <h2 id={titleId} className="text-sm font-semibold">{title}</h2>
        <button type="button" onClick={onClose} aria-label="Close" className="rounded p-1.5 text-[var(--tt-fg-muted)] hover:bg-[var(--tt-raised)] hover:text-[var(--tt-fg)]">
          <X size={16} />
        </button>
      </div>
      <div className="max-h-[calc(100dvh-8rem)] overflow-y-auto p-5">{children}</div>
    </dialog>
  );
}
