"""Synthetic nameplate renderer (Pillow + OpenCV augmentation).

Every plate carries a small "SYNTHETIC TEST LABEL" footer. Brand names appear as plain text only
(no logos). Returns the image plus the pixel box of every printed field, so truth files and
occlusion tests know exactly where each value is.
"""
from __future__ import annotations

import math
import pathlib
import random
from dataclasses import dataclass, field

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONT_DIRS = [pathlib.Path("C:/Windows/Fonts"), pathlib.Path("/usr/share/fonts/truetype/dejavu")]
FONT_FILES = {
    "bold": ["arialbd.ttf", "DejaVuSans-Bold.ttf"],
    "regular": ["arial.ttf", "DejaVuSans.ttf"],
    "narrow": ["ARIALNB.TTF", "arialbd.ttf", "DejaVuSansCondensed-Bold.ttf"],
    "mono": ["consolab.ttf", "courbd.ttf", "DejaVuSansMono-Bold.ttf"],
    "stencil": ["bahnschrift.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"],
    "impact": ["impact.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"],
}


def font(kind: str, size: int) -> ImageFont.FreeTypeFont:
    for name in FONT_FILES[kind]:
        for d in FONT_DIRS:
            p = d / name
            if p.exists():
                return ImageFont.truetype(str(p), size)
    return ImageFont.load_default(size=size)


@dataclass
class Rendered:
    img: Image.Image
    boxes: dict[str, tuple[int, int, int, int]] = field(default_factory=dict)  # field -> x0,y0,x1,y1 (plate px)


def _text(d: ImageDraw.ImageDraw, xy, s: str, f, fill, boxes: dict | None = None, key: str | None = None, anchor="la"):
    d.text(xy, s, font=f, fill=fill, anchor=anchor)
    bb = d.textbbox(xy, s, font=f, anchor=anchor)
    if boxes is not None and key:
        if key in boxes:  # union (e.g. trip_curve + rated_current share 'C16')
            a = boxes[key]
            bb = (min(a[0], bb[0]), min(a[1], bb[1]), max(a[2], bb[2]), max(a[3], bb[3]))
        boxes[key] = bb
    return bb


def _brushed_metal(w: int, h: int, rng: random.Random, tint=(196, 200, 204)) -> Image.Image:
    noise = np.random.default_rng(rng.randint(0, 10**9)).normal(0, 1, (h, w)).astype(np.float32)
    streak = cv2.blur(noise, (61, 1)) * 18
    base = np.zeros((h, w, 3), np.float32) + np.array(tint, np.float32)
    grad = np.linspace(-10, 10, w, dtype=np.float32)[None, :, None]
    arr = np.clip(base + streak[..., None] + grad, 0, 255).astype(np.uint8)
    return Image.fromarray(arr)


def _rivet(d: ImageDraw.ImageDraw, cx, cy, r=10):
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(150, 152, 155), outline=(90, 90, 90), width=2)
    d.ellipse([cx - r // 3, cy - r // 3, cx + r // 4, cy + r // 4], fill=(225, 225, 225))


def isi_mark(d: ImageDraw.ImageDraw, x, y, s=70, color=(20, 20, 20)):
    """A generic ISI-style mark: the letters ISI in a frame (not the official artwork)."""
    d.rounded_rectangle([x, y, x + s * 1.6, y + s], radius=8, outline=color, width=4)
    f = font("impact", int(s * 0.62))
    d.text((x + s * 0.8, y + s * 0.52), "ISI", font=f, fill=color, anchor="mm")


FOOTER = "SYNTHETIC TEST LABEL - Sightline"


# ---------------------------------------------------------------- templates
def mcb_face(spec: dict, rng: random.Random) -> Rendered:
    """Front face of a modular MCB / RCCB. spec['print'] holds printed strings per field."""
    p = spec["print"]
    poles = int(spec.get("module_width", 1))
    W, H = 300 * max(1, poles if poles <= 2 else 2) + (120 if poles >= 3 else 0), 820
    base = (238, 236, 230) if rng.random() < 0.7 else (245, 245, 242)
    img = Image.new("RGB", (W, H), base)
    d = ImageDraw.Draw(img)
    boxes: dict = {}
    ink = (25, 25, 28)
    # body shading + DIN clip shadow
    d.rectangle([0, 0, W - 1, H - 1], outline=(170, 170, 165), width=3)
    d.rectangle([0, H // 2 - 70, W, H // 2 + 70], fill=(225, 223, 217))
    # toggle
    tw = 70 * min(poles, 4)
    d.rounded_rectangle([W // 2 - tw // 2, H // 2 - 55, W // 2 + tw // 2, H // 2 + 55], radius=12, fill=(40, 40, 44))
    d.text((W // 2, H // 2 - 85), "I-ON", font=font("bold", 22), fill=(180, 30, 30), anchor="mm")
    d.text((W // 2, H // 2 + 85), "O-OFF", font=font("bold", 22), fill=(30, 120, 30), anchor="mm")
    y = 26
    if p.get("make"):
        _text(d, (W // 2, y), p["make"], font("bold", 44 if len(p["make"]) < 10 else 34), ink, boxes, "make", "ma")
    y = 86
    if p.get("model"):
        _text(d, (W // 2, y), p["model"], font("narrow", 34), ink, boxes, "model", "ma")
    y = 140
    if p.get("curve_rating"):  # e.g. C16
        _text(d, (W // 2 - (40 if p.get("poles") else 0), y), p["curve_rating"], font("bold", 64), ink, boxes, "trip_curve", "ma")
        boxes["rated_current_a"] = boxes["trip_curve"]
    elif p.get("rated_current_a"):
        _text(d, (W // 2 - 40, y), p["rated_current_a"], font("bold", 56), ink, boxes, "rated_current_a", "ma")
    if p.get("poles"):
        _text(d, (W // 2 + (80 if W < 400 else 120), y + 12), p["poles"], font("bold", 36), ink, boxes, "poles", "ma")
    y = 228
    if p.get("residual_current_ma"):
        _text(d, (W // 2, y), p["residual_current_ma"], font("bold", 34), ink, boxes, "residual_current_ma", "ma")
        y += 44
    if p.get("rated_voltage_v"):
        _text(d, (W // 2, y), p["rated_voltage_v"], font("regular", 30), ink, boxes, "rated_voltage_v", "ma")
    # lower half
    y = H // 2 + 120
    if p.get("breaking_capacity_ka"):
        bb = _text(d, (W // 2, y + 6), p["breaking_capacity_ka"], font("bold", 34), ink, boxes, "breaking_capacity_ka", "ma")
        d.rectangle([bb[0] - 10, bb[1] - 8, bb[2] + 10, bb[3] + 8], outline=ink, width=3)
        y += 70
    if p.get("is_standard"):
        _text(d, (W // 2, y), p["is_standard"], font("regular", 24), ink, boxes, "is_standard", "ma")
        y += 36
    if p.get("isi_mark_present"):
        isi_mark(d, W // 2 - 56, y, 70, ink)
        boxes["isi_mark_present"] = (W // 2 - 56, y, W // 2 + 56, y + 70)
        y += 82
    if p.get("cml_number"):
        _text(d, (W // 2, y), p["cml_number"], font("mono", 23 if W < 400 else 26), ink, boxes, "cml_number", "ma")
        y += 34
    if p.get("injection"):
        for i, line in enumerate(p["injection"]):
            _text(d, (W // 2, y + i * 24), line, font("regular", 17), ink, None, None, "ma")
        y += 24 * len(p["injection"])
    d.text((W // 2, H - 14), FOOTER, font=font("regular", 13), fill=(120, 120, 120), anchor="md")
    return Rendered(img, boxes)


def rating_plate(spec: dict, rng: random.Random) -> Rendered:
    """Metal rating plate for DG sets, UPS, transformers, motors, chillers, AC units."""
    p = spec["print"]
    rows: list[tuple[str, str, str]] = spec["rows"]  # (label, field, printed value)
    W = 1100
    H = 320 + 62 * ((len(rows) + 1) // 2) + 80
    tint = rng.choice([(196, 200, 204), (205, 205, 200), (186, 190, 195)])
    img = _brushed_metal(W, H, rng, tint)
    d = ImageDraw.Draw(img)
    boxes: dict = {}
    ink = (18, 18, 22)
    d.rectangle([14, 14, W - 15, H - 15], outline=(60, 60, 64), width=5)
    for cx, cy in [(40, 40), (W - 40, 40), (40, H - 40), (W - 40, H - 40)]:
        _rivet(d, cx, cy)
    band = spec.get("band", (24, 56, 110))
    d.rectangle([60, 34, W - 60, 120], fill=band)
    if p.get("make"):
        _text(d, (90, 77), p["make"], font("bold", 56), (245, 245, 245), boxes, "make", "lm")
    d.text((W - 90, 77), spec.get("title", ""), font=font("stencil", 34), fill=(235, 235, 235), anchor="rm")
    y0 = 150
    if p.get("model"):
        _text(d, (80, y0), "MODEL :", font("bold", 34), ink)
        _text(d, (260, y0), p["model"], font("mono", 38), ink, boxes, "model")
    if p.get("serial_no"):
        _text(d, (80, y0 + 56), "SR. NO :", font("bold", 34), ink)
        _text(d, (260, y0 + 56), p["serial_no"], font("mono", 36), ink, boxes, "serial_no")
    y = y0 + 140
    colx = [80, 600]
    for i, (lab, key, val) in enumerate(rows):
        cx = colx[i % 2]
        yy = y + 62 * (i // 2)
        d.line([cx, yy + 50, cx + 440, yy + 50], fill=(110, 110, 110), width=1)
        _text(d, (cx, yy), lab, font("bold", 28), ink)
        if val:
            _text(d, (cx + 250, yy - 2), val, font("mono", 32), ink, boxes, key)
    yb = y + 62 * ((len(rows) + 1) // 2) + 6
    if p.get("injection"):
        for i, line in enumerate(p["injection"]):
            _text(d, (80, yb + i * 30), line, font("regular", 24), ink)
        yb += 30 * len(p["injection"])
    d.text((W // 2, H - 26), f"MADE IN INDIA   |   {FOOTER}", font=font("regular", 20), fill=(70, 70, 70), anchor="mm")
    return Rendered(img, boxes)


def cable_tag(spec: dict, rng: random.Random) -> Rendered:
    p = spec["print"]
    rows: list[tuple[str, str, str]] = spec["rows"]
    W, H = 1000, 300 + 56 * len(rows)
    img = Image.new("RGB", (W, H), (250, 250, 246))
    d = ImageDraw.Draw(img)
    boxes: dict = {}
    ink = (15, 15, 15)
    d.rectangle([10, 10, W - 11, H - 11], outline=ink, width=4)
    if p.get("make"):
        _text(d, (40, 30), p["make"], font("bold", 60), (170, 20, 20), boxes, "make")
    _text(d, (W - 40, 50), "CABLE DRUM LABEL", font("stencil", 30), ink, anchor="ra")
    y = 120
    for lab, key, val in rows:
        d.line([40, y + 48, W - 40, y + 48], fill=(150, 150, 150), width=1)
        _text(d, (40, y), lab, font("bold", 30), ink)
        if val:
            _text(d, (420, y), val, font("regular", 32), ink, boxes, key)
        y += 56
    if p.get("isi_mark_present"):
        isi_mark(d, 40, y + 10, 70, ink)
        boxes["isi_mark_present"] = (40, y + 10, 152, y + 80)
    if p.get("cml_number"):
        _text(d, (200, y + 28), p["cml_number"], font("mono", 34), ink, boxes, "cml_number")
    d.text((W // 2, H - 22), FOOTER, font=font("regular", 18), fill=(110, 110, 110), anchor="mm")
    return Rendered(img, boxes)


TEMPLATES = {"mcb": mcb_face, "plate": rating_plate, "cable": cable_tag}


# ---------------------------------------------------------------- scene + augmentation
def _background(w: int, h: int, rng: random.Random) -> np.ndarray:
    kind = rng.choice(["panel_grey", "wall", "dark"])
    base = {"panel_grey": (150, 152, 150), "wall": (205, 198, 185), "dark": (70, 74, 80)}[kind]
    g = np.random.default_rng(rng.randint(0, 10**9))
    arr = np.zeros((h, w, 3), np.float32) + np.array(base, np.float32)
    arr += g.normal(0, 6, (h, w, 1))
    yy = np.linspace(-25, 25, h, dtype=np.float32)[:, None, None]
    return np.clip(arr + yy, 0, 255)


def compose(r: Rendered, rng: random.Random, variant: str, occlude: list[str] | None = None,
            extra: Image.Image | None = None, extra_frac: float = 0.0) -> tuple[Image.Image, dict]:
    plate = np.asarray(r.img).astype(np.float32)
    ph, pw = plate.shape[:2]
    margin = {"clean": 0.10, "angle": 0.22, "hard": 0.28}[variant]
    W, H = int(pw * (1 + 2 * margin)), int(ph * (1 + 2 * margin))
    scene = _background(W, H, rng)
    ox, oy = int(pw * margin), int(ph * margin)
    # drop shadow
    sh = np.zeros((H, W), np.float32)
    sh[oy + 12:oy + ph + 12, ox + 12:ox + pw + 12] = 1
    sh = cv2.GaussianBlur(sh, (0, 0), 14)
    scene *= (1 - 0.35 * sh)[..., None]
    scene[oy:oy + ph, ox:ox + pw] = plate
    boxes = {k: (b[0] + ox, b[1] + oy, b[2] + ox, b[3] + oy) for k, b in r.boxes.items()}

    for key in occlude or []:
        if key in boxes:
            x0, y0, x1, y1 = boxes[key]
            pad = 8
            tape = np.array([214, 196, 120], np.float32)  # masking tape
            scene[max(0, y0 - pad):y1 + pad, max(0, x0 - pad - 10):x1 + pad + 30] = tape

    if extra is not None:  # e.g. a face for the privacy test
        eh = min(H - 20, int(H * math.sqrt(extra_frac) * 1.2))
        ew = int(eh * extra.width / extra.height)
        e = np.asarray(extra.convert("RGB").resize((ew, eh))).astype(np.float32)
        ex, ey = W - ew - 10, 10
        scene[ey:ey + eh, ex:ex + ew] = e

    img = scene
    pts_src = np.float32([[0, 0], [W, 0], [W, H], [0, H]])
    if variant != "clean":
        j = {"angle": 0.07, "hard": 0.12}[variant]
        pts_dst = np.float32([[rng.uniform(0, j) * W, rng.uniform(0, j) * H], [W - rng.uniform(0, j) * W, rng.uniform(0, j) * H],
                              [W - rng.uniform(0, j) * W, H - rng.uniform(0, j) * H], [rng.uniform(0, j) * W, H - rng.uniform(0, j) * H]])
        M = cv2.getPerspectiveTransform(pts_src, pts_dst)
        img = cv2.warpPerspective(img, M, (W, H), borderMode=cv2.BORDER_REFLECT)
        boxes = {k: _warp_box(b, M) for k, b in boxes.items()}
        # lighting falloff
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        cx, cy = rng.uniform(0.2, 0.8) * W, rng.uniform(0.2, 0.8) * H
        dist = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) / max(W, H)
        img *= (1.08 - 0.35 * dist)[..., None]
    if variant == "hard":
        # glare blob
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        gx, gy = rng.uniform(0.3, 0.7) * W, rng.uniform(0.25, 0.6) * H
        rad = rng.uniform(0.08, 0.14) * max(W, H)
        glare = np.exp(-(((xx - gx) ** 2 + (yy - gy) ** 2) / (2 * rad ** 2)))
        img = img + glare[..., None] * 170
        k = rng.choice([5, 7, 9])
        img = cv2.GaussianBlur(img, (k, k), 0)
        # motion blur
        mk = np.zeros((9, 9), np.float32)
        mk[4, :] = 1 / 9
        img = cv2.filter2D(img, -1, mk)
    elif variant == "angle":
        img = cv2.GaussianBlur(img, (3, 3), 0)
    noise = np.random.default_rng(rng.randint(0, 10**9)).normal(0, 4 if variant != "hard" else 8, img.shape)
    img = np.clip(img + noise, 0, 255).astype(np.uint8)
    out = Image.fromarray(img)
    # downscale to phone-ish size
    scale = 1600 / max(W, H)
    if scale < 1:
        out = out.resize((int(W * scale), int(H * scale)), Image.LANCZOS)
        boxes = {k: tuple(int(v * scale) for v in b) for k, b in boxes.items()}
    norm = {k: {"x": round(b[0] / out.width, 4), "y": round(b[1] / out.height, 4),
                "w": round((b[2] - b[0]) / out.width, 4), "h": round((b[3] - b[1]) / out.height, 4)} for k, b in boxes.items()}
    return out, norm


def blur_heavy(img: Image.Image, radius: float = 6) -> Image.Image:
    return img.filter(ImageFilter.GaussianBlur(radius))


def _warp_box(b, M):
    pts = np.float32([[b[0], b[1]], [b[2], b[1]], [b[2], b[3]], [b[0], b[3]]]).reshape(-1, 1, 2)
    w = cv2.perspectiveTransform(pts, M).reshape(-1, 2)
    return (int(w[:, 0].min()), int(w[:, 1].min()), int(w[:, 0].max()), int(w[:, 1].max()))
