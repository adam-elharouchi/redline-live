// The watchlist as a printed wire page (ADR-0008): the newest filing leads at the top with
// its counts as marks and a one-line lede; the other filings in this view follow as rows
// with their ledes; the companies with nothing filed yet sit in a compact WATCHING block
// with the month their next 10-K is roughly due. Hovering a filing (wide screens) fills the
// preview pane beside the list; clicking a READY one opens the redline. On a narrow screen
// a tap opens the preview under the row, and the redline link is in there.
import { useEffect, useState } from "react";

import { dueMonth, etDate, etTime, statusText } from "../lib/format";
import { defaultEntry, type RosterEntry, rosterOf } from "../lib/roster";
import { navigate, withView } from "../lib/router";
import type { Company, FeedRow as Row } from "../lib/types";
import { type PreviewLoad, usePreviews } from "../lib/usePreview";
import { Marks } from "./Marks";
import { PreviewPane } from "./PreviewPane";

export interface WatchlistProps {
  rows: Row[];
  companies: Company[];
  /** Filing ids that arrived since the snapshot; each flashes once, then reports back. */
  flashIds: ReadonlySet<number>;
  onFlashEnd: (id: number) => void;
  replayRunId: number | null;
  latestReplayRunId: number | null;
  loaded: boolean;
}

const WIDE = "(min-width: 1024px)";
const LOADING: PreviewLoad = { kind: "loading" };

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

function TickerLink({ entry, replayRunId }: { entry: RosterEntry; replayRunId: number | null }) {
  const { latest, company } = entry;
  if (latest?.status !== "READY") return <>{company.ticker}</>;
  const href = withView(`/filings/${String(latest.id)}`, replayRunId);
  return (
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
  );
}

function StatusMarks({ entry }: { entry: RosterEntry }) {
  const { latest } = entry;
  if (latest === null) return null;
  if (latest.status === "READY") return <Marks counts={latest.counts} summary={latest.changes} />;
  return <span className="marks marks--none">{statusText(latest.status)}</span>;
}

export function Watchlist({
  rows,
  companies,
  flashIds,
  onFlashEnd,
  replayRunId,
  latestReplayRunId,
  loaded,
}: WatchlistProps) {
  const wide = useWide();
  const roster = rosterOf(companies, rows);
  const filed = roster.filter((e) => e.latest !== null);
  const waiting = roster.filter((e) => e.latest === null);
  const [lead, ...rest] = filed;
  const previews = usePreviews(
    filed.flatMap((e) => (e.latest?.status === "READY" ? [e.latest.id] : [])),
  );
  const loadOf = (e: RosterEntry | null): PreviewLoad =>
    e?.latest?.status === "READY" ? (previews.get(e.latest.id) ?? LOADING) : LOADING;

  const [hovered, setHovered] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<string | null>(null);
  const byTicker = (t: string | null) => roster.find((e) => e.company.ticker === t) ?? null;
  const shown: RosterEntry | null = wide
    ? (byTicker(hovered) ?? defaultEntry(filed))
    : byTicker(expanded);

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

  const ledeOf = (entry: RosterEntry): string | null => {
    const { latest } = entry;
    if (latest === null) return null;
    if (latest.status !== "READY") {
      return latest.status === "FAILED"
        ? (latest.status_reason ?? "FAILED")
        : `${statusText(latest.status)} · RECEIVED ${etTime(latest.accepted_at)} ET`;
    }
    const load = loadOf(entry);
    if (load.kind !== "ok") return load.kind === "loading" ? "LOADING…" : null;
    return load.data.preview?.lede ?? latest.changes;
  };

  // Shared behaviour: hover drives the pane, click opens (wide) or expands (narrow).
  const handlers = (entry: RosterEntry) => ({
    tabIndex: 0,
    onMouseEnter: () => {
      setHovered(entry.company.ticker);
    },
    onMouseLeave: () => {
      setHovered(null);
    },
    onFocus: () => {
      setHovered(entry.company.ticker);
    },
    onClick: () => {
      open(entry);
    },
    onKeyDown: (e: React.KeyboardEvent) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        open(entry);
      }
    },
    onAnimationEnd: () => {
      if (entry.latest !== null && flashIds.has(entry.latest.id)) onFlashEnd(entry.latest.id);
    },
  });
  const stateClasses = (entry: RosterEntry) => {
    const { latest } = entry;
    const ready = latest?.status === "READY";
    return [
      latest !== null && flashIds.has(latest.id) ? "is-flash" : "",
      ready || !wide ? "is-ready" : "",
      wide && shown?.company.ticker === entry.company.ticker ? "is-shown" : "",
      !wide && expanded === entry.company.ticker ? "is-expanded" : "",
    ]
      .filter(Boolean)
      .join(" ");
  };
  const inlinePreview = (entry: RosterEntry) =>
    !wide &&
    expanded === entry.company.ticker && (
      <PreviewPane entry={entry} load={loadOf(entry)} replayRunId={replayRunId} aside={false} />
    );
  const cue = (entry: RosterEntry) =>
    wide ? (
      entry.latest?.status === "READY" && <span className="row__open">REDLINE →</span>
    ) : (
      <span className="row__open">{expanded === entry.company.ticker ? "CLOSE" : "PREVIEW"}</span>
    );

  return (
    <div className="watch">
      <section className="feed" data-shot="feed" aria-label="Watched companies">
        {!loaded ? (
          <p className="feed__empty">LOADING…</p>
        ) : lead === undefined ? (
          <p className="feed__empty">
            NO 10-K FROM THE {String(roster.length)} WATCHED COMPANIES YET · POLLING EDGAR EVERY 15
            MIN
            {replayRunId === null && latestReplayRunId !== null && (
              <>
                {" · "}
                <a
                  href={`/?replay=${String(latestReplayRunId)}`}
                  onClick={(e) => {
                    e.preventDefault();
                    navigate(`/?replay=${String(latestReplayRunId)}`);
                  }}
                >
                  WATCH THE 2026-02-25 REPLAY →
                </a>
              </>
            )}
          </p>
        ) : (
          <>
            <article
              className={`lead ${stateClasses(lead)}`}
              data-status={lead.latest?.status}
              {...handlers(lead)}
            >
              <p className="lead__kicker">
                LATEST · FILED {etDate(lead.latest?.accepted_at ?? "")}{" "}
                {etTime(lead.latest?.accepted_at ?? "")} ET
              </p>
              <div className="lead__head">
                <h2 className="lead__name">{lead.company.name}</h2>
                <span className="lead__ticker">
                  <TickerLink entry={lead} replayRunId={replayRunId} />
                </span>
                <span className="lead__marks">
                  <StatusMarks entry={lead} />
                </span>
                {cue(lead)}
              </div>
              <p className="lead__lede">{ledeOf(lead)}</p>
            </article>
            {inlinePreview(lead)}
            {rest.map((entry) => (
              <div key={entry.company.ticker} className="entry">
                <article
                  className={`row ${stateClasses(entry)}`}
                  data-status={entry.latest?.status}
                  {...handlers(entry)}
                >
                  <span className="row__ticker">
                    <TickerLink entry={entry} replayRunId={replayRunId} />
                  </span>
                  <span className="row__body">
                    <span className="row__name">{entry.company.name}</span>
                    <span className="row__lede">{ledeOf(entry)}</span>
                  </span>
                  <span className="row__marks">
                    <StatusMarks entry={entry} />
                  </span>
                  {cue(entry)}
                </article>
                {inlinePreview(entry)}
              </div>
            ))}
          </>
        )}
        {loaded && waiting.length > 0 && (
          <section className="waiting" aria-label="Companies with no 10-K in this view">
            <h3 className="waiting__head">
              WATCHING · {String(waiting.length)} WITH NO 10-K IN THIS VIEW
            </h3>
            <ul className="waiting__grid">
              {waiting.map(({ company }) => (
                <li key={company.ticker} className="waiting__item">
                  <span className="waiting__ticker">{company.ticker}</span>
                  <span className="waiting__due">
                    {company.last_10k_at === null
                      ? "NO 10-K ON FILE"
                      : `DUE ~${dueMonth(company.last_10k_at)}`}
                  </span>
                  <span className="waiting__name">{company.name}</span>
                </li>
              ))}
            </ul>
          </section>
        )}
      </section>
      {wide && loaded && shown !== null && (
        <PreviewPane entry={shown} load={loadOf(shown)} replayRunId={replayRunId} aside />
      )}
    </div>
  );
}
