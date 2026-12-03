// Top bar (CLAUDE.md layout): `● LIVE`, last poll time, watchlist count. In a replay view it
// reads `REPLAY · 60× · 2026-02-25` in place of `● LIVE` (DESIGN.md §9.3). While the stream is
// down the live view reads `RECONNECTING…` instead of `● LIVE`; a replay view keeps its banner
// (replay data is always marked) and shows `RECONNECTING…` beside it (§8.4).
// §10.5 with ADR-0007 applied: no start button; while a run is RUNNING the live view offers
// `WATCH REPLAY IN PROGRESS →` linking to /?replay=<run_id>.
import type { Connection } from "../lib/reducer";
import { navigate } from "../lib/router";
import type { ReplayInfo } from "../lib/types";

export interface StatusBarProps {
  replay: ReplayInfo | null;
  connection: Connection;
  /** False until the first snapshot: the counts on the right are unknown, so they stay off. */
  loaded: boolean;
  lastPollAt: string | null;
  watchlist: number;
  /** Shown on hover of the count: which companies are watched. */
  tickers: string[];
  activeRunId: number | null;
  error: string | null;
  formatTime: (iso: string) => string;
}

export function StatusBar({
  replay,
  connection,
  loaded,
  lastPollAt,
  watchlist,
  tickers,
  activeRunId,
  error,
  formatTime,
}: StatusBarProps) {
  // "connecting" is the first second of a page load, not a drop: the bar says nothing yet.
  const down = connection === "reconnecting";
  const mode = replay !== null ? "replay" : down ? "reconnecting" : connection;
  const watchHref = activeRunId === null ? null : `/?replay=${String(activeRunId)}`;
  return (
    <header className="bar" data-mode={mode}>
      <span className="bar__brand">REDLINE LIVE</span>
      <span className="bar__mode">
        {replay !== null ? (
          `REPLAY · ${String(replay.speed)}× · ${replay.replay_date}`
        ) : down ? (
          "RECONNECTING…"
        ) : connection === "live" ? (
          <>
            <span className="bar__dot" aria-hidden="true">
              ●
            </span>{" "}
            LIVE
          </>
        ) : null}
      </span>
      {replay !== null && down && <span className="bar__down">RECONNECTING…</span>}
      {error !== null && <span className="bar__error">{error}</span>}
      <span className="bar__meta">
        {loaded && replay === null && watchHref !== null && (
          <a
            className="bar__watch"
            href={watchHref}
            onClick={(e) => {
              e.preventDefault();
              navigate(watchHref);
            }}
          >
            WATCH REPLAY IN PROGRESS →
          </a>
        )}
        {loaded && replay === null && (
          <span className="bar__poll">
            LAST POLL {lastPollAt === null ? "—" : `${formatTime(lastPollAt)} ET`}
          </span>
        )}
        {replay !== null && <span className="bar__poll">START {replay.start_time_et} ET</span>}
        {loaded && (
          <span className="bar__count" title={`WATCHING ${tickers.join(" · ")}`}>
            {String(watchlist)} COMPANIES
          </span>
        )}
      </span>
    </header>
  );
}
