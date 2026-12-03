"""Confidence scoring (BUILD_PLAN 7.7). Monotone: worse evidence never raises confidence."""
from __future__ import annotations

from ..schemas import ExtractedField, ImageQuality

VISION_FACTOR = {"high": 1.0, "medium": 0.85, "low": 0.6}


def field_conf(f: ExtractedField, q: ImageQuality, th: dict) -> float:
    # Two independent readers (Textract + Claude) agreeing is strong evidence on its own, so OCR's
    # token confidence is rescaled to [0.5, 1] when they agree; without agreement it is halved.
    ocr = max(0.0, min(1.0, f.ocr_confidence))
    c = (0.5 + 0.5 * ocr) if f.agreement else 0.5 * ocr
    c *= VISION_FACTOR.get(f.vision_confidence, 0.6)
    c *= min(1.0, q.score / th["Q_REF"]) if th["Q_REF"] > 0 else 1.0
    c *= 0.7 if f.confusion_dependent else 1.0
    if q.score < th["Q_MIN"]:
        c = min(c, 0.6)
    return round(max(0.0, min(1.0, c)), 4)


def overall(critical_confs: list[float], match_score: float, missing_critical: int) -> float:
    if not critical_confs:
        return 0.0
    c = min(critical_confs) * min(1.0, match_score / 0.95) * (0.9 ** missing_critical)
    return round(max(0.0, min(1.0, c)), 4)
