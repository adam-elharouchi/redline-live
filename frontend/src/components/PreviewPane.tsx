// The marked galley (ADR-0008): what changed in one company's latest 10-K, shown as the
// sentences themselves with the redline's marks and the reviewer's note under each, a
// miniature of the redline page. Beside the list on a wide screen, under the tapped row
// on a narrow one. The full redline is one click away.
import { etDate, statusText } from "../lib/format";
import type { RosterEntry } from "../lib/roster";
import { navigate, withView } from "../lib/router";
import type { PreviewItem, Severity } from "../lib/types";
import type { PreviewLoad } from "../lib/usePreview";

export interface PreviewPaneProps {
  entry: RosterEntry;
  load: PreviewLoad;
  replayRunId: number | null;
  /** True for the pane beside the list: it says how it is driven. */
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
  const prior = load.kind === "ok" ? load.data.prior : null;
  return (
    <aside className={`preview${aside ? " preview--aside" : ""}`} aria-live="polite">
      {aside && (
        <p className="preview__hint">HOVER A COMPANY FOR WHAT CHANGED · CLICK IT FOR THE REDLINE</p>
      )}
      <h2 className="preview__title">{company.name}</h2>
      {latest === null ? (
        <p className="preview__meta">
          {company.ticker} · NO 10-K IN THIS VIEW YET · WHEN ONE IS FILED, ITEM 1A IS DIFFED AGAINST
          LAST YEAR&apos;S AND LISTED HERE WITHIN 20 MINUTES
        </p>
      ) : (
        <>
          <p className="preview__meta">
            {company.ticker} · {latest.form} · FILED {etDate(latest.accepted_at)}
            {prior !== null && ` · vs ${prior.form} ${etDate(prior.accepted_at)}`}
            {latest.status !== "READY" && ` · ${statusText(latest.status)}`}
            {latest.status === "FAILED" &&
              latest.status_reason !== null &&
              ` · ${latest.status_reason}`}
          </p>
          {latest.status === "READY" && <Galley load={load} summary={latest.changes} />}
          {latest.status === "READY" && href !== null && (
            <a
              className="preview__open"
              href={href}
              onClick={(e) => {
                e.preventDefault();
                navigate(href);
              }}
            >
              READ THE FULL REDLINE →
            </a>
          )}
        </>
      )}
    </aside>
  );
}

function Galley({ load, summary }: { load: PreviewLoad; summary: string | null }) {
  if (load.kind === "loading") return <p className="preview__meta">LOADING…</p>;
  if (load.kind === "error") return <p className="preview__meta">PREVIEW UNAVAILABLE</p>;
  const { preview } = load.data;
  const items = preview?.items ?? [];
  if (items.length === 0) {
    return <p className="preview__meta">{summary ?? "NO CHANGE IN MEANING"} · WORDING ONLY</p>;
  }
  return (
    <>
      <ol className="galley">
        {items.map((it, i) => (
          <Excerpt key={i} item={it} />
        ))}
      </ol>
      {preview !== null && preview.more > 0 && (
        <p className="preview__meta">+{String(preview.more)} MORE IN THE REDLINE</p>
      )}
    </>
  );
}

function Excerpt({ item }: { item: PreviewItem }) {
  const cls = NOTE_CLASS[item.severity];
  const whole = item.severity === "NEW RISK" || item.severity === "REMOVED";
  return (
    <li className={`galley__item galley__item--${cls}`}>
      {whole && <span className="galley__heading">{item.heading}</span>}
      {item.spans.length > 0 && (
        <p className={`galley__text${whole ? ` galley__text--${cls}` : ""}`}>
          {item.spans.map((s, i) =>
            // a wholly new or gone block carries its mark on the heading; its text is plain
            s.op === "equal" || whole ? (
              <span key={i}>{s.text} </span>
            ) : s.op === "delete" ? (
              <del key={i}>{s.text} </del>
            ) : (
              <ins key={i}>{s.text} </ins>
            ),
          )}
        </p>
      )}
      <span className={`note note--${cls} galley__note`}>
        <span className="note__label">{item.severity}</span>
        {!whole && item.text !== null && <span className="note__change">{item.text}</span>}
      </span>
    </li>
  );
}
