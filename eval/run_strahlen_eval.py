"""Read STRAHLEN's CC BY motor image against its reviewed table.

Run `python scripts/fetch_public_data.py strahlen` first. The archive contains
attribute tables and photo URLs, not photo bytes. This run calls the live API.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
from zipfile import ZipFile

import httpx

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "data" / "external" / "strahlen" / "STRAHLEN_Dataset.zip"
IMAGE_ID = "motor_image_002"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--endpoint", default="https://dzmiyttaowyci.cloudfront.net")
    ap.add_argument("--output", type=Path, default=ROOT / "eval" / "results" / "strahlen_sample.json")
    args = ap.parse_args()
    with ZipFile(ARCHIVE) as archive:
        metadata = list(csv.DictReader(io.StringIO(
            archive.read("STRAHLEN_Dataset/images/images_metadata.csv").decode("utf-8-sig"))))
        photo = next(row for row in metadata if row["image_id"] == IMAGE_ID)
        if photo["source_image_license"] != "cc-by-3.0":
            raise ValueError("Unexpected photo licence")
        table = archive.read("STRAHLEN_Dataset/tables_nvu/motor/motor_nvu_002.csv")
    response = httpx.get(photo["source_image_url"], timeout=30)
    response.raise_for_status()
    data = response.content
    digest = hashlib.sha256(data).hexdigest()
    if digest != photo["source_image_sha256"]:
        raise ValueError("Photo digest differs from STRAHLEN metadata")
    read = httpx.post(args.endpoint.rstrip("/") + "/v1/read",
                      files={"file": (IMAGE_ID + ".jpg", data, "image/jpeg")}, timeout=90)
    read.raise_for_status()
    result = read.json()
    output = {"kind": "strahlen_sample", "image_id": IMAGE_ID,
              "source_page": photo["source_page_url"], "source_image": photo["source_image_url"],
              "license": photo["source_image_license"], "sha256": digest,
              "table_nvu_sha256": hashlib.sha256(table).hexdigest(),
              "reading_id": result["reading_id"],
              "equipment_type": result["equipment_type"],
              "fields": [{k: f.get(k) for k in ("name", "value", "unit", "guarded")}
                         for f in result["fields"]],
              "cost_usd": result["cost_usd"], "latency_ms": result["latency_ms"]}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes((json.dumps(output, indent=2) + "\n").encode("utf-8"))
    print(IMAGE_ID, len(result["fields"]), f"${result['cost_usd']:.4f}", args.output)


if __name__ == "__main__":
    main()
