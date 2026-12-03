"""The whole diff for one filing pair: match → marks → tags → counts (DESIGN.md §6–§7).

Pure: two filings' HTML in, a `Redline` out. The worker stores `Redline.to_json()` in
`diffs.result` and the counts in the `diffs` columns (§3.1); the API serves the JSON as is.

Reading order: this year's blocks in filing order. A block that last year had and this year
hasn't (REMOVED) is placed right after the new block matched to the old block before it, so
the reader meets it where it used to be.

Inside a matched block the unit is one old paragraph with the new paragraph(s) it matched
(one-to-many, §6.3), diffed against them joined in order (§6.6). A new paragraph that
several old paragraphs matched (a merge) is rendered once, under the old paragraph that
scored highest; an old paragraph left with no new paragraph renders as deleted.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from redline.diff.marks import Span, word_marks
from redline.diff.match import DEFAULT_THRESHOLD, MatchResult, RiskBlock, Unit, match
from redline.diff.severity import (
    NEW_RISK,
    REMOVED,
    REWORDED,
    RULES_VERSION,
    SOFTENED,
    STRENGTHENED,
    feed_summary,
    tag_paragraph,
)
from redline.parse.item1a import extract_item1a
from redline.parse.paragraphs import Paragraph, split_paragraphs


@dataclass
class RedlineParagraph:
    kind: str
    tag: str | None  # None (unchanged) | REWORDED | SOFTENED | STRENGTHENED
    note: str | None
    spans: list[Span]
    old_index: int | None  # P number − 1; None for a paragraph new this year
    new_indexes: list[int]  # C numbers − 1; empty for a paragraph gone this year

    @property
    def text(self) -> str:
        return " ".join(s.text for s in self.spans)

    def to_json(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "tag": self.tag,
            "note": self.note,
            "spans": [{"op": s.op, "text": s.text} for s in self.spans],
            "old": self.old_index,
            "new": self.new_indexes,
        }


@dataclass
class RedlineBlock:
    heading: str | None
    tag: str | None  # None | NEW RISK | REMOVED
    moved: bool
    paragraphs: list[RedlineParagraph]
    old_index: int | None
    new_index: int | None

    def to_json(self) -> dict[str, Any]:
        return {
            "heading": self.heading,
            "tag": self.tag,
            "moved": self.moved,
            "old": self.old_index,
            "new": self.new_index,
            "paragraphs": [p.to_json() for p in self.paragraphs],
        }


@dataclass
class Redline:
    blocks: list[RedlineBlock]
    counts: dict[str, int]
    threshold: float
    summary: str = field(init=False)

    def __post_init__(self) -> None:
        self.summary = feed_summary(self.counts)

    def paragraphs(self) -> list[RedlineParagraph]:
        return [p for b in self.blocks for p in b.paragraphs]

    def find(self, snippet: str) -> RedlineParagraph | None:
        """First paragraph unit whose text contains `snippet` (tests, hand checks)."""
        return next((p for p in self.paragraphs() if snippet in p.text), None)

    def find_block(self, heading_start: str) -> RedlineBlock | None:
        return next(
            (b for b in self.blocks if b.heading and b.heading.startswith(heading_start)), None
        )

    def to_json(self) -> dict[str, Any]:
        return {
            "rules_version": RULES_VERSION,
            "threshold": self.threshold,
            "counts": self.counts,
            "summary": self.summary,
            "blocks": [b.to_json() for b in self.blocks],
        }


def _deleted(u: Unit, tag: str | None) -> RedlineParagraph:
    return RedlineParagraph(u.kind, tag, None, [Span("delete", u.text)], u.index, [])


def _inserted(u: Unit, tag: str | None) -> RedlineParagraph:
    return RedlineParagraph(u.kind, tag, None, [Span("insert", u.text)], None, [u.index])


class _Renderer:
    def __init__(self, result: MatchResult) -> None:
        self.r = result
        self.new_units = {u.index: u for b in result.new_blocks for u in b.units}
        self.old_units = {u.index: u for b in result.old_blocks for u in b.units}
        # A new paragraph matched by several old ones belongs to the best-scoring one.
        self.owner: dict[int, int] = {}
        best: dict[int, float] = {}
        for p in sorted(result.paragraph_pairs, key=lambda p: (p.new, -p.score, p.old)):
            if p.new not in self.owner or p.score > best[p.new]:
                self.owner[p.new], best[p.new] = p.old, p.score
        self.targets: dict[int, list[int]] = {}
        for new_i, old_i in self.owner.items():
            self.targets.setdefault(old_i, []).append(new_i)
        for lst in self.targets.values():
            lst.sort()
        self.olds_of_new: dict[int, list[int]] = {}
        for bp in result.block_pairs:
            self.olds_of_new.setdefault(bp.new, []).append(bp.old)
        self.moved_pairs = {(p.old, p.new) for p in result.moved}
        self.emitted_old: set[int] = set()  # old paragraph indexes already rendered
        self.emitted_old_blocks: set[int] = set()
        self.blocks: list[RedlineBlock] = []
        self.counts = {"added": 0, "removed": 0, "softened": 0, "strengthened": 0, "reworded": 0}

    def group(self, old_i: int) -> RedlineParagraph:
        u = self.old_units[old_i]
        targets = self.targets.get(old_i, [])
        if not targets:
            return _deleted(u, REWORDED)
        diff = word_marks(u.text, [self.new_units[j].text for j in targets])
        tag, note = tag_paragraph(diff)
        return RedlineParagraph(u.kind, tag, note, list(diff.spans), old_i, targets)

    def matched_block(self, nb: RiskBlock, olds: list[int]) -> RedlineBlock:
        """Paragraphs of a matched new block, in this year's order, with last year's deleted
        paragraphs interleaved where they used to sit."""
        paras: list[RedlineParagraph] = []
        pending_old = [
            u.index
            for oi in sorted(olds)
            for u in self.r.old_blocks[oi].units
            if u.index not in self.emitted_old
        ]

        def flush_old_up_to(limit: int | None) -> None:
            while pending_old and (limit is None or pending_old[0] < limit):
                oi = pending_old.pop(0)
                if oi in self.emitted_old:
                    continue
                self.emitted_old.add(oi)
                paras.append(self.group(oi))

        for u in nb.units:
            owner = self.owner.get(u.index)
            if owner is None:
                paras.append(_inserted(u, REWORDED))
                continue
            if owner in self.emitted_old:
                continue  # rendered with an earlier new paragraph of the same group
            flush_old_up_to(owner)
            if owner in pending_old:
                pending_old.remove(owner)
            self.emitted_old.add(owner)
            paras.append(self.group(owner))
        # Old paragraphs of these blocks that matched nothing in this block: deleted here only
        # if no later new block still shares the old block (a split block renders them there).
        later_shares = any(
            oi in self.olds_of_new.get(other.index, [])
            for other in self.r.new_blocks[nb.index + 1 :]
            for oi in olds
        )
        if not later_shares:
            flush_old_up_to(None)
        moved = any((oi, nb.index) in self.moved_pairs for oi in olds)
        return RedlineBlock(nb.heading, None, moved, paras, min(olds), nb.index)

    def removed_block(self, ob: RiskBlock) -> RedlineBlock:
        paras = [_deleted(u, None) for u in ob.units]
        self.emitted_old.update(u.index for u in ob.units)
        return RedlineBlock(ob.heading, REMOVED, False, paras, ob.index, None)

    def emit_removed_after(self, old_block_index: int) -> None:
        nxt = old_block_index + 1
        while nxt < len(self.r.old_blocks) and nxt in self.r.unmatched_old_blocks:
            if nxt not in self.emitted_old_blocks:
                self.emitted_old_blocks.add(nxt)
                self.blocks.append(self.removed_block(self.r.old_blocks[nxt]))
                self.counts["removed"] += 1
            nxt += 1

    def render(self, threshold: float) -> Redline:
        self.emit_removed_after(-1)
        for nb in self.r.new_blocks:
            olds = self.olds_of_new.get(nb.index)
            if not olds:
                self.blocks.append(
                    RedlineBlock(
                        nb.heading,
                        NEW_RISK,
                        False,
                        [_inserted(u, None) for u in nb.units],
                        None,
                        nb.index,
                    )
                )
                self.counts["added"] += 1
                continue
            self.blocks.append(self.matched_block(nb, olds))
            for oi in sorted(olds):
                self.emitted_old_blocks.add(oi)
                self.emit_removed_after(oi)
        for b in self.blocks:
            if b.tag is not None:
                continue
            for p in b.paragraphs:
                if p.tag == SOFTENED:
                    self.counts["softened"] += 1
                elif p.tag == STRENGTHENED:
                    self.counts["strengthened"] += 1
                elif p.tag == REWORDED:
                    self.counts["reworded"] += 1
        return Redline(self.blocks, self.counts, threshold)


def build_redline_from_paragraphs(
    old: Sequence[Paragraph], new: Sequence[Paragraph], threshold: float = DEFAULT_THRESHOLD
) -> Redline:
    return _Renderer(match(old, new, threshold=threshold)).render(threshold)


def build_redline(
    old_html: str | bytes, new_html: str | bytes, threshold: float = DEFAULT_THRESHOLD
) -> Redline:
    """From two filings' HTML. The worker has both in the `documents` cache (§3.1)."""
    old = split_paragraphs(extract_item1a(old_html).blocks)
    new = split_paragraphs(extract_item1a(new_html).blocks)
    return build_redline_from_paragraphs(old, new, threshold)
