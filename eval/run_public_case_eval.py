"""Read selected public-report nameplates via the deployed API (billable).

Run `python scripts/fetch_public_case_data.py` first. Source PDFs and image
crops remain under ignored data/external/. The source documents are not
purchase orders or approved submittals; grade conclusions by hand.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "data" / "external" / "public_cases"
INPUTS = (
    ("dc_roof", "dc_facility.pdf", 102, "extracted/dc_facility_p102_4_rgb.jpg"),
    ("dc_room", "dc_facility.pdf", 103, "extracted/dc_facility_p103_4_rgb.jpg"),
    ("metro_switchgear", "metro_investigation.pdf", 59, "extracted/metro_switchgear_crop.jpg"),
    ("hos_plate_4404", "HOS listing 9743", None, "hos/4404.jpg"),
    ("hos_plate_6714", "HOS listing 9743", None, "hos/6714.jpg"),
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--endpoint", default="https://dzmiyttaowyci.cloudfront.net")
    parser.add_argument("--output", type=Path, default=ROOT / "eval" / "results" / "public_cases.json")
    parser.add_argument("--case", action="append", dest="cases", help="Run only these case IDs")
    args = parser.parse_args()
    rows = []
    if args.cases and args.output.exists():
        rows = json.loads(args.output.read_text(encoding="utf-8"))["rows"]
    for case_id, pdf, page, image in INPUTS:
        if args.cases and case_id not in args.cases:
            continue
        data = (CASES / image).read_bytes()
        response = httpx.post(args.endpoint.rstrip("/") + "/v1/read",
                              files={"file": (Path(image).name, data, "image/jpeg")}, timeout=90)
        response.raise_for_status()
        reading = response.json()
        rows = [row for row in rows if row["case_id"] != case_id]
        rows.append({
            "case_id": case_id, "source_pdf": pdf, "pdf_page": page,
            "image": image, "image_sha256": hashlib.sha256(data).hexdigest(),
            "reading_id": reading["reading_id"], "equipment_type": reading["equipment_type"],
            "fields": [{k: field.get(k) for k in ("name", "value", "raw_text", "unit", "guarded")}
                       for field in reading["fields"]],
            "unclear_fields": reading["unclear_fields"],
            "cost_usd": reading["cost_usd"], "latency_ms": reading["latency_ms"],
            "models_used": reading["models_used"],
        })
        print(f"{case_id}: {len(reading['fields'])} fields, ${reading['cost_usd']:.4f}")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes((json.dumps({"kind": "public_report_cases", "rows": rows}, indent=2) + "\n")
                            .encode("utf-8"))
    print(args.output)


if __name__ == "__main__":
    main()
