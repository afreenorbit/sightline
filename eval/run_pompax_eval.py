"""Run a fixed Pompax test subset through /v1/read (live, billable).

Run `python scripts/fetch_public_data.py pompax` first.
Its labels say whether a nameplate is present, not what fields it contains.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import hashlib
import json
from pathlib import Path

import httpx
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
PARQUET = ROOT / "data" / "external" / "pompax" / "test-00000-of-00001.parquet"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--endpoint", default="https://dzmiyttaowyci.cloudfront.net")
    ap.add_argument("--output", type=Path, default=ROOT / "eval" / "results" / "pompax_subset.json")
    args = ap.parse_args()
    rows = pq.read_table(PARQUET).to_pylist()
    negatives = [r for r in rows if r["label"] == 1]
    positives = [r for r in rows if r["label"] == 2]
    # All 30 non-nameplates and 30 evenly spaced nameplates; exclude the one unlabeled row.
    selected = negatives + [positives[i * len(positives) // 30] for i in range(30)]

    def read(row: dict) -> dict:
        data = row["image"]["bytes"]
        record = {"image_id": row["image_id"], "label": row["label"],
                  "sha256": hashlib.sha256(data).hexdigest()}
        try:
            response = httpx.post(
                args.endpoint.rstrip("/") + "/v1/read",
                files={"file": (f"pompax_{row['image_id']}.jpg", data, "image/jpeg")},
                timeout=90,
            )
            record["status_code"] = response.status_code
            if response.is_success:
                d = response.json()
                record.update({"equipment_type": d["equipment_type"],
                               "fields": [{"name": f["name"], "value": f["value"]} for f in d["fields"]],
                               "cost_usd": d["cost_usd"], "latency_ms": d["latency_ms"]})
            else:
                record["error"] = response.text[:200]
        except httpx.HTTPError as exc:
            record["error"] = str(exc)[:200]
        return record

    with cf.ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(read, selected))
    output = {"kind": "pompax_subset", "source": "kahua-ml/pompax-classification test split",
              "selection": "all 30 label=1 and 30 evenly spaced label=2; label=0 excluded",
              "rows": results}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes((json.dumps(output, indent=2) + "\n").encode("utf-8"))
    print({"rows": len(results), "ok": sum(r.get("status_code") == 200 for r in results),
           "errors": sum(r.get("status_code") != 200 for r in results),
           "cost_usd": round(sum(r.get("cost_usd", 0) for r in results), 4)})
    print(args.output)


if __name__ == "__main__":
    main()
