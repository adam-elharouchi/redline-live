"""Pure helpers for EDGAR submissions JSON (DESIGN.md §2, §3.5). No network, no DB."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from redline.config import edgar_data_base, edgar_www_base


# Base URLs come from config (EDGAR_DATA_BASE / EDGAR_WWW_BASE), so tests can point the
# poller and worker at a local server. Defaults are the real SEC hosts.
def submissions_url(cik: str) -> str:
    return f"{edgar_data_base()}/submissions/CIK{cik}.json"


def tickers_url() -> str:
    return f"{edgar_www_base()}/files/company_tickers.json"


def older_filings_url(name: str) -> str:
    return f"{edgar_data_base()}/submissions/{name}"


@dataclass(frozen=True)
class Filing:
    accession: str  # with dashes, e.g. 0001045810-26-000012 (DESIGN.md §3.2)
    form: str
    filing_date: str  # YYYY-MM-DD
    acceptance_datetime: str  # ISO timestamp as EDGAR reports it
    primary_document: str
    report_date: str

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


def pad_cik(cik: int | str) -> str:
    return str(int(cik)).zfill(10)


def normalize_accession(accession: str) -> str:
    """Return the dashed form 0001045810-26-000012 from either form."""
    digits = accession.replace("-", "").strip()
    if len(digits) != 18 or not digits.isdigit():
        raise ValueError(f"not an accession number: {accession!r}")
    return f"{digits[:10]}-{digits[10:12]}-{digits[12:]}"


def document_url(cik: int | str, filing: Filing) -> str:
    nodash = filing.accession.replace("-", "")
    return f"{edgar_www_base()}/Archives/edgar/data/{int(cik)}/{nodash}/{filing.primary_document}"


def ticker_to_cik(tickers_json: dict[str, Any]) -> dict[str, str]:
    """company_tickers.json → {TICKER: 10-digit CIK}."""
    return {str(row["ticker"]).upper(): pad_cik(row["cik_str"]) for row in tickers_json.values()}


def filings_from_columns(block: dict[str, Any]) -> list[Filing]:
    """A column-oriented filings block (`filings.recent`, or an older-filings file)."""
    rows = zip(
        block["accessionNumber"],
        block["form"],
        block["filingDate"],
        block["acceptanceDateTime"],
        block["primaryDocument"],
        block["reportDate"],
        strict=True,
    )
    return [
        Filing(normalize_accession(acc), form, fdate, accepted, doc, rdate)
        for acc, form, fdate, accepted, doc, rdate in rows
    ]


def recent_filings(submissions: dict[str, Any]) -> list[Filing]:
    """The `filings.recent` block (the newest ~1,000 filings), as Filing rows."""
    return filings_from_columns(submissions["filings"]["recent"])


def older_filing_files(submissions: dict[str, Any]) -> list[str]:
    """Names of the extra JSON files holding filings older than `recent`.

    Heavy filers (e.g. GS, with thousands of structured-note filings a year) push last
    year's 10-K out of `recent`; it then lives in one of these files.
    """
    return [f["name"] for f in submissions["filings"].get("files", [])]


def find_filing_pair(
    filings: list[Filing], form: str, filing_date: str
) -> tuple[Filing, Filing | None]:
    """The `form` filed on `filing_date` and the previous filing of the same form.

    Amendments (10-K/A) never count: DESIGN.md §2.6 ignores them. Returns (current, prior),
    with prior None when no earlier filing of that form is in the data.
    """
    same_form = sorted(
        (f for f in filings if f.form == form), key=lambda f: f.filing_date, reverse=True
    )
    for i, filing in enumerate(same_form):
        if filing.filing_date == filing_date:
            prior = same_form[i + 1] if i + 1 < len(same_form) else None
            return filing, prior
    raise LookupError(f"no {form} filed on {filing_date}")
