// Mirrors the JSON the API sends (backend/redline/api/feed.py, diff/redline.py to_json()).

export type Status = "RECEIVED" | "PARSING" | "DIFFING" | "READY" | "FAILED";

export interface Counts {
  added: number;
  removed: number;
  softened: number;
  strengthened: number;
  reworded: number;
}

export interface FeedRow {
  id: number;
  ticker: string;
  company: string;
  form: string;
  accession: string;
  accepted_at: string;
  period_of_report: string | null;
  status: Status;
  status_reason: string | null;
  replay_run_id: number | null;
  has_prior: boolean;
  counts: Counts | null;
  changes: string | null;
  updated_at: string;
}

export type SpanOp = "equal" | "delete" | "insert";

export interface Span {
  op: SpanOp;
  text: string;
}

export type ParagraphKind = "heading" | "bullet" | "body";
export type ParagraphTag = "REWORDED" | "SOFTENED" | "STRENGTHENED" | null;
export type BlockTag = "NEW RISK" | "REMOVED" | null;

/** Every tag a margin note or the summary strip can carry. */
export type Severity = "NEW RISK" | "REMOVED" | "SOFTENED" | "STRENGTHENED" | "REWORDED";

export interface RedlineParagraph {
  kind: ParagraphKind;
  tag: ParagraphTag;
  note: string | null;
  spans: Span[];
  old: number | null;
  new: number[];
}

export interface RedlineBlock {
  heading: string | null;
  tag: BlockTag;
  moved: boolean;
  old: number | null;
  new: number | null;
  paragraphs: RedlineParagraph[];
}

export interface Redline {
  rules_version: number;
  threshold: number;
  counts: Counts;
  summary: string;
  blocks: RedlineBlock[];
}

// ---------- API envelopes ----------

export interface Company {
  ticker: string;
  name: string;
  /** The newest 10-K on file in the live view (any status): when the next is roughly due. */
  last_10k_at: string | null;
}

/** One line of the hover preview (GET /api/filings/<id>/preview, api/preview.py). */
export interface PreviewItem {
  severity: Severity;
  heading: string;
  /** An excerpt for a block, the `"may" → "could"` change for a paragraph, or null. */
  text: string | null;
  /** The marked sentence around the change: the galley the pane shows. */
  spans: Span[];
}

export interface Preview {
  items: PreviewItem[];
  more: number;
  /** One rule-based line from the headings: `Added: tariffs · Removed: climate change`. */
  lede: string | null;
}

export interface PreviewResponse {
  filing: FeedRow;
  prior: { accession: string; form: string; accepted_at: string } | null;
  /** null until the filing is READY. */
  preview: Preview | null;
}

export interface ReplayInfo {
  id: number;
  replay_date: string;
  start_time_et: string;
  speed: number;
  status: "RUNNING" | "FINISHED" | "FAILED";
}

/** GET /api/feed?replay=<run>: rows + the max event id from one snapshot (DESIGN.md §8.3). */
export interface Snapshot {
  rows: FeedRow[];
  last_event_id: number;
  replay_run_id: number | null;
  watchlist: number;
  /** The watched tickers, sorted: shown on the bar's count. */
  tickers: string[];
  /** Every watched company, sorted by ticker: the watchlist lists them all (ADR-0008). */
  companies: Company[];
  last_poll_at: string | null;
  /** The RUNNING replay a live viewer can join (§10.5 `WATCH REPLAY IN PROGRESS`). */
  active_run_id: number | null;
  /** The newest FINISHED replay: the empty live feed links to it. */
  latest_replay_run_id: number | null;
  replay: ReplayInfo | null;
}

export interface EventPayload {
  ticker: string;
  form: string;
  accession: string;
  accepted_at?: string;
  reason?: string | null;
  counts?: Counts;
  changes?: string;
}

/** One `event: filing` frame on /api/stream (events table row, §8.2). */
export interface StreamEvent {
  id: number;
  filing_id: number;
  replay_run_id: number | null;
  status: Status;
  payload: EventPayload;
  created_at: string;
}

/** GET /api/filings/<id>. `redline` is null until the filing is READY. */
export interface FilingDetail {
  filing: FeedRow;
  prior: { accession: string; form: string; accepted_at: string } | null;
  redline: Redline | null;
  computed_at: string | null;
}
