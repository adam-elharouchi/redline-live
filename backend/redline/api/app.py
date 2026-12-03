"""Flask API: feed snapshot, redlines and the SSE stream (DESIGN.md §8, ADR-0005).

    GET /api/feed?replay=<run>            rows + last_event_id from one snapshot (§8.3)
    GET /api/filings/<id>                 feed row + diffs.result JSON
    GET /api/filings/<id>/preview         the hover preview: a few lines of what changed
    GET /api/desk                         {available, model}: is the desk configured (ADR-0009)
    POST /api/filings/<id>/desk           the desk: streams a plain-text answer to a question
                                          about this filing's redline, for a stated position
                                          and risk tolerance. 503 without GEMINI_API_KEY or
                                          ANTHROPIC_API_KEY.
    GET /api/stream?after=<id>&replay=<run>
                                          SSE. `Last-Event-ID` (reconnect) wins over `after`.
                                          Replays every event after the cursor, then live.
                                          `: connected` first, then `: ping` every
                                          PING_INTERVAL_S (§8.4).
                                          `event: reset` once for an unusable cursor (§8.3).
    GET /healthz                          200 "ok" (keep-awake ping target, §10.2)
    GET /, /filings/<id>                  the built frontend's index.html (§10.1)
    GET /assets/<file>                    hashed build assets, cached for a year

One `EventBroker` per process (ADR-0007: one gunicorn process). Each open stream holds a
gthread thread, so viewers ≤ threads (§8.6).
"""

from __future__ import annotations

import encodings.idna  # noqa: F401  # werkzeug needs the codec; importing it lazily from a
import json  # request thread while the broker thread boots raised "unknown encoding: idna"
import os
import queue
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import psycopg
from flask import Flask, Response, abort, jsonify, request, send_from_directory, stream_with_context

from redline.api import desk
from redline.api.broker import LIVE, Event, EventBroker, Subscriber, events_after
from redline.api.feed import feed_snapshot, redline_for
from redline.api.preview import preview_items
from redline.config import BACKEND_DIR
from redline.db.connection import connect

# The built frontend (DESIGN.md §10.1: Flask serves it). FRONTEND_DIST overrides the default.
DEFAULT_DIST = BACKEND_DIR.parent / "frontend" / "dist"

PING_INTERVAL_S = 20.0  # §8.4


def sse(event: Event) -> str:
    return f"id: {event.id}\nevent: filing\ndata: {json.dumps(event.to_json())}\n\n"


RESET = "event: reset\ndata: {}\n\n"
PING = ": ping\n\n"
# First frame on every stream: the browser's EventSource fires `onopen` only once a byte
# arrives (proxies hold the headers back too), and the bar would read RECONNECTING… until
# the first event or ping. A comment is ignored by the client.
CONNECTED = ": connected\n\n"


def cursor_is_usable(conn: psycopg.Connection, after: int, replay_run_id: int | None) -> bool:
    """§8.3: a cursor below the smallest stored id (events were deleted under it) or in a
    deleted replay run can't be resumed: the browser must refetch the snapshot."""
    if replay_run_id is not None:
        run = conn.execute("SELECT 1 FROM replay_runs WHERE id = %s", (replay_run_id,)).fetchone()
        if run is None:
            return False
    if after <= 0:
        return True
    row = conn.execute("SELECT min(id) AS m FROM events").fetchone()
    smallest = row["m"] if row else None
    # `after` may equal the last id ever deleted + anything; only an id *below* every stored
    # event means history under it is gone. An empty table or after ≥ min is fine.
    return smallest is None or after >= smallest - 1


def stream_events(
    connect_fn: Callable[[], psycopg.Connection],
    broker: EventBroker,
    after: int,
    replay_run_id: int | None,
    *,
    ping_interval: float = PING_INTERVAL_S,
    max_events: int | None = None,
    stop: Callable[[], bool] | None = None,
) -> Iterator[str]:
    """The SSE body. Subscribe FIRST, then read the missed events, then drain the queue:
    anything committed during the read reaches the queue too and is dropped by id (I8).

    `max_events` and `stop` exist for tests; production streams run until the client leaves.
    """
    sub: Subscriber = broker.subscribe(replay_run_id)
    sent = 0
    try:
        with connect_fn() as conn:
            if not cursor_is_usable(conn, after, replay_run_id):
                yield RESET
                return
            missed = events_after(conn, after, replay_run_id)
        yield CONNECTED
        last = after
        for event in missed:
            yield sse(event)
            last, sent = event.id, sent + 1
            if max_events is not None and sent >= max_events:
                return
        next_ping = time.monotonic() + ping_interval
        while not (stop and stop()):
            timeout = max(0.0, next_ping - time.monotonic())
            try:
                event = sub.queue.get(timeout=min(timeout, 1.0))
            except queue.Empty:
                if time.monotonic() >= next_ping:
                    yield PING
                    next_ping = time.monotonic() + ping_interval
                continue
            if event.id <= last:
                continue  # already sent from the catch-up read
            yield sse(event)
            last, sent = event.id, sent + 1
            if max_events is not None and sent >= max_events:
                return
    finally:
        broker.unsubscribe(sub)


def _replay_arg() -> int | None:
    raw = request.args.get("replay")
    if raw in (None, ""):
        return LIVE
    try:
        return int(raw)
    except ValueError:
        abort(400, "replay must be an integer run id")


def create_app(
    connect_fn: Callable[[], psycopg.Connection] | None = None,
    broker: EventBroker | None = None,
    start_broker: bool = True,
    dist_dir: Path | None = None,
    desk_client: Any | None = None,
    desk_http: Any | None = None,
) -> Flask:
    connect_fn = connect_fn or connect
    broker = broker or EventBroker(connect_fn)
    dist = dist_dir or Path(os.environ.get("FRONTEND_DIST", str(DEFAULT_DIST)))
    app = Flask("redline", static_folder=None)
    app.config["BROKER"] = broker
    app.config["CONNECT"] = connect_fn
    app.config["DESK_CLIENT"] = desk_client  # built on first use unless injected (tests)
    app.config["DESK_HTTP"] = desk_http  # httpx client for Gemini, same rule
    if start_broker:
        broker.start()

    @app.get("/healthz")
    def healthz() -> Any:
        return "ok"

    @app.get("/")
    @app.get("/filings/<int:_filing_id>")
    def index(_filing_id: int | None = None) -> Any:
        if not (dist / "index.html").is_file():
            return Response("frontend not built: run `npm run build` in frontend/", 503)
        resp = send_from_directory(dist, "index.html", max_age=0)
        resp.headers["Cache-Control"] = "no-cache"
        return resp

    @app.get("/assets/<path:filename>")
    def assets(filename: str) -> Any:
        return send_from_directory(dist / "assets", filename, max_age=60 * 60 * 24 * 365)

    @app.get("/api/feed")
    def feed() -> Any:
        replay_run_id = _replay_arg()
        with connect_fn() as conn:
            snapshot = feed_snapshot(conn, replay_run_id)
        if replay_run_id is not None and snapshot["replay"] is None:
            abort(404, "no such replay run")  # deleted by cleanup (§12 row 11)
        return jsonify(snapshot)

    @app.get("/api/filings/<int:filing_id>")
    def filing(filing_id: int) -> Any:
        with connect_fn() as conn:
            data = redline_for(conn, filing_id)
        if data is None:
            abort(404)
        return jsonify(data)

    @app.get("/api/filings/<int:filing_id>/preview")
    def preview(filing_id: int) -> Any:
        with connect_fn() as conn:
            data = redline_for(conn, filing_id)
        if data is None:
            abort(404)
        redline = data["redline"]
        return jsonify(
            {
                "filing": data["filing"],
                "prior": data["prior"],
                "preview": None if redline is None else preview_items(redline),
            }
        )

    @app.get("/api/desk")
    def desk_status() -> Any:
        return jsonify(
            {
                "available": desk.desk_available(),
                "provider": desk.provider(),
                "model": desk.desk_model(),
            }
        )

    @app.post("/api/filings/<int:filing_id>/desk")
    def desk_ask(filing_id: int) -> Any:
        if not desk.desk_available():
            abort(503, "The desk is offline: no GEMINI_API_KEY or ANTHROPIC_API_KEY is set.")
        try:
            req = desk.parse_request(request.get_json(silent=True))
        except desk.DeskRequestError as e:
            abort(400, str(e))
        with connect_fn() as conn:
            data = redline_for(conn, filing_id)
        if data is None or data["redline"] is None:
            abort(404, "No redline for this filing yet.")
        brief_text = desk.brief(data["filing"], data["prior"], data["redline"])
        if desk.provider() == "gemini":
            if app.config["DESK_HTTP"] is None:
                import httpx

                app.config["DESK_HTTP"] = httpx.Client()
            body = desk.stream_gemini(app.config["DESK_HTTP"], req, brief_text)
        else:
            if app.config["DESK_CLIENT"] is None:
                import anthropic  # the SDK loads only when the desk is used

                app.config["DESK_CLIENT"] = anthropic.Anthropic()
            body = desk.stream_anthropic(app.config["DESK_CLIENT"], req, brief_text)
        return Response(
            stream_with_context(body),
            mimetype="text/plain",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.get("/api/stream")
    def stream() -> Any:
        raw = request.headers.get("Last-Event-ID") or request.args.get("after", "0")
        try:
            after = int(raw)
        except ValueError:
            abort(400, "after / Last-Event-ID must be an integer")
        body = stream_events(connect_fn, broker, after, _replay_arg())
        return Response(
            body,
            mimetype="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    return app


app = None  # gunicorn: `redline.api.app:create_app()` (one process, ADR-0007)
