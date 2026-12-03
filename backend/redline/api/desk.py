"""The desk (ADR-0009): a reader asks about one filing's redline, with their position and risk
tolerance stated, and a model answers from the filing's changes alone: Gemini when
GEMINI_API_KEY is set, else Claude when ANTHROPIC_API_KEY is set.

This module shapes the request: the brief of what changed (pure, from diffs.result JSON), the
system prompt, the validation of what the browser sends, and the streamed answer. It never
touches the redline itself: severity stays rule-based (CLAUDE.md, docs/severity.md); the desk
reads the marks, it does not make them.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from typing import Any

DEFAULT_MODELS = {"gemini": "gemini-2.5-flash", "anthropic": "claude-opus-5-5"}
GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
POSITIONS = ("none", "long", "short")
RISKS = ("low", "medium", "high")
MAX_QUESTION_CHARS = 1500
MAX_HISTORY_TURNS = 8
BRIEF_CHARS = 28_000  # the whole brief, roughly 7k tokens
PARAGRAPH_CHARS = 700  # one changed paragraph, as rendered with its marks
BLOCK_PARAGRAPHS = 2  # of a NEW RISK / REMOVED block

SYSTEM = """You are the desk at Redline, a wire service that redlines SEC 10-K risk factors \
(Item 1A) against the prior year's filing. A reader is asking about one company's redline. \
You have the filing's changes in the brief below, each tagged by a fixed rule: NEW RISK (a \
risk block added this year), REMOVED (a block gone), SOFTENED (hedging language weakened, e.g. \
"will" → "may"), STRENGTHENED (the reverse), REWORDED (no change in meaning; not in the brief).

Answer from the brief only. Quote the filing's own words, short, when they carry the point. If \
the brief does not support an answer, say so in one line; never invent a change, a number, a \
price, or a fact about the market. You do not know the share price, the sector, or the news.

The reader states a position in the stock (none, long, short) and a risk tolerance (low, \
medium, high). Read the changes through that lens: what a holder, a short, or an onlooker \
would weigh, and which changes matter at their tolerance. Say what to watch for and what would \
confirm or weaken the reading. Give no trade instruction, no target, no "buy" or "sell": you \
are a reader of filings, not a licensed adviser, and the reader decides.

Write wire-service terse: plain words, short paragraphs, no headings, no bullet lists, no \
markdown, no preamble, no closing offer. Three short paragraphs at most unless the reader asks \
for more. Name a change by its tag and the risk's heading."""


def provider() -> str | None:
    """Which model answers: "gemini" (GEMINI_API_KEY), else "anthropic" (ANTHROPIC_API_KEY),
    else None and the UI shows `DESK OFFLINE`."""
    if os.environ.get("GEMINI_API_KEY"):
        return "gemini"
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "anthropic"
    return None


def desk_model() -> str:
    return os.environ.get("DESK_MODEL") or DEFAULT_MODELS[provider() or "gemini"]


def desk_available() -> bool:
    return provider() is not None


# ---------- the brief ----------


def _marked(spans: list[dict[str, Any]]) -> str:
    """A paragraph with its marks as text: [-deleted-] and {+inserted+}."""
    out: list[str] = []
    for s in spans:
        t = s["text"].strip()
        if not t:
            continue
        if s["op"] == "delete":
            out.append(f"[-{t}-]")
        elif s["op"] == "insert":
            out.append(f"{{+{t}+}}")
        else:
            out.append(t)
    return " ".join(out)


def _plain(spans: list[dict[str, Any]]) -> str:
    return " ".join(s["text"].strip() for s in spans if s["text"].strip())


def _clip(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:·") + "…"


def _windowed(spans: list[dict[str, Any]], limit: int) -> str:
    """A changed paragraph clipped around its first mark, so long paragraphs keep the change."""
    marked = _marked(spans)
    if len(marked) <= limit:
        return marked
    first = min(
        (i for i in (marked.find("[-"), marked.find("{+")) if i >= 0),
        default=0,
    )
    start = max(0, first - limit // 4)
    if start > 0:
        start = marked.find(" ", start) + 1
    window = marked[start : start + limit]
    window = window.rsplit(" ", 1)[0] if len(marked) > start + limit else window
    return ("…" if start > 0 else "") + window + ("…" if start + limit < len(marked) else "")


def brief(filing: dict[str, Any], prior: dict[str, Any] | None, redline: dict[str, Any]) -> str:
    """What changed, as text for the model: the counts, then every tagged change in filing
    order. REWORDED paragraphs are left out (no change in meaning). Capped at BRIEF_CHARS."""
    c = redline["counts"]
    head = [
        f"{filing['company']} ({filing['ticker']}), {filing['form']} accepted "
        f"{filing['accepted_at'][:10]}"
        + (f", compared with the {prior['form']} of {prior['accepted_at'][:10]}" if prior else "")
        + ".",
        f"Counts: {c['added']} NEW RISK, {c['removed']} REMOVED, {c['softened']} SOFTENED, "
        f"{c['strengthened']} STRENGTHENED, {c['reworded']} REWORDED.",
        "",
    ]
    lines: list[str] = []
    for b in redline["blocks"]:
        heading = b["heading"] or "(no heading)"
        if b["tag"] is not None:
            lines.append(f"{b['tag']}: {heading}")
            body = [p for p in b["paragraphs"] if p["kind"] != "heading"][:BLOCK_PARAGRAPHS]
            for p in body:
                lines.append("  " + _clip(_plain(p["spans"]), PARAGRAPH_CHARS))
            lines.append("")
            continue
        for p in b["paragraphs"]:
            if p["tag"] in (None, "REWORDED"):
                continue
            note = f" ({p['note']})" if p["note"] else ""
            lines.append(f"{p['tag']}{note}, under: {heading}")
            lines.append("  " + _windowed(p["spans"], PARAGRAPH_CHARS))
            lines.append("")
    if not lines:
        lines = ["No change in meaning this year: only rewording, if anything.", ""]
    text = "\n".join(head + lines)
    if len(text) > BRIEF_CHARS:
        text = text[:BRIEF_CHARS].rsplit("\n", 1)[0] + "\n\n(brief cut here: more changes follow)"
    return text


# ---------- the request ----------


class DeskRequestError(ValueError):
    """The browser sent something the desk cannot take; the message is for the reader."""


def parse_request(body: Any) -> dict[str, Any]:
    if not isinstance(body, dict):
        raise DeskRequestError("A JSON object is required.")
    position = body.get("position", "none")
    risk = body.get("risk", "medium")
    question = body.get("question")
    history = body.get("history", [])
    if position not in POSITIONS:
        raise DeskRequestError("position must be none, long or short.")
    if risk not in RISKS:
        raise DeskRequestError("risk must be low, medium or high.")
    if not isinstance(question, str) or not question.strip():
        raise DeskRequestError("Ask a question.")
    if len(question) > MAX_QUESTION_CHARS:
        raise DeskRequestError(f"Keep the question under {MAX_QUESTION_CHARS} characters.")
    if not isinstance(history, list) or any(
        not isinstance(t, dict)
        or t.get("role") not in ("user", "assistant")
        or not isinstance(t.get("content"), str)
        or not t["content"].strip()
        for t in history
    ):
        raise DeskRequestError("history must be a list of {role, content} turns.")
    return {
        "position": position,
        "risk": risk,
        "question": question.strip(),
        "history": [
            {"role": t["role"], "content": t["content"].strip()}
            for t in history[-MAX_HISTORY_TURNS * 2 :]
        ],
    }


def messages_for(req: dict[str, Any], brief_text: str) -> list[dict[str, Any]]:
    """The conversation: the brief and the reader's profile open the first user turn, so the
    model reads the filing before any question; later turns carry only the words."""
    profile = f"Reader's position in the stock: {req['position']}. Risk tolerance: {req['risk']}."
    first = f"BRIEF\n{brief_text}\n\n{profile}"
    turns: list[dict[str, Any]] = []
    history = req["history"]
    # Keep role alternation: drop a leading assistant turn and collapse doubles.
    for t in history:
        if not turns and t["role"] == "assistant":
            continue
        if turns and turns[-1]["role"] == t["role"]:
            turns[-1]["content"] += "\n\n" + t["content"]
            continue
        turns.append(dict(t))
    if turns and turns[-1]["role"] == "user":
        turns[-1]["content"] += "\n\n" + req["question"]
    else:
        turns.append({"role": "user", "content": req["question"]})
    turns[0]["content"] = first + "\n\n" + turns[0]["content"]
    return turns


DECLINED = "\n\nThe desk declined this question."


def stream_gemini(http: Any, req: dict[str, Any], brief_text: str) -> Iterator[str]:
    """Yield the answer's text as Gemini streams it (generateContent over SSE). `http` is an
    httpx.Client (or a test double with the same `stream(...)` shape)."""
    body = {
        "system_instruction": {"parts": [{"text": SYSTEM}]},
        "contents": [
            {
                "role": "model" if m["role"] == "assistant" else "user",
                "parts": [{"text": m["content"]}],
            }
            for m in messages_for(req, brief_text)
        ],
        "generationConfig": {"maxOutputTokens": 2048, "temperature": 0.4},
    }
    url = f"{GEMINI_BASE}/models/{desk_model()}:streamGenerateContent?alt=sse"
    headers = {"x-goog-api-key": os.environ.get("GEMINI_API_KEY", "")}
    with http.stream("POST", url, headers=headers, json=body, timeout=120.0) as res:
        if res.status_code != 200:
            yield f"The desk could not answer (Gemini returned HTTP {res.status_code})."
            return
        finish = None
        for line in res.iter_lines():
            if not line.startswith("data:"):
                continue
            try:
                chunk = json.loads(line[5:].strip())
            except ValueError:
                continue
            for cand in chunk.get("candidates", []):
                finish = cand.get("finishReason", finish)
                for part in cand.get("content", {}).get("parts", []):
                    if part.get("text"):
                        yield part["text"]
            if "promptFeedback" in chunk and chunk["promptFeedback"].get("blockReason"):
                finish = "SAFETY"
    if finish in ("SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST"):
        yield DECLINED


def stream_anthropic(client: Any, req: dict[str, Any], brief_text: str) -> Iterator[str]:
    """Yield the answer's text as it arrives. `client` is an anthropic.Anthropic (or a test
    double with the same `beta.messages.stream` shape)."""
    with client.beta.messages.stream(
        model=desk_model(),
        max_tokens=2048,
        system=SYSTEM,
        messages=messages_for(req, brief_text),
        output_config={"effort": "low"},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    ) as stream:
        yield from stream.text_stream
        final = stream.get_final_message()
    if final.stop_reason == "refusal":
        yield DECLINED
