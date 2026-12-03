"""Word-level marks for a matched paragraph (DESIGN.md §6.6). Pure functions.

`difflib.SequenceMatcher` over display tokens: the text after `normalize_typography`
(curly quotes, dashes and whitespace runs → ASCII), split on spaces. Typography-only
changes therefore produce zero marks (U7). Case and punctuation are kept: "may" → "May" or
a dropped comma is a real edit and shows as one.

One-to-many (§6.3/§6.6): the old paragraph is diffed against the new paragraphs **joined in
order**, so a split shows as one redline with no false deletions at the seam.

The severity rules (§7) look only at `inserted` and `deleted`, the comparison words of the
marked spans, never at the whole paragraph.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher

from redline.diff.text import tokens, words


@dataclass(frozen=True)
class Span:
    op: str  # "equal" | "delete" (strikethrough) | "insert" (double underline)
    text: str


@dataclass(frozen=True)
class WordDiff:
    spans: tuple[Span, ...]
    deleted: tuple[str, ...]  # comparison words inside "delete" spans, in order
    inserted: tuple[str, ...]  # comparison words inside "insert" spans, in order

    @property
    def changed(self) -> bool:
        return any(s.op != "equal" for s in self.spans)

    @property
    def mark_count(self) -> int:
        return sum(1 for s in self.spans if s.op != "equal")

    def to_json(self) -> list[dict[str, str]]:
        return [{"op": s.op, "text": s.text} for s in self.spans]


def word_marks(old_text: str, new_texts: Sequence[str] | str) -> WordDiff:
    """Marks for one old paragraph against its matched new paragraph(s), joined in order."""
    if isinstance(new_texts, str):
        new_texts = [new_texts]
    a = tokens(old_text)
    b = [t for text in new_texts for t in tokens(text)]
    sm = SequenceMatcher(None, a, b, autojunk=False)
    spans: list[Span] = []
    deleted: list[str] = []
    inserted: list[str] = []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            spans.append(Span("equal", " ".join(a[i1:i2])))
            continue
        if op in ("delete", "replace"):
            text = " ".join(a[i1:i2])
            spans.append(Span("delete", text))
            deleted += words(text)
        if op in ("insert", "replace"):
            text = " ".join(b[j1:j2])
            spans.append(Span("insert", text))
            inserted += words(text)
    return WordDiff(tuple(spans), tuple(deleted), tuple(inserted))
