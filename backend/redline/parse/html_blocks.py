"""Filing HTML → ordered text blocks with formatting flags (DESIGN.md §5.1–§5.2).

Pure: bytes/str in, list of Block out. No network, no DB.

A *block* is a leaf block element (p, div, li, h1–h6) or a whole table row, so one
block is one "line" of the filing. Table rows are flattened: their cells are joined with
spaces (§5.2 "tables flattened"). Inline-XBRL hidden headers and display:none content are
dropped.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import lxml.html
from lxml import etree

BLOCK_TAGS = frozenset({"p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "td", "th"})
DROP_TAGS = ("script", "style", "head", "title")
BOLD_RE = re.compile(r"font-weight\s*:\s*(bold|bolder|[6-9]00)", re.I)
ITALIC_RE = re.compile(r"font-style\s*:\s*italic", re.I)
HIDDEN_RE = re.compile(r"display\s*:\s*none", re.I)
WS_RE = re.compile(r"[ \t\r\n\f\v        　]+")
ZERO_WIDTH_RE = re.compile(r"[​‌‍﻿]")


@dataclass(frozen=True)
class Block:
    text: str
    bold: bool  # ≥ 90% of the block's characters are bold
    italic: bool
    kind: str  # "p" | "li" | "row" (a flattened table row)


def clean_text(text: str) -> str:
    """Collapse all whitespace (incl. non-breaking spaces) to single spaces."""
    return WS_RE.sub(" ", ZERO_WIDTH_RE.sub("", text)).strip()


def _style(el: etree._Element) -> str:
    style = el.get("style")
    return style if isinstance(style, str) else ""


def _tag(el: etree._Element) -> str:
    tag = el.tag
    return tag.lower() if isinstance(tag, str) else ""


def _has_block_descendant(el: etree._Element) -> bool:
    return any(_tag(d) in BLOCK_TAGS for d in el.iterdescendants())


def _formatting(block: etree._Element) -> tuple[bool, bool]:
    """(bold, italic): whether ≥ 90% of the visible characters carry that style.

    Styles are inherited, so each text run checks its ancestors up to the block.
    """
    total = bold = italic = 0

    def flags(el: etree._Element) -> tuple[bool, bool]:
        b = i = False
        node: etree._Element | None = el
        while node is not None:
            tag, style = _tag(node), _style(node)
            b = b or tag in ("b", "strong") or bool(BOLD_RE.search(style))
            i = i or tag in ("i", "em") or bool(ITALIC_RE.search(style))
            if node is block:
                break
            node = node.getparent()
        return b, i

    for el in block.iter():
        if not isinstance(el.tag, str):
            continue
        runs = [(el.text, el)]
        if el is not block:
            runs.append((el.tail, el.getparent()))
        for text, owner in runs:
            n = len(clean_text(text or ""))
            if n and owner is not None:
                b, i = flags(owner)
                total += n
                bold += n if b else 0
                italic += n if i else 0
    if not total:
        return False, False
    return bold / total >= 0.9, italic / total >= 0.9


XML_DECLARATION_RE = re.compile(r"^\s*<\?xml[^>]*\?>", re.I)


def html_to_blocks(html: str | bytes) -> list[Block]:
    if isinstance(html, str):
        # Inline-XBRL 10-Ks start with <?xml … encoding="…"?>. lxml refuses a str that
        # declares an encoding; the worker reads documents back from Postgres as str.
        # (Found 2026-12-02: the eval passed only because it reads fixture files as bytes.)
        html = XML_DECLARATION_RE.sub("", html, count=1)
    root = lxml.html.fromstring(html)
    for el in list(root.iter()):
        tag = _tag(el)
        if (
            tag in DROP_TAGS
            or tag.endswith("header")
            and ":" in tag
            or HIDDEN_RE.search(_style(el))
        ):
            el.drop_tree()

    blocks: list[Block] = []
    in_row: set[etree._Element] = set()
    for el in root.iter():
        tag = _tag(el)
        if tag not in BLOCK_TAGS or el in in_row:
            continue
        if tag == "tr":
            # A whole table row is one block; skip everything inside it afterwards.
            cells = [clean_text(c.text_content()) for c in el if _tag(c) in ("td", "th")]
            in_row.update(el.iterdescendants())
            text = clean_text(" ".join(c for c in cells if c))
            if text:
                bold, italic = _formatting(el)
                blocks.append(Block(text, bold, italic, "row"))
            continue
        if tag in ("td", "th") or _has_block_descendant(el):
            continue
        text = clean_text(el.text_content())
        if text:
            bold, italic = _formatting(el)
            blocks.append(Block(text, bold, italic, "li" if tag == "li" else "p"))
    return blocks
