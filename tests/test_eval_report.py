"""The statistics quoted in eval/report.md: false-PASS upper bounds and the PASS-threshold re-scoring."""
from eval.report import _verdict_at, upper_bound


def test_zero_event_bound_matches_closed_form():
    assert abs(upper_bound(0, 23) - (1 - 0.05 ** (1 / 23))) < 1e-12
    assert 0.12 < upper_bound(0, 23) < 0.125
    assert upper_bound(0, 300) < 0.01


def test_bound_rises_with_events_and_falls_with_trials():
    assert upper_bound(1, 30) > upper_bound(0, 30)
    assert upper_bound(0, 50) < upper_bound(0, 20)
    # known value: 1 event in 20 trials, one-sided 95% Clopper-Pearson upper bound = 0.2161
    assert abs(upper_bound(1, 20) - 0.2161) < 1e-3
    assert upper_bound(5, 5) == 1.0


def test_threshold_rescoring_only_moves_pass_and_confidence_only_reviews():
    passed = {"verdict": "PASS", "confidence": 0.82, "reasons": ["7 critical fields match"]}
    low = {"verdict": "NEEDS_REVIEW", "confidence": 0.55, "reasons": ["overall confidence 0.55 below 0.8"]}
    rule = {"verdict": "NEEDS_REVIEW", "confidence": 0.99, "reasons": ["ISI certification: no CM/L number"]}
    fail = {"verdict": "FAIL", "confidence": 0.3, "reasons": ["make X is not on the approved-makes list"]}
    assert _verdict_at(passed, 0.85) == "NEEDS_REVIEW"
    assert _verdict_at(passed, 0.80) == "PASS"
    assert _verdict_at(low, 0.50) == "PASS"
    assert _verdict_at(rule, 0.10) == "NEEDS_REVIEW"   # a rule-based review never becomes a PASS
    assert _verdict_at(fail, 0.10) == "FAIL"
