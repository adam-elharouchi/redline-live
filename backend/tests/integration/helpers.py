"""Synthetic EDGAR data for integration tests: small 10-Ks and submissions JSON.

No real EDGAR traffic: tests serve these through httpx.MockTransport (in-process) or a
local HTTP server (I2, where the worker runs as a subprocess).
"""

from __future__ import annotations

from typing import Any

import httpx
import psycopg

from redline.edgar.client import EdgarClient

UA = "RedlineLive/1.0 (test@redline.test)"
CIK = "0001045810"
CUR = "0001045810-26-000021"
PRIOR = "0001045810-25-000023"
CUR_DOC = "nvda-20260125.htm"
PRIOR_DOC = "nvda-20250126.htm"


def ten_k(year: int) -> str:
    """A minimal 10-K that passes the parser and the §5.5 content check."""
    paras = "".join(
        f"<p>Risk paragraph {i} for fiscal {year}: our results could be adversely affected.</p>"
        for i in range(14)
    )
    return (
        '<?xml version="1.0" encoding="utf-8"?><html><body>'
        "<p>Item 1A. Risk Factors 12</p><p>Item 1B. Unresolved Staff Comments 30</p>"
        '<p style="font-weight:700">Item 1A. Risk Factors</p>'
        f"{paras}{'<p>' + 'More detail on these risks. ' * 80 + '</p>'}"
        "<p>Item 1B. Unresolved Staff Comments</p><p>None.</p></body></html>"
    )


def submissions(filings: list[dict[str, str]]) -> dict[str, Any]:
    """Column-oriented `filings.recent`, as EDGAR serves it."""
    keys = {
        "accessionNumber": "accession",
        "form": "form",
        "filingDate": "date",
        "acceptanceDateTime": "accepted",
        "primaryDocument": "doc",
        "reportDate": "report",
    }
    return {"filings": {"recent": {k: [f[v] for f in filings] for k, v in keys.items()}}}


NVDA_FILINGS = [
    {
        "accession": CUR,
        "form": "10-K",
        "date": "2026-02-25",
        "accepted": "2026-02-25T21:36:12.000Z",
        "doc": CUR_DOC,
        "report": "2026-01-25",
    },
    {
        "accession": "0001045810-25-000100",
        "form": "8-K",
        "date": "2025-11-19",
        "accepted": "2025-11-19T21:20:00.000Z",
        "doc": "a.htm",
        "report": "",
    },
    {
        "accession": PRIOR,
        "form": "10-K",
        "date": "2025-02-26",
        "accepted": "2025-02-26T21:40:00.000Z",
        "doc": PRIOR_DOC,
        "report": "2025-01-26",
    },
]


def mock_client(subs: dict[str, Any], docs: dict[str, str] | None = None) -> EdgarClient:
    docs = docs or {}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.startswith("/submissions/"):
            return httpx.Response(200, json=subs)
        for name, html in docs.items():
            if path.endswith(name):
                return httpx.Response(200, text=html)
        return httpx.Response(404)

    return EdgarClient(UA, transport=httpx.MockTransport(handler))


def add_company(conn: psycopg.Connection, mark: str | None = None) -> int:
    row = conn.execute(
        """
        INSERT INTO companies (ticker, cik, name, high_water_accession, high_water_accepted_at)
        VALUES ('NVDA', %s, 'NVIDIA CORP', %s, %s) RETURNING id
        """,
        (CIK, "mark" if mark else None, mark),
    ).fetchone()
    conn.commit()
    assert row is not None
    return int(row["id"])


def seed_documents(conn: psycopg.Connection) -> None:
    """Pre-fill the shared documents cache so the worker never fetches a document."""
    for accession, year in ((CUR, 2026), (PRIOR, 2025)):
        conn.execute(
            "INSERT INTO documents (accession_number, cik, document_url, raw_html) "
            "VALUES (%s, %s, 'test', %s)",
            (accession, CIK, ten_k(year)),
        )
    conn.commit()


def count(conn: psycopg.Connection, sql: str, *params: object) -> int:
    row = conn.execute(f"SELECT count(*) AS n FROM ({sql}) q", params).fetchone()
    assert row is not None
    return int(row["n"])
