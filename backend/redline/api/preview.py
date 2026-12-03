"""The preview of a redline: what changed, in a handful of marked lines (ADR-0008).

Pure shaping of the diffs.result JSON (diff/redline.py to_json()), no DB. The watchlist
fetches this per READY filing instead of the whole redline (110–200 KB):
  - items: one per NEW RISK or REMOVED block and per SOFTENED / STRENGTHENED paragraph,
    strongest first, capped, each with a marked excerpt (spans) around the change;
  - lede: one rule-based line assembled from those headings, in the same order. It is
    built from the filing's own words, never written (CLAUDE.md: no LLM summaries).
REWORDED paragraphs are left out: a reworded sentence is not a change in meaning.
"""

from __future__ import annotations

from typing import Any

ORDER = {"NEW RISK": 0, "REMOVED": 1, "STRENGTHENED": 2, "SOFTENED": 3}
LEDE_LABEL = {
    "NEW RISK": "Added",
    "REMOVED": "Removed",
    "STRENGTHENED": "Strengthened",
    "SOFTENED": "Softened",
}
MAX_ITEMS = 6
TEXT_CHARS = 160
EXCERPT_BEFORE = 70
EXCERPT_AFTER = 110
LEDE_HEADING_CHARS = 48
LEDE_PER_GROUP = {"NEW RISK": 2, "REMOVED": 2, "STRENGTHENED": 1, "SOFTENED": 1}
LEDE_CHARS = 220


def _plain(paragraph: dict[str, Any], ops: tuple[str, ...]) -> str:
    return " ".join(s["text"] for s in paragraph["spans"] if s["op"] in ops).strip()


def _clip(text: str, limit: int = TEXT_CHARS) -> str:
    """Cut at a word boundary with an ellipsis; a clipped lede never ends mid-word."""
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[: limit - 1]
    if " " in cut[limit // 2 :]:
        cut = cut[: cut.rfind(" ")]
    return cut.rstrip(" ,;:·") + "…"


def _change(note: str | None) -> str | None:
    """`SOFTENED: "will" → "can"` → `"will" → "can"`; a bare label gives None."""
    if note is None:
        return None
    head, sep, tail = note.partition(": ")
    return tail if sep else None


def _excerpt(paragraph: dict[str, Any], ops: tuple[str, ...]) -> list[dict[str, str]]:
    """The paragraph's spans windowed around its first mark: ~70 chars of context before,
    ~110 after, cut at word boundaries with ellipses. A wholly inserted/deleted paragraph
    (a NEW RISK / REMOVED block) is clipped from its start."""
    spans = [s for s in paragraph["spans"] if s["op"] in ops and s["text"]]
    first = next((i for i, s in enumerate(spans) if s["op"] != "equal"), None)
    out: list[dict[str, str]] = []
    if first is None or first == 0:
        budget = EXCERPT_BEFORE + EXCERPT_AFTER
        for s in spans:
            text = " ".join(s["text"].split())
            if len(text) > budget:
                out.append({"op": s["op"], "text": _clip(text, budget)})
                break
            out.append({"op": s["op"], "text": text})
            budget -= len(text) + 1
        return out
    before = " ".join(" ".join(s["text"].split()) for s in spans[:first])
    if len(before) > EXCERPT_BEFORE:
        cut = before[-EXCERPT_BEFORE:]
        before = "…" + cut[cut.find(" ") + 1 :] if " " in cut else "…" + cut
    out.append({"op": "equal", "text": before})
    budget = EXCERPT_AFTER
    for s in spans[first:]:
        text = " ".join(s["text"].split())
        if s["op"] == "equal" and len(text) > budget:
            out.append({"op": "equal", "text": _clip(text, max(budget, 12))})
            break
        out.append({"op": s["op"], "text": text})
        if s["op"] == "equal":
            budget -= len(text) + 1
    return out


def preview_items(redline: dict[str, Any]) -> dict[str, Any]:
    """{"items": [{severity, heading, text, spans}], "more": n, "lede": str | None}."""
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
            source = body[0] if body else (paragraphs[0] if paragraphs else None)
            items.append(
                {
                    "severity": block["tag"],
                    "heading": _clip(heading or "", 120),
                    "text": _clip(" ".join(_plain(p, ops) for p in body)) or None,
                    "spans": _excerpt(source, ops) if source else [],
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
                        "spans": _excerpt(p, ("equal", "insert", "delete")),
                    }
                )
    items.sort(key=lambda i: ORDER[i["severity"]])
    return {
        "items": items[:MAX_ITEMS],
        "more": max(0, len(items) - MAX_ITEMS),
        "lede": lede(items),
    }


def lede(items: list[dict[str, Any]]) -> str | None:
    """`Added: sustainability reporting obligations… · Removed: climate change…, damage to
    our reputation… +1 · Strengthened: "may" → "can"`. Headings are the filing's own words,
    lower-cased at the start; modal changes show the words themselves."""
    groups: dict[str, list[str]] = {}
    for it in items:
        sev = it["severity"]
        if sev in ("STRENGTHENED", "SOFTENED") and it["text"]:
            phrase = it["text"]
        else:
            h = it["heading"].rstrip(".")
            phrase = (h[:1].lower() + h[1:]) if h[:2].isupper() is False else h
            phrase = _clip(phrase, LEDE_HEADING_CHARS)
        if phrase and phrase not in groups.setdefault(sev, []):
            groups[sev].append(phrase)
    parts: list[str] = []
    for sev in sorted(groups, key=lambda s: ORDER[s]):
        phrases = groups[sev]
        shown = "; ".join(phrases[: LEDE_PER_GROUP[sev]])
        extra = len(phrases) - LEDE_PER_GROUP[sev]
        if extra > 0:
            shown += f" +{extra}"
        parts.append(f"{LEDE_LABEL[sev]}: {shown}")
    if not parts:
        return None
    return _clip(" · ".join(parts), LEDE_CHARS)
