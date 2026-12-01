"""Word-overlap score used by the parser eval (DESIGN.md §5.4). Pure."""

from __future__ import annotations

import re
from collections import Counter

WORD_RE = re.compile(r"[a-z0-9]+")
CORRECT_AT = 0.95


def words(text: str) -> Counter[str]:
    return Counter(WORD_RE.findall(text.lower()))


def overlap(expected: str, actual: str) -> float:
    """Shared words / the larger word count. Penalizes both missing and extra text."""
    a, b = words(expected), words(actual)
    denom = max(sum(a.values()), sum(b.values()))
    return sum((a & b).values()) / denom if denom else 0.0
