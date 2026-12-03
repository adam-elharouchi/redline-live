// The counts of a filing set as the redline's own marks (ADR-0008): ADDED double-underlined
// in the insert blue, REMOVED struck in the delete red, STRENGTHENED / SOFTENED with the
// ochre bar. REWORDED is left to the redline's strip. Falls back to the summary text
// (`NO MATERIAL CHANGES`) when no mark applies.
import type { Counts } from "../lib/types";

export function Marks({ counts, summary }: { counts: Counts | null; summary: string | null }) {
  if (counts === null) return null;
  const parts: { cls: string; text: string }[] = [];
  if (counts.added > 0) parts.push({ cls: "mark--insert", text: `${String(counts.added)} ADDED` });
  if (counts.removed > 0) {
    parts.push({ cls: "mark--delete", text: `${String(counts.removed)} REMOVED` });
  }
  if (counts.strengthened > 0) {
    parts.push({ cls: "mark--modified", text: `${String(counts.strengthened)} STRENGTHENED` });
  }
  if (counts.softened > 0) {
    parts.push({ cls: "mark--modified", text: `${String(counts.softened)} SOFTENED` });
  }
  if (parts.length === 0) return <span className="marks marks--none">{summary ?? "—"}</span>;
  return (
    <span className="marks">
      {parts.map((p) => (
        <span key={p.text} className={`mark ${p.cls}`}>
          {p.text}
        </span>
      ))}
    </span>
  );
}
