// One wire row: TIME (ET) · TICKER · FORM · STATUS · CHANGES. READY rows link to the redline.
// On mobile the CHANGES cell drops to a second line (CSS). A row that just arrived carries
// `flash` for one 600 ms background flash; a status change updates the text in place.
import { etTime, statusText } from "../lib/format";
import { navigate, withView } from "../lib/router";
import type { FeedRow as Row } from "../lib/types";

export interface FeedRowProps {
  row: Row;
  flash: boolean;
  onFlashEnd: (id: number) => void;
  replayRunId: number | null;
}

export function FeedRow({ row, flash, onFlashEnd, replayRunId }: FeedRowProps) {
  const href = withView(`/filings/${String(row.id)}`, replayRunId);
  const ready = row.status === "READY";
  const changes =
    row.status === "FAILED" ? (row.status_reason ?? "FAILED") : ready ? (row.changes ?? "—") : "";

  const open = (e: React.MouseEvent) => {
    if (!ready) return;
    e.preventDefault();
    navigate(href);
  };

  return (
    <div
      className={`row${flash ? " row--flash" : ""}${ready ? " row--ready" : ""}`}
      data-status={row.status}
      role="row"
      onClick={open}
      onAnimationEnd={() => {
        if (flash) onFlashEnd(row.id);
      }}
    >
      <span className="row__time" role="cell">
        {etTime(row.accepted_at)}
      </span>
      <span className="row__ticker" role="cell">
        {ready ? (
          <a href={href} onClick={open} title={row.company}>
            {row.ticker}
          </a>
        ) : (
          <span title={row.company}>{row.ticker}</span>
        )}
      </span>
      <span className="row__form" role="cell">
        {row.form}
      </span>
      <span className="row__status" role="cell">
        {statusText(row.status)}
      </span>
      <span className="row__changes" role="cell">
        {changes !== "" && <span>{changes}</span>}
        {ready && (
          <a className="row__open" href={href} onClick={open} aria-label="Open the redline">
            REDLINE →
          </a>
        )}
      </span>
    </div>
  );
}
