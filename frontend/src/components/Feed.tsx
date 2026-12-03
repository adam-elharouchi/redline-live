// The feed: a full-width table, newest first, hairline rules, ~32 px mono rows (CLAUDE.md).
// Above the table, one terse line says what the view is: in a replay view, that nothing here
// is live (with the way back); in an empty live view, what will appear here and where the
// demo is. The copy stays wire-service terse (CLAUDE.md "Copy voice").
import { navigate } from "../lib/router";
import type { FeedRow as Row, ReplayInfo } from "../lib/types";
import { FeedRow } from "./FeedRow";

export interface FeedProps {
  rows: Row[];
  /** Filing ids that arrived since the snapshot; each flashes once, then reports back. */
  flashIds: ReadonlySet<number>;
  onFlashEnd: (id: number) => void;
  replayRunId: number | null;
  replay: ReplayInfo | null;
  watchlist: number;
  tickers: string[];
  latestReplayRunId: number | null;
  loaded: boolean;
}

function Link({ href, children }: { href: string; children: string }) {
  return (
    <a
      href={href}
      onClick={(e) => {
        e.preventDefault();
        navigate(href);
      }}
    >
      {children}
    </a>
  );
}

export function Feed({
  rows,
  flashIds,
  onFlashEnd,
  replayRunId,
  replay,
  watchlist,
  tickers,
  latestReplayRunId,
  loaded,
}: FeedProps) {
  const inReplay = replayRunId !== null;
  return (
    <section className="feed" data-shot="feed" role="table" aria-label="Filings">
      {loaded && inReplay && replay !== null && (
        <p className="feed__note">
          REPLAY OF THE 10-Ks ACCEPTED ON {replay.replay_date}, AT {String(replay.speed)}× · NOT
          LIVE DATA · <Link href="/">← LIVE FEED</Link>
        </p>
      )}
      {loaded && !inReplay && rows.length === 0 && (
        <p className="feed__note">
          WHEN ONE OF THE {String(watchlist)} WATCHED COMPANIES FILES A 10-K, ITS ITEM 1A RISK
          FACTORS ARE DIFFED AGAINST LAST YEAR&apos;S AND LISTED HERE WITHIN 20 MINUTES.
        </p>
      )}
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
          CHANGES VS PRIOR 10-K
        </span>
      </div>
      {!loaded ? (
        <p className="feed__empty">LOADING…</p>
      ) : rows.length === 0 && inReplay ? (
        <p className="feed__empty">WAITING FOR THE FIRST FILING…</p>
      ) : rows.length === 0 ? (
        <div className="feed__empty">
          <p>
            NO 10-K YET · WATCHING {tickers.length > 0 ? tickers.join(" · ") : "—"} · POLLING EDGAR
            EVERY 15 MIN
          </p>
          {latestReplayRunId !== null && (
            <p>
              <Link href={`/?replay=${String(latestReplayRunId)}`}>
                WATCH THE 2026-02-25 REPLAY →
              </Link>{" "}
              FIVE 10-Ks LAND IN ABOUT 80 SECONDS AT 60×
            </p>
          )}
        </div>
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
