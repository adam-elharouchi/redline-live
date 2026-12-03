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
