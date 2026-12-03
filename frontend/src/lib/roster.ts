// The watchlist roster (ADR-0008): one entry per watched company, carrying its latest filing
// in this view (or none). Companies that have filed come first, newest first; the rest wait
// in ticker order. Pure, so the component stays thin and this is unit-tested.
import { compareRows } from "./reducer";
import type { Company, FeedRow } from "./types";

export interface RosterEntry {
  company: Company;
  /** The newest filing for this company in the current view, or null while it waits. */
  latest: FeedRow | null;
}

export function rosterOf(companies: Company[], rows: FeedRow[]): RosterEntry[] {
  const latest = new Map<string, FeedRow>();
  for (const r of [...rows].sort(compareRows)) {
    if (!latest.has(r.ticker)) latest.set(r.ticker, r);
  }
  const known = new Set(companies.map((c) => c.ticker));
  // A filing for a ticker the snapshot's company list lacks (a company added since) still
  // gets a row: a filing must never be dropped from the view.
  const extra: Company[] = [];
  for (const r of latest.values()) {
    if (!known.has(r.ticker)) {
      known.add(r.ticker);
      extra.push({ ticker: r.ticker, name: r.company, last_10k_at: null });
    }
  }
  const entries = [...companies, ...extra].map((c) => ({
    company: c,
    latest: latest.get(c.ticker) ?? null,
  }));
  return entries.sort((a, b) => {
    if (a.latest !== null && b.latest !== null) return compareRows(a.latest, b.latest);
    if (a.latest !== null) return -1;
    if (b.latest !== null) return 1;
    return a.company.ticker < b.company.ticker ? -1 : a.company.ticker > b.company.ticker ? 1 : 0;
  });
}

/** The entry the preview pane shows when nothing is hovered: the newest READY filing. */
export function defaultEntry(roster: RosterEntry[]): RosterEntry | null {
  return roster.find((e) => e.latest?.status === "READY") ?? roster[0] ?? null;
}
