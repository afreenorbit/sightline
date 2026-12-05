"""Bounded, evidence-only re-read of uncertain fields from a privacy-processed photo.

This is opt-in. A crop never supplies a field from project records: Claude proposes
the value, and fresh Textract OCR of that crop must support it. The full-photo
quality cap still applies to the final verdict.
"""
from __future__ import annotations

from PIL import Image

from ..cache import OfflineMiss
from ..schemas import BBox, ExtractedField, ModelCall, OcrToken
from ..verify.confidence import VISION_FACTOR
from . import align, imageio, ocr, vision
from .normalise import norm_model

RATINGS = {"model", "rated_power_kva", "rated_power_kw", "rated_current_a", "rated_voltage_v",
           "breaking_capacity_ka", "trip_curve", "residual_current_ma", "poles", "phases",
           "cooling_capacity_tr", "cable_size_sqmm"}


def _crop(img: Image.Image, box: BBox) -> tuple[Image.Image, tuple[int, int]]:
    w, h = img.size
    cx = (box.x + box.w / 2) * w
    cy = (box.y + box.h / 2) * h
    cw = min(w, max(360, box.w * w * 5))
    ch = min(h, max(220, box.h * h * 6))
    left = max(0, min(w - cw, round(cx - cw / 2)))
    top = max(0, min(h - ch, round(cy - ch / 2)))
    return img.crop((left, top, left + cw, top + ch)), (left, top)


def _near(tokens: list[OcrToken], offset: tuple[int, int], crop_size: tuple[int, int],
          full_size: tuple[int, int]) -> list[OcrToken]:
    left, top = offset
    cw, ch = crop_size
    w, h = full_size
    return [t for t in tokens if left <= (t.bbox.x + t.bbox.w / 2) * w <= left + cw
            and top <= (t.bbox.y + t.bbox.h / 2) * h <= top + ch]


def _full_box(box: BBox, offset: tuple[int, int], crop_size: tuple[int, int], full_size: tuple[int, int]) -> BBox:
    left, top = offset
    cw, ch = crop_size
    w, h = full_size
    return BBox(x=round((left + box.x * cw) / w, 4), y=round((top + box.y * ch) / h, 4),
                w=round(box.w * cw / w, 4), h=round(box.h * ch / h, 4))


def recover(img: Image.Image, fields: list[ExtractedField], lines: list[OcrToken], words: list[OcrToken],
            model: str, align_min: float,
            max_fields: int = 3) -> tuple[list[ExtractedField], list[ModelCall], list[dict]]:
    calls: list[ModelCall] = []
    debug: list[dict] = []
    out = list(fields)
    candidates = [(i, f) for i, f in enumerate(out) if f.name in RATINGS and f.bbox and f.raw_text
                  and (f.value is None or f.vision_confidence != "high" and f.ocr_confidence < 0.85)]
    candidates.sort(key=lambda pair: (pair[1].value is not None, pair[1].ocr_confidence))
    for i, original in candidates[:max_fields]:
        crop, offset = _crop(img, original.bbox)
        nearby_lines = _near(lines, offset, crop.size, img.size)
        nearby_words = _near(words, offset, crop.size, img.size)
        if not nearby_lines and not nearby_words:
            continue
        try:
            crop_ocr = ocr.read(crop, 1.0)
            calls.extend(crop_ocr.calls)
            if not crop_ocr.lines and not crop_ocr.words:
                continue
            reread = vision.read(imageio.to_jpeg(crop), [t.text for t in crop_ocr.lines], model)
            calls.append(reread.call)
        except OfflineMiss:
            continue
        except Exception as exc:  # a failed optional second look must preserve the first read
            debug.append({"field": original.name, "recheck_error": type(exc).__name__})
            continue
        if not reread.ok:
            continue
        for candidate in reread.data.get("fields", []):
            if candidate.get("name") != original.name or not candidate.get("value"):
                continue
            value = candidate["value"]
            raw = candidate.get("raw_text") or value
            # The crop must clarify the same text, not introduce a different nearby rating.
            if norm_model(value) not in norm_model(original.raw_text) or norm_model(value) not in norm_model(raw):
                continue
            if original.value is not None and norm_model(value) != norm_model(original.value):
                continue
            hit = align.align(raw, crop_ocr.lines, crop_ocr.words, align_min)
            if not hit.agreement or hit.bbox is None:
                continue
            new_vision = candidate.get("vision_confidence", "low")
            if original.value is not None:
                old_score = (0.5 + 0.5 * original.ocr_confidence) * VISION_FACTOR[original.vision_confidence]
                new_score = (0.5 + 0.5 * hit.conf) * VISION_FACTOR.get(new_vision, 0.6)
                if new_score <= old_score:
                    continue
            out[i] = original.model_copy(update={
                "value": value, "raw_text": raw, "unit": candidate.get("unit") or original.unit,
                "bbox": _full_box(hit.bbox, offset, crop.size, img.size),
                "ocr_confidence": round(hit.conf, 4),
                "vision_confidence": new_vision,
                "agreement": True, "confusion_dependent": False,
            })
            debug.append({"field": original.name, "rechecked": True, "crop": True})
            break
    return out, calls, debug
