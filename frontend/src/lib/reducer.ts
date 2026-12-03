// The one reducer behind the feed (CLAUDE.md: the SSE stream feeds one reducer; components
// stay thin). State = the last snapshot plus every event after it, applied in id order:
//   - an event for a row we have updates that row IN PLACE (status, reason, counts, changes);
//   - an event for a filing we don't have inserts a new row (newest first) and flashes it once;
//   - an event with id ≤ last_event_id was already applied (catch-up overlap, I8) and is dropped;
//   - `reset` from the server, or a new snapshot, replaces everything (DESIGN.md §8.3).
import type { Company, Counts, FeedRow, ReplayInfo, Snapshot, Status, StreamEvent } from "./types";

export type Connection = "connecting" | "live" | "reconnecting";

export interface FeedState {
  loaded: boolean;
  error: string | null;
  connection: Connection;
  replayRunId: number | null;
  replay: ReplayInfo | null;
  activeRunId: number | null;
  latestReplayRunId: number | null;
  watchlist: number;
  tickers: string[];
  companies: Company[];
  lastPollAt: string | null;
  lastEventId: number;
  rows: FeedRow[];
  /** Filing ids whose row arrived since the snapshot and hasn't finished its 600 ms flash. */
  flashIds: ReadonlySet<number>;
}

export type Action =
  | { type: "snapshot"; snapshot: Snapshot }
  | { type: "event"; event: StreamEvent }
  | { type: "connected" }
  | { type: "disconnected" }
  | { type: "flash_done"; id: number }
  | { type: "error"; message: string };

export function initialState(replayRunId: number | null): FeedState {
  return {
    loaded: false,
    error: null,
    connection: "connecting",
    replayRunId,
    replay: null,
    activeRunId: null,
    latestReplayRunId: null,
    watchlist: 0,
    tickers: [],
    companies: [],
    lastPollAt: null,
    lastEventId: 0,
    rows: [],
    flashIds: new Set(),
  };
}

/** Newest first: accepted_at desc, then id desc (the feed query's order). */
export function compareRows(a: FeedRow, b: FeedRow): number {
  if (a.accepted_at !== b.accepted_at) return a.accepted_at < b.accepted_at ? 1 : -1;
  return b.id - a.id;
}

function rowFromEvent(e: StreamEvent): FeedRow {
  const p = e.payload;
  return {
    id: e.filing_id,
    ticker: p.ticker,
    company: p.ticker,
    form: p.form,
    accession: p.accession,
    accepted_at: p.accepted_at ?? e.created_at,
    period_of_report: null,
    status: e.status,
    status_reason: p.reason ?? null,
    replay_run_id: e.replay_run_id,
    has_prior: true,
    counts: p.counts ?? null,
    changes: p.changes ?? null,
    updated_at: e.created_at,
  };
}

function applyEvent(row: FeedRow, e: StreamEvent): FeedRow {
  const p = e.payload;
  const counts: Counts | null = p.counts ?? (e.status === "READY" ? row.counts : null);
  const status: Status = e.status;
  return {
    ...row,
    status,
    status_reason: p.reason ?? null,
    counts,
    changes: p.changes ?? (e.status === "READY" ? row.changes : null),
    updated_at: e.created_at,
  };
}

export function reduce(state: FeedState, action: Action): FeedState {
  switch (action.type) {
    case "snapshot": {
      const s = action.snapshot;
      return {
        ...state,
        loaded: true,
        error: null,
        replayRunId: s.replay_run_id,
        replay: s.replay,
        activeRunId: s.active_run_id,
        latestReplayRunId: s.latest_replay_run_id,
        watchlist: s.watchlist,
        tickers: s.tickers,
        companies: s.companies,
        lastPollAt: s.last_poll_at,
        lastEventId: s.last_event_id,
        rows: [...s.rows].sort(compareRows),
        flashIds: new Set(),
      };
    }
    case "event": {
      const e = action.event;
      if (e.id <= state.lastEventId) return state; // already applied
      if (e.replay_run_id !== state.replayRunId) return { ...state, lastEventId: e.id };
      const i = state.rows.findIndex((r) => r.id === e.filing_id);
      if (i === -1) {
        const rows = [...state.rows, rowFromEvent(e)].sort(compareRows);
        const flashIds = new Set(state.flashIds);
        flashIds.add(e.filing_id);
        return { ...state, lastEventId: e.id, rows, flashIds };
      }
      const current = state.rows[i];
      if (current === undefined) return state;
      const rows = state.rows.slice();
      rows[i] = applyEvent(current, e);
      return { ...state, lastEventId: e.id, rows };
    }
    case "connected":
      return state.connection === "live" ? state : { ...state, connection: "live" };
    case "disconnected":
      return state.connection === "reconnecting" ? state : { ...state, connection: "reconnecting" };
    case "flash_done": {
      if (!state.flashIds.has(action.id)) return state;
      const flashIds = new Set(state.flashIds);
      flashIds.delete(action.id);
      return { ...state, flashIds };
    }
    case "error":
      return { ...state, error: action.message };
  }
}
