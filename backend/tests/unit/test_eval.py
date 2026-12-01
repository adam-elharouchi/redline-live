"""Eval scoring and failure causes (DESIGN.md §5.4). The full eval itself is U2 in CI."""

from redline.eval import Result, cause_for, report
from redline.eval_overlap import overlap


def test_overlap_is_symmetric_and_penalizes_missing_and_extra_text() -> None:
    label = "alpha beta gamma delta " * 25  # 100 words
    assert overlap(label, label) == 1.0
    assert overlap(label, label + "extra " * 10) < 0.95  # over-extraction
    assert overlap(label, "alpha beta gamma delta " * 20) == 0.8  # under-extraction
    assert overlap("", "") == 0.0


def test_causes() -> None:
    assert cause_for(1.0, 0, 100, None).startswith("LABEL MISSING")
    assert cause_for(0.99, 100, 99, None) is None
    assert cause_for(0.5, 100, 50, None).startswith("UNDER")
    assert cause_for(0.5, 100, 200, None).startswith("OVER")
    assert cause_for(0.5, 100, 200, "PARSE SUSPECT: X") == "PARSE SUSPECT: X"


def test_report_groups_failures_and_scores_against_the_threshold() -> None:
    results = [
        Result("AAA", 100, 100, 1.0, None),
        Result("BBB", 0, 50, 0.0, "LABEL MISSING (empty labels file)"),
        Result("CCC", 0, 50, 0.0, "LABEL MISSING (empty labels file)"),
    ]
    out = report(results, threshold=2)
    assert "2 × LABEL MISSING (empty labels file): BBB, CCC" in out
    assert out.endswith("SCORE 1/3 (threshold 2) FAIL")
