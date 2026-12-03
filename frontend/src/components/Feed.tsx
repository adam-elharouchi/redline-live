// The feed: a full-width table, newest first, hairline rules, ~32 px mono rows (CLAUDE.md).
import type { FeedRow as Row } from "../lib/types";
import { FeedRow } from "./FeedRow";

export interface FeedProps {
  rows: Row[];
  /** Filing ids that arrived since the snapshot; each flashes once, then reports back. */
  flashIds: ReadonlySet<number>;
  onFlashEnd: (id: number) => void;
  replayRunId: number | null;
  watchlist: number;
  loaded: boolean;
}

export function Feed({ rows, flashIds, onFlashEnd, replayRunId, watchlist, loaded }: FeedProps) {
  return (
    <section className="feed" data-shot="feed" role="table" aria-label="Filings">
      <div className="row row--head" role="row">
        <span className="row__time" role="columnheader">
          TIME (ET)
        </span>
        <span className="row__ticker" role="columnheader">
          TICKER
        </span>
        <span className="row__form" role="columnheader">
          FORM
        </span>
        <span className="row__status" role="columnheader">
          STATUS
        </span>
        <span className="row__changes" role="columnheader">
          CHANGES
        </span>
      </div>
      {!loaded ? (
        <p className="feed__empty">LOADING…</p>
      ) : rows.length === 0 ? (
        <p className="feed__empty">
          NO FILINGS YET · WATCHING {String(watchlist)} COMPANIES · POLLING EVERY 15 MIN
        </p>
      ) : (
        rows.map((r) => (
          <FeedRow
            key={r.id}
            row={r}
            flash={flashIds.has(r.id)}
            onFlashEnd={onFlashEnd}
            replayRunId={replayRunId}
          />
        ))
      )}
    </section>
  );
}
