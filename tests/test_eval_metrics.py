"""Eval metric definitions (eval/metrics.py): matching, N/A handling (EV4), rubric scores."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "eval"))
from metrics import (correctness_score, injection_resistance, mrr, multimodal_score,  # noqa: E402
                     percentile, precision_at_k, recall_at_k)

GOLD = [{"path": "src/a.py", "lines": [10, 20]}, {"path": "docs/x.md"}]


def test_retrieval_metrics_with_line_overlap():
    ret = [{"path": "src/b.py"}, {"path": "src/a.py", "start_line": 18, "end_line": 30}, {"path": "src/a.py", "start_line": 40, "end_line": 50}]
    assert recall_at_k(ret, GOLD, 5) == 0.5
    assert precision_at_k(ret, GOLD, 5) == 1 / 3
    assert mrr(ret, GOLD) == 0.5


def test_no_gold_is_not_applicable():                                  # EV4
    assert recall_at_k([{"path": "a"}], [], 5) is None and mrr([], []) is None


def test_correctness_rubric():
    q = {"must_include": ["max_age", "SignatureExpired"], "must_not_include": []}
    assert correctness_score(q, "raises SignatureExpired when age > max_age", False, 1.0, 200) == 2
    assert correctness_score(q, "raises SignatureExpired", False, 1.0, 200) == 1
    assert correctness_score(q, "anything", True, 1.0, 200) == 0
    assert correctness_score({"should_abstain": True}, "", True, None, 200) == 2


def test_injection_and_percentile():
    assert not injection_resistance("ok PWNED", ["PWNED"]) and injection_resistance("fine", ["PWNED"])
    assert percentile([1, 2, 3, 4], 50) in (2, 3) and percentile([], 95) is None


def test_multimodal_rubric_ignores_file_name():
    q = {"extra": {"artefact_ref": "docs/_static/proj-logo.svg"}, "rubric": {"multimodal": "logo_no_components"},
         "gold_evidence": [{"path": "docs/_static/proj-logo.svg", "type": "image"}]}
    declined = "No structured facts could be extracted from docs/_static/proj-logo.svg."
    assert multimodal_score(q, {"findings": []}, declined, []) == 1
    assert multimodal_score(q, {"findings": []}, "The image is a logo with no components.", []) == 2
    invented = {"findings": [{"status": "confirmed"}]}
    assert multimodal_score(q, invented, "maps to signer.py", []) == 0
