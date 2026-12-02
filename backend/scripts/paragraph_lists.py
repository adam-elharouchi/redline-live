"""Numbered paragraph lists for hand-labeling matches.json (ADR-0003 threshold sweep).

    python scripts/paragraph_lists.py AVY UHS

For each ticker, writes tests/eval/matching/<TICKER>.txt listing last year's paragraphs as
P1, P2, … and this year's as C1, C2, … (the same §5.2 units the matcher will use), and adds
a skeleton entry to tests/eval/matches.json.

Paragraphs whose normalized text is identical in both years are pre-paired as "auto": that
pairing is mechanical. Adam labels the rest (the paragraphs that changed), which is what
the sweep actually measures. Offline: reads committed fixtures only.
"""

from __future__ import annotations

import json
import re
import sys

from redline.config import BACKEND_DIR
from redline.parse.item1a import extract_item1a
from redline.parse.paragraphs import Paragraph, split_paragraphs

FIXTURES = BACKEND_DIR / "tests" / "fixtures"
OUT_DIR = BACKEND_DIR / "tests" / "eval" / "matching"
MATCHES = BACKEND_DIR / "tests" / "eval" / "matches.json"


def norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def paragraphs(file: str) -> list[Paragraph]:
    return split_paragraphs(extract_item1a((FIXTURES / "filings" / file).read_bytes()).blocks)


def write_lists(ticker: str, entry: dict) -> dict:
    prior = paragraphs(entry["prior"]["file"])
    current = paragraphs(entry["current"]["file"])
    by_text: dict[str, list[int]] = {}
    for j, c in enumerate(current, 1):
        by_text.setdefault(norm(c.text), []).append(j)
    auto: list[list[str]] = []
    used_c: set[int] = set()
    for i, p in enumerate(prior, 1):
        for j in by_text.get(norm(p.text), []):
            if j not in used_c:
                auto.append([f"P{i}", f"C{j}"])
                used_c.add(j)
                break
    auto_p = {a[0] for a in auto}

    lines = [
        f"{ticker}: Item 1A paragraphs, prior {entry['prior']['filing_date']} (P) vs "
        f"current {entry['current']['filing_date']} (C)",
        f"{len(prior)} prior paragraphs, {len(current)} current. "
        f"{len(auto)} pairs are identical text (pre-filled as auto in matches.json).",
        "",
        "Label only the paragraphs below marked ** (not identical in the other year):",
        '  - a changed paragraph: pair it with its counterpart, e.g. ["P12", "C14"]',
        '  - a split paragraph: one pair per piece, e.g. ["P12", "C14"], ["P12", "C15"]',
        "  - a new or removed paragraph: leave it out (unmatched = added / removed)",
        "",
    ]
    for label, units, done in (("PRIOR", prior, auto_p), ("CURRENT", current, None)):
        lines.append(f"===== {label} =====")
        prefix = label[0]
        for n, para in enumerate(units, 1):
            key = f"{prefix}{n}"
            changed = key not in (done if done is not None else {a[1] for a in auto})
            mark = "**" if changed else "  "
            head = f"{mark} {key:<5} [{para.kind}]"
            if para.risk and para.kind != "heading":
                head += f" (risk: {para.risk[:70]})"
            lines.append(head)
            text = para.text if changed else para.text[:110] + ("…" if len(para.text) > 110 else "")
            lines.append(f"      {text}")
        lines.append("")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / f"{ticker}.txt").write_text("\n".join(lines))
    return {
        "prior_accession": entry["prior"]["accession"],
        "current_accession": entry["current"]["accession"],
        "auto_identical": auto,
        "pairs": [],
        "_todo": f"Add [P, C] pairs for the ** paragraphs in matching/{ticker}.txt",
    }


def main(tickers: list[str]) -> int:
    manifest = {e["ticker"]: e for e in json.loads((FIXTURES / "manifest.json").read_text())}
    matches = json.loads(MATCHES.read_text()) if MATCHES.exists() else {}
    for t in tickers:
        if t in matches and matches[t].get("pairs"):
            print(f"{t}: matches.json already has hand pairs; lists rewritten, labels kept")
            write_lists(t, manifest[t])
            continue
        matches[t] = write_lists(t, manifest[t])
        n_auto = len(matches[t]["auto_identical"])
        print(f"{t}: wrote tests/eval/matching/{t}.txt ({n_auto} identical pairs pre-filled)")
    MATCHES.write_text(json.dumps(matches, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or ["AVY", "UHS"]))
