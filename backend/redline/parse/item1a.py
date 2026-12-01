"""Find Item 1A (Risk Factors) in a 10-K (DESIGN.md §5.1, §5.5). Pure functions.

Approach (§5.1, text pattern):
- Work on blocks (one block = one line of the filing), so a cross-reference in the middle
  of a sentence ("see Item 1A, Risk Factors") can never look like a heading.
- Start candidates: a block that *begins* with "Item 1A" (any punctuation/spacing), whose
  own text or the next block says "Risk Factors". This also catches headings split across
  two blocks ("Item 1A." / "Risk Factors").
- The table of contents repeats the heading: a candidate followed by fewer than
  TOC_SKIP_CHARS characters before the next item heading is a TOC entry and is skipped.
- End: the next block that begins with "Item 1B", "Item 1C" or "Item 2" (in that order of
  appearance). Item 1C (Cybersecurity) now often sits between 1B and 2.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from redline.parse.html_blocks import Block, html_to_blocks

TOC_SKIP_CHARS = 2_000  # DESIGN.md §5.1
MIN_PARAGRAPHS = 10  # DESIGN.md §5.5 content check

_SEP = r"[\s.:\-–—|]*"
ITEM_1A_START = re.compile(rf"^item{_SEP}1a\b", re.I)
RISK_FACTORS = re.compile(r"risk\s+factors", re.I)
END_HEADING = re.compile(rf"^item{_SEP}(1b|1c|2)\b", re.I)
ANY_ITEM_HEADING = re.compile(rf"^item{_SEP}(\d{{1,2}}[a-c]?)\b", re.I)

PARSE_FAILED = "PARSE FAILED: ITEM 1A NOT FOUND"
PARSE_SUSPECT = "PARSE SUSPECT: EXTRACTION FAILED CHECK"


class Item1ANotFound(Exception):
    """No Item 1A heading with body text was found."""


@dataclass(frozen=True)
class Extraction:
    blocks: list[Block]  # the heading block first, through the last block before the end
    start_index: int  # index of the heading block in the full block list
    end_index: int  # index of the end heading (exclusive), or len(blocks) if none found
    end_heading: str | None  # e.g. "item 1b", or None if the section ran to the end

    @property
    def text(self) -> str:
        return "\n".join(b.text for b in self.blocks)


def _is_start(blocks: list[Block], i: int) -> bool:
    text = blocks[i].text
    if not ITEM_1A_START.match(text) or len(text) > 200:
        return False
    if RISK_FACTORS.search(text):
        return True
    nxt = blocks[i + 1].text if i + 1 < len(blocks) else ""
    return bool(RISK_FACTORS.match(nxt)) and len(nxt) < 60  # split heading


def _next_heading(blocks: list[Block], start: int, pattern: re.Pattern[str]) -> int:
    for j in range(start, len(blocks)):
        text = blocks[j].text
        if len(text) <= 200 and pattern.match(text):
            return j
    return len(blocks)


def find_item1a(blocks: list[Block]) -> Extraction:
    for i in range(len(blocks)):
        if not _is_start(blocks, i):
            continue
        nxt_item = _next_heading(blocks, i + 1, ANY_ITEM_HEADING)
        body_chars = sum(len(b.text) for b in blocks[i + 1 : nxt_item])
        if body_chars < TOC_SKIP_CHARS:
            continue  # table-of-contents entry
        end = _next_heading(blocks, i + 1, END_HEADING)
        heading = None
        if end < len(blocks):
            m = END_HEADING.match(blocks[end].text)
            heading = f"item {m.group(1).lower()}" if m else None
        return Extraction(blocks[i:end], i, end, heading)
    raise Item1ANotFound(PARSE_FAILED)


def extract_item1a(html: str | bytes) -> Extraction:
    return find_item1a(html_to_blocks(html))


def content_check(extraction: Extraction, paragraph_count: int) -> str | None:
    """§5.5: return PARSE_SUSPECT if the extraction looks wrong, else None.

    Suspect when it holds fewer than MIN_PARAGRAPHS paragraphs (e.g. only a TOC entry)
    or another item's heading appears inside it (overshoot past the real end).
    """
    if paragraph_count < MIN_PARAGRAPHS:
        return PARSE_SUSPECT
    for block in extraction.blocks[1:]:
        m = ANY_ITEM_HEADING.match(block.text)
        if m and len(block.text) <= 200 and m.group(1).lower() != "1a":
            return PARSE_SUSPECT
    return None
