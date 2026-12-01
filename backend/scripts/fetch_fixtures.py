"""Download every eval fixture pair through the rate-limited EDGAR client (DESIGN.md §5.4).

For each fixture in tests/eval/labels.json:
  1. find its CIK (company_tickers.json, fetched once);
  2. read its submissions JSON and pick the 10-K filed on the fixture's date plus the
     prior-year 10-K (amendments ignored);
  3. download both primary documents into tests/fixtures/filings/ (skipped if present);
  4. record everything in tests/fixtures/manifest.json and fill accession numbers into
     labels.json.

Re-running fetches nothing once every fixture is in the manifest and on disk
("never fetch the same filing document twice", CLAUDE.md).

Run from the repo root:  docker compose run --rm backend python scripts/fetch_fixtures.py
About 31 requests (1 tickers file + 10 submissions + 20 documents), roughly 10 s.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from redline.config import BACKEND_DIR, ConfigError
from redline.edgar.client import EdgarClient, EdgarError, client_from_settings
from redline.edgar.submissions import (
    SUBMISSIONS_URL,
    TICKERS_URL,
    document_url,
    filings_from_columns,
    find_filing_pair,
    older_filing_files,
    older_filings_url,
    pad_cik,
    recent_filings,
    ticker_to_cik,
)

LABELS = BACKEND_DIR / "tests" / "eval" / "labels.json"
FILINGS_DIR = BACKEND_DIR / "tests" / "fixtures" / "filings"
MANIFEST = BACKEND_DIR / "tests" / "fixtures" / "manifest.json"


def load_json(path: Path, default: Any) -> Any:
    return json.loads(path.read_text()) if path.exists() else default


def write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def file_name(ticker: str, filing_date: str, document: str) -> str:
    suffix = Path(document).suffix or ".htm"
    return f"{ticker}_{filing_date}{suffix}"


def download(client: EdgarClient, url: str, dest: Path) -> str:
    if dest.exists():
        return "cached"
    dest.write_bytes(client.get(url).content)
    return f"{dest.stat().st_size / 1_000_000:.1f} MB"


def complete(entry: dict[str, Any] | None) -> bool:
    """A fixture is done only with BOTH filings on disk: the eval needs the prior year."""
    if not entry or not entry.get("current") or not entry.get("prior"):
        return False
    files = [entry["current"]["file"], entry["prior"]["file"]]
    return all((FILINGS_DIR / f).exists() for f in files)


def main() -> int:
    labels = load_json(LABELS, None)
    if labels is None:
        print(f"missing {LABELS}", file=sys.stderr)
        return 1
    manifest: dict[str, Any] = {e["ticker"]: e for e in load_json(MANIFEST, [])}
    todo = [f for f in labels["fixtures"] if not complete(manifest.get(f["ticker"]))]
    if not todo:
        print(f"All {len(labels['fixtures'])} fixtures already fetched. Nothing to do.")
        return 0

    try:
        client = client_from_settings()
    except ConfigError as exc:
        print(exc, file=sys.stderr)
        return 1

    FILINGS_DIR.mkdir(parents=True, exist_ok=True)
    failures = 0
    with client:
        ciks = ticker_to_cik(client.get_json(TICKERS_URL))
        for fixture in todo:
            ticker, form, filed = fixture["ticker"], fixture["form"], fixture["filed"]
            try:
                cik = fixture.get("cik") or ciks.get(ticker)
                if cik is None:
                    raise LookupError(
                        f"{ticker} is not in company_tickers.json (renamed or delisted?). "
                        f'Add its 10-digit "cik" to this fixture in labels.json.'
                    )
                cik = pad_cik(cik)
                submissions = client.get_json(SUBMISSIONS_URL.format(cik=cik))
                filings = recent_filings(submissions)
                current, prior = find_filing_pair(filings, form, filed)
                # Heavy filers push last year's 10-K out of `recent`: search older files.
                for name in older_filing_files(submissions) if prior is None else []:
                    filings += filings_from_columns(client.get_json(older_filings_url(name)))
                    current, prior = find_filing_pair(filings, form, filed)
                    if prior is not None:
                        break
                entry: dict[str, Any] = {"ticker": ticker, "cik": cik, "form": form}
                for key, filing in (("current", current), ("prior", prior)):
                    if filing is None:
                        entry[key] = None
                        continue
                    name = file_name(ticker, filing.filing_date, filing.primary_document)
                    size = download(client, document_url(cik, filing), FILINGS_DIR / name)
                    entry[key] = {**filing.to_dict(), "file": name}
                    print(f"{ticker:<5} {key:<7} {filing.accession} {filing.filing_date} {size}")
                if prior is None:
                    print(f"{ticker:<5} WARNING: no prior {form} found in submissions")
                manifest[ticker] = entry
                fixture["accession"] = current.accession
                fixture["prior_accession"] = prior.accession if prior else None
            except (KeyError, LookupError, EdgarError) as exc:
                failures += 1
                print(f"{ticker:<5} FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
            # Save after every fixture so an interrupted run keeps what it fetched.
            order = [f["ticker"] for f in labels["fixtures"]]
            write_json(MANIFEST, [manifest[t] for t in order if t in manifest])
            write_json(LABELS, labels)

    print(f"Done: {len(todo) - failures} fetched, {failures} failed. Manifest: {MANIFEST}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
