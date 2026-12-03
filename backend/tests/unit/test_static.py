"""Flask serves the built frontend (DESIGN.md §10.1): index.html for the two routes, hashed
assets, a clear 503 when dist/ is missing, and the API untouched."""

from __future__ import annotations

from pathlib import Path

from redline.api.app import create_app


def nope():  # the API is never called in this test
    raise AssertionError("no DB access expected")


def test_serves_index_and_assets(tmp_path: Path) -> None:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><title>Redline Live</title>")
    (tmp_path / "assets" / "index-abc.js").write_text("console.log(1)")
    app = create_app(nope, start_broker=False, dist_dir=tmp_path)
    c = app.test_client()
    for path in ("/", "/filings/42"):
        r = c.get(path)
        assert r.status_code == 200 and b"Redline Live" in r.data
        assert r.headers["Cache-Control"] == "no-cache"
    r = c.get("/assets/index-abc.js")
    assert r.status_code == 200 and b"console.log" in r.data
    assert "max-age=31536000" in r.headers["Cache-Control"]
    assert c.get("/assets/missing.js").status_code == 404
    assert c.get("/healthz").data == b"ok"


def test_503_when_frontend_not_built(tmp_path: Path) -> None:
    app = create_app(nope, start_broker=False, dist_dir=tmp_path / "nope")
    r = app.test_client().get("/")
    assert r.status_code == 503 and b"npm run build" in r.data
