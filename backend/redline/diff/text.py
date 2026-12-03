"""Text normalization shared by the matcher (§6.2) and the word marks (§6.6). Pure.

Two levels:
- `normalize_typography` keeps the words but maps curly quotes, every dash variant and all
  whitespace runs to plain ASCII, so a typography-only change produces zero marks (U7).
- `words` goes further for similarity: lowercase alphanumeric tokens only, so punctuation
  and case never count toward or against a match.
"""

from __future__ import annotations

import re

QUOTES = {
    "‘": "'",
    "’": "'",
    "‚": "'",
    "‛": "'",
    "′": "'",
    "“": '"',
    "”": '"',
    "„": '"',
    "‟": '"',
    "″": '"',
}
DASHES = {
    "‐": "-",
    "‑": "-",
    "‒": "-",
    "–": "-",
    "—": "-",
    "―": "-",
    "−": "-",
}
_TRANSLATE = str.maketrans({**QUOTES, **DASHES, " ": " ", " ": " ", " ": " "})
_WS_RE = re.compile(r"\s+")
_WORD_RE = re.compile(r"[a-z0-9]+")


def normalize_typography(text: str) -> str:
    return _WS_RE.sub(" ", text.translate(_TRANSLATE)).strip()


def tokens(text: str) -> list[str]:
    """Display tokens: the normalized text split on whitespace (punctuation stays attached)."""
    return normalize_typography(text).split()


def words(text: str) -> list[str]:
    """Comparison words: lowercase alphanumeric runs."""
    return _WORD_RE.findall(normalize_typography(text).lower())


def word_set(text: str) -> frozenset[str]:
    return frozenset(words(text))


def text_key(text: str) -> str:
    """Exact-match key (§6.2 "exact hash first"): the comparison words joined."""
    return " ".join(words(text))


def jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)
