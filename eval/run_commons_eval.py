"""Read the three downloaded Commons photos on the deployed API.

Run `python scripts/fetch_public_data.py commons_equipment` first. Photos stay
under ignored data/external/. This makes live API calls and incurs a small cost.
The human audit is in eval/commons_audit.json; this script does not grade itself.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
PHOTOS = ROOT / "data" / "external" / "commons_equipment"
FILES = (
    "Motor_Nameplate.jpg",
    "Circuit_breaker_10amps.jpg",
    "Generator_Nameplate_PF_Percent.JPG",
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--endpoint", default="https://dzmiyttaowyci.cloudfront.net")
    parser.add_argument("--output", type=Path, default=ROOT / "eval" / "results" / "commons_equipment.json")
    args = parser.parse_args()
    rows = []
    for name in FILES:
        path = PHOTOS / name
        data = path.read_bytes()
        response = httpx.post(
            args.endpoint.rstrip("/") + "/v1/read",
            files={"file": (name, data, "image/jpeg")},
            timeout=90,
        )
        response.raise_for_status()
        reading = response.json()
        rows.append({
            "file": name,
            "sha256": hashlib.sha256(data).hexdigest(),
            "reading_id": reading["reading_id"],
            "equipment_type": reading["equipment_type"],
            "fields": [{k: f.get(k) for k in ("name", "value", "raw_text", "unit", "guarded")}
                       for f in reading["fields"]],
            "cost_usd": reading["cost_usd"],
            "latency_ms": reading["latency_ms"],
            "models_used": reading["models_used"],
        })
        print(f"{name}: {len(reading['fields'])} fields, ${reading['cost_usd']:.4f}")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes((json.dumps({"kind": "commons_equipment", "rows": rows}, indent=2) + "\n").encode("utf-8"))
    print(args.output)


if __name__ == "__main__":
    main()
