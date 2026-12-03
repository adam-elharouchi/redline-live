"""U7: word marks — typography changes are never edits; one-to-many joined diff (§6.6)."""

from __future__ import annotations

import pytest

from redline.diff.marks import word_marks

OLD = (
    'We depend on "key" suppliers - including single-source vendors - and a disruption '
    "could delay shipments; see Item 7."
)


@pytest.mark.parametrize(
    "new",
    [
        OLD.replace('"key"', "“key”"),  # curly double quotes
        OLD.replace(" - ", " — "),  # em dash
        OLD.replace(" - ", " – "),  # en dash
        OLD.replace("single-source", "single‑source"),  # non-breaking hyphen
        OLD.replace(" ", " ", 3),  # non-breaking spaces
        OLD.replace(" ", "   ").replace("Item", "\n Item"),  # whitespace runs and newlines
        "  " + OLD + "\n",
    ],
)
def test_typography_only_changes_produce_zero_marks(new: str) -> None:
    d = word_marks(OLD, new)
    assert not d.changed
    assert d.mark_count == 0
    assert d.deleted == () and d.inserted == ()
    assert len(d.spans) == 1 and d.spans[0].op == "equal"


def test_one_word_change_is_one_delete_and_one_insert() -> None:
    d = word_marks(OLD, OLD.replace("could delay", "may delay"))
    assert [s.op for s in d.spans] == ["equal", "delete", "insert", "equal"]
    assert d.deleted == ("could",) and d.inserted == ("may",)


def test_inserted_and_deleted_words_are_comparison_words_in_order() -> None:
    d = word_marks("Costs will rise.", "Costs may, in some cases, rise materially.")
    # "rise." and "rise" are different display tokens (punctuation stays attached), so
    # "rise" appears on both sides; the ladder only cares that "will" is deleted-only.
    assert d.deleted == ("will", "rise")
    assert d.inserted == ("may", "in", "some", "cases", "rise", "materially")
    assert "will" not in d.inserted


def test_case_and_punctuation_changes_are_real_edits() -> None:
    assert word_marks("we may fail", "We may fail").mark_count == 2
    assert word_marks("we may fail.", "we may fail").mark_count == 2


def test_one_to_many_diffs_against_the_new_paragraphs_joined_in_order() -> None:
    old = "First sentence about demand. Second sentence about supply chains and tariffs."
    first, second = (
        "First sentence about demand.",
        "Second sentence about supply chains and tariffs.",
    )
    d = word_marks(old, [first, second])
    assert not d.changed  # a pure split is not an edit
    d2 = word_marks(old, [first, second.replace("tariffs", "duties")])
    assert d2.deleted == ("tariffs",) and d2.inserted == ("duties",)
    # order matters: the halves reversed are a real reordering
    assert word_marks(old, [second, first]).changed


def test_to_json_shape() -> None:
    d = word_marks("a b c", "a x c")
    assert d.to_json() == [
        {"op": "equal", "text": "a"},
        {"op": "delete", "text": "b"},
        {"op": "insert", "text": "x"},
        {"op": "equal", "text": "c"},
    ]
