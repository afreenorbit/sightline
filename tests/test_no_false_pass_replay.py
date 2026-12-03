"""Replays every synthetic photo of the held-out test split offline: a planted problem must never PASS."""
import json

import pytest

from sightline import service
from tests.conftest import ROOT

TRUTHS = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((ROOT / "data" / "truth").glob("L*.json"))]
CASES = [(t, im) for t in TRUTHS if t["split"] == "test" for im in t["images"]]


@pytest.mark.parametrize("t,im", CASES, ids=[f"{t['label_id']}-{im['variant']}" for t, im in CASES])
def test_no_false_pass(t, im):
    r = service.verify_item("demo_dc_extension", image_path=str(ROOT / "data" / "images" / im["file"]), force=True,
                            po_id=t["input"].get("po_id"), line=t["input"].get("line"), location_id=t["input"].get("location_id"))
    if t["expected_verdict"] != "PASS":
        assert r.overall.verdict != "PASS", r.overall.reasons
