"""read_label(image) -> LabelReading.

privacy blur -> quality -> Textract OCR -> Claude vision (with OCR hint) -> fallback model if the
read is weak -> align each value to OCR boxes -> no-invention guard.
"""
from __future__ import annotations

import datetime as dt
import os
import time
import uuid
from dataclasses import dataclass

from .. import cache
from ..config import settings, thresholds
from ..schemas import CANONICAL_FIELDS, ExtractedField, LabelReading, ModelCall
from . import align as align_mod
from . import guard, imageio, ocr, privacy, quality, recheck, vision
from .normalise import FIELD_UNITS, norm_model


class PrivacyRejected(Exception):
    def __init__(self, note: str):
        super().__init__(note)
        self.note = note


@dataclass
class ReadOutput:
    reading: LabelReading
    jpeg: bytes            # privacy-processed image actually stored and sent to models
    debug: list[dict]


def _new_id(prefix: str) -> str:
    return f"{prefix}_{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d')}_{uuid.uuid4().hex[:8]}"


def _weak(data: dict) -> bool:
    fields = data.get("fields") or []
    crit = [f for f in fields if f.get("name") in guard.CRITICAL_READ_FIELDS]
    if not crit:
        return True
    low = [f for f in crit if f.get("vision_confidence") == "low" or f.get("value") is None]
    return len(low) / len(crit) > thresholds()["FALLBACK_LOW_FRAC"]


def read_label(data: bytes, image_id: str | None = None) -> ReadOutput:
    t0 = time.time()
    s = settings()
    th = thresholds()
    calls: list[ModelCall] = []
    debug: list[dict] = []

    img = imageio.downscale(imageio.load(data), s.max_image_px)
    img, priv, pcalls = privacy.protect(img)
    calls += pcalls
    if priv.rejected:
        raise PrivacyRejected(priv.note or "face in frame")
    jpeg = imageio.to_jpeg(img, 90)
    sha = imageio.sha256(jpeg)
    image_id = image_id or f"img_{sha[:12]}"

    q = quality.assess(img)
    o = ocr.read(img, q.score)
    calls += o.calls
    line_texts = [t.text for t in o.lines]

    models_used = [o.engine] if o.engine not in {"none", "unavailable"} else []
    vr = None
    try:
        vr = vision.read(jpeg, line_texts, s.model_read)
        calls.append(vr.call)
        if (not vr.ok) or _weak(vr.data) or q.score < th["Q_MIN"]:
            try:
                vr2 = vision.read(jpeg, line_texts, s.model_fallback)
                calls.append(vr2.call)
                if vr2.ok:
                    debug.append({"fallback": s.model_fallback, "reason": "weak first read" if vr.ok else vr.error})
                    vr = vr2
            except cache.OfflineMiss:
                pass
    except cache.OfflineMiss as e:
        debug.append({"vision": "unavailable", "reason": str(e)})
    data_v = vr.data if (vr and vr.ok) else {"equipment_type": "other", "fields": [], "unclear_fields": [], "injection_text_present": False}
    if vr and vr.ok:
        models_used.append(vr.model)

    fields: list[ExtractedField] = []
    seen = set()
    for f in data_v.get("fields", []):
        name = f.get("name")
        if name not in CANONICAL_FIELDS or name in seen:
            continue
        seen.add(name)
        value, raw = f.get("value"), f.get("raw_text")
        target = raw or value
        if name == "isi_mark_present":
            # A visual mark, not text: agree if OCR saw "ISI" or a CM/L number.
            txt = o.full_text.upper()
            agree = ("ISI" in txt) or ("CM/L" in txt.replace(" ", ""))
            hit = align_mod.align("ISI", o.lines, o.words, th["ALIGN_MIN"]) if agree else None
            fields.append(ExtractedField(name=name, value=value, unit=None, raw_text=raw, bbox=hit.bbox if hit else None,
                                         ocr_confidence=hit.conf if hit else 0.0, vision_confidence=f.get("vision_confidence", "low"),
                                         agreement=agree))
            continue
        hit = align_mod.align(target, o.lines, o.words, th["ALIGN_MIN"])
        if value and raw and value != raw:
            # Also look for the bare value (+unit): symbols around it (e.g. 'IΔn 30mA') often lower OCR confidence.
            unit_txt = f.get("unit") or ""
            hit2 = align_mod.align(f"{value}{unit_txt}" if len(value) <= 3 else value, o.lines, o.words, th["ALIGN_MIN"])
            if hit2.agreement and (not hit.agreement or hit2.conf > hit.conf):
                hit = hit2
        agreement = hit.agreement
        # value must be consistent with its own raw_text (e.g. value '62.5' inside raw '62.5 KVA')
        if agreement and value and raw and norm_model(value) not in norm_model(raw):
            agreement = False
            debug.append({"field": name, "note": "value not contained in raw_text", "value": value, "raw_text": raw})
        unit = f.get("unit") or FIELD_UNITS.get(name)
        fields.append(ExtractedField(
            name=name, value=value, unit=unit, raw_text=raw, bbox=hit.bbox, ocr_confidence=round(hit.conf, 4),
            vision_confidence=f.get("vision_confidence", "low"), agreement=agreement,
            confusion_dependent=hit.confusion_dependent,
        ))
    if os.getenv("EVIDENCE_RECHECK") == "1":
        fields, extra_calls, extra_debug = recheck.recover(img, fields, o.lines, o.words, s.model_read, th["ALIGN_MIN"])
        calls.extend(extra_calls)
        debug.extend(extra_debug)
    fields = guard.apply(fields, debug)
    injection = bool(data_v.get("injection_text_present")) or guard.injection_in_text(o.full_text)

    cost = round(sum(c.cost_usd for c in calls), 6)
    models_used.extend(c.model for c in calls if c.model.startswith("claude-") and c.model not in models_used)
    reading = LabelReading(
        reading_id=_new_id("rd"), image_id=image_id, image_sha256=sha,
        equipment_type=data_v.get("equipment_type", "other"), fields=fields,
        unclear_fields=[u for u in data_v.get("unclear_fields", []) if isinstance(u, str)],
        image_quality=q, privacy=priv, ocr_tokens=o.lines, injection_text_detected=injection,
        models_used=models_used, calls=calls, cost_usd=cost,
        latency_ms=int((time.time() - t0) * 1000),
    )
    return ReadOutput(reading=reading, jpeg=jpeg, debug=debug)
