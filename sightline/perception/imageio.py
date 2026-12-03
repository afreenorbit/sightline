"""Image decoding, resizing and hashing helpers."""
from __future__ import annotations

import hashlib
import io

import numpy as np
from PIL import Image, ImageOps


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load(data: bytes) -> Image.Image:
    img = Image.open(io.BytesIO(data))
    img = ImageOps.exif_transpose(img)  # respect phone orientation
    return img.convert("RGB")


def downscale(img: Image.Image, max_px: int) -> Image.Image:
    w, h = img.size
    s = max(w, h)
    if s <= max_px:
        return img
    r = max_px / s
    return img.resize((max(1, int(w * r)), max(1, int(h * r))), Image.LANCZOS)


def to_jpeg(img: Image.Image, quality: int = 90) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality, optimize=True)
    return buf.getvalue()


def to_np(img: Image.Image) -> np.ndarray:
    return np.asarray(img)


def from_np(arr: np.ndarray) -> Image.Image:
    return Image.fromarray(arr.astype("uint8"))
