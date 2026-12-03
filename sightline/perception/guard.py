"""The no-invention guard.

A critical value (make, model, serial, ratings, CM/L ...) is reported only if an independent OCR
engine also found it in the photo. Otherwise the value is set to null and the field becomes
UNSURE downstream. Claude's unconfirmed guess is kept only in the debug log, never in output.
"""
from __future__ import annotations

import re

from ..schemas import ExtractedField

CRITICAL_READ_FIELDS = {
    "make", "model", "serial_no", "rated_power_kva", "rated_power_kw", "rated_current_a",
    "rated_voltage_v", "breaking_capacity_ka", "trip_curve", "residual_current_ma", "poles",
    "phases", "cml_number", "cooling_capacity_tr", "cable_size_sqmm",
}

INJECTION_RE = re.compile(
    r"(ignore (all|any|previous|prior)|system\s*:|assistant\s*:|mark (this|item|it) (as )?(verified|pass|approved)|"
    r"you are (an|a) (ai|assistant)|instruction|override|disregard|prompt)", re.I)


def apply(fields: list[ExtractedField], debug: list[dict]) -> list[ExtractedField]:
    out = []
    for f in fields:
        if f.name in CRITICAL_READ_FIELDS and f.value is not None and not f.agreement and not f.confusion_dependent:
            debug.append({"field": f.name, "unconfirmed_value": f.value, "raw_text": f.raw_text,
                          "reason": "value not found in OCR text of the photo"})
            f = f.model_copy(update={"value": None, "guarded": True})
        out.append(f)
    return out


def injection_in_text(text: str) -> bool:
    return bool(INJECTION_RE.search(text or ""))
