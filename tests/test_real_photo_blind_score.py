"""The real-photo scorer must distinguish omissions from unsupported values."""
import json

from eval.score_real_photo_blind import READS, TRUTH, score


def test_frozen_photo_audit_scores_saved_reads_and_pins_images(tmp_path):
    truth = json.loads(TRUTH.read_text(encoding="utf-8"))
    reads = json.loads(READS.read_text(encoding="utf-8"))
    for case in truth["cases"]:
        (tmp_path / case["file"]).write_bytes(case["file"].encode())
    result = score(truth, reads, image_dir=tmp_path)
    assert len(result["rows"]) == 10
    assert result["counts"] == {
        "correct_value": 34,
        "missed_field": 2,
        "wrong_value": 0,
        "correct_abstention": 4,
        "unsupported_value": 0,
    }
    assert all(len(row["sha256"]) == 64 for row in result["rows"])
    assert any(field["status"] == "missed_field" and field["field"] == "phase"
               for row in result["rows"] for field in row["fields"])
