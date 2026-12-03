"""The hover preview shaping (api/preview.py): which paragraphs make it, in what order."""

from __future__ import annotations

from typing import Any

from redline.api.preview import MAX_ITEMS, preview_items


def para(kind: str, text: str, op: str = "equal", tag: str | None = None, note: str | None = None):
    return {
        "kind": kind,
        "tag": tag,
        "note": note,
        "spans": [{"op": op, "text": text}],
        "old": None,
        "new": [],
    }


def block(heading: str | None, tag: str | None, paragraphs: list[dict[str, Any]]):
    return {
        "heading": heading,
        "tag": tag,
        "moved": False,
        "old": None,
        "new": None,
        "paragraphs": paragraphs,
    }


def redline(blocks: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "rules_version": 1,
        "threshold": 0.6,
        "summary": "",
        "blocks": blocks,
        "counts": {"added": 0, "removed": 0, "softened": 0, "strengthened": 0, "reworded": 0},
    }


def test_items_come_strongest_first_and_reworded_is_left_out() -> None:
    r = redline(
        [
            block("Pricing", None, [para("body", "we may lose", tag="REWORDED")]),
            block(
                "Staff",
                None,
                [
                    para(
                        "heading",
                        "If we cannot hire",
                        tag="SOFTENED",
                        note='SOFTENED: "will" → "can"',
                    ),
                ],
            ),
            block(
                "Lawsuits",
                None,
                [
                    para(
                        "body",
                        "claims could",
                        tag="STRENGTHENED",
                        note='STRENGTHENED: "may" → "could"',
                    ),
                ],
            ),
            block(
                "Climate change could harm us",
                "REMOVED",
                [
                    para("heading", "Climate change could harm us", op="delete"),
                    para("body", "Floods and fires.", op="delete"),
                ],
            ),
            block(
                "Tariffs",
                "NEW RISK",
                [
                    para("heading", "Tariffs", op="insert"),
                    para("body", "New duties raise our costs.", op="insert"),
                ],
            ),
        ]
    )
    out = preview_items(r)
    assert [i["severity"] for i in out["items"]] == [
        "NEW RISK",
        "REMOVED",
        "STRENGTHENED",
        "SOFTENED",
    ]
    assert out["items"][0] == {
        "severity": "NEW RISK",
        "heading": "Tariffs",
        "text": "New duties raise our costs.",
    }
    assert out["items"][1]["text"] == "Floods and fires."
    assert out["items"][2] == {
        "severity": "STRENGTHENED",
        "heading": "Lawsuits",
        "text": '"may" → "could"',
    }
    assert out["more"] == 0


def test_cap_and_more_count() -> None:
    blocks = [
        block(f"Risk {i}", "NEW RISK", [para("heading", f"Risk {i}", op="insert")])
        for i in range(MAX_ITEMS + 3)
    ]
    out = preview_items(redline(blocks))
    assert len(out["items"]) == MAX_ITEMS
    assert out["more"] == 3


def test_long_text_is_clipped_and_headingless_block_uses_its_first_paragraph() -> None:
    long = "word " * 100
    out = preview_items(redline([block(None, "NEW RISK", [para("body", long, op="insert")])]))
    item = out["items"][0]
    assert item["heading"].endswith("…") and len(item["heading"]) <= 120
    assert item["text"] is None  # the only paragraph became the heading


def test_no_changes_gives_no_items() -> None:
    assert preview_items(redline([block("A", None, [para("body", "same")])])) == {
        "items": [],
        "more": 0,
    }
