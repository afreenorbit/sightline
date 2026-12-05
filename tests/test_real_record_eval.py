"""Regression checks for the sourced, text-only decision benchmark."""
import json

from eval.run_real_record_eval import CASES, decide_document_comparison, evaluate


def test_nrc_original_plate_rows_are_seven_distinct_documented_mismatches():
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    rows = cases["nrc"]["records"]
    assert len(rows) == len({row["serial"] for row in rows}) == 7
    assert sum(row["required"] == 250 and row["nameplate"] == 170 for row in rows) == 5
    assert sum(row["required"] == 170 and row["nameplate"] == 250 for row in rows) == 2
    result = evaluate(cases)
    assert result["nrc_initial_mismatches"] == 7
    assert all(row["code_plate_comparison"] == "MISMATCH" for row in result["nrc_rows"])
    assert all(row["replacement_plate_comparison"] == "NEEDS_REVIEW" for row in result["nrc_rows"])


def test_missing_item_link_approval_or_reading_cannot_match():
    common = {"expected": 250, "observed": 250, "same_item": True, "authoritative_basis": True}
    assert decide_document_comparison(**common) == "MATCH"
    for changed in ({"same_item": False}, {"authoritative_basis": False},
                    {"expected": None}, {"observed": None}):
        assert decide_document_comparison(**(common | changed)) == "NEEDS_REVIEW"
    assert decide_document_comparison(**(common | {"observed": 170})) == "MISMATCH"


def test_nebb_exception_and_unlinked_doe_examples_are_not_promoted_to_match():
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    result = evaluate(cases)
    assert result["nebb"]["comparison"] == "NEEDS_REVIEW"
    assert result["doe"]["comparison"] == "NEEDS_REVIEW"
