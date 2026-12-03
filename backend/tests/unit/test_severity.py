"""U8: the severity ladder against the 10 real examples in docs/severity.md (§7).

Each case runs the whole §6–§7 pipeline on the committed fixture pair and checks the tag
the rules in severity.md say the example must get. The quotes are from severity.md; a
failure here means code and document disagree, and the document wins (CLAUDE.md).
"""

from __future__ import annotations

import json
from functools import cache

import pytest

from redline.config import BACKEND_DIR
from redline.diff.marks import WordDiff, word_marks
from redline.diff.redline import Redline, build_redline
from redline.diff.severity import (
    NEW_RISK,
    NO_MATERIAL_CHANGES,
    REMOVED,
    REWORDED,
    SOFTENED,
    STRENGTHENED,
    feed_summary,
    strongest_modal,
    tag_paragraph,
)

FIXTURES = BACKEND_DIR / "tests" / "fixtures"


@cache
def redline_for(ticker: str) -> Redline:
    entry = {e["ticker"]: e for e in json.loads((FIXTURES / "manifest.json").read_text())}[ticker]
    old = (FIXTURES / "filings" / entry["prior"]["file"]).read_bytes()
    new = (FIXTURES / "filings" / entry["current"]["file"]).read_bytes()
    return build_redline(old, new)


# ---------- the rules on their own ----------


def test_ladder_order() -> None:
    assert strongest_modal(["may", "will", "might"]) == (5, "will")
    assert strongest_modal(["can", "could"]) == (3, "can")  # tie → first in text order
    assert strongest_modal(["adversely"]) is None


def test_tag_paragraph_rules() -> None:
    assert tag_paragraph(word_marks("a b", "a b")) == (None, None)
    assert tag_paragraph(word_marks("we could fail", "we may fail")) == (
        SOFTENED,
        'SOFTENED: "could" → "may"',
    )
    assert tag_paragraph(word_marks("we may fail", "we will fail")) == (
        STRENGTHENED,
        'STRENGTHENED: "may" → "will"',
    )
    # a modal on one side only, or the same rank on both sides, is REWORDED
    assert tag_paragraph(word_marks("we fail", "we may fail")) == (REWORDED, None)
    assert tag_paragraph(word_marks("we could fail", "we can fail")) == (REWORDED, None)
    assert tag_paragraph(word_marks("costs rose", "costs rose materially")) == (REWORDED, None)


def test_rules_look_only_at_marked_words() -> None:
    # "will" is in the unchanged part; only "could" → "may" is marked
    d: WordDiff = word_marks("We will act and could fail.", "We will act and may fail.")
    assert tag_paragraph(d)[0] == SOFTENED


def test_feed_summary_format() -> None:
    assert (
        feed_summary({"added": 6, "removed": 2, "softened": 11})
        == "6 ADDED · 2 REMOVED · 11 SOFTENED"
    )
    assert feed_summary({"reworded": 40}) == NO_MATERIAL_CHANGES
    assert feed_summary({"strengthened": 1, "reworded": 3}) == "1 STRENGTHENED"


# ---------- the 10 real examples (severity.md table) ----------


@pytest.mark.parametrize(
    ("ticker", "heading_start", "n_paragraphs"),
    [
        ("NVDA", "Commercial arrangements expose us to counterparty risks", 1),
        ("CRL", "Our review of potential strategic alternatives", 3),
    ],
)
def test_new_risk_examples(ticker: str, heading_start: str, n_paragraphs: int) -> None:
    block = redline_for(ticker).find_block(heading_start)
    assert block is not None, f"{ticker}: block not found"
    assert block.tag == NEW_RISK
    assert len(block.paragraphs) == n_paragraphs


@pytest.mark.parametrize(
    ("ticker", "heading_start"),
    [
        ("MELI", "We may require additional capital in the future"),
        ("WTW", "Our ability to successfully manage ongoing organizational changes"),
    ],
)
def test_removed_examples(ticker: str, heading_start: str) -> None:
    block = redline_for(ticker).find_block(heading_start)
    assert block is not None, f"{ticker}: block not found"
    assert block.tag == REMOVED


@pytest.mark.parametrize(
    ("ticker", "snippet", "tag", "note"),
    [
        (
            "TRMB",
            "increase the size and productivity of our sales and channel management groups",
            SOFTENED,
            'SOFTENED: "will" → "can"',  # two edits; strongest inserted modal wins (doc #5)
        ),
        (
            "WTW",
            "without appropriate adaptation of our business",
            SOFTENED,
            'SOFTENED: "would" → "could"',
        ),
        (
            "ZETA",
            "dilute current stockholders' holdings in our company",
            STRENGTHENED,
            'STRENGTHENED: "could" → "would"',
        ),
        (
            "TRMB",
            "price reductions, reduced margins, or loss of market share",
            STRENGTHENED,
            'STRENGTHENED: "may" → "can"',
        ),
        ("UHS", "moderated the rate of increase experienced", REWORDED, None),
        ("UHS", "Texas: We own 7 inpatient acute care hospitals", REWORDED, None),
    ],
)
def test_paragraph_examples(ticker: str, snippet: str, tag: str, note: str | None) -> None:
    para = redline_for(ticker).find(snippet)
    assert para is not None, f"{ticker}: paragraph not found"
    assert (para.tag, para.note) == (tag, note), para.text[:300]
