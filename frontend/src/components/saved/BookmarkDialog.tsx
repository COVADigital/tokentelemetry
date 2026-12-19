"use client";

import { useState } from "react";
import { Button, Dialog, fieldClass } from "@/components/ui";
import { KIND, TAGS, deleteBookmark, saveBookmark, type Bookmark, type BookmarkTarget } from "@/lib/bookmarks";

interface Props {
  target: BookmarkTarget;
  /** Set when this record is already saved. */
  saved?: Bookmark;
  onClose: () => void;
  onChange: () => void;
}

/** Skips the tag lines agents wrap pasted text in. */
const firstLine = (text: string) => (text.split("\n").map((l) => l.trim()).find((l) => l && !/^<[^>]*>$/.test(l)) ?? "").slice(0, 80);

export default function BookmarkDialog({ target, saved, onClose, onChange }: Props) {
  const [label, setLabel] = useState(saved?.label ?? firstLine(target.excerpt));
  const [note, setNote] = useState(saved?.note ?? "");
  const [tag, setTag] = useState(saved?.tag ?? "");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  const run = async (work: () => Promise<unknown>) => {
    setBusy(true);
    setFailed(false);
    try {
      await work();
      onChange();
      onClose();
    } catch {
      setFailed(true);
      setBusy(false);
    }
  };

  const what = (KIND[target.kind] ?? "Record").toLowerCase();
  return (
    <Dialog title={saved ? "Edit saved item" : `Save this ${what}`} onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          void run(() => saveBookmark({ ...target, label, note, tag }));
        }}
      >
        {target.excerpt && (
          <blockquote className="line-clamp-4 whitespace-pre-wrap break-words rounded-md bg-[var(--tt-sunken)] px-3 py-2 text-[12px] leading-5 text-[var(--tt-fg-muted)]">
            {target.excerpt}
          </blockquote>
        )}
        <label className="block space-y-1.5">
          <span className="text-[12px] font-medium text-[var(--tt-fg-muted)]">Label</span>
          <input required maxLength={200} value={label} onChange={(e) => setLabel(e.target.value)} className={fieldClass} />
        </label>
        <label className="block space-y-1.5">
          <span className="text-[12px] font-medium text-[var(--tt-fg-muted)]">Type</span>
          <select value={tag} onChange={(e) => setTag(e.target.value as Bookmark["tag"])} className={fieldClass}>
            <option value="">None</option>
            {Object.entries(TAGS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </label>
        <label className="block space-y-1.5">
          <span className="text-[12px] font-medium text-[var(--tt-fg-muted)]">Your note</span>
          <textarea rows={4} maxLength={10000} value={note} onChange={(e) => setNote(e.target.value)} className={fieldClass} />
        </label>
        {failed && <p role="alert" className="text-[13px] text-[var(--tt-danger-fg)]">That could not be saved. Check that the dashboard is still running, then try again.</p>}
        <div className="flex items-center justify-between gap-3">
          {saved ? <Button type="button" variant="ghost" disabled={busy} onClick={() => run(() => deleteBookmark(saved.id))}>Remove</Button> : <span />}
          <div className="flex gap-2">
            <Button type="button" onClick={onClose}>Cancel</Button>
            <Button type="submit" variant="primary" disabled={busy || !label.trim()}>Save</Button>
          </div>
        </div>
      </form>
    </Dialog>
  );
}
