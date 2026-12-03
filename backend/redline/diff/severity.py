"""Severity tags, implementing docs/severity.md exactly (DESIGN.md §7, ADR-0004). Pure.

Only the modal ladder, applied to the words the §6.6 marks inserted and deleted; never the
whole paragraph. Everything else that changed is REWORDED. Block-level tags (NEW RISK,
REMOVED) are decided by the matcher's unmatched blocks, not here.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from redline.diff.marks import WordDiff

RULES_VERSION = 1

NEW_RISK = "NEW RISK"
REMOVED = "REMOVED"
SOFTENED = "SOFTENED"
STRENGTHENED = "STRENGTHENED"
REWORDED = "REWORDED"
NO_MATERIAL_CHANGES = "NO MATERIAL CHANGES"

# docs/severity.md "Modal ladder": strongest to weakest.
LADDER: dict[str, int] = {
    "will": 5,
    "shall": 5,
    "would": 4,
    "could": 3,
    "can": 3,
    "may": 2,
    "might": 1,
}


def strongest_modal(words: Iterable[str]) -> tuple[int, str] | None:
    """The highest-ranked modal among `words` (first one in text order on a tie), or None."""
    best: tuple[int, str] | None = None
    for w in words:
        rank = LADDER.get(w)
        if rank is not None and (best is None or rank > best[0]):
            best = (rank, w)
    return best


def tag_paragraph(diff: WordDiff) -> tuple[str | None, str | None]:
    """(tag, margin note) for a matched paragraph.

    - no marks → (None, None): unchanged, no tag;
    - a modal on both sides and the inserted one ranks lower → SOFTENED, higher → STRENGTHENED,
      with the note `SOFTENED: "<old>" → "<new>"`;
    - otherwise → REWORDED (text changes without a modal change, or a modal on one side only).
    """
    if not diff.changed:
        return None, None
    old = strongest_modal(diff.deleted)
    new = strongest_modal(diff.inserted)
    if old is None or new is None or old[0] == new[0]:
        return REWORDED, None
    tag = SOFTENED if new[0] < old[0] else STRENGTHENED
    return tag, f'{tag}: "{old[1]}" → "{new[1]}"'


def feed_summary(counts: Mapping[str, int]) -> str:
    """docs/severity.md "Feed summary": ADDED · REMOVED · SOFTENED · STRENGTHENED, zeros
    omitted, REWORDED never shown; none → NO MATERIAL CHANGES."""
    parts = [
        f"{counts.get(key, 0)} {label}"
        for key, label in (
            ("added", "ADDED"),
            ("removed", "REMOVED"),
            ("softened", "SOFTENED"),
            ("strengthened", "STRENGTHENED"),
        )
        if counts.get(key, 0)
    ]
    return " · ".join(parts) if parts else NO_MATERIAL_CHANGES
