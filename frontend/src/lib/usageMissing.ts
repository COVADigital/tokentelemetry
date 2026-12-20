// Some sessions have no saved token counts: the agent deleted the transcript, or
// never logged usage. Their usage is unknown, so it must not read as zero.

export type UsageMissing = "transcript_gone" | "not_recorded" | "unreadable";

export const USAGE_MISSING_REASON: Record<UsageMissing, string> = {
  transcript_gone: "The agent's transcript is no longer on disk, so its token counts can't be read.",
  not_recorded: "The agent replied in this session but didn't save any token counts.",
  unreadable: "The agent's transcript could not be fully read on the last check, so its usage is incomplete.",
};

/** A total that leaves out sessions with unknown usage: "12M+", or "—" when nothing is known. */
export function knownTotal(value: number, missing: number | undefined, format: (n: number) => string): string {
  if (!missing) return format(value);
  return value > 0 ? `${format(value)}+` : "—";
}

/** One sentence for next to a total, or null when every session has its counts. `of` is how many sessions the total covers, when that is known. */
export function missingUsageNote(missing: number | undefined, of?: number): string | null {
  if (!missing) return null;
  if (of && of > missing) return `Token counts are complete for ${(of - missing).toLocaleString()} of ${of.toLocaleString()} sessions, so actual tokens and cost may be higher than shown.`;
  return `${missing.toLocaleString()} ${missing === 1 ? "session has" : "sessions have"} missing or incomplete token counts, so actual tokens and cost may be higher than shown.`;
}

/** Says which costs rest on a general rate, because the model's own price is not known yet. */
export function guessedPriceNote(models: string[] | undefined): string | null {
  if (!models?.length) return null;
  const names = models.length > 3 ? `${models.slice(0, 3).join(", ")} and ${models.length - 3} more` : models.join(", ");
  return `No price is known yet for ${names}, so the cost shown for ${models.length === 1 ? "it" : "them"} is only a rough guess.`;
}
