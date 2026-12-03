// The watchlist (ADR-0008): one mono row per watched company, its latest 10-K in this view,
// its status and the counts of what changed. Hovering a row (wide screens) shows the preview
// pane beside the list; clicking a READY row opens the full redline. On a narrow screen a tap
// opens the preview under the row, and the redline link is in there. Still newswire: hairline
// rules, ~32 px rows, a one-line note above the table saying what the view is.
import { useEffect, useState } from "react";

import { etDate, statusText } from "../lib/format";
import { defaultEntry, type RosterEntry, rosterOf } from "../lib/roster";
import { navigate, withView } from "../lib/router";
import type { Company, FeedRow as Row, ReplayInfo } from "../lib/types";
import { usePreview } from "../lib/usePreview";
import { PreviewPane } from "./PreviewPane";

export interface WatchlistProps {
  rows: Row[];
  companies: Company[];
  /** Filing ids that arrived since the snapshot; each flashes once, then reports back. */
  flashIds: ReadonlySet<number>;
  onFlashEnd: (id: number) => void;
  replayRunId: number | null;
  replay: ReplayInfo | null;
  latestReplayRunId: number | null;
  loaded: boolean;
}

const WIDE = "(min-width: 1024px)";

function useWide(): boolean {
  const [wide, setWide] = useState(() => window.matchMedia(WIDE).matches);
  useEffect(() => {
    const mq = window.matchMedia(WIDE);
    const update = () => {
      setWide(mq.matches);
    };
    mq.addEventListener("change", update);
    return () => {
      mq.removeEventListener("change", update);
    };
  }, []);
  return wide;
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

export function Watchlist({
  rows,
  companies,
  flashIds,
  onFlashEnd,
  replayRunId,
  replay,
  latestReplayRunId,
  loaded,
}: WatchlistProps) {
  const wide = useWide();
  const roster = rosterOf(companies, rows);
  const [hovered, setHovered] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<string | null>(null);
  const inReplay = replayRunId !== null;
  const filed = roster.filter((e) => e.latest !== null).length;

  const byTicker = (t: string | null) => roster.find((e) => e.company.ticker === t) ?? null;
  const shown: RosterEntry | null = wide
    ? (byTicker(hovered) ?? defaultEntry(roster))
    : byTicker(expanded);
  const load = usePreview(shown?.latest?.status === "READY" ? shown.latest.id : null);

  const open = (entry: RosterEntry) => {
    const { latest } = entry;
    if (wide) {
      if (latest?.status === "READY") {
        navigate(withView(`/filings/${String(latest.id)}`, replayRunId));
      }
      return;
    }
    setExpanded(expanded === entry.company.ticker ? null : entry.company.ticker);
  };

  return (
    <div className="watch">
      <section className="feed" data-shot="feed" role="table" aria-label="Watched companies">
        {loaded && inReplay && replay !== null && (
          <p className="feed__note">
            REPLAY OF THE 10-Ks ACCEPTED ON {replay.replay_date}, AT {String(replay.speed)}× · NOT
            LIVE DATA · <Link href="/">← LIVE FEED</Link>
          </p>
        )}
        {loaded && !inReplay && filed === 0 && (
          <p className="feed__note">
            NO 10-K FROM THE {String(roster.length)} WATCHED COMPANIES YET · POLLING EDGAR EVERY 15
            MIN
            {latestReplayRunId !== null && (
              <>
                {" · "}
                <Link href={`/?replay=${String(latestReplayRunId)}`}>
                  WATCH THE 2026-02-25 REPLAY →
                </Link>
              </>
            )}
          </p>
        )}
        <div className="row row--head" role="row">
          <span className="row__ticker" role="columnheader">
            TICKER
          </span>
          <span className="row__company" role="columnheader">
            COMPANY
          </span>
          <span className="row__date" role="columnheader">
            LATEST 10-K
          </span>
          <span className="row__status" role="columnheader">
            STATUS
          </span>
          <span className="row__changes" role="columnheader">
            CHANGES VS PRIOR 10-K
          </span>
          <span className="row__open" role="columnheader" />
        </div>
        {!loaded ? (
          <p className="feed__empty">LOADING…</p>
        ) : (
          roster.map((entry) => {
            const { company, latest } = entry;
            const ready = latest?.status === "READY";
            const href =
              latest === null ? null : withView(`/filings/${String(latest.id)}`, replayRunId);
            const flash = latest !== null && flashIds.has(latest.id);
            const isExpanded = !wide && expanded === company.ticker;
            const isShown = wide && shown?.company.ticker === company.ticker;
            const changes =
              latest === null
                ? ""
                : latest.status === "FAILED"
                  ? (latest.status_reason ?? "FAILED")
                  : ready
                    ? (latest.changes ?? "—")
                    : "";
            return (
              <div key={company.ticker} className="entry">
                <div
                  className={[
                    "row",
                    flash ? "row--flash" : "",
                    ready || !wide ? "row--ready" : "",
                    isShown ? "row--shown" : "",
                    isExpanded ? "row--expanded" : "",
                  ]
                    .filter(Boolean)
                    .join(" ")}
                  data-status={latest?.status ?? "NONE"}
                  role="row"
                  tabIndex={0}
                  onMouseEnter={() => {
                    setHovered(company.ticker);
                  }}
                  onMouseLeave={() => {
                    setHovered(null);
                  }}
                  onFocus={() => {
                    setHovered(company.ticker);
                  }}
                  onClick={() => {
                    open(entry);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      open(entry);
                    }
                  }}
                  onAnimationEnd={() => {
                    if (flash) onFlashEnd(latest.id);
                  }}
                >
                  <span className="row__ticker" role="cell">
                    {ready && href !== null ? (
                      <a
                        href={href}
                        onClick={(e) => {
                          e.preventDefault();
                          e.stopPropagation();
                          navigate(href);
                        }}
                      >
                        {company.ticker}
                      </a>
                    ) : (
                      company.ticker
                    )}
                  </span>
                  <span className="row__company" role="cell">
                    {company.name}
                  </span>
                  <span className="row__date" role="cell">
                    {latest === null ? "—" : etDate(latest.accepted_at)}
                  </span>
                  <span className="row__status" role="cell">
                    {latest === null ? "NO 10-K YET" : statusText(latest.status)}
                  </span>
                  <span className="row__changes" role="cell">
                    {changes}
                  </span>
                  <span className="row__open" role="cell">
                    {ready && wide && "REDLINE →"}
                    {!wide && latest !== null && (isExpanded ? "CLOSE" : "PREVIEW")}
                  </span>
                </div>
                {isExpanded && (
                  <PreviewPane entry={entry} load={load} replayRunId={replayRunId} aside={false} />
                )}
              </div>
            );
          })
        )}
      </section>
      {wide && loaded && shown !== null && (
        <PreviewPane entry={shown} load={load} replayRunId={replayRunId} aside />
      )}
    </div>
  );
}
