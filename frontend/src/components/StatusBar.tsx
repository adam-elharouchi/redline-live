// The masthead (ADR-0008): the wordmark in the redline's serif, the mode beside it
// (`● LIVE`, `REPLAY · 60× · 2026-02-25`, `RECONNECTING…`), and under a rule the dateline:
// day and last poll in ET on the left, what the page compares and how many companies are
// watched on the right. A replay view's dateline says NOT LIVE DATA with the way back (§9.3).
// §10.5 with ADR-0007 applied: no start button; while a run is RUNNING the live view offers
// `WATCH REPLAY IN PROGRESS →` linking to /?replay=<run_id>.
import type { Connection } from "../lib/reducer";
import { navigate } from "../lib/router";
import type { ReplayInfo } from "../lib/types";

export interface StatusBarProps {
  replay: ReplayInfo | null;
  connection: Connection;
  /** False until the first snapshot: the counts are unknown, so the dateline waits. */
  loaded: boolean;
  lastPollAt: string | null;
  watchlist: number;
  /** Shown on hover of the count: which companies are watched. */
  tickers: string[];
  activeRunId: number | null;
  error: string | null;
  formatTime: (iso: string) => string;
  /** Today's date in ET, e.g. THURSDAY, 3 DECEMBER 2026. */
  dateline: string;
}

function Link({
  href,
  children,
  className,
}: {
  href: string;
  children: string;
  className?: string;
}) {
  return (
    <a
      className={className}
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
  dateline,
}: StatusBarProps) {
  // "connecting" is the first second of a page load, not a drop: the bar says nothing yet.
  const down = connection === "reconnecting";
  const mode = replay !== null ? "replay" : down ? "reconnecting" : connection;
  const watchHref = activeRunId === null ? null : `/?replay=${String(activeRunId)}`;
  return (
    <header className="bar" data-mode={mode}>
      <div className="bar__top">
        <span className="bar__brand">Redline</span>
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
            <Link className="bar__watch" href={watchHref}>
              WATCH REPLAY IN PROGRESS →
            </Link>
          )}
        </span>
      </div>
      <div className="bar__dateline">
        <span className="bar__left">
          {replay !== null ? (
            <>
              THE 10-Ks ACCEPTED ON {replay.replay_date}, FROM {replay.start_time_et} ET, AT{" "}
              {String(replay.speed)}× · NOT LIVE DATA · <Link href="/">← LIVE FEED</Link>
            </>
          ) : (
            <>
              {dateline}
              {loaded && (
                <span className="bar__poll">
                  {" · "}LAST POLL {lastPollAt === null ? "—" : `${formatTime(lastPollAt)} ET`}
                </span>
              )}
            </>
          )}
        </span>
        {loaded && (
          <span className="bar__right">
            ITEM 1A, 10-K VS PRIOR 10-K ·{" "}
            <span className="bar__count" title={`WATCHING ${tickers.join(" · ")}`}>
              {String(watchlist)} COMPANIES WATCHED
            </span>
          </span>
        )}
      </div>
    </header>
  );
}
