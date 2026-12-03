// The feed reducer (DESIGN.md §8.1 hop 5, §8.3): snapshot, in-place status updates, new rows
// with one flash, de-duplication across the snapshot/stream handoff, view isolation.
import { describe, expect, it } from "vitest";

import { compareRows, initialState, reduce } from "../../src/lib/reducer";
import type { FeedRow, Snapshot, StreamEvent } from "../../src/lib/types";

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

function snapshot(rows: FeedRow[], last_event_id: number, replay_run_id: number | null = null) {
  const s: Snapshot = {
    rows,
    last_event_id,
    replay_run_id,
    watchlist: 12,
    tickers: ["GS", "NVDA"],
    companies: [
      { ticker: "GS", name: "GOLDMAN SACHS GROUP INC", last_10k_at: null },
      { ticker: "NVDA", name: "NVIDIA CORP", last_10k_at: "2025-02-26T21:00:00Z" },
    ],
    last_poll_at: "2026-02-25T22:30:04Z",
    active_run_id: null,
    latest_replay_run_id: 3,
    replay: null,
  };
  return s;
}

function event(
  id: number,
  filing_id: number,
  status: StreamEvent["status"],
  payload: Partial<StreamEvent["payload"]> = {},
  replay_run_id: number | null = null,
): StreamEvent {
  return {
    id,
    filing_id,
    replay_run_id,
    status,
    payload: { ticker: "X", form: "10-K", accession: `000-${String(filing_id)}`, ...payload },
    created_at: "2026-02-25T22:00:00Z",
  };
}

const TRMB = row(2, "TRMB", "2026-02-25T21:20:00Z", "PARSING");
const MELI = row(1, "MELI", "2026-02-25T21:05:31Z", "READY");

describe("snapshot", () => {
  it("loads rows newest first with the snapshot's event cursor", () => {
    const s = reduce(initialState(null), {
      type: "snapshot",
      snapshot: snapshot([MELI, TRMB], 40),
    });
    expect(s.loaded).toBe(true);
    expect(s.rows.map((r) => r.ticker)).toEqual(["TRMB", "MELI"]);
    expect(s.lastEventId).toBe(40);
    expect(s.watchlist).toBe(12);
    expect(s.flashIds.size).toBe(0);
  });
});

describe("events", () => {
  const base = reduce(initialState(null), {
    type: "snapshot",
    snapshot: snapshot([TRMB, MELI], 40),
  });

  it("updates a known row in place without a flash", () => {
    const s = reduce(base, { type: "event", event: event(41, 2, "DIFFING") });
    expect(s.rows.map((r) => r.ticker)).toEqual(["TRMB", "MELI"]);
    expect(s.rows[0]?.status).toBe("DIFFING");
    expect(s.flashIds.has(2)).toBe(false);
    expect(s.lastEventId).toBe(41);
  });

  it("READY carries counts and the CHANGES text", () => {
    const counts = { added: 1, removed: 3, softened: 1, strengthened: 3, reworded: 75 };
    const s = reduce(base, {
      type: "event",
      event: event(41, 2, "READY", {
        counts,
        changes: "1 ADDED · 3 REMOVED · 1 SOFTENED · 3 STRENGTHENED",
        reason: null,
      }),
    });
    expect(s.rows[0]?.counts).toEqual(counts);
    expect(s.rows[0]?.changes).toBe("1 ADDED · 3 REMOVED · 1 SOFTENED · 3 STRENGTHENED");
  });

  it("FAILED carries the §12 reason", () => {
    const s = reduce(base, {
      type: "event",
      event: event(41, 2, "FAILED", { reason: "PARSE FAILED: ITEM 1A NOT FOUND" }),
    });
    expect(s.rows[0]?.status).toBe("FAILED");
    expect(s.rows[0]?.status_reason).toBe("PARSE FAILED: ITEM 1A NOT FOUND");
  });

  it("RECEIVED for an unknown filing inserts a new row, sorted, flashed once", () => {
    const s = reduce(base, {
      type: "event",
      event: event(41, 9, "RECEIVED", { ticker: "GS", accepted_at: "2026-02-25T22:22:27Z" }),
    });
    expect(s.rows.map((r) => r.ticker)).toEqual(["GS", "TRMB", "MELI"]);
    expect(s.rows[0]?.status).toBe("RECEIVED");
    expect(s.flashIds.has(9)).toBe(true);
    const done = reduce(s, { type: "flash_done", id: 9 });
    expect(done.flashIds.has(9)).toBe(false);
    // the next status update on that row does not flash again
    const next = reduce(done, { type: "event", event: event(42, 9, "PARSING") });
    expect(next.flashIds.has(9)).toBe(false);
    expect(next.rows[0]?.status).toBe("PARSING");
  });

  it("an older filing arriving late slots below newer rows", () => {
    const s = reduce(base, {
      type: "event",
      event: event(41, 7, "RECEIVED", { ticker: "OLD", accepted_at: "2026-02-25T20:00:00Z" }),
    });
    expect(s.rows.map((r) => r.ticker)).toEqual(["TRMB", "MELI", "OLD"]);
  });

  it("drops an event already covered by the snapshot (id ≤ last_event_id)", () => {
    const s = reduce(base, { type: "event", event: event(40, 2, "FAILED") });
    expect(s).toBe(base);
    expect(s.rows[0]?.status).toBe("PARSING");
  });

  it("ignores events from another view but advances the cursor", () => {
    const s = reduce(base, { type: "event", event: event(41, 2, "FAILED", {}, 3) });
    expect(s.rows[0]?.status).toBe("PARSING");
    expect(s.lastEventId).toBe(41);
  });

  it("applies events strictly in id order after a reconnect replay", () => {
    let s = base;
    for (const e of [
      event(41, 2, "DIFFING"),
      event(42, 2, "READY", { changes: "NO MATERIAL CHANGES" }),
    ]) {
      s = reduce(s, { type: "event", event: e });
    }
    expect(s.rows[0]?.status).toBe("READY");
    expect(s.rows[0]?.changes).toBe("NO MATERIAL CHANGES");
    expect(s.lastEventId).toBe(42);
  });
});

describe("connection and reset", () => {
  it("tracks RECONNECTING… and back to live", () => {
    const s0 = reduce(initialState(null), { type: "snapshot", snapshot: snapshot([], 0) });
    const down = reduce(s0, { type: "disconnected" });
    expect(down.connection).toBe("reconnecting");
    expect(reduce(down, { type: "connected" }).connection).toBe("live");
  });

  it("a fresh snapshot after `reset` replaces rows, cursor and pending flashes", () => {
    const s = reduce(initialState(null), { type: "snapshot", snapshot: snapshot([TRMB], 40) });
    const withNew = reduce(s, {
      type: "event",
      event: event(41, 9, "RECEIVED", { ticker: "GS", accepted_at: "2026-02-25T22:22:27Z" }),
    });
    expect(withNew.flashIds.size).toBe(1);
    const after = reduce(withNew, { type: "snapshot", snapshot: snapshot([MELI], 50) });
    expect(after.rows.map((r) => r.ticker)).toEqual(["MELI"]);
    expect(after.lastEventId).toBe(50);
    expect(after.flashIds.size).toBe(0);
  });

  it("replay view: keeps only that run's rows", () => {
    const replayRow = { ...row(30, "NVDA", "2026-02-25T21:42:19Z", "RECEIVED"), replay_run_id: 3 };
    const s = reduce(initialState(3), { type: "snapshot", snapshot: snapshot([replayRow], 60, 3) });
    const live = reduce(s, { type: "event", event: event(61, 2, "RECEIVED", {}, null) });
    expect(live.rows.map((r) => r.ticker)).toEqual(["NVDA"]);
    const own = reduce(live, { type: "event", event: event(62, 30, "PARSING", {}, 3) });
    expect(own.rows[0]?.status).toBe("PARSING");
  });
});

describe("compareRows", () => {
  it("orders by accepted_at desc then id desc", () => {
    const a = row(1, "A", "2026-02-25T21:00:00Z", "READY");
    const b = row(2, "B", "2026-02-25T21:00:00Z", "READY");
    const c = row(3, "C", "2026-02-25T22:00:00Z", "READY");
    expect([a, b, c].sort(compareRows).map((r) => r.ticker)).toEqual(["C", "B", "A"]);
  });
});
