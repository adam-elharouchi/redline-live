"""U1 (Item 1A boundaries), U3 (content check), U4 (paragraph rules). DESIGN.md §5.1–§5.5."""

from __future__ import annotations

import pytest

from redline.parse.html_blocks import Block, html_to_blocks
from redline.parse.item1a import (
    PARSE_SUSPECT,
    Item1ANotFound,
    content_check,
    extract_item1a,
    find_item1a,
)
from redline.parse.paragraphs import split_paragraphs

BODY = "<p>" + "Our business faces many risks that could hurt results. " * 50 + "</p>"
B = 'style="font-weight:700"'


def filing(body: str, toc: bool = True) -> str:
    toc_html = (
        "<table><tr><td>Item 1A.</td><td>Risk Factors</td><td>12</td></tr>"
        "<tr><td>Item 1B.</td><td>Unresolved Staff Comments</td><td>30</td></tr></table>"
        if toc
        else ""
    )
    return f"<html><body><ix:header><p>hidden xbrl</p></ix:header>{toc_html}{body}</body></html>"


# ---------- U1: boundaries ----------


def test_u1_skips_the_table_of_contents_and_ends_at_item_1b() -> None:
    html = filing(
        f"<p {B}>Item 1A. Risk Factors</p>{BODY}"
        f"<p {B}>Item 1B. Unresolved Staff Comments</p><p>None.</p>"
    )
    ex = extract_item1a(html)
    assert ex.blocks[0].text == "Item 1A. Risk Factors"
    assert ex.end_heading == "item 1b"
    assert "Unresolved" not in ex.text
    assert "hidden xbrl" not in ex.text


def test_u1_heading_split_across_blocks_and_nbsp() -> None:
    html = filing(f"<p {B}>ITEM&nbsp;1A.</p><p {B}>RISK FACTORS</p>{BODY}<p>Item 2. Properties</p>")
    ex = extract_item1a(html)
    assert ex.blocks[0].text == "ITEM 1A."
    assert ex.end_heading == "item 2"


def test_u1_mid_sentence_cross_references_are_not_boundaries() -> None:
    html = filing(
        f"<p {B}>Item 1A. Risk Factors</p>{BODY}"
        "<p>Our facilities are listed in Item 2. Properties and described below.</p>"
        "<p>See Item 1C. Cybersecurity for our security program.</p>"
        f"{BODY}<p>Item 1B. Unresolved Staff Comments</p>"
    )
    ex = extract_item1a(html)
    assert ex.end_heading == "item 1b"
    assert "listed in Item 2. Properties" in ex.text
    assert "See Item 1C. Cybersecurity" in ex.text


def test_u1_ends_at_item_1c_when_there_is_no_1b() -> None:
    html = filing(f"<p>Item 1A — Risk Factors</p>{BODY}<p>Item 1C. Cybersecurity</p>")
    assert extract_item1a(html).end_heading == "item 1c"


def test_u1_no_item_1a_raises_parse_failed() -> None:
    with pytest.raises(Item1ANotFound, match="ITEM 1A NOT FOUND"):
        extract_item1a(filing(BODY))


def test_u1_only_a_toc_entry_is_not_an_extraction() -> None:
    with pytest.raises(Item1ANotFound):
        extract_item1a(filing("<p>Item 2. Properties</p>" + BODY))


# ---------- U4: paragraphs ----------


def para_blocks() -> list[Block]:
    html = (
        f"<p {B}>Item 1A. Risk Factors</p>"
        f"<p {B}>Risks Related to Our Business</p>"
        '<p><span style="font-weight:bold;font-style:italic">'
        "We depend on key customers.</span></p>"
        "<p>Our top ten customers drive most revenue.</p>"
        "<p>Losing one would hurt results.</p>"
        "<p>• Customers may leave.</p>"
        "<p>•Prices may fall.</p>"
        "<table><tr><td>Customer</td><td>Share</td></tr></table>"
        "<p>Table of Contents</p><p>14</p><p>Acme Corp 2025 Form 10-K</p>"
        f"<p {B}>Market</p>"
        f"<p {B}>Our stock price may be volatile.</p>"
        f"<p {B}>Inflation could raise our costs.</p>"
        "<p>Costs have risen and</p><p>may keep rising in the future.</p>"
    )
    return html_to_blocks(html)


def test_u4_heading_merges_with_first_body_paragraph_only() -> None:
    paras = split_paragraphs(para_blocks())
    assert paras[0].text == "We depend on key customers. Our top ten customers drive most revenue."
    assert paras[0].kind == "heading"
    assert paras[1].text == "Losing one would hurt results."
    assert paras[1].kind == "body"
    assert paras[1].risk == "We depend on key customers."


def test_u4_bullets_and_rows_are_their_own_units() -> None:
    kinds = [(p.kind, p.text) for p in split_paragraphs(para_blocks())]
    assert ("bullet", "Customers may leave.") in kinds
    assert ("bullet", "Prices may fall.") in kinds
    assert ("row", "Customer Share") in kinds


def test_u4_category_is_a_label_not_a_unit() -> None:
    paras = split_paragraphs(para_blocks())
    texts = [p.text for p in paras]
    assert "Risks Related to Our Business" not in texts
    assert "Market" not in texts
    assert paras[0].category == "Risks Related to Our Business"
    assert paras[-1].category == "Market"


def test_u4_artifacts_dropped_and_page_split_rejoined() -> None:
    paras = split_paragraphs(para_blocks())
    texts = [p.text for p in paras]
    assert not any(t in ("Table of Contents", "14", "Acme Corp 2025 Form 10-K") for t in texts)
    # A heading followed directly by another heading stands alone.
    assert ("heading", "Our stock price may be volatile.") in [(p.kind, p.text) for p in paras]
    assert texts[-1] == (
        "Inflation could raise our costs. Costs have risen and may keep rising in the future."
    )


# ---------- U3: content check ----------


def test_u3_too_few_paragraphs_is_suspect() -> None:
    blocks = html_to_blocks(f"<p {B}>Item 1A. Risk Factors</p>{BODY}<p>Item 1B. None</p>")
    ex = find_item1a(blocks)
    assert content_check(ex, len(split_paragraphs(ex.blocks))) == PARSE_SUSPECT


def test_u3_another_item_heading_inside_is_suspect() -> None:
    blocks = html_to_blocks(
        f"<p>Item 1A. Risk Factors</p>{BODY}<p>Item 7. Management's Discussion</p>{BODY}"
    )
    ex = find_item1a(blocks)  # no 1B/1C/2 heading: runs to the end, past Item 7
    assert content_check(ex, 50) == PARSE_SUSPECT


def test_u3_a_normal_extraction_passes() -> None:
    body = "".join(f"<p>Risk paragraph number {i} with enough words in it.</p>" for i in range(60))
    ex = find_item1a(html_to_blocks(f"<p>Item 1A. Risk Factors</p>{body}<p>Item 1B. X</p>"))
    assert content_check(ex, len(split_paragraphs(ex.blocks))) is None


def test_u4_risk_headings_without_a_period_are_not_categories() -> None:
    """Regression (2026-12-01): MELI and TRMB risk headings have no final period."""
    html = (
        f"<p {B}>Item 1A. Risk Factors</p>"
        f"<p {B}>Intellectual Property Risks</p>"
        f"<p {B}>Our stock price is volatile</p>"
        "<p>Prices swing widely.</p>"
        f"<p {B}>Risks Related to Our Indebtedness, Liquidity and Financial Position</p>"
        f"<p {B}>We operate in a highly competitive and evolving environment</p>"
        "<p>Competitors are many.</p>"
    )
    paras = split_paragraphs(html_to_blocks(html))
    assert [(p.kind, p.category) for p in paras] == [
        ("heading", "Intellectual Property Risks"),
        ("heading", "Risks Related to Our Indebtedness, Liquidity and Financial Position"),
    ]
    assert paras[0].text == "Our stock price is volatile Prices swing widely."


def test_str_input_with_an_xml_encoding_declaration() -> None:
    """Regression (2026-12-02): the worker passes text from Postgres; iXBRL files start with
    an XML declaration, which lxml rejects for str input."""
    html = '<?xml version="1.0" encoding="utf-8"?>\n' + filing(
        f"<p {B}>Item 1A. Risk Factors</p>{BODY}<p>Item 1B. Unresolved Staff Comments</p>"
    )
    assert extract_item1a(html).end_heading == "item 1b"
    assert extract_item1a(html.encode()).end_heading == "item 1b"


def test_u4_page_split_rejoined_even_when_next_piece_starts_uppercase_or_digit() -> None:
    """Regression (2026-12-02, UHS): a page break cut "…the previous administration's section"
    / "1115 waiver policy…" and "…including, most significantly," / "Texas. Most…"."""
    html = (
        f"<p {B}>Item 1A. Risk Factors</p>"
        f"<p {B}>We depend on government programs.</p>"
        "<p>Funding is volatile.</p>"
        "<p>The previous administration's section</p><p>14</p>"
        "<p>1115 waiver policy emphasized work requirements.</p>"
        "<p>We receive payments in certain states including, most significantly,</p>"
        "<p>Texas. Most of these programs are approved yearly.</p>"
        "<p>For example, as discussed elsewhere herein:</p>"
        "<p>Cumberland is a defendant in lawsuits.</p>"
    )
    texts = [p.text for p in split_paragraphs(html_to_blocks(html))]
    assert texts[1] == (
        "The previous administration's section 1115 waiver policy emphasized work requirements."
    )
    assert texts[2] == (
        "We receive payments in certain states including, most significantly, "
        "Texas. Most of these programs are approved yearly."
    )
    # A piece ending in ":" is a complete lead-in, not a page split: kept separate.
    assert texts[3:] == [
        "For example, as discussed elsewhere herein:",
        "Cumberland is a defendant in lawsuits.",
    ]
