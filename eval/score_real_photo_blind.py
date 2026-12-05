"""Score pre-transcribed real plate photos against saved public reader outputs.

No model calls. The truth file was written before inspecting these five outputs.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TRUTH = ROOT / "eval/real_photo_blind_truth.json"
READS = ROOT / "eval/results/public.json"
IMAGES = ROOT / "data/external/hf_motor_nameplate/images"
RESULT = ROOT / "eval/results/real_photo_blind.json"
REPORT = ROOT / "eval/real_photo_blind_report.md"
FIELDS = ("manufacturer", "voltage", "rpm", "phase")


def canonical(value: str) -> str:
    value = value.upper().replace("THREE-PHASE", "3").replace("THREE PHASE", "3")
    value = value.replace("3 PHASE", "3").replace("3PHASE", "3")
    return re.sub(r"[^A-Z0-9]", "", value)


def score(truth: dict, reads: dict, image_dir: Path = IMAGES) -> dict:
    by_file = {row["file"]: row for row in reads["rows"]}
    rows = []
    for case in truth["cases"]:
        name = case["file"]
        image = image_dir / name
        read = by_file[name]
        fields = []
        for field in FIELDS:
            accepted = case[field]
            observed = read["comparisons"][field]["read"]
            if not accepted:
                status = "correct_abstention" if observed is None else "unsupported_value"
            elif observed is None:
                status = "missed_field"
            elif canonical(observed) in {canonical(v) for v in accepted}:
                status = "correct_value"
            else:
                status = "wrong_value"
            fields.append({"field": field, "truth": accepted, "read": observed, "status": status})
        rows.append({"file": name, "sha256": hashlib.sha256(image.read_bytes()).hexdigest(),
                     "fields": fields, "cost_usd": read["cost_usd"],
                     "api_latency_ms": read.get("api_latency_ms")})
    counts = {status: sum(f["status"] == status for row in rows for f in row["fields"])
              for status in ("correct_value", "missed_field", "wrong_value",
                             "correct_abstention", "unsupported_value")}
    return {"source": truth["source"], "method": truth["method"],
            "selection": truth["selection"], "excluded_non_photos": truth["excluded_non_photos"],
            "counts": counts, "rows": rows}


def main() -> None:
    truth = json.loads(TRUTH.read_text(encoding="utf-8"))
    reads = json.loads(READS.read_text(encoding="utf-8"))
    if "--fetch-images" in sys.argv:
        IMAGES.mkdir(parents=True, exist_ok=True)
        for case in truth["cases"]:
            image = IMAGES / case["file"]
            if not image.exists():
                url = "https://huggingface.co/datasets/sergiudanstan/motor-nameplate/resolve/main/" + case["file"]
                request = urllib.request.Request(url, headers={"User-Agent": "sightline-eval/1.0"})
                image.write_bytes(urllib.request.urlopen(request, timeout=60).read())
    result = score(truth, reads)
    with RESULT.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    c = result["counts"]
    lines = ["# Pre-transcribed real equipment photos", "",
             "Ten physical motor nameplate photos from the [public motor dataset](https://huggingface.co/datasets/sergiudanstan/motor-nameplate-labels) were selected from previously unaudited saved reads. Two seeded samples of ten also contained ten diagrams or editorial graphics; those were excluded **before** looking at outputs. The four fields for each retained photo were transcribed visually in [the frozen truth file](real_photo_blind_truth.json) before opening its saved reader output. This is a blinded *manual comparison* of existing outputs, not a new live or prospective model run.", "",
             f"**Result:** {c['correct_value']}/{c['correct_value'] + c['missed_field'] + c['wrong_value']} printed fields correct; {c['missed_field']} missed; {c['wrong_value']} wrong; {c['correct_abstention']}/{c['correct_abstention'] + c['unsupported_value']} unclear or absent fields correctly withheld. These are field counts from ten selected photos, not a population accuracy estimate.", "",
             "The source photos are embedded below from the [upstream image collection](https://huggingface.co/datasets/sergiudanstan/motor-nameplate); select a thumbnail for the original. The dataset card labels the collection MIT and says its images originated as web thumbnails. We link to the upstream files rather than commit copies.", "",
             "| Source photo | Correct printed | Missed | Wrong | Correct abstention | Unsupported |", "|---|---:|---:|---:|---:|---:|"]
    for row in result["rows"]:
        n = {k: sum(f["status"] == k for f in row["fields"]) for k in c}
        url = "https://huggingface.co/datasets/sergiudanstan/motor-nameplate/resolve/main/" + row["file"]
        photo = f'<a href="{url}"><img src="{url}" alt="Source motor plate {row["file"]}" width="180"></a><br>[{row["file"]} source](https://huggingface.co/datasets/sergiudanstan/motor-nameplate/blob/main/{row["file"]})'
        lines.append(f"| {photo} | {n['correct_value']} | {n['missed_field']} | {n['wrong_value']} | {n['correct_abstention']} | {n['unsupported_value']} |")
    lines += ["", "The misses are `053.jpg` (the plate says `3~motor`, but the reader left phase empty) and `047.jpg` (the visible Baldor Reliance make was withheld). On `079.jpg` and `080.jpg`, maker or phase information was unclear or unprinted, and the reader withheld it. Multiple voltage and speed values were accepted only when printed on the same plate; this evaluation does not check whether the reader kept a coherent frequency row across fields.", "",
              "The dataset's generated labels were **not** used as truth. The [per-photo result](results/real_photo_blind.json) includes the saved reader values, accepted markings, status, image SHA-256, cost estimates, and API timings. Image bytes remain in ignored `data/external/`. Reproduce with `python -m eval.score_real_photo_blind --fetch-images` (or omit the flag when the photos are already present). This may download the ten source images but makes no billable model calls.", "",
              "These photos have no linked project purchase orders, controlling submittals, or verified site locations. This result measures selected photo field reading only. It does **not** establish real-world installation PASS/FAIL accuracy or calibrated confidence. Previous [external-source tests](external_sources_report.md) exposed a breaker unit and pole error and a motor power-unit error, so this ten-photo result should not be presented as eliminating those known failures.", ""]
    with REPORT.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write("\n".join(lines))
    print(c)


if __name__ == "__main__":
    main()
