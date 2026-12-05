"""A cropped re-read may clarify an observed value but may not invent or replace one."""
from PIL import Image

from sightline.perception import recheck
from sightline.perception.ocr import OcrResult
from sightline.perception.vision import VisionRead
from sightline.schemas import BBox, ExtractedField, ModelCall, OcrToken


def _field(value=None):
    return ExtractedField(name="rated_voltage_v", value=value, raw_text="415 V", agreement=value is not None,
                          bbox=BBox(x=0.45, y=0.45, w=0.1, h=0.04), ocr_confidence=0.5,
                          vision_confidence="low")


def _mock(monkeypatch, value, ocr_text="415 V"):
    token = OcrToken(text=ocr_text, bbox=BBox(x=0.45, y=0.45, w=0.1, h=0.04), conf=0.98)
    monkeypatch.setattr(recheck.ocr, "read", lambda *_: OcrResult(lines=[token], words=[token], engine="amazon-textract"))
    monkeypatch.setattr(recheck.vision, "read", lambda *_: VisionRead(
        model="claude-haiku-5-5", data={"fields": [{"name": "rated_voltage_v", "value": value,
                                                  "raw_text": f"{value} V", "vision_confidence": "high"}]},
        call=ModelCall(model="claude-haiku-5-5", purpose="read_label")))
    return token


def test_recheck_accepts_only_corroborated_same_photo_value(monkeypatch):
    token = _mock(monkeypatch, "415")
    out, _, debug = recheck.recover(Image.new("RGB", (1000, 800)), [_field()], [token], [token],
                                    "claude-haiku-5-5", 85)
    assert out[0].value == "415" and out[0].agreement and out[0].ocr_confidence == 0.98
    assert debug[0]["rechecked"]
    assert 0 <= out[0].bbox.x <= 1 and 0 <= out[0].bbox.y <= 1


def test_recheck_rejects_new_or_unsupported_value(monkeypatch):
    img = Image.new("RGB", (1000, 800))
    token = _mock(monkeypatch, "110", "110 V")
    out, _, _ = recheck.recover(img, [_field()], [token], [token], "claude-haiku-5-5", 85)
    assert out[0].value is None
    out, _, _ = recheck.recover(img, [_field("415")], [token], [token], "claude-haiku-5-5", 85)
    assert out[0].value == "415" and out[0].ocr_confidence == 0.5
    token = _mock(monkeypatch, "415", "110 V")
    out, _, _ = recheck.recover(img, [_field()], [token], [token], "claude-haiku-5-5", 85)
    assert out[0].value is None


def test_recheck_cannot_lower_existing_evidence_confidence(monkeypatch):
    token = _mock(monkeypatch, "415")
    original = _field("415").model_copy(update={"ocr_confidence": 0.99, "vision_confidence": "high"})
    out, _, _ = recheck.recover(Image.new("RGB", (1000, 800)), [original], [token], [token],
                                "claude-haiku-5-5", 85)
    assert out[0] == original


def test_recheck_failure_preserves_first_read(monkeypatch):
    def fail(*_args):
        raise ConnectionError("Textract unavailable")

    monkeypatch.setattr(recheck.ocr, "read", fail)
    original = _field()
    token = OcrToken(text="415 V", bbox=original.bbox, conf=0.5)
    out, calls, debug = recheck.recover(Image.new("RGB", (1000, 800)), [original], [token], [token],
                                        "claude-haiku-5-5", 85)
    assert out[0] == original and not calls and debug[0]["recheck_error"] == "ConnectionError"
