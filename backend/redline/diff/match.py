"""Two-level paragraph matching (DESIGN.md §6.1–§6.5, ADR-0003). Pure functions.

Level 1: *risk blocks*. A block is a risk heading (a "heading" paragraph from §5.2) plus
the body paragraphs, bullets and rows that follow it up to the next heading. Paragraphs
before the first heading form a block with no heading; a filing with no headings at all is
one block (the §6.1 fallback).

Level 2: *paragraphs inside matched blocks*. An old paragraph is compared only with the
paragraphs of the new blocks its own block matched.

At both levels: exact key first (most text is identical year over year), then Jaccard on
word sets built once per unit, and **one-to-many** assignment: every pair at or above the
threshold is a match, so a paragraph split in two matches both halves (§6.3). Anything left
is unmatched; §7 turns unmatched blocks into NEW RISK / REMOVED and unmatched paragraphs
inside matched blocks into REWORDED.

Reordering: matching ignores position (§6.4). A matched block whose position moved by more
than MOVED_BLOCKS is reported in `moved`, for the margin note only.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from redline.diff.text import jaccard, text_key, word_set
from redline.parse.paragraphs import Paragraph

DEFAULT_THRESHOLD = 0.5  # ADR-0003 sweep, 2026-12-02 (UHS labels); both levels
MOVED_BLOCKS = 5  # §6.4


@dataclass(frozen=True)
class Unit:
    """One §5.2 paragraph with its comparison data built once (§6.5)."""

    index: int  # position in the filing's paragraph list (P1 = index 0)
    text: str
    kind: str
    key: str
    words: frozenset[str]


@dataclass(frozen=True)
class RiskBlock:
    index: int  # position among the filing's blocks
    heading: str | None  # the risk heading text, None for the preamble / fallback block
    units: tuple[Unit, ...]
    key: str
    words: frozenset[str]


@dataclass(frozen=True)
class Pair:
    old: int
    new: int
    score: float  # 1.0 for an exact match


@dataclass
class MatchResult:
    old_blocks: list[RiskBlock]
    new_blocks: list[RiskBlock]
    block_pairs: list[Pair] = field(default_factory=list)  # block indexes
    paragraph_pairs: list[Pair] = field(default_factory=list)  # paragraph indexes
    unmatched_old_blocks: list[int] = field(default_factory=list)  # → REMOVED
    unmatched_new_blocks: list[int] = field(default_factory=list)  # → NEW RISK
    unmatched_old_paragraphs: list[int] = field(default_factory=list)  # inside matched blocks
    unmatched_new_paragraphs: list[int] = field(default_factory=list)  # inside matched blocks
    moved: list[Pair] = field(default_factory=list)  # block pairs displaced > MOVED_BLOCKS

    def new_for_old(self, old: int) -> list[int]:
        """New paragraph indexes matched to one old paragraph, in filing order (§6.6)."""
        return sorted(p.new for p in self.paragraph_pairs if p.old == old)

    def old_for_new(self, new: int) -> list[int]:
        return sorted(p.old for p in self.paragraph_pairs if p.new == new)


def make_units(paragraphs: Sequence[Paragraph]) -> list[Unit]:
    return [
        Unit(i, p.text, p.kind, text_key(p.text), word_set(p.text))
        for i, p in enumerate(paragraphs)
    ]


def make_blocks(paragraphs: Sequence[Paragraph]) -> list[RiskBlock]:
    """Group paragraphs into risk blocks; one block when the filing has no headings."""
    groups: list[tuple[str | None, list[Unit]]] = []
    units = make_units(paragraphs)
    for unit, para in zip(units, paragraphs, strict=True):
        if para.kind == "heading" or not groups:
            groups.append((para.risk if para.kind == "heading" else None, [unit]))
        else:
            groups[-1][1].append(unit)
    if not any(p.kind == "heading" for p in paragraphs):
        groups = [(None, units)] if units else []
    blocks = []
    for i, (heading, members) in enumerate(groups):
        text = " ".join(u.text for u in members)
        blocks.append(RiskBlock(i, heading, tuple(members), text_key(text), word_set(text)))
    return blocks


def _match_units(
    old: Sequence[tuple[int, str, frozenset[str]]],
    new: Sequence[tuple[int, str, frozenset[str]]],
    threshold: float,
) -> list[Pair]:
    """One-to-many matching of (id, key, words) rows: exact key first, Jaccard for the rest.

    Every pair at or above the threshold is kept (§6.3). An exact match is a pair with score
    1.0 and takes its new unit out of the Jaccard round, so identical boilerplate repeated in
    the filing can't be re-matched by a merely similar paragraph.
    """
    pairs: list[Pair] = []
    new_by_key: dict[str, list[int]] = {}
    for pos, (_, key, _) in enumerate(new):
        new_by_key.setdefault(key, []).append(pos)
    exact_old: set[int] = set()
    exact_new: set[int] = set()
    for opos, (oid, key, _) in enumerate(old):
        for npos in new_by_key.get(key, []):
            if npos not in exact_new:
                pairs.append(Pair(oid, new[npos][0], 1.0))
                exact_old.add(opos)
                exact_new.add(npos)
                break
    for opos, (oid, _, owords) in enumerate(old):
        if opos in exact_old:
            continue
        for npos, (nid, _, nwords) in enumerate(new):
            if npos in exact_new:
                continue
            score = jaccard(owords, nwords)
            if score >= threshold:
                pairs.append(Pair(oid, nid, score))
    return pairs


def match(
    old_paragraphs: Sequence[Paragraph],
    new_paragraphs: Sequence[Paragraph],
    threshold: float = DEFAULT_THRESHOLD,
    block_threshold: float | None = None,
) -> MatchResult:
    """Match last year's paragraphs to this year's. Thresholds are Jaccard on word sets."""
    block_threshold = threshold if block_threshold is None else block_threshold
    old_blocks = make_blocks(old_paragraphs)
    new_blocks = make_blocks(new_paragraphs)
    result = MatchResult(old_blocks, new_blocks)

    result.block_pairs = _match_units(
        [(b.index, b.key, b.words) for b in old_blocks],
        [(b.index, b.key, b.words) for b in new_blocks],
        block_threshold,
    )
    matched_old = {p.old for p in result.block_pairs}
    matched_new = {p.new for p in result.block_pairs}
    result.unmatched_old_blocks = [b.index for b in old_blocks if b.index not in matched_old]
    result.unmatched_new_blocks = [b.index for b in new_blocks if b.index not in matched_new]
    result.moved = [p for p in result.block_pairs if abs(p.old - p.new) > MOVED_BLOCKS]

    # Level 2: each old block's paragraphs against the paragraphs of every new block it
    # matched. A new block matched by several old blocks is a merge; its paragraphs are
    # candidates for all of them, and the exact-match guard above keeps the pairing sane.
    candidates: dict[int, set[int]] = {}
    for p in result.block_pairs:
        candidates.setdefault(p.old, set()).add(p.new)
    seen_pairs: set[tuple[int, int]] = set()
    for ob in old_blocks:
        if ob.index not in candidates:
            continue
        new_units = [
            u for nb_index in sorted(candidates[ob.index]) for u in new_blocks[nb_index].units
        ]
        for pair in _match_units(
            [(u.index, u.key, u.words) for u in ob.units],
            [(u.index, u.key, u.words) for u in new_units],
            threshold,
        ):
            if (pair.old, pair.new) not in seen_pairs:
                seen_pairs.add((pair.old, pair.new))
                result.paragraph_pairs.append(pair)

    matched_old_p = {p.old for p in result.paragraph_pairs}
    matched_new_p = {p.new for p in result.paragraph_pairs}
    result.unmatched_old_paragraphs = [
        u.index
        for b in old_blocks
        if b.index in matched_old
        for u in b.units
        if u.index not in matched_old_p
    ]
    result.unmatched_new_paragraphs = [
        u.index
        for b in new_blocks
        if b.index in matched_new
        for u in b.units
        if u.index not in matched_new_p
    ]
    return result
