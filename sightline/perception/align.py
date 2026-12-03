"""Tie each value Claude read to the OCR tokens that contain it (gives the photo bbox + an
independent agreement signal)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from rapidfuzz import fuzz

from ..schemas import BBox, OcrToken
from .normalise import confusion_key


def _n(s: str) -> str:
    return re.sub(r"[\s\-_.:/,()]", "", s.upper())


@dataclass
class AlignHit:
    bbox: Optional[BBox]
    conf: float
    score: float
    agreement: bool
    confusion_dependent: bool
    token_text: Optional[str]


def _spans(words: list[OcrToken], max_len: int = 4) -> list[OcrToken]:
    """Adjacent-word spans on the same text row (values printed with a space, e.g. '62.5 KVA')."""
    out = []
    for i in range(len(words)):
        for j in range(i + 1, min(len(words), i + max_len)):
            a, b = words[i], words[j]
            if abs((a.bbox.y + a.bbox.h / 2) - (b.bbox.y + b.bbox.h / 2)) > max(a.bbox.h, b.bbox.h) * 0.6:
                break
            seg = words[i:j + 1]
            x0 = min(t.bbox.x for t in seg)
            y0 = min(t.bbox.y for t in seg)
            x1 = max(t.bbox.x + t.bbox.w for t in seg)
            y1 = max(t.bbox.y + t.bbox.h for t in seg)
            out.append(OcrToken(text=" ".join(t.text for t in seg), conf=min(t.conf for t in seg),
                                bbox=BBox(x=x0, y=y0, w=x1 - x0, h=y1 - y0)))
    return out


def align(target: Optional[str], lines: list[OcrToken], words: list[OcrToken], align_min: float = 85) -> AlignHit:
    if not target or not (lines or words):
        return AlignHit(None, 0.0, 0.0, False, False, None)
    t = _n(target)
    if not t:
        return AlignHit(None, 0.0, 0.0, False, False, None)
    cands = words + _spans(words) + lines
    best: tuple[float, float, Optional[OcrToken]] = (0.0, 0.0, None)
    for c in cands:
        ct = _n(c.text)
        if not ct:
            continue
        if len(t) <= 3:
            score = 100.0 if (t == ct or re.search(rf"(?<![A-Z0-9]){re.escape(t)}(?![0-9])", ct) or t in ct and len(ct) <= 6) else 0.0
        else:
            score = float(fuzz.partial_ratio(t, ct)) if len(ct) >= len(t) * 0.6 else 0.0
        area = c.bbox.w * c.bbox.h
        # Among agreeing tokens prefer the most confident, then the smallest box.
        key_new = (min(score, align_min), c.conf, -area)
        key_old = (min(best[0], align_min), best[2].conf if best[2] is not None else -1, -best[1])
        if best[2] is None or key_new > key_old or (score >= align_min > best[0]):
            best = (score, area, c)
    score, _, tok = best
    if tok is not None and score >= align_min:
        return AlignHit(tok.bbox, tok.conf, score, True, False, tok.text)
    # Not found as-is: would it match if OCR-confusable characters were merged (O/0, I/1, S/5, ...)?
    tk = confusion_key(t)
    for c in cands:
        ck = confusion_key(_n(c.text))
        if tk and (tk == ck or (len(tk) > 3 and tk in ck)):
            return AlignHit(c.bbox, c.conf, score, False, True, c.text)
    return AlignHit(tok.bbox if tok is not None and score >= 60 else None, tok.conf if tok is not None else 0.0, score, False, False,
                    tok.text if tok is not None else None)
