// One filing paragraph with its word marks: deletions struck through, insertions double
// underlined (tokens.css diff colors), a left bar on modified paragraphs, and the margin
// note in the gutter. Inside a NEW RISK / REMOVED block every paragraph is wholly inserted or
// deleted, and the block's note sits on its heading paragraph.
import type { BlockTag, RedlineParagraph, Severity } from "../lib/types";
import { MarginNote } from "./MarginNote";

export interface ParagraphProps {
  paragraph: RedlineParagraph;
  /** The block's tag, when the whole block is new or gone. */
  blockTag: BlockTag;
  /** True for the first paragraph of a tagged block: it carries the block note. */
  first: boolean;
}

export function severityOf(p: RedlineParagraph, blockTag: BlockTag): Severity | null {
  if (blockTag !== null) return blockTag;
  return p.tag;
}

export function Paragraph({ paragraph, blockTag, first }: ParagraphProps) {
  const changed = paragraph.spans.some((s) => s.op !== "equal");
  const severity = severityOf(paragraph, blockTag);
  // A REWORDED paragraph gets the bar, not a note: the note is for a change in meaning.
  const noted =
    severity !== null && severity !== "REWORDED" && (blockTag === null || first) ? severity : null;
  const Tag = paragraph.kind === "heading" ? "h3" : "p";
  const classes = ["para", `para--${paragraph.kind}`];
  if (changed) classes.push("para--changed");
  if (blockTag === "REMOVED") classes.push("para--removed");
  if (blockTag === "NEW RISK") classes.push("para--added");

  return (
    <div className={classes.join(" ")} data-severity={severity ?? undefined}>
      <Tag className="para__text">
        {paragraph.spans.map((s, i) =>
          s.op === "equal" ? (
            <span key={i}>{s.text} </span>
          ) : s.op === "delete" ? (
            <del key={i}>{s.text} </del>
          ) : (
            <ins key={i}>{s.text} </ins>
          ),
        )}
      </Tag>
      <aside className="para__gutter">
        {noted !== null && (
          <MarginNote
            severity={noted}
            {...(paragraph.note !== null && blockTag === null ? { text: paragraph.note } : {})}
          />
        )}
      </aside>
    </div>
  );
}
