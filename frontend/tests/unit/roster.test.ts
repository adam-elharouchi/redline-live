// The roster behind the watchlist: every company once, filed first (newest first), waiting
// companies after in ticker order; a filing for an unlisted ticker is never dropped.
import { describe, expect, it } from "vitest";

import { defaultEntry, rosterOf } from "../../src/lib/roster";
import type { Company, FeedRow } from "../../src/lib/types";

const companies: Company[] = [
  { ticker: "GS", name: "GOLDMAN SACHS GROUP INC", last_10k_at: null },
  { ticker: "NVDA", name: "NVIDIA CORP", last_10k_at: null },
  { ticker: "TRMB", name: "TRIMBLE INC.", last_10k_at: null },
];

function row(id: number, ticker: string, accepted_at: string, status: FeedRow["status"]): FeedRow {
  return {
    id,
    ticker,
    company: ticker,
    form: "10-K",
    accession: `000-${String(id)}`,
    accepted_at,
    period_of_report: null,
    status,
    status_reason: null,
    replay_run_id: null,
    has_prior: true,
    counts: null,
    changes: null,
    updated_at: accepted_at,
  };
}

describe("rosterOf", () => {
  it("lists every company once, filed first and newest first, then the rest by ticker", () => {
    const roster = rosterOf(companies, [
      row(1, "TRMB", "2026-02-25T21:20:00Z", "READY"),
      row(2, "NVDA", "2026-02-25T21:42:19Z", "PARSING"),
    ]);
    expect(roster.map((e) => e.company.ticker)).toEqual(["NVDA", "TRMB", "GS"]);
    expect(roster[2]?.latest).toBeNull();
  });

  it("keeps only the newest filing per company", () => {
    const roster = rosterOf(companies, [
      row(1, "TRMB", "2025-02-25T21:20:00Z", "READY"),
      row(2, "TRMB", "2026-02-25T21:20:00Z", "RECEIVED"),
    ]);
    expect(roster[0]?.latest?.id).toBe(2);
    expect(roster).toHaveLength(3);
  });

  it("adds a row for a filing whose ticker is not in the company list", () => {
    const roster = rosterOf(companies, [row(9, "MELI", "2026-02-25T21:05:31Z", "READY")]);
    expect(roster[0]?.company).toEqual({ ticker: "MELI", name: "MELI", last_10k_at: null });
    expect(roster).toHaveLength(4);
  });

  it("defaults the preview to the newest READY filing, else the first entry", () => {
    const roster = rosterOf(companies, [
      row(1, "TRMB", "2026-02-25T21:20:00Z", "READY"),
      row(2, "NVDA", "2026-02-25T21:42:19Z", "DIFFING"),
    ]);
    expect(defaultEntry(roster)?.company.ticker).toBe("TRMB");
    expect(defaultEntry(rosterOf(companies, []))?.company.ticker).toBe("GS");
    expect(defaultEntry([])).toBeNull();
  });
});
