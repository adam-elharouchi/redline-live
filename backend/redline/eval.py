"""Parser eval: Item 1A extraction vs Adam's hand labels (DESIGN.md §5.4, test U2).

    python -m redline.eval

For each fixture in tests/eval/labels.json, extract Item 1A from the committed current-year
10-K (tests/fixtures/manifest.json) and compare it with the hand label. Correct = word
overlap ≥ 95%. Prints a per-filing table, failures grouped by cause, and the score; exits 1
when fewer than EVAL_THRESHOLD fixtures are correct (9 since Session 4; it was 7 in Session 3).

Offline: reads only committed files and the EVAL_THRESHOLD env var (no EDGAR, no DB).
"""

from __future__ import annotations

import json
import os
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from redline.config import BACKEND_DIR
from redline.eval_overlap import CORRECT_AT, overlap, words
from redline.parse.item1a import Item1ANotFound, content_check, extract_item1a
from redline.parse.paragraphs import split_paragraphs

EVAL_DIR = BACKEND_DIR / "tests" / "eval"
FIXTURES_DIR = BACKEND_DIR / "tests" / "fixtures"


@dataclass(frozen=True)
class Result:
    ticker: str
    label_words: int
    got_words: int
    score: float
    cause: str | None  # None = correct

    @property
    def correct(self) -> bool:
        return self.cause is None


def cause_for(score: float, label_words: int, got_words: int, suspect: str | None) -> str | None:
    if label_words == 0:
        return "LABEL MISSING (empty labels file)"
    if score >= CORRECT_AT:
        return None
    if suspect:
        return suspect
    if got_words < label_words:
        return "UNDER-EXTRACTION (ended early or started late)"
    return "OVER-EXTRACTION (ran past the end or started early)"


def evaluate_one(ticker: str, html_path: Path, label_path: Path) -> Result:
    label = label_path.read_text() if label_path.exists() else ""
    label_words = sum(words(label).values())
    if not html_path.exists():
        return Result(ticker, label_words, 0, 0.0, "FIXTURE MISSING (run fetch_fixtures.py)")
    try:
        extraction = extract_item1a(html_path.read_bytes())
    except Item1ANotFound as exc:
        return Result(ticker, label_words, 0, 0.0, str(exc))
    got = extraction.text
    suspect = content_check(extraction, len(split_paragraphs(extraction.blocks)))
    score = overlap(label, got)
    got_words = sum(words(got).values())
    return Result(
        ticker, label_words, got_words, score, cause_for(score, label_words, got_words, suspect)
    )


def run(eval_dir: Path = EVAL_DIR, fixtures_dir: Path = FIXTURES_DIR) -> list[Result]:
    labels = json.loads((eval_dir / "labels.json").read_text())
    manifest_path = fixtures_dir / "manifest.json"
    manifest = (
        {e["ticker"]: e for e in json.loads(manifest_path.read_text())}
        if manifest_path.exists()
        else {}
    )
    results = []
    for fixture in labels["fixtures"]:
        ticker = fixture["ticker"]
        entry = manifest.get(ticker)
        html = fixtures_dir / "filings" / entry["current"]["file"] if entry else Path("/missing")
        results.append(evaluate_one(ticker, html, eval_dir / fixture["expected_text_file"]))
    return results


def report(results: list[Result], threshold: int) -> str:
    lines = [f"{'TICKER':<6} {'LABEL':>7} {'GOT':>7} {'OVERLAP':>8}  RESULT"]
    for r in results:
        verdict = "OK" if r.correct else f"MISS: {r.cause}"
        lines.append(
            f"{r.ticker:<6} {r.label_words:>7} {r.got_words:>7} {r.score:>8.3f}  {verdict}"
        )
    by_cause: dict[str, list[str]] = defaultdict(list)
    for r in results:
        if r.cause:
            by_cause[r.cause].append(r.ticker)
    if by_cause:
        lines.append("")
        lines.append("Failures by cause:")
        for cause, tickers in sorted(by_cause.items(), key=lambda kv: -len(kv[1])):
            lines.append(f"  {len(tickers)} × {cause}: {', '.join(tickers)}")
    correct = sum(r.correct for r in results)
    status = "PASS" if correct >= threshold else "FAIL"
    lines.append("")
    lines.append(f"SCORE {correct}/{len(results)} (threshold {threshold}) {status}")
    return "\n".join(lines)


def main() -> int:
    threshold = int(os.environ.get("EVAL_THRESHOLD", "9"))
    results = run()
    print(report(results, threshold))
    return 0 if sum(r.correct for r in results) >= threshold else 1


if __name__ == "__main__":
    sys.exit(main())
