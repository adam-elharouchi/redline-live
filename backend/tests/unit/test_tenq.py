"""U5: 10-Q "no material changes" detection (DESIGN.md §5.3)."""

from __future__ import annotations

import pytest

from redline.parse.item1a import Item1ANotFound
from redline.parse.tenq import (
    NO_MATERIAL_CHANGES,
    RISK_FACTORS_UPDATED,
    classify,
    classify_tenq,
)

TEN_Q = """<html><body>
<table><tr><td>Item 1A.</td><td>Risk Factors</td><td>40</td></tr>
<tr><td>Item 2.</td><td>Unregistered Sales of Equity Securities</td><td>41</td></tr></table>
<p>PART I</p><p>Item 2. Management's Discussion and Analysis</p><p>Revenue grew.</p>
<p>PART II</p><p>Item 1A. Risk Factors</p>
<p>{body}</p>
<p>Item 2. Unregistered Sales of Equity Securities and Use of Proceeds</p><p>None.</p>
</body></html>"""


@pytest.mark.parametrize(
    "sentence",
    [
        "There have been no material changes to the risk factors disclosed in our 2025 10-K.",
        "There have been no material changes from the risk factors previously disclosed.",
        "Our risk factors have not materially changed since our Annual Report.",
        "There has not been any material change to our risk factors.",
        "The risk factors in our Annual Report have not changed materially.",
        "There have been no material changes in our risk factors’ disclosure.",
    ],
)
def test_u5_known_wordings_are_no_material_changes(sentence: str) -> None:
    assert classify(sentence) == NO_MATERIAL_CHANGES


@pytest.mark.parametrize(
    "sentence",
    [
        "There have been no material changes to our risk factors, except as set forth below.",
        "There have been no material changes other than the risk factor below.",
        "With the exception of the following, there have been no material changes.",
    ],
)
def test_u5_except_rule_means_updated(sentence: str) -> None:
    # Includes a qualifier placed BEFORE the phrase ("With the exception of …").
    assert classify(sentence) == RISK_FACTORS_UPDATED


def test_u5_qualifier_in_an_unrelated_earlier_sentence_does_not_count() -> None:
    text = (
        "Other than our quarterly filings, we file annual reports. "
        "There have been no material changes to our risk factors."
    )
    assert classify(text) == NO_MATERIAL_CHANGES


def test_u5_no_phrase_means_updated() -> None:
    text = "We face new risks from tariffs on imported components, described below."
    assert classify(text) == RISK_FACTORS_UPDATED


def test_u5_finds_part_ii_item_1a_not_the_toc() -> None:
    html = TEN_Q.format(body="There have been no material changes to our risk factors.")
    assert classify_tenq(html) == NO_MATERIAL_CHANGES


def test_u5_part_ii_with_new_risk_is_updated() -> None:
    html = TEN_Q.format(body="Except as described below, there have been no material changes.")
    assert classify_tenq(html) == RISK_FACTORS_UPDATED


def test_u5_no_item_1a_raises() -> None:
    with pytest.raises(Item1ANotFound):
        classify_tenq("<html><body><p>Item 2. Properties</p></body></html>")
