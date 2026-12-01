"""10-Q Item 1A: "no material changes" detection (DESIGN.md §5.3). Pure functions.

Kept by Adam on 2026-12-01 even though ADR-0007 makes the feed 10-K-only; nothing calls
this from the pipeline until 10-Qs are restored to the feed.

- Extraction: in a 10-Q, Item 1A sits in Part II and is often one sentence, so the 10-K
  "skip anything shorter than 2,000 chars as a TOC entry" rule would discard it. Instead we
  take the LAST "Item 1A" heading in the document (Part II comes after the TOC and Part I)
  and read until the next item heading.
- Classification (phrase list, no LLM): a known "no material changes" wording →
  NO MATERIAL CHANGES. No match, or a match qualified by "except"/"other than" →
  RISK FACTORS UPDATED.
"""

from __future__ import annotations

import re

from redline.parse.html_blocks import Block, html_to_blocks
from redline.parse.item1a import ANY_ITEM_HEADING, ITEM_1A_START, Item1ANotFound

NO_MATERIAL_CHANGES = "NO MATERIAL CHANGES"
RISK_FACTORS_UPDATED = "RISK FACTORS UPDATED"

# Normalized (lowercase, straight quotes, single spaces). Extend as new wordings appear.
NO_CHANGE_PHRASES = (
    "no material changes",
    "no material change",
    "not been any material changes",
    "not been any material change",
    "have not materially changed",
    "has not materially changed",
    "have not changed materially",
    "has not changed materially",
    "no material modifications",
    "no significant changes to the risk factors",
)
EXCEPTION_RE = re.compile(r"\b(except|other than|with the exception|apart from|other then)\b")


def normalize(text: str) -> str:
    text = text.lower().replace("’", "'").replace("‘", "'")
    text = text.replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", text).strip()


def find_tenq_item1a(blocks: list[Block]) -> str:
    """Text of the last Item 1A section (the heading line excluded)."""
    starts = [i for i, b in enumerate(blocks) if len(b.text) <= 200 and ITEM_1A_START.match(b.text)]
    if not starts:
        raise Item1ANotFound("PARSE FAILED: ITEM 1A NOT FOUND")
    start = starts[-1]
    body: list[str] = []
    for block in blocks[start + 1 :]:
        if len(block.text) <= 200 and ANY_ITEM_HEADING.match(block.text):
            break
        body.append(block.text)
    # A split heading ("Item 1A." / "Risk Factors") leaves "Risk Factors" as the first line.
    if body and normalize(body[0]).rstrip(".") == "risk factors":
        body = body[1:]
    return "\n".join(body)


def classify(item1a_text: str) -> str:
    text = normalize(item1a_text)
    for phrase in NO_CHANGE_PHRASES:
        pos = text.find(phrase)
        if pos != -1:
            # The qualifier can come before or after the phrase in the same sentence
            # ("With the exception of …, there have been no material changes"), so check
            # the whole sentence, plus the start of the next one.
            start = text.rfind(". ", 0, pos)
            start = 0 if start == -1 else start + 2
            end = text.find(". ", pos)
            end = len(text) if end == -1 else min(len(text), end + 200)
            window = text[start:end]
            return RISK_FACTORS_UPDATED if EXCEPTION_RE.search(window) else NO_MATERIAL_CHANGES
    return RISK_FACTORS_UPDATED


def classify_tenq(html: str | bytes) -> str:
    return classify(find_tenq_item1a(html_to_blocks(html)))
