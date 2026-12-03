"""The desk (ADR-0009): the brief is built from the redline alone, the request is validated,
the conversation keeps role alternation, and the route streams or refuses cleanly."""

from __future__ import annotations

import json
from contextlib import contextmanager
from typing import Any

import pytest

from redline.api import desk
from redline.api.app import create_app


def span(op: str, text: str) -> dict[str, Any]:
    return {"op": op, "text": text}


FILING = {
    "id": 7,
    "ticker": "TRMB",
    "company": "TRIMBLE INC.",
    "form": "10-K",
    "accepted_at": "2026-02-25T21:20:00+00:00",
}
PRIOR = {"form": "10-K", "accepted_at": "2025-04-25T20:00:00+00:00", "accession": "x"}
REDLINE = {
    "counts": {"added": 1, "removed": 1, "softened": 0, "strengthened": 1, "reworded": 4},
    "blocks": [
        {
            "heading": "Tariffs may raise our costs",
            "tag": "NEW RISK",
            "paragraphs": [
                {
                    "kind": "heading",
                    "tag": None,
                    "note": None,
                    "spans": [span("insert", "Tariffs may raise our costs")],
                },
                {
                    "kind": "body",
                    "tag": None,
                    "note": None,
                    "spans": [
                        span(
                            "insert", "New tariffs on imports could raise the cost of our products."
                        )
                    ],
                },
                {
                    "kind": "body",
                    "tag": None,
                    "note": None,
                    "spans": [span("insert", "Second paragraph.")],
                },
                {
                    "kind": "body",
                    "tag": None,
                    "note": None,
                    "spans": [span("insert", "Third paragraph, not in the brief.")],
                },
            ],
        },
        {
            "heading": "Competition",
            "tag": None,
            "paragraphs": [
                {
                    "kind": "body",
                    "tag": "REWORDED",
                    "note": None,
                    "spans": [span("delete", "a"), span("insert", "the"), span("equal", "market")],
                },
                {
                    "kind": "body",
                    "tag": "STRENGTHENED",
                    "note": '"may" → "can"',
                    "spans": [
                        span("equal", "Such competition"),
                        span("delete", "may"),
                        span("insert", "can"),
                        span("equal", "reduce prices."),
                    ],
                },
            ],
        },
        {
            "heading": "Climate change could harm us",
            "tag": "REMOVED",
            "paragraphs": [
                {
                    "kind": "heading",
                    "tag": None,
                    "note": None,
                    "spans": [span("delete", "Climate change could harm us")],
                },
                {
                    "kind": "body",
                    "tag": None,
                    "note": None,
                    "spans": [span("delete", "We face climate risk.")],
                },
            ],
        },
    ],
}


def test_brief_lists_tagged_changes_in_order_without_reworded() -> None:
    text = desk.brief(FILING, PRIOR, REDLINE)
    assert text.startswith(
        "TRIMBLE INC. (TRMB), 10-K accepted 2026-02-25, compared with the 10-K of 2025-04-25."
    )
    assert "Counts: 1 NEW RISK, 1 REMOVED, 0 SOFTENED, 1 STRENGTHENED, 4 REWORDED." in text
    i_new = text.index("NEW RISK: Tariffs may raise our costs")
    i_str = text.index('STRENGTHENED ("may" → "can"), under: Competition')
    i_rem = text.index("REMOVED: Climate change could harm us")
    assert i_new < i_str < i_rem
    assert "Such competition [-may-] {+can+} reduce prices." in text
    assert "New tariffs on imports" in text and "Second paragraph." in text
    assert "Third paragraph" not in text  # BLOCK_PARAGRAPHS
    assert "REWORDED, under" not in text and "the market" not in text


def test_brief_without_prior_or_changes() -> None:
    quiet = {
        "counts": {"added": 0, "removed": 0, "softened": 0, "strengthened": 0, "reworded": 2},
        "blocks": [
            {
                "heading": "A",
                "tag": None,
                "paragraphs": [
                    {"kind": "body", "tag": "REWORDED", "note": None, "spans": [span("equal", "x")]}
                ],
            }
        ],
    }
    text = desk.brief(FILING, None, quiet)
    assert "compared with" not in text
    assert "No change in meaning this year" in text


def test_brief_is_capped() -> None:
    big = {
        "counts": REDLINE["counts"],
        "blocks": [
            {
                "heading": f"Risk {i}",
                "tag": "NEW RISK",
                "paragraphs": [
                    {
                        "kind": "body",
                        "tag": None,
                        "note": None,
                        "spans": [span("insert", "word " * 200)],
                    }
                ],
            }
            for i in range(200)
        ],
    }
    text = desk.brief(FILING, None, big)
    assert len(text) <= desk.BRIEF_CHARS + 60
    assert text.endswith("(brief cut here: more changes follow)")


def test_windowed_keeps_the_mark_of_a_long_paragraph() -> None:
    spans = [
        span("equal", "lead " * 300),
        span("delete", "will"),
        span("insert", "may"),
        span("equal", "tail " * 300),
    ]
    out = desk._windowed(spans, 200)
    assert "[-will-] {+may+}" in out
    assert out.startswith("…") and out.endswith("…") and len(out) <= 205


@pytest.mark.parametrize(
    "body, message",
    [
        (None, "JSON object"),
        ({"question": "x", "position": "hedged"}, "position must be"),
        ({"question": "x", "risk": "yolo"}, "risk must be"),
        ({"question": "   "}, "Ask a question"),
        ({"question": "x" * 1501}, "under 1500"),
        ({"question": "x", "history": [{"role": "system", "content": "y"}]}, "history must be"),
    ],
)
def test_parse_request_rejects(body: Any, message: str) -> None:
    with pytest.raises(desk.DeskRequestError, match=message):
        desk.parse_request(body)


def test_parse_request_defaults_and_history_cap() -> None:
    history = [
        {"role": "user", "content": f"q{i}"}
        if i % 2 == 0
        else {"role": "assistant", "content": f"a{i}"}
        for i in range(40)
    ]
    req = desk.parse_request({"question": " What changed? ", "history": history})
    assert req["position"] == "none" and req["risk"] == "medium"
    assert req["question"] == "What changed?"
    assert len(req["history"]) == desk.MAX_HISTORY_TURNS * 2
    assert req["history"][0]["content"] == "q24"


def test_messages_open_with_the_brief_and_alternate() -> None:
    req = {
        "position": "long",
        "risk": "low",
        "question": "And now?",
        "history": [
            {"role": "assistant", "content": "stray"},
            {"role": "user", "content": "first"},
            {"role": "user", "content": "second"},
            {"role": "assistant", "content": "answer"},
        ],
    }
    msgs = desk.messages_for(req, "THE BRIEF")
    assert [m["role"] for m in msgs] == ["user", "assistant", "user"]
    assert msgs[0]["content"].startswith(
        "BRIEF\nTHE BRIEF\n\nReader's position in the stock: long. Risk tolerance: low."
    )
    assert msgs[0]["content"].endswith("first\n\nsecond")
    assert msgs[2]["content"] == "And now?"
    first_only = desk.messages_for({**req, "history": []}, "B")
    assert len(first_only) == 1 and first_only[0]["content"].endswith("And now?")


# ---------- the route ----------


class FakeStream:
    def __init__(self, chunks: list[str], stop_reason: str = "end_turn") -> None:
        self.text_stream = iter(chunks)
        self.stop_reason = stop_reason

    def get_final_message(self) -> Any:
        return type("Final", (), {"stop_reason": self.stop_reason})()


class FakeClient:
    def __init__(self, chunks: list[str], stop_reason: str = "end_turn") -> None:
        self.calls: list[dict[str, Any]] = []
        self._chunks, self._stop = chunks, stop_reason
        outer = self

        class Messages:
            @contextmanager
            def stream(self, **kwargs: Any):
                outer.calls.append(kwargs)
                yield FakeStream(outer._chunks, outer._stop)

        self.beta = type("Beta", (), {"messages": Messages()})()


class FakeConn:
    """A connection whose redline_for lookups are answered from a dict."""

    def __init__(self, found: bool) -> None:
        self.found = found

    def __enter__(self) -> FakeConn:
        return self

    def __exit__(self, *a: Any) -> None:
        pass


def app_with(monkeypatch: pytest.MonkeyPatch, client: Any, found: bool = True) -> Any:
    monkeypatch.setattr(
        "redline.api.app.redline_for",
        lambda conn, fid: (
            {"filing": FILING, "prior": PRIOR, "redline": REDLINE, "computed_at": "t"}
            if found
            else None
        ),
    )
    return create_app(lambda: FakeConn(found), start_broker=False, desk_client=client).test_client()


class FakeResponse:
    def __init__(self, status: int, lines: list[str]) -> None:
        self.status_code, self._lines = status, lines

    def iter_lines(self):
        yield from self._lines


class FakeHttp:
    """An httpx.Client double: records the request, answers with scripted SSE lines."""

    def __init__(self, status: int, lines: list[str]) -> None:
        self.calls: list[dict[str, Any]] = []
        self._res = FakeResponse(status, lines)

    @contextmanager
    def stream(self, method: str, url: str, **kwargs: Any):
        self.calls.append({"method": method, "url": url, **kwargs})
        yield self._res


def sse(obj: Any) -> str:
    return "data: " + json.dumps(obj)


def test_route_503_without_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("DESK_MODEL", raising=False)
    c = app_with(monkeypatch, FakeClient([]))
    assert c.get("/api/desk").get_json() == {
        "available": False,
        "provider": None,
        "model": "gemini-2.5-flash",
    }
    r = c.post("/api/filings/7/desk", json={"question": "x"})
    assert r.status_code == 503


def test_route_streams_the_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setenv("DESK_MODEL", "claude-test")
    fake = FakeClient(["Tariffs ", "are new."])
    c = app_with(monkeypatch, fake)
    assert c.get("/api/desk").get_json() == {
        "available": True,
        "provider": "anthropic",
        "model": "claude-test",
    }
    r = c.post(
        "/api/filings/7/desk",
        json={"question": "What is new?", "position": "short", "risk": "high"},
    )
    assert r.status_code == 200 and r.mimetype == "text/plain"
    assert r.get_data(as_text=True) == "Tariffs are new."
    call = fake.calls[0]
    assert call["model"] == "claude-test" and call["fallbacks"] == "default"
    assert call["messages"][0]["content"].startswith("BRIEF\nTRIMBLE INC. (TRMB)")
    assert "position in the stock: short. Risk tolerance: high." in call["messages"][0]["content"]
    assert call["messages"][-1]["content"].endswith("What is new?")


def test_gemini_wins_and_streams_sse(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "g-key")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "a-key")
    monkeypatch.delenv("DESK_MODEL", raising=False)
    http = FakeHttp(
        200,
        [
            sse({"candidates": [{"content": {"parts": [{"text": "Tariffs "}]}}]}),
            "",
            "event: ping",
            sse(
                {
                    "candidates": [
                        {"content": {"parts": [{"text": "are new."}]}, "finishReason": "STOP"}
                    ]
                }
            ),
        ],
    )
    monkeypatch.setattr(
        "redline.api.app.redline_for",
        lambda conn, fid: {
            "filing": FILING,
            "prior": PRIOR,
            "redline": REDLINE,
            "computed_at": "t",
        },
    )
    c = create_app(lambda: FakeConn(True), start_broker=False, desk_http=http).test_client()
    assert c.get("/api/desk").get_json() == {
        "available": True,
        "provider": "gemini",
        "model": "gemini-2.5-flash",
    }
    history = [{"role": "user", "content": "Earlier?"}, {"role": "assistant", "content": "Yes."}]
    r = c.post(
        "/api/filings/7/desk",
        json={"question": "What is new?", "position": "long", "history": history},
    )
    assert r.status_code == 200 and r.get_data(as_text=True) == "Tariffs are new."
    call = http.calls[0]
    assert call["url"].endswith("/models/gemini-2.5-flash:streamGenerateContent?alt=sse")
    assert call["headers"] == {"x-goog-api-key": "g-key"}
    body = call["json"]
    assert body["system_instruction"]["parts"][0]["text"] == desk.SYSTEM
    assert [m["role"] for m in body["contents"]] == ["user", "model", "user"]
    assert body["contents"][0]["parts"][0]["text"].startswith("BRIEF\nTRIMBLE INC. (TRMB)")
    assert body["contents"][2]["parts"][0]["text"] == "What is new?"


def test_gemini_errors_and_blocks_are_plain_text(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "g-key")
    req = desk.parse_request({"question": "x"})
    assert list(desk.stream_gemini(FakeHttp(403, []), req, "B")) == [
        "The desk could not answer (Gemini returned HTTP 403)."
    ]
    blocked = FakeHttp(200, [sse({"promptFeedback": {"blockReason": "SAFETY"}, "candidates": []})])
    assert list(desk.stream_gemini(blocked, req, "B")) == [desk.DECLINED]


def test_route_notes_a_refusal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    c = app_with(monkeypatch, FakeClient([], stop_reason="refusal"))
    r = c.post("/api/filings/7/desk", json={"question": "x"})
    assert "The desk declined this question." in r.get_data(as_text=True)


def test_route_400_and_404(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    assert (
        app_with(monkeypatch, FakeClient([]))
        .post("/api/filings/7/desk", json={"risk": "none"})
        .status_code
        == 400
    )
    assert (
        app_with(monkeypatch, FakeClient([]), found=False)
        .post("/api/filings/7/desk", json={"question": "x"})
        .status_code
        == 404
    )
