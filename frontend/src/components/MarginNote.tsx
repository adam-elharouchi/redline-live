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
  return (
    <span className={`note note--${CLASS[severity]}`} data-severity={severity}>
      {text ?? severity}
    </span>
  );
}
