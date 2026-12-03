"""Image quality: blur (variance of Laplacian), glare (saturated pixels), combined score."""
from __future__ import annotations

import math

import cv2
import numpy as np
from PIL import Image

from ..schemas import ImageQuality


def assess(img: Image.Image) -> ImageQuality:
    w, h = img.size
    small = img.copy()
    small.thumbnail((1000, 1000))
    arr = np.asarray(small)
    gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)
    lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    # var ~1000+ sharp -> 0 ; var ~30 -> 0.5 ; var <=1 -> 1
    blur = 1.0 - min(1.0, math.log10(lap_var + 1.0) / 3.0)
    # Glare = contiguous clipped highlights (opening removes isolated noise / white paper grain).
    clipped = (gray >= 254).astype(np.uint8)
    clipped = cv2.morphologyEx(clipped, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8))
    glare = min(1.0, float(clipped.mean()) * 4.0)
    score = max(0.0, min(1.0, (1.0 - blur) * (1.0 - 0.6 * glare)))
    # Very small images read badly no matter how sharp.
    if max(w, h) < 500:
        score *= max(w, h) / 500
    return ImageQuality(blur=round(blur, 3), glare=round(glare, 3), score=round(score, 3), width=w, height=h)
