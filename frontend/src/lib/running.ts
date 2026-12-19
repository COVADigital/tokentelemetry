/* Sessions that are open on this computer now, from GET /running. */

export type RunningStatus = "approval" | "waiting" | "busy" | "open" | "idle" | "recent";

export interface RunningSession {
  id: string;
  agent: string;
  project: string | null;
  title: string | null;
  status: RunningStatus;
  /** How long it has had this status; for "recent", since its log last changed. */
  seconds: number | null;
  background: boolean;
  /** False until its first message is saved and read. */
  has_page: boolean;
}

export interface Running {
  /** False where other programs can't be seen, such as in a container. */
  checked: boolean;
  sessions: RunningSession[];
  unreadable: number;
}

export const STATUS_TEXT: Record<RunningStatus, string> = {
  approval: "Needs your approval",
  waiting: "Needs your answer",
  busy: "Working",
  open: "Open",
  idle: "Ready for you",
  recent: "Recently active",
};

/** "for 12 min", or "3 min ago" for a log that was last written then. */
export function howLong({ status, seconds }: Pick<RunningSession, "status" | "seconds">): string {
  if (seconds === null) return "";
  const [n, unit] = seconds < 3600 ? [seconds / 60, "min"] : seconds < 172_800 ? [seconds / 3600, "h"] : [seconds / 86_400, "days"];
  const time = n < 1 ? "under 1 min" : `${Math.floor(n)} ${unit}`;
  return status === "recent" ? `${time} ago` : `for ${time}`;
}
