"""Split an Item 1A extraction into diff units (DESIGN.md §5.2). Pure functions.

Rules (§5.2):
- A bold *risk heading* (a full sentence, usually ending in a period) is merged with its
  first body paragraph; later body paragraphs are separate units.
- Each bullet (a block starting with •, ●, ▪ …) is its own unit.
- Table rows are flattened text (done in html_blocks) and are their own units.
- Bold *category headers* ("Risks Related to Our Business", GS's "Market") are not units:
  they become a label on every following paragraph and are never diffed.
- Page artifacts ("Table of Contents", bare page numbers, "… Form 10-K" footers) are dropped,
  and a body paragraph cut in two by a page break is re-joined.

Real filings checked: bullets are never <li> (they are <p>/<div> starting with "•"), and bold
is set with inline font-weight:700 or font-weight:bold.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from redline.parse.html_blocks import Block

BULLET_RE = re.compile(r"^[•●▪◦‣∙·]\s*")
PAGE_NUMBER_RE = re.compile(r"^(page\s+)?[-–—]?\s*\d{1,3}\s*[-–—]?$", re.I)
TOC_RE = re.compile(r"^(back\s+to\s+)?table\s+of\s+contents$", re.I)
FOOTER_RE = re.compile(r"\bform\s+10-?k\b", re.I)
SENTENCE_END = (".", "?", "!", ":", ";", '."', ".”", ")")
CATEGORY_MAX_CHARS = 120


@dataclass(frozen=True)
class Paragraph:
    text: str
    kind: str  # "heading" (risk heading + first body), "body", "bullet", "row"
    category: str | None  # label only, never diffed (§5.2)
    risk: str | None  # the risk heading this unit belongs to (two-level matching, §6.1)


def is_artifact(block: Block) -> bool:
    text = block.text
    return bool(
        TOC_RE.match(text)
        or PAGE_NUMBER_RE.match(text)
        or (len(text) < 80 and FOOTER_RE.search(text) and not text.endswith("."))
    )


CATEGORY_START_RE = re.compile(
    r"^(risks?\s+(related|relating|associated|regarding|concerning|specific|pertaining)\b"
    r"|risk\s+factors\b|summary\s+of\s+risk)",
    re.I,
)
CATEGORY_END_RE = re.compile(r"\b(risks|risk\s+factors|uncertainties)$", re.I)


def is_category(block: Block) -> bool:
    """A bold category header ("Risks Related to Our Business", "Legal and Regulatory Risks",
    GS's "Market"), as opposed to a risk heading.

    Not "any bold line without a period": MELI and TRMB write risk headings without a final
    period ("Our stock price is volatile"), and those must stay diffable (found 2026-12-01).
    """
    text = block.text
    if not block.bold or block.kind != "p" or BULLET_RE.match(text):
        return False
    if len(text) > CATEGORY_MAX_CHARS or text.endswith(SENTENCE_END):
        return False
    n_words = len(text.split())
    return bool(
        CATEGORY_START_RE.match(text)
        or (CATEGORY_END_RE.search(text) and n_words <= 8)
        or n_words <= 3
    )


def is_risk_heading(block: Block) -> bool:
    return block.bold and block.kind == "p" and not BULLET_RE.match(block.text)


def split_paragraphs(blocks: list[Block]) -> list[Paragraph]:
    """`blocks` is an Extraction's blocks; the first one (the Item 1A heading) is skipped."""
    out: list[Paragraph] = []
    category: str | None = None
    risk: str | None = None
    pending_heading: str | None = None

    def flush_heading() -> None:
        nonlocal pending_heading
        if pending_heading is not None:
            out.append(Paragraph(pending_heading, "heading", category, risk))
            pending_heading = None

    for block in blocks[1:]:
        text = block.text
        if is_artifact(block):
            continue
        if is_category(block):
            flush_heading()
            category, risk = text, None
            continue
        if is_risk_heading(block):
            flush_heading()
            risk = pending_heading = text
            continue
        if BULLET_RE.match(text):
            flush_heading()
            out.append(Paragraph(BULLET_RE.sub("", text), "bullet", category, risk))
            continue
        if block.kind == "row":
            flush_heading()
            out.append(Paragraph(text, "row", category, risk))
            continue
        # Body text.
        if pending_heading is not None:
            out.append(Paragraph(f"{pending_heading} {text}", "heading", category, risk))
            pending_heading = None
            continue
        prev = out[-1] if out else None
        if (
            prev is not None
            and prev.kind in ("body", "heading")
            and not prev.text.rstrip().endswith(SENTENCE_END)
        ):
            # A paragraph split by a page break: the first piece stops mid-sentence.
            # Not "next piece starts lowercase": UHS breaks before "1115 waiver…" and
            # "Texas. Most…" (found 2026-12-02 while labeling matches.json).
            out[-1] = Paragraph(f"{prev.text} {text}", prev.kind, prev.category, prev.risk)
            continue
        out.append(Paragraph(text, "body", category, risk))
    flush_heading()
    return out
