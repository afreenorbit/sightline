"""Offline full-pipeline decision replay on real plate photos and labelled sample approvals.

The project approvals and locations are constructed test fixtures from the manual
transcriptions, never historical POs. No live model calls are permitted here.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from sightline import service
from sightline.schemas import ApprovedMakes, Location, PoLine, Project, SourceRef, Submittal
from sightline.store import LocalStore, set_store
from sightline.verify import engine

ROOT = Path(__file__).resolve().parents[1]
TRUTH = ROOT / "eval/real_photo_blind_truth.json"
RESULT = ROOT / "eval/results/real_photo_decisions.json"
REPORT = ROOT / "eval/real_photo_decisions_report.md"
IMAGES = ROOT / "data/external/hf_motor_nameplate/images"


def project_for(case: dict, index: int, voltage: str) -> Project:
    make = case["manufacturer"][0] if case["manufacturer"] else "UNREADABLE SAMPLE MAKE"
    source = SourceRef(doc="eval/real_photo_blind_truth.json", row=index,
                       note="Team-created sample approval; derived from the manual plate transcription")
    fields = {"make": make, "rated_voltage_v": voltage}
    if case["phase"]:
        fields["phases"] = case["phase"][0]
    return Project(project_id=f"photo_sample_{index}", name="Real-photo sample-approval benchmark",
                   disclosure="Sample PO, approval, and location made for evaluation; not a historical project order.",
                   approved_makes=[ApprovedMakes(category="motor_pump", item="motor", makes=[make], source=source)],
                   po_lines=[PoLine(po_id=f"SAMPLE-{index:02d}", line=1, item="Motor", category="motor_pump",
                                    make=make, submittal_id=f"S-{index:02d}", install_location="ROOM-A", source=source)],
                   submittals=[Submittal(submittal_id=f"S-{index:02d}", status="approved", category="motor_pump",
                                          fields=fields, doc=source)],
                   locations=[Location(location_id="ROOM-A", name="Sample planned room", drawing=source),
                              Location(location_id="ROOM-B", name="Sample wrong room", drawing=source)])


def run() -> dict:
    if os.getenv("OFFLINE") != "1":
        raise RuntimeError("Set OFFLINE=1; this benchmark must not call paid models")
    set_store(LocalStore(ROOT / "eval/var/real_photo_decisions"))
    truth = json.loads(TRUTH.read_text(encoding="utf-8"))
    out = []
    for index, case in enumerate(truth["cases"], 1):
        photo = IMAGES / case["file"]
        reading = service.read_label(image_path=str(photo))
        # The first project matches the team's visible-field transcription. The
        # second moves the same item to a wrong sample room. The third requests
        # a disjoint voltage class. These scenarios are set without using the read.
        scenarios = (("matching_sample", case["voltage"][0], "ROOM-A"),
                     ("wrong_sample_room", case["voltage"][0], "ROOM-B"),
                     ("wrong_sample_voltage", "110", "ROOM-A"))
        for scenario, approved_voltage, scanned_room in scenarios:
            project = project_for(case, index, approved_voltage)
            verdict = engine.verify(reading, project, po_id=f"SAMPLE-{index:02d}", line_no=1,
                                    location_id=scanned_room)
            out.append({"photo": case["file"], "image_sha256": reading.image_sha256,
                        "scenario": scenario, "verdict": verdict.overall.verdict,
                        "confidence": verdict.overall.confidence,
                        "reasons": verdict.overall.reasons, "match": verdict.match.status,
                        "make": verdict.make_check.status, "location": verdict.location_check.status,
                        "voltage": next((f.status for f in verdict.field_verdicts if f.field == "rated_voltage_v"), None),
                        "source_types": sorted({e.type for f in verdict.field_verdicts for e in f.evidence}),
                        "models_used": reading.models_used, "cached": all(c.cached for c in reading.calls)})
    counts = {scenario: {v: sum(r["scenario"] == scenario and r["verdict"] == v for r in out)
                         for v in ("PASS", "FAIL", "NEEDS_REVIEW")}
              for scenario in ("matching_sample", "wrong_sample_room", "wrong_sample_voltage")}
    return {"description": "Real photos through offline OCR/reader replay and deterministic verification against explicitly sample approvals and locations.",
            "sample_approvals_not_historical": True, "counts": counts, "rows": out}


def main() -> None:
    result = run()
    with RESULT.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    counts = result["counts"]
    lines = ["# Real-photo decision replay with sample approvals", "",
             "Ten [public motor nameplate photos](https://huggingface.co/datasets/sergiudanstan/motor-nameplate-labels) were run through SiteParakh's **offline photo reader replay and actual verifier**. The [hand-transcribed fields](real_photo_blind_truth.json) were used to create clearly labelled **sample** PO, submittal, approved-make, and location records. For each photo we tested a matching sample record, a wrong sample room, and a deliberately wrong 110 V sample voltage: 30 full decision cases. The sample records are test fixtures derived from the photos, **not historical purchase orders or verified physical locations**.", "",
             "| Scenario | PASS | FAIL | NEEDS_REVIEW |", "|---|---:|---:|---:|"]
    for scenario, count in counts.items():
        lines.append(f"| {scenario.replace('_', ' ')} | {count['PASS']} | {count['FAIL']} | {count['NEEDS_REVIEW']} |")
    lines += ["", "A wrong-room or wrong-voltage case must never PASS. Matching sample cases may go to review when a visible field is missed or evidence is unclear. A FAIL on a matching sample is an error and is reported in the rows below.", "",
              "| Photo | Matching sample | Wrong room | Wrong voltage |", "|---|---|---|---|"]
    for case in json.loads(TRUTH.read_text(encoding="utf-8"))["cases"]:
        name = case["file"]
        values = [next(r["verdict"] for r in result["rows"] if r["photo"] == name and r["scenario"] == s)
                  for s in counts]
        lines.append("| " + name + " | " + " | ".join(values) + " |")
    lines += ["", "[Per-case outputs](results/real_photo_decisions.json) retain the photo hash, verdict, confidence, reason, make, location, voltage result, and evidence types. Run `OFFLINE=1 PRIVACY_PROVIDER=opencv python -m eval.run_real_photo_decisions` after downloading the ten images with `python -m eval.score_real_photo_blind --fetch-images`; the decision run makes no paid model calls.", "",
              "This closes the **real-image-to-sample-approval decision test**. It does not establish accuracy against a real buyer's controlling order or actual scanned site location. The public cases we located do not publish a linked, authoritative photo + approval + location packet for the same item. The sample records are cited as sample records so the output cannot be mistaken for a real procurement decision.", ""]
    with REPORT.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write("\n".join(lines))
    print(counts)


if __name__ == "__main__":
    main()
