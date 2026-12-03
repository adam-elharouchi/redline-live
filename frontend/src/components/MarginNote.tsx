// The reviewer's note in the right gutter (inline above the paragraph on mobile):
// `NEW RISK`, `REMOVED`, `SOFTENED: "could" → "may"`. Mono, --text-xs (CLAUDE.md).
import type { Severity } from "../lib/types";

export interface MarginNoteProps {
  severity: Severity;
  /** Full note text from the API, e.g. `SOFTENED: "will" → "can"`. Defaults to the severity. */
  text?: string;
}

const CLASS: Record<Severity, string> = {
  "NEW RISK": "insert",
  REMOVED: "delete",
  SOFTENED: "modified",
  STRENGTHENED: "modified",
  REWORDED: "modified",
};

export function MarginNote({ severity, text }: MarginNoteProps) {
  // `SOFTENED: "will" → "can"` is label + change on two lines: in a 200 px gutter the one-line
  // form breaks after the arrow, which reads as a different note.
  const full = text ?? severity;
  const colon = full.indexOf(": ");
  const label = colon === -1 ? full : full.slice(0, colon);
  const change = colon === -1 ? null : full.slice(colon + 2);
  return (
    <span className={`note note--${CLASS[severity]}`} data-severity={severity}>
      <span className="note__label">{label}</span>
      {change !== null && <span className="note__change">{change}</span>}
    </span>
  );
}
