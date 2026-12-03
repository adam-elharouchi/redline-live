"""ADR-0003 threshold sweep: the matcher at 0.3–0.9 against the hand labels.

    python scripts/threshold_sweep.py            # every labeled ticker in matches.json
    python scripts/threshold_sweep.py UHS        # one ticker

Truth = `auto_identical` + hand `pairs` in tests/eval/matches.json (P/C numbers are
1-based positions in the §5.2 paragraph lists). Tickers without hand pairs are skipped.

Per threshold it prints:
- false matches: pairs the matcher made that are not in the labels (ADR-0004: the worse error);
- missed matches: labeled pairs the matcher did not make;
- the same with the block level held at a loose 0.3, to show how much of each error is
  blocks failing to match rather than paragraphs.
Offline: committed fixtures only. Prints the table; picks nothing (Adam picks).
"""

from __future__ import annotations

import json
import sys

from redline.config import BACKEND_DIR
from redline.diff.match import match
from redline.parse.item1a import extract_item1a
from redline.parse.paragraphs import split_paragraphs

FIXTURES = BACKEND_DIR / "tests" / "fixtures"
MATCHES = BACKEND_DIR / "tests" / "eval" / "matches.json"
THRESHOLDS = [0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]
LOOSE_BLOCK = 0.3


def paragraphs(file: str):
    return split_paragraphs(extract_item1a((FIXTURES / "filings" / file).read_bytes()).blocks)


def truth_pairs(entry: dict) -> set[tuple[int, int]]:
    out = set()
    for p, c in entry["auto_identical"] + entry["pairs"]:
        out.add((int(p[1:]) - 1, int(c[1:]) - 1))
    return out


def predicted(old, new, threshold: float, block_threshold: float | None) -> set[tuple[int, int]]:
    r = match(old, new, threshold=threshold, block_threshold=block_threshold)
    return {(p.old, p.new) for p in r.paragraph_pairs}


def main(tickers: list[str]) -> int:
    manifest = {e["ticker"]: e for e in json.loads((FIXTURES / "manifest.json").read_text())}
    matches = json.loads(MATCHES.read_text())
    labeled = [t for t in (tickers or sorted(matches)) if matches.get(t, {}).get("pairs")]
    if not labeled:
        print("no labeled tickers in matches.json")
        return 1
    data = {}
    for t in labeled:
        e = manifest[t]
        data[t] = (
            paragraphs(e["prior"]["file"]),
            paragraphs(e["current"]["file"]),
            truth_pairs(matches[t]),
        )
        old, new, truth = data[t]
        print(f"{t}: {len(old)} prior, {len(new)} current, {len(truth)} labeled pairs")
    print()
    head = (
        f"{'threshold':>9} | {'false':>5} {'missed':>6} | "
        f"{'false':>5} {'missed':>6}  (block level held at {LOOSE_BLOCK})"
    )
    print(head)
    print("-" * len(head))
    details: dict[float, tuple[set, set]] = {}
    for th in THRESHOLDS:
        false = missed = false_l = missed_l = 0
        fp_all: set = set()
        miss_all: set = set()
        for t, (old, new, truth) in data.items():
            pred = predicted(old, new, th, None)
            fp, miss = pred - truth, truth - pred
            false += len(fp)
            missed += len(miss)
            fp_all |= {(t, *x) for x in fp}
            miss_all |= {(t, *x) for x in miss}
            pred_l = predicted(old, new, th, LOOSE_BLOCK)
            false_l += len(pred_l - truth)
            missed_l += len(truth - pred_l)
        details[th] = (fp_all, miss_all)
        print(f"{th:>9.1f} | {false:>5} {missed:>6} | {false_l:>5} {missed_l:>6}")
    print()
    for th in THRESHOLDS:
        fp, miss = details[th]
        if fp or miss:

            def fmt(items):
                return ", ".join(f"{t} P{o + 1}→C{n + 1}" for t, o, n in sorted(items))

            print(f"{th:.1f}: false [{fmt(fp)}]  missed [{fmt(miss)}]")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
