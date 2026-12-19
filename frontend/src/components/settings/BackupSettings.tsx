"use client";

import { useState, type ReactNode } from "react";
import { AlertTriangle, DatabaseBackup, RotateCcw } from "lucide-react";
import { format, formatDistanceToNow } from "date-fns";
import { Badge, Button, Card, CardHeader, CardTitle, Dialog, Skeleton, fieldClass } from "@/components/ui";
import { useResource } from "@/lib/api";
import { formatBytes, makeBackup, restoreBackup, setBackupFolder, type BackupReport } from "@/lib/backup";

const when = (iso: string) => format(new Date(iso), "MMM d, yyyy, HH:mm");
const folderName = (path: string) => path.split(/[\\/]/).pop();

function Notice({ tone, children }: { tone: "warn" | "danger"; children: ReactNode }) {
  return (
    <div role={tone === "danger" ? "alert" : "status"} className="flex gap-2 rounded-[var(--tt-radius)] border px-3 py-2.5 text-[12px] leading-relaxed text-[var(--tt-fg)]"
      style={{ borderColor: `var(--tt-${tone}-bd)`, background: `var(--tt-${tone}-bg)` }}>
      <AlertTriangle size={14} aria-hidden className="mt-0.5 shrink-0" style={{ color: `var(--tt-${tone}-fg)` }} />
      <div className="min-w-0 [overflow-wrap:anywhere]">{children}</div>
    </div>
  );
}

export function BackupSettings() {
  const [fast, setFast] = useState(false);
  const { data, loading, error, refetch } = useResource<BackupReport>("/backup", { pollMs: fast ? 1000 : 60_000 });
  const [problem, setProblem] = useState<string | null>(null);
  const [folder, setFolder] = useState<string | null>(null);
  const [restoring, setRestoring] = useState<BackupReport["backups"][number] | null>(null);

  const running = data?.running ?? null;
  if (fast !== !!running && data) setFast(!!running);

  const change = async (action: () => Promise<BackupReport>) => {
    setProblem(null);
    try {
      const next = await action();
      if (next.running) setFast(true);
      refetch();
      return true;
    } catch (e) {
      setProblem(e instanceof Error ? e.message : "That did not work. Try again.");
      return false;
    }
  };

  if (!data) {
    return (
      <Card>
        <CardHeader><CardTitle><DatabaseBackup size={14} className="text-[var(--tt-brand)]" />Backup</CardTitle></CardHeader>
        {loading ? <Skeleton className="h-24 w-full" /> : (
          <p className="text-[13px] text-[var(--tt-fg-muted)]">
            {error?.message.startsWith("403")
              ? "Backups can only be managed on the PC that runs TokenTelemetry."
              : <>The backup status could not be loaded. <button onClick={refetch} className="text-[var(--tt-brand)] hover:underline">Try again</button></>}
          </p>
        )}
      </Card>
    );
  }

  const good = data.last_good_backup, last = data.last_backup, restored = data.last_restore;
  const defaultPlace = data.folder === data.default_folder;

  return (
    <>
      <Card>
        <CardHeader>
          <CardTitle><DatabaseBackup size={14} className="text-[var(--tt-brand)]" />Backup</CardTitle>
          <Badge variant={good ? "success" : "warn"} size="sm">
            {good ? `Last backup ${formatDistanceToNow(new Date(good.at), { addSuffix: true })}` : "No backup yet"}
          </Badge>
        </CardHeader>

        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="max-w-[560px] text-[13px] leading-relaxed text-[var(--tt-fg-muted)]">
              Copies your settings, notes, summaries and session history ({formatBytes(data.size)}) to a folder and checks the copy.
              Make one before an update. You can keep working while it runs.
            </p>
            <Button variant="primary" disabled={!!running} onClick={() => void change(makeBackup)}>Back up now</Button>
          </div>

          {running && (
            <div role="status" className="space-y-1.5">
              <div className="flex justify-between gap-3 text-[12px] text-[var(--tt-fg-muted)]">
                <span>{running.step}…</span>
                <span className="tabular">{formatBytes(running.done)} of about {formatBytes(running.total)}</span>
              </div>
              <progress aria-label={running.kind === "backup" ? "Backup progress" : "Restore progress"} value={Math.min(running.done, running.total)} max={running.total || 1}
                className="block h-1.5 w-full overflow-hidden rounded-full [&::-moz-progress-bar]:bg-[var(--tt-brand)] [&::-webkit-progress-bar]:bg-[var(--tt-sunken)] [&::-webkit-progress-value]:bg-[var(--tt-brand)]" />
            </div>
          )}

          {problem && <Notice tone="danger">{problem}</Notice>}
          {!running && last?.error && <Notice tone="danger">The backup on {when(last.at)} failed. {last.error}</Notice>}
          {!running && data.unfinished_restore && (
            <Notice tone="danger">A restore was cut off on {when(data.unfinished_restore.started_at)}, so old and new data may be mixed. To go back to how it was, restore the safety copy {folderName(data.unfinished_restore.safety_copy)} from the list.</Notice>
          )}
          {!running && restored?.error && <Notice tone="danger">The restore on {when(restored.at)} did not happen. {restored.error}</Notice>}

          <div className="border-t border-[var(--tt-border)] pt-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0">
                <h4 className="text-[12px] font-medium text-[var(--tt-fg)]">Backup folder</h4>
                <p className="mt-1 font-mono text-[12px] text-[var(--tt-fg-muted)] [overflow-wrap:anywhere]">{data.folder}</p>
              </div>
              {folder === null && <Button size="sm" disabled={!!running} onClick={() => setFolder(defaultPlace ? "" : data.folder)}>Change</Button>}
            </div>
            {folder !== null && (
              <form className="mt-3 space-y-2" onSubmit={async (e) => { e.preventDefault(); if (await change(() => setBackupFolder(folder))) setFolder(null); }}>
                <label htmlFor="backup-folder" className="block text-[12px] text-[var(--tt-fg-muted)]">Full path of an existing folder. Leave it empty for the default one.</label>
                <div className="flex flex-wrap gap-2">
                  <input id="backup-folder" autoFocus value={folder} onChange={(e) => setFolder(e.target.value)} placeholder="E:\Backups" className={`${fieldClass} min-w-0 flex-1 basis-60`} />
                  <Button type="submit" variant="primary">Use this folder</Button>
                  <Button type="button" variant="ghost" onClick={() => { setFolder(null); setProblem(null); }}>Cancel</Button>
                </div>
              </form>
            )}
            {data.folder_missing
              ? <div className="mt-3"><Notice tone="warn">That folder is not there right now. Connect the drive, or choose another folder.</Notice></div>
              : defaultPlace && <p className="mt-2 text-[12px] leading-relaxed text-[var(--tt-fg-dim)]">This is inside the app&apos;s own data folder. A folder on another drive also helps when this drive fails.</p>}
          </div>

          <details className="border-t border-[var(--tt-border)] pt-4 text-[12px]">
            <summary className="cursor-pointer font-medium text-[var(--tt-fg)]">What a backup holds</summary>
            <ul className="mt-3 space-y-1.5 text-[var(--tt-fg-muted)]">
              {data.included.map((f) => (
                <li key={f.name} className="flex justify-between gap-4"><span>{f.about} <span className="font-mono text-[11px] text-[var(--tt-fg-dim)]">{f.name}</span></span><span className="tabular shrink-0">{formatBytes(f.size)}</span></li>
              ))}
            </ul>
            <p className="mt-3 leading-relaxed text-[var(--tt-fg-muted)]">Backups are not encrypted and can hold your conversations, so keep them somewhere private. The dashboard never deletes old ones, but a program that makes backups for you on a schedule may keep only the newest.</p>
            <h4 className="mt-4 font-medium text-[var(--tt-fg)]">Not in a backup</h4>
            <ul className="mt-2 list-disc space-y-1.5 pl-4 leading-relaxed text-[var(--tt-fg-muted)]">{data.not_included.map((t) => <li key={t}>{t}</li>)}</ul>
          </details>
        </div>
      </Card>

      <Card className="mt-4">
        <CardHeader><CardTitle><RotateCcw size={14} className="text-[var(--tt-brand)]" />Restore</CardTitle></CardHeader>
        {restored && !restored.error && (
          <p role="status" className="mb-4 text-[12px] leading-relaxed text-[var(--tt-fg-muted)] [overflow-wrap:anywhere]">
            Last restore: {folderName(restored.path ?? "")}, on {when(restored.at)}. What was there before is in {folderName(restored.safety_copy ?? "")}.
            {!!restored.left_alone?.length && ` Not in that backup, so left as it was: ${restored.left_alone.join(", ")}.`}
          </p>
        )}
        {data.backups.length === 0 ? (
          <p className="text-[13px] text-[var(--tt-fg-muted)]">No backups in this folder. To use one you keep elsewhere, choose its folder above.</p>
        ) : (
          <ul className="divide-y divide-[var(--tt-border)]">
            {data.backups.map((b) => (
              <li key={b.path} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 py-3 first:pt-0 last:pb-0">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2 text-[13px] text-[var(--tt-fg)]">
                    {b.created_at ? when(b.created_at) : "Unknown date"}
                    {b.before_restore && <Badge size="sm">Safety copy before a restore</Badge>}
                  </div>
                  <div className="mt-0.5 text-[12px] text-[var(--tt-fg-dim)] [overflow-wrap:anywhere]">{b.size !== null && `${formatBytes(b.size)}, `}<span className="font-mono text-[11px]">{folderName(b.path)}</span></div>
                  {b.problem && <p className="mt-1 text-[12px] text-[var(--tt-warn-fg)]">{b.problem}</p>}
                </div>
                <Button size="sm" disabled={!!running || !!b.problem} aria-label={`Restore the backup from ${b.created_at ? when(b.created_at) : folderName(b.path)}`} onClick={() => setRestoring(b)}>Restore</Button>
              </li>
            ))}
          </ul>
        )}
      </Card>

      {restoring && (
        <Dialog title="Restore this backup?" onClose={() => setRestoring(null)}>
          <div className="space-y-3 text-[13px] leading-relaxed text-[var(--tt-fg-muted)]">
            <p>Your settings, notes, summaries and session history go back to how they were on <strong className="font-medium text-[var(--tt-fg)]">{restoring.created_at && when(restoring.created_at)}</strong>. Anything you added since then goes away.</p>
            <p>First the backup is checked, and what is there now is copied to a safety copy ({formatBytes(data.size)}) that you can restore the same way. If anything fails, everything is put back.</p>
            <p>Your agents&apos; logs are not touched. Sessions still in them show up again by themselves.</p>
            <div className="flex justify-end gap-2 pt-2">
              <Button variant="ghost" onClick={() => setRestoring(null)}>Cancel</Button>
              <Button variant="primary" onClick={() => { const { path } = restoring; setRestoring(null); void change(() => restoreBackup(path)); }}>Restore</Button>
            </div>
          </div>
        </Dialog>
      )}
    </>
  );
}
