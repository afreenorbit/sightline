"""OCR with Amazon Textract (DetectDocumentText): text lines and words with boxes and confidence.

Textract is the independent second reader. Claude's reading of each field must be found in
Textract's text (see align.py / guard.py), otherwise critical values are not reported.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import cv2
import numpy as np
from PIL import Image

from .. import cache
from ..config import settings
from ..schemas import BBox, ModelCall, OcrToken
from .imageio import sha256, to_jpeg


@dataclass
class OcrResult:
    lines: list[OcrToken] = field(default_factory=list)
    words: list[OcrToken] = field(default_factory=list)
    engine: str = "none"
    variant: str = "original"
    calls: list[ModelCall] = field(default_factory=list)

    @property
    def mean_conf(self) -> float:
        if not self.words:
            return 0.0
        return sum(w.conf for w in self.words) / len(self.words)

    @property
    def full_text(self) -> str:
        return "\n".join(t.text for t in self.lines)


def _parse_blocks(blocks: list[dict]) -> tuple[list[OcrToken], list[OcrToken]]:
    lines, words = [], []
    for b in blocks:
        if b.get("BlockType") not in {"LINE", "WORD"}:
            continue
        bb = b["Geometry"]["BoundingBox"]
        tok = OcrToken(text=b.get("Text", ""), conf=round(b.get("Confidence", 0) / 100.0, 4),
                       bbox=BBox(x=round(bb["Left"], 4), y=round(bb["Top"], 4), w=round(bb["Width"], 4), h=round(bb["Height"], 4)))
        (lines if b["BlockType"] == "LINE" else words).append(tok)
    return lines, words


def _textract(jpeg: bytes) -> tuple[list[dict], int]:
    import boto3

    t0 = time.time()
    client = boto3.client("textract", region_name=settings().aws_region)
    resp = client.detect_document_text(Document={"Bytes": jpeg})
    keep = [{"BlockType": b["BlockType"], "Text": b.get("Text", ""), "Confidence": b.get("Confidence", 0),
             "Geometry": {"BoundingBox": b["Geometry"]["BoundingBox"]}}
            for b in resp.get("Blocks", []) if b["BlockType"] in {"LINE", "WORD"}]
    return keep, int((time.time() - t0) * 1000)


def _clahe(img: Image.Image) -> Image.Image:
    arr = np.asarray(img)
    lab = cv2.cvtColor(arr, cv2.COLOR_RGB2LAB)
    l, a, b = cv2.split(lab)
    l = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8)).apply(l)
    return Image.fromarray(cv2.cvtColor(cv2.merge([l, a, b]), cv2.COLOR_LAB2RGB))


def _run(img: Image.Image, variant: str) -> OcrResult:
    jpeg = to_jpeg(img, 92)
    key = sha256(jpeg)
    hit = cache.get("textract", key)
    calls: list[ModelCall] = []
    if hit is not None:
        blocks = hit["blocks"]
        calls.append(ModelCall(model="amazon-textract", purpose=f"ocr_{variant}", cost_usd=0.0015, cached=True,
                               latency_ms=hit.get("latency_ms", 0)))
    elif settings().offline or settings().ocr_provider == "none":
        raise cache.OfflineMiss(f"no recorded Textract response for {key[:12]}")
    else:
        blocks, ms = _textract(jpeg)
        cache.put("textract", key, {"blocks": blocks, "latency_ms": ms})
        calls.append(ModelCall(model="amazon-textract", purpose=f"ocr_{variant}", cost_usd=0.0015, latency_ms=ms))
    lines, words = _parse_blocks(blocks)
    return OcrResult(lines=lines, words=words, engine="amazon-textract", variant=variant, calls=calls)


def read(img: Image.Image, quality_score: float) -> OcrResult:
    """OCR the image; when the read is weak, also try a contrast-enhanced (CLAHE) copy and keep the better."""
    if settings().ocr_provider == "none":
        return OcrResult()
    try:
        first = _run(img, "original")
    except cache.OfflineMiss:
        return OcrResult(engine="unavailable")
    if first.mean_conf >= 0.85 and quality_score >= 0.5:
        return first
    try:
        second = _run(_clahe(img), "clahe")
    except cache.OfflineMiss:
        return first
    best = second if second.mean_conf > first.mean_conf + 0.02 else first
    best.calls = first.calls + second.calls
    return best
