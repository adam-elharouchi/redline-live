"""U6: matching — exact key, Jaccard threshold, one-to-many, two-level + fallback (§6)."""

from __future__ import annotations

from redline.diff.match import make_blocks, match
from redline.diff.text import jaccard, normalize_typography, text_key, word_set
from redline.parse.paragraphs import Paragraph

RISK_A = (
    "We depend on a small number of customers. A handful of customers account for most "
    "of our revenue, and the loss of any one of them would reduce our sales materially."
)
BODY_A1 = (
    "Our ten largest customers represented 60% of revenue in 2024. These customers may "
    "reduce orders, delay payments or move to competitors with little notice to us."
)
BODY_A2 = (
    "We do not have long-term purchase commitments from most of these customers, so our "
    "revenue in any quarter depends on orders placed and shipped in that quarter."
)
RISK_B = (
    "Cyberattacks could disrupt our operations. Our systems are targets for attackers, and "
    "a successful intrusion could expose data and interrupt manufacturing for weeks."
)
BODY_B1 = (
    "We have experienced phishing attempts and expect them to continue. Our insurance may "
    "not cover every loss, and remediation costs could be significant in a serious incident."
)
RISK_C = (
    "Changes in trade policy could raise our costs. Tariffs on components we import would "
    "increase our cost of goods and could not be passed on to customers quickly."
)


def section(*items: tuple[str, str]) -> list[Paragraph]:
    """Build §5.2 units: ("heading", text) starts a risk block; ("body", text) follows."""
    out: list[Paragraph] = []
    risk: str | None = None
    for kind, text in items:
        if kind == "heading":
            risk = text.split(". ")[0] + "."
        out.append(Paragraph(text, kind, None, risk))
    return out


OLD = section(
    ("heading", RISK_A),
    ("body", BODY_A1),
    ("body", BODY_A2),
    ("heading", RISK_B),
    ("body", BODY_B1),
)


def pairs(result) -> set[tuple[int, int]]:
    return {(p.old, p.new) for p in result.paragraph_pairs}


# ---------- normalization and scores ----------


def test_text_key_ignores_typography_case_and_punctuation() -> None:
    assert text_key("We “may” — in some cases — fail.") == text_key(
        'We "may" - in some cases - fail'
    )
    assert normalize_typography("a b  — c’s") == "a b - c's"


def test_jaccard_on_word_sets() -> None:
    assert jaccard(word_set("a b c d"), word_set("a b c d")) == 1.0
    assert jaccard(word_set("a b c d"), word_set("a b x y")) == 2 / 6
    assert jaccard(frozenset(), frozenset()) == 1.0


# ---------- U6 cases ----------


def test_identical_sections_match_everything_exactly() -> None:
    r = match(OLD, list(OLD))
    assert pairs(r) == {(i, i) for i in range(len(OLD))}
    assert all(p.score == 1.0 for p in r.paragraph_pairs)
    assert not r.unmatched_old_blocks and not r.unmatched_new_blocks
    assert not r.unmatched_old_paragraphs and not r.unmatched_new_paragraphs
    assert not r.moved


def test_one_paragraph_added_inside_a_block_is_unmatched_not_a_new_block() -> None:
    new_body = (
        "In 2025 one customer began dual-sourcing the parts we supply, and we expect its "
        "orders to decline through 2026 as the second supplier ramps."
    )
    new = section(
        ("heading", RISK_A),
        ("body", BODY_A1),
        ("body", new_body),
        ("body", BODY_A2),
        ("heading", RISK_B),
        ("body", BODY_B1),
    )
    r = match(OLD, new)
    assert pairs(r) == {(0, 0), (1, 1), (2, 3), (3, 4), (4, 5)}
    assert r.unmatched_new_paragraphs == [2]
    assert not r.unmatched_new_blocks  # it's a paragraph inside a matched block (§7.1 REWORDED)


def test_one_paragraph_removed_inside_a_block() -> None:
    new = section(("heading", RISK_A), ("body", BODY_A1), ("heading", RISK_B), ("body", BODY_B1))
    r = match(OLD, new)
    assert pairs(r) == {(0, 0), (1, 1), (3, 2), (4, 3)}
    assert r.unmatched_old_paragraphs == [2]
    assert not r.unmatched_old_blocks


def test_a_whole_new_block_and_a_whole_removed_block() -> None:
    new = section(("heading", RISK_A), ("body", BODY_A1), ("body", BODY_A2), ("heading", RISK_C))
    r = match(OLD, new)
    assert r.unmatched_old_blocks == [1]  # RISK_B gone → REMOVED
    assert r.unmatched_new_blocks == [1]  # RISK_C new → NEW RISK
    assert pairs(r) == {(0, 0), (1, 1), (2, 2)}
    # paragraphs of unmatched blocks are not "unmatched paragraphs": the block tag covers them
    assert not r.unmatched_old_paragraphs and not r.unmatched_new_paragraphs


def test_one_paragraph_reworded_matches_below_exact_but_above_threshold() -> None:
    reworded = BODY_A1.replace(
        "may reduce orders, delay payments", "could cut orders, defer payments"
    )
    new = section(
        ("heading", RISK_A),
        ("body", reworded),
        ("body", BODY_A2),
        ("heading", RISK_B),
        ("body", BODY_B1),
    )
    r = match(OLD, new)
    assert pairs(r) == {(0, 0), (1, 1), (2, 2), (3, 3), (4, 4)}
    score = next(p.score for p in r.paragraph_pairs if p.old == 1)
    assert 0.5 <= score < 1.0


def test_a_paragraph_split_in_two_matches_both_halves_one_to_many() -> None:
    half1, half2 = BODY_A1.split(". ", 1)
    new = section(
        ("heading", RISK_A),
        ("body", half1 + "."),
        ("body", half2),
        ("body", BODY_A2),
        ("heading", RISK_B),
        ("body", BODY_B1),
    )
    r = match(OLD, new, threshold=0.3)
    assert r.new_for_old(1) == [1, 2]
    assert (2, 3) in pairs(r) and (4, 5) in pairs(r)
    assert not r.unmatched_new_paragraphs and not r.unmatched_old_paragraphs


def test_two_blocks_swapped_still_match_and_are_not_moved_within_five() -> None:
    new = section(
        ("heading", RISK_B),
        ("body", BODY_B1),
        ("heading", RISK_A),
        ("body", BODY_A1),
        ("body", BODY_A2),
    )
    r = match(OLD, new)
    assert {(p.old, p.new) for p in r.block_pairs} == {(0, 1), (1, 0)}
    assert pairs(r) == {(0, 2), (1, 3), (2, 4), (3, 0), (4, 1)}
    assert not r.moved  # displaced by 1, under the §6.4 limit of 5


def test_a_block_displaced_by_more_than_five_is_reported_moved() -> None:
    fillers = [
        (
            "heading",
            f"Risk number {i} about a distinct topic {i}. Filler sentence {i} describes a "
            f"separate hazard involving factor {i} and item {i} with words unique{i} only{i}.",
        )
        for i in range(7)
    ]
    old = section(("heading", RISK_A), *fillers)
    new = section(*fillers, ("heading", RISK_A))
    r = match(old, new)
    assert [(p.old, p.new) for p in r.moved] == [(0, 7)]


def test_threshold_controls_jaccard_matching() -> None:
    far = (
        "We depend on a small number of customers. Entirely different wording here about "
        "concentration, with almost no vocabulary shared with the earlier version at all."
    )
    new = section(
        ("heading", far),
        ("body", BODY_A1),
        ("body", BODY_A2),
        ("heading", RISK_B),
        ("body", BODY_B1),
    )
    strict = match(OLD, new, threshold=0.9, block_threshold=0.3)
    loose = match(OLD, new, threshold=0.2)  # the pair scores ≈0.23
    assert 0 in strict.unmatched_old_paragraphs and 0 in strict.unmatched_new_paragraphs
    assert (0, 0) in pairs(loose)
    # With one threshold for both levels, the whole block drops out instead (REMOVED + NEW RISK).
    both = match(OLD, new, threshold=0.9)
    assert both.unmatched_old_blocks == [0] and both.unmatched_new_blocks == [0]


def test_no_headings_fallback_is_one_block() -> None:
    old = [Paragraph(t, "body", None, None) for t in (BODY_A1, BODY_A2, BODY_B1)]
    new = [Paragraph(t, "body", None, None) for t in (BODY_B1, BODY_A1)]
    assert len(make_blocks(old)) == 1 and make_blocks(old)[0].heading is None
    r = match(old, new)
    assert [(p.old, p.new) for p in r.block_pairs] == [(0, 0)]
    assert pairs(r) == {(0, 1), (2, 0)}
    assert r.unmatched_old_paragraphs == [1]


def test_identical_boilerplate_is_not_double_matched() -> None:
    """Two identical old bullets, two identical new bullets: one pair each, no cross pairs."""
    bullet = "the timing of orders from large customers"
    old = [Paragraph(bullet, "bullet", None, None), Paragraph(bullet, "bullet", None, None)]
    r = match(old, list(old))
    assert pairs(r) == {(0, 0), (1, 1)}
