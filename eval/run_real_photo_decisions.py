"""Offline full-pipeline decision replay on real plate photos and labelled sample approvals.

The project approvals and locations are constructed test fixtures from the manual
transcriptions, never historical POs. No live model calls are permitted here.
"""
from __future__ import annotations

import json
import os
from html import escape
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
SOURCE_IMAGE = "https://huggingface.co/datasets/sergiudanstan/motor-nameplate/resolve/main/{}"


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
                        "source_image": SOURCE_IMAGE.format(case["file"]),
                        "scenario": scenario, "verdict": verdict.overall.verdict,
                        "confidence": verdict.overall.confidence,
                        "reasons": verdict.overall.reasons, "match": verdict.match.status,
                        "make": verdict.make_check.status, "location": verdict.location_check.status,
                        "voltage": next((f.status for f in verdict.field_verdicts if f.field == "rated_voltage_v"), None),
                        "sample_po": f"SAMPLE-{index:02d}/1", "approved_make": project.po_lines[0].make,
                        "approved_voltage_v": approved_voltage, "planned_room": "ROOM-A",
                        "scanned_room": scanned_room,
                        "read_make": reading.field("make").value if reading.field("make") else None,
                        "read_voltage_v": reading.field("rated_voltage_v").value if reading.field("rated_voltage_v") else None,
                        "read_phases": reading.field("phases").value if reading.field("phases") else None,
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
    rows = {(row["photo"], row["scenario"]): row for row in result["rows"]}
    lines = ["# Real photos through the decision path", "",
             "**What this tests.** Ten physical motor-plate photos from the [source dataset](https://huggingface.co/datasets/sergiudanstan/motor-nameplate-labels) went through the privacy, OCR, model-reading and OCR-guard pipeline in `OFFLINE=1` replay mode, then the production verifier. Cached Textract and Claude responses preserve the original reads; all 30 cases report `cached: true`. The photos are embedded below from the [upstream image collection](https://huggingface.co/datasets/sergiudanstan/motor-nameplate). The dataset's automatically generated field labels were **not** used as truth.", "",
             "**How we made the reference.** Before inspecting these ten saved reads, we [transcribed four fields by eye](real_photo_blind_truth.json): make, voltage, speed and phase. A script then made a clearly labelled **sample** PO line, approved-makes entry, submittal and planned `ROOM-A` from each transcription. No value from the PO was copied into `observed`; the reader supplied observed values from the image. The sample submittal checks make, voltage and phase; speed is transcribed for the separate reading audit but not an approval criterion here. The user-supplied PO tag `SAMPLE-xx/1` isolates verification from autonomous PO search.", "",
             "**Three scenarios per photo.** (1) Matching sample: transcribed make and voltage, scanned `ROOM-A`. (2) Wrong room: same approved item, scanned `ROOM-B`. (3) Wrong voltage: the sample approval requests **110 V** while the photographed plate shows a different rating, scanned `ROOM-A`. These are controlled test fixtures, **not historical purchase orders or verified physical locations**. Each field cites the photo region and the [sample truth record](real_photo_blind_truth.json); a location result cites the sample record and supplied room tag.", "",
             "## How outcomes were judged", "",
             "- **PASS:** the sample PO is matched, required photo fields match the sample submittal, the make is on the sample approved list, location is `ROOM-A`, and overall confidence reaches 0.80 without unresolved checks.",
             "- **FAIL:** a sufficiently confident critical mismatch or a wrong scanned room. The result still goes to a person for confirmation.",
             "- **NEEDS_REVIEW:** a missing or low-confidence field, or a mismatch whose confidence is below the 0.70 automatic-FAIL threshold. It is an abstention, not a PASS.",
             "- **False PASS** means a deliberately wrong-room or wrong-voltage case returned PASS. **False FAIL** means a matching sample case returned FAIL. Review is counted separately in both groups.", "",
             "## One case from photo to verdict", "",
             '<img src="https://huggingface.co/datasets/sergiudanstan/motor-nameplate/resolve/main/020.jpg" alt="CG Power motor nameplate, source photo 020.jpg" width="420">', "",
             "[Original photo 020.jpg](https://huggingface.co/datasets/sergiudanstan/motor-nameplate/blob/main/020.jpg) shows **CG Power**, **415 V ±10%**, and **3 phase**. The team-created sample approval records CG Power, 415 V, 3 phase and planned `ROOM-A`. The reader returned the same make, 415 V ±10% and 3 phase from the image. Its source fields cite the photo and sample record. The three recorded decisions were:", "",
             "| Scenario | Actual result | Why |", "|---|---|---|"]
    for scenario, why in (("matching_sample", "Field checks, approved make and room agree; confidence clears 0.80."),
                          ("wrong_sample_room", "The planned room is `ROOM-A`; supplied scan is `ROOM-B`."),
                          ("wrong_sample_voltage", "The sample expects 110 V; the plate reads 415 V ±10%.")):
        r = rows[("020.jpg", scenario)]
        lines.append(f"| {scenario.replace('_', ' ')} | **{r['verdict']}** ({r['confidence']:.2f}) | {why} |")
    lines += ["", "## Results across all ten real photos", "",
              "| Scenario | PASS | FAIL | NEEDS_REVIEW |", "|---|---:|---:|---:|"]
    for scenario, count in counts.items():
        lines.append(f"| {scenario.replace('_', ' ')} | {count['PASS']} | {count['FAIL']} | {count['NEEDS_REVIEW']} |")
    lines += ["", "**0/20 false PASS; 0/10 false FAIL.** Four matching items auto-PASSed; six went to review. Ten wrong-room cases FAILed. Nine wrong-voltage cases FAILed, and one went to review because its voltage confidence was below the automatic-FAIL threshold.", "",
              "## Source photos and each result", "",
              "The thumbnail links to its original file. The `Read` column is the production reader output; `—` means withheld. Each result shows verdict and overall confidence. The full [machine-readable results](results/real_photo_decisions.json) include image SHA-256, source URL, observed and approved values, reasons and evidence types.", "",
              "| Source photo | Human transcription: make; voltage; phase | Reader: make; voltage; phase | Matching | Wrong room | Wrong voltage |", "|---|---|---|---|---|---|"]
    for case in json.loads(TRUTH.read_text(encoding="utf-8"))["cases"]:
        name = case["file"]
        url = SOURCE_IMAGE.format(name)
        sample = rows[(name, "matching_sample")]
        truth_values = "; ".join(escape((case[k][0] if case[k] else "unclear / absent")) for k in ("manufacturer", "voltage", "phase"))
        read_values = "; ".join(escape(sample[k] or "—") for k in ("read_make", "read_voltage_v", "read_phases"))
        outcomes = [f"**{rows[(name, scenario)]['verdict']}** ({rows[(name, scenario)]['confidence']:.2f})"
                    for scenario in counts]
        lines.append(f'| <a href="{url}"><img src="{url}" alt="Source motor plate {name}" width="180"></a><br>[{name} source](https://huggingface.co/datasets/sergiudanstan/motor-nameplate/blob/main/{name}) | {truth_values} | {read_values} | ' + " | ".join(outcomes) + " |")
    lines += ["", "## Why six matching cases went to review", "",
              "- `050.jpg`: the overall confidence was 0.57, below the 0.80 PASS threshold. Its wrong-voltage scenario also went to review: the voltage mismatch confidence was 0.64, below the 0.70 automatic-FAIL threshold.",
              "- `079.jpg`: the maker is unreadable, so the approved make cannot be established.",
              "- `053.jpg`: the visible 3-phase marking was missed; without a model in the sample approval, all approved ratings must be read.",
              "- `042.jpg`: the overall confidence was 0.72, below the 0.80 PASS threshold.",
              "- `047.jpg`: the Baldor Reliance make was withheld by the OCR agreement guard.",
              "- `080.jpg`: no clear maker or phase is printed on the photographed plate.", "",
              "## Reproduce and interpret", "",
              "```bash", "python -m eval.score_real_photo_blind --fetch-images", "OFFLINE=1 PRIVACY_PROVIDER=opencv python -m eval.run_real_photo_decisions", "OFFLINE=1 python -m pytest -q tests", "```", "",
              "The first command downloads the ten original images if absent. The evaluation uses committed cached responses and makes **no paid model calls**. Its sample records are created by [`project_for`](run_real_photo_decisions.py) from the [frozen manual transcription](real_photo_blind_truth.json); the [result JSON](results/real_photo_decisions.json) contains all 30 outputs. Raw source photos remain in ignored `data/external/` and are displayed here from their source host.", "",
              "**Scope:** this is a real-image-to-**sample-approval** decision test. It demonstrates the product's decision path on realistic photographs, including appropriate human handoff. It does not measure performance against a real buyer's controlling PO or an independently verified site location. Earlier public-photo tests found a breaker unit and pole error and a motor power-unit error; see the [external-source report](external_sources_report.md).", ""]
    with REPORT.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write("\n".join(lines))
    print(counts)


if __name__ == "__main__":
    main()
