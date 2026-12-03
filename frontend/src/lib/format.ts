// Times are shown in ET (the feed's TIME column, DESIGN.md §9.4 start time), dates as ISO.
const ET = "America/New_York";

const timeFmt = new Intl.DateTimeFormat("en-US", {
  timeZone: ET,
  hourCycle: "h23",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});

const dateFmt = new Intl.DateTimeFormat("en-CA", {
  timeZone: ET,
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
});

/** "16:20:00" in ET. */
export function etTime(iso: string): string {
  return timeFmt.format(new Date(iso));
}

/** "2026-02-25" in ET. */
export function etDate(iso: string): string {
  return dateFmt.format(new Date(iso));
}

/** STATUS column text: in-progress states carry the ellipsis (CLAUDE.md: status is text). */
export function statusText(status: string): string {
  return status === "PARSING" || status === "DIFFING" ? `${status}…` : status;
}

const datelineFmt = new Intl.DateTimeFormat("en-GB", {
  timeZone: ET,
  weekday: "long",
  day: "numeric",
  month: "long",
  year: "numeric",
});

/** "THURSDAY, 3 DECEMBER 2026" in ET: the masthead's dateline. */
export function etDateline(d: Date): string {
  return datelineFmt.format(d).toUpperCase();
}

const monthFmt = new Intl.DateTimeFormat("en-US", { timeZone: ET, month: "short" });

/** "FEB": the month a year after the last 10-K, when the next one is roughly due. */
export function dueMonth(lastIso: string): string {
  const d = new Date(lastIso);
  d.setUTCFullYear(d.getUTCFullYear() + 1);
  return monthFmt.format(d).toUpperCase();
}
