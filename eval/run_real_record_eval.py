"""Score transcribed public documentary cases; no image inference or API calls.

NRC labels assess printed set-pressure correctness at receiving inspection.
The report says the physical set pressures were correct and the plates wrong.
This module does not add pressure-relief valves to SiteParakh's product schema.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "eval" / "real_record_cases.json"
RESULTS = ROOT / "eval" / "results" / "real_record_decisions.json"


def decide_document_comparison(*, expected: int | None, observed: int | None,
                               same_item: bool, authoritative_basis: bool) -> str:
    """A narrow, source-aware comparison, independent of SiteParakh's image path."""
    if not same_item or not authoritative_basis or expected is None or observed is None:
        return "NEEDS_REVIEW"
    return "MATCH" if observed == expected else "MISMATCH"


def evaluate(cases: dict) -> dict:
    nrc = cases["nrc"]
    source = cases["sources"]["nrc_initial"]
    rows = []
    for item in nrc["records"]:
        serial = item["serial"]
        rows.append({
            "serial": serial,
            "required_psig": item["required"],
            "printed_nameplate_psig": item["nameplate"],
            "printed_code_plate_psig": item["code_plate"],
            "nameplate_comparison": decide_document_comparison(
                expected=item["required"], observed=item["nameplate"],
                same_item=bool(serial), authoritative_basis=True),
            "code_plate_comparison": decide_document_comparison(
                expected=item["required"], observed=item["code_plate"],
                same_item=bool(serial), authoritative_basis=True),
            "source": source,
            "resolution_reported_by": cases["sources"]["nrc_update"],
            "replacement_plate_reading": None,
            "replacement_plate_comparison": "NEEDS_REVIEW",
        })
    return {
        "dataset": cases["dataset"],
        "method": "Deterministic comparison of human-transcribed source table, not SiteParakh product execution",
        "nrc_rows": rows,
        "nrc_initial_mismatches": sum(r["nameplate_comparison"] == "MISMATCH" for r in rows),
        "nrc_reported_group_resolution": nrc["reported_resolution"],
        "nebb": {
            "asset_tag": cases["nebb"]["asset_tag"],
            "documented_exception": cases["nebb"]["documented_exception"],
            "comparison": "NEEDS_REVIEW",
            "reason": "Published checklist states an exception but gives no plate image, approved values, or final disposition",
            "source": cases["sources"]["nebb"],
        },
        "doe": {
            "comparison": decide_document_comparison(
                expected=None, observed=None,
                same_item=cases["doe"]["documented_link_between_examples"],
                authoritative_basis=False),
            "reason": "The slide presents separate examples, not a linked approved item and PO",
            "source": cases["sources"]["doe"],
        },
    }


def main() -> None:
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    result = evaluate(cases)
    RESULTS.write_bytes((json.dumps(result, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    print(f"NRC original nameplates: {result['nrc_initial_mismatches']}/{len(result['nrc_rows'])} mismatches")
    print("NRC replacement plates: reported corrected as a group; individual values unavailable")
    print(f"NEBB: {result['nebb']['comparison']}; DOE: {result['doe']['comparison']}")
    print(RESULTS)


if __name__ == "__main__":
    main()
