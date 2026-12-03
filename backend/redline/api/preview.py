"""The hover preview of a redline: what changed, in a handful of lines (ADR-0008).

Pure shaping of the diffs.result JSON (diff/redline.py to_json()), no DB. The watchlist
view fetches this on hover instead of the whole redline (110–200 KB): one item per NEW RISK
or REMOVED block and per SOFTENED / STRENGTHENED paragraph, strongest first, capped.
REWORDED paragraphs are left out: a reworded sentence is not a change in meaning.
"""

from __future__ import annotations

from typing import Any

ORDER = {"NEW RISK": 0, "REMOVED": 1, "STRENGTHENED": 2, "SOFTENED": 3}
MAX_ITEMS = 6
TEXT_CHARS = 160


def _plain(paragraph: dict[str, Any], ops: tuple[str, ...]) -> str:
    return " ".join(s["text"] for s in paragraph["spans"] if s["op"] in ops).strip()


def _clip(text: str, limit: int = TEXT_CHARS) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _change(note: str | None) -> str | None:
    """`SOFTENED: "will" → "can"` → `"will" → "can"`; a bare label gives None."""
    if note is None:
        return None
    head, sep, tail = note.partition(": ")
    return tail if sep else None


def preview_items(redline: dict[str, Any]) -> dict[str, Any]:
    """{"items": [{severity, heading, text}], "more": n}: the lines the preview pane shows."""
    items: list[dict[str, Any]] = []
    for block in redline["blocks"]:
        paragraphs = block["paragraphs"]
        if block["tag"] in ("NEW RISK", "REMOVED"):
            kept = "insert" if block["tag"] == "NEW RISK" else "delete"
            ops: tuple[str, ...] = (kept, "equal")
            heading = block["heading"]
            body = [p for p in paragraphs if p["kind"] != "heading"]
            if heading is None and paragraphs:
                heading = _plain(paragraphs[0], ops)
                body = paragraphs[1:]
            items.append(
                {
                    "severity": block["tag"],
                    "heading": _clip(heading or "", 120),
                    "text": _clip(" ".join(_plain(p, ops) for p in body)) or None,
                }
            )
            continue
        for p in paragraphs:
            if p["tag"] in ("SOFTENED", "STRENGTHENED"):
                items.append(
                    {
                        "severity": p["tag"],
                        "heading": _clip(block["heading"] or _plain(p, ("equal", "insert")), 120),
                        "text": _change(p["note"]),
                    }
                )
    items.sort(key=lambda i: ORDER[i["severity"]])
    return {"items": items[:MAX_ITEMS], "more": max(0, len(items) - MAX_ITEMS)}
