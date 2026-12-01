"""Pure submissions-JSON helpers used by the fixture fetcher and, later, the poller."""

import pytest

from redline.edgar.submissions import (
    Filing,
    document_url,
    filings_from_columns,
    find_filing_pair,
    normalize_accession,
    older_filing_files,
    pad_cik,
    recent_filings,
    ticker_to_cik,
)

SUBMISSIONS = {
    "filings": {
        "recent": {
            "accessionNumber": [
                "0001045810-26-000020",
                "000104581026000012",
                "0001045810-25-000099",
                "0001045810-25-000023",
                "0001045810-24-000029",
            ],
            "form": ["8-K", "10-K", "10-K/A", "10-K", "10-K"],
            "filingDate": ["2026-02-25", "2026-02-25", "2025-06-01", "2025-02-26", "2024-02-21"],
            "acceptanceDateTime": [
                "2026-02-25T16:20:00.000Z",
                "2026-02-25T16:36:12.000Z",
                "2025-06-01T09:00:00.000Z",
                "2025-02-26T16:40:00.000Z",
                "2024-02-21T16:30:00.000Z",
            ],
            "primaryDocument": ["a.htm", "nvda-20260125.htm", "b.htm", "nvda-20250126.htm", "c"],
            "reportDate": ["", "2026-01-25", "", "2025-01-26", "2024-01-28"],
        }
    }
}


def test_pad_cik_and_accession_normalization() -> None:
    assert pad_cik(1045810) == "0001045810"
    assert normalize_accession("000104581026000012") == "0001045810-26-000012"
    assert normalize_accession("0001045810-26-000012") == "0001045810-26-000012"
    with pytest.raises(ValueError):
        normalize_accession("1234")


def test_ticker_to_cik() -> None:
    raw = {"0": {"cik_str": 1045810, "ticker": "nvda", "title": "NVIDIA CORP"}}
    assert ticker_to_cik(raw) == {"NVDA": "0001045810"}


def test_pair_skips_8k_and_amendments() -> None:
    current, prior = find_filing_pair(recent_filings(SUBMISSIONS), "10-K", "2026-02-25")
    assert current.accession == "0001045810-26-000012"
    assert current.acceptance_datetime == "2026-02-25T16:36:12.000Z"
    assert prior is not None
    assert prior.accession == "0001045810-25-000023"  # not the 10-K/A


def test_pair_without_prior_and_missing_date() -> None:
    _, prior = find_filing_pair(recent_filings(SUBMISSIONS), "10-K", "2024-02-21")
    assert prior is None
    with pytest.raises(LookupError):
        find_filing_pair(recent_filings(SUBMISSIONS), "10-K", "2026-03-02")


def test_prior_found_in_older_filings_file() -> None:
    """GS case: last year's 10-K isn't in `recent`, only in an older-filings file."""
    recent = {
        "filings": {"recent": {k: v[:2] for k, v in SUBMISSIONS["filings"]["recent"].items()}}
    }
    recent["filings"]["files"] = [{"name": "CIK0001045810-submissions-001.json"}]
    filings = recent_filings(recent)
    _, prior = find_filing_pair(filings, "10-K", "2026-02-25")
    assert prior is None
    assert older_filing_files(recent) == ["CIK0001045810-submissions-001.json"]
    older = {k: v[2:] for k, v in SUBMISSIONS["filings"]["recent"].items()}
    _, prior = find_filing_pair(filings + filings_from_columns(older), "10-K", "2026-02-25")
    assert prior is not None and prior.accession == "0001045810-25-000023"


def test_document_url_uses_undashed_accession_and_integer_cik() -> None:
    f = Filing("0001045810-26-000012", "10-K", "2026-02-25", "", "nvda-20260125.htm", "")
    assert document_url("0001045810", f) == (
        "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000012/nvda-20260125.htm"
    )
