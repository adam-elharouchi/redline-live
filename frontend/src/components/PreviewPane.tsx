// What changed in one company's latest 10-K, in a few lines (ADR-0008): the filing header,
// the counts, then the strongest changes with the marks' own colors. Beside the roster on a
// wide screen, under the tapped row on a narrow one. The full redline is one click away.
import { etDate, statusText } from "../lib/format";
import type { RosterEntry } from "../lib/roster";
import { navigate, withView } from "../lib/router";
import type { PreviewLoad } from "../lib/usePreview";
import type { Severity } from "../lib/types";

export interface PreviewPaneProps {
  entry: RosterEntry;
  load: PreviewLoad;
  replayRunId: number | null;
  /** True for the pane beside the roster: it says how it is driven. */
  aside: boolean;
}

const NOTE_CLASS: Record<Severity, string> = {
  "NEW RISK": "insert",
  REMOVED: "delete",
  SOFTENED: "modified",
  STRENGTHENED: "modified",
  REWORDED: "modified",
};

export function PreviewPane({ entry, load, replayRunId, aside }: PreviewPaneProps) {
  const { company, latest } = entry;
  const href = latest === null ? null : withView(`/filings/${String(latest.id)}`, replayRunId);
  return (
    <aside className={`preview${aside ? " preview--aside" : ""}`} aria-live="polite">
      {aside && (
        <p className="preview__hint">HOVER A COMPANY FOR WHAT CHANGED · CLICK IT FOR THE REDLINE</p>
      )}
      <h2 className="preview__title">
        {company.ticker} · {company.name}
      </h2>
      {latest === null ? (
        <p className="preview__meta">
          NO 10-K IN THIS VIEW YET · WHEN ONE IS FILED, ITEM 1A IS DIFFED AGAINST LAST YEAR&apos;S
          AND LISTED HERE WITHIN 20 MINUTES
        </p>
      ) : (
        <>
          <p className="preview__meta">
            {latest.form} · FILED {etDate(latest.accepted_at)}
            {latest.status !== "READY" && ` · ${statusText(latest.status)}`}
            {latest.status === "FAILED" &&
              latest.status_reason !== null &&
              ` · ${latest.status_reason}`}
          </p>
          {latest.status === "READY" && <Body load={load} summary={latest.changes} />}
          {latest.status === "READY" && href !== null && (
            <a
              className="preview__open"
              href={href}
              onClick={(e) => {
                e.preventDefault();
                navigate(href);
              }}
            >
              OPEN THE FULL REDLINE →
            </a>
          )}
        </>
      )}
    </aside>
  );
}

function Body({ load, summary }: { load: PreviewLoad; summary: string | null }) {
  if (load.kind === "loading") return <p className="preview__meta">LOADING…</p>;
  if (load.kind === "error") return <p className="preview__meta">PREVIEW UNAVAILABLE</p>;
  const { prior, preview } = load.data;
  const items = preview?.items ?? [];
  return (
    <>
      <p className="preview__meta">
        {prior !== null && `vs ${prior.form} ${etDate(prior.accepted_at)} · `}
        {summary ?? "—"}
      </p>
      {items.length === 0 ? (
        <p className="preview__meta">NO CHANGE IN MEANING · WORDING ONLY</p>
      ) : (
        <ol className="preview__items">
          {items.map((it, i) => (
            <li key={i} className={`preview__item preview__item--${NOTE_CLASS[it.severity]}`}>
              <span className="preview__label">{it.severity}</span>
              <span className="preview__heading">{it.heading}</span>
              {it.text !== null && <span className="preview__text">{it.text}</span>}
            </li>
          ))}
        </ol>
      )}
      {preview !== null && preview.more > 0 && (
        <p className="preview__meta">+{String(preview.more)} MORE IN THE REDLINE</p>
      )}
    </>
  );
}
