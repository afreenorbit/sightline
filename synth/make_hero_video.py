"""Render the landing-page background video from our own synthetic labels and real eval results.

Each segment: a label photo floats in, a scan line sweeps it, the boxes Sightline actually read light up
(green = matched, red = mismatch, amber = unsure) and a verdict stamp lands. No stock footage.

  python -m synth.make_hero_video      -> sightline/web/assets/hero.webm (+ hero.jpg poster)
"""
from __future__ import annotations

import json
import pathlib

import cv2
import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[1]
VAR = ROOT / "eval" / "var"
OUT = ROOT / "sightline" / "web" / "assets"
W, H, FPS = 1280, 720, 24
SEG = 3.2  # seconds per label
SEGMENTS = ["vr_20261203_853aa2d8", "vr_20261203_b4e08739", "vr_20261203_7c146c27", "vr_20261203_28b6f80f",
            "vr_20261203_dcfa75c1", "vr_20261203_2812eb05"]
COL = {"MATCH": (164, 211, 55), "MISMATCH": (70, 70, 235), "UNSURE": (66, 185, 245), "NOT_ON_LABEL": (66, 185, 245)}
BG = (45, 27, 15)  # BGR of #0f1b2d


def background() -> np.ndarray:
    bg = np.zeros((H, W, 3), np.uint8)
    bg[:] = BG
    yy, xx = np.mgrid[0:H, 0:W]
    glow = np.exp(-(((xx - W * 0.72) / (W * 0.45)) ** 2 + ((yy - H * 0.45) / (H * 0.6)) ** 2))
    bg = (bg + glow[..., None] * np.array([60, 45, 10])).clip(0, 255).astype(np.uint8)
    for x in range(0, W, 40):
        cv2.line(bg, (x, 0), (x, H), (70, 48, 30), 1)
    for y in range(0, H, 40):
        cv2.line(bg, (0, y), (W, y), (70, 48, 30), 1)
    return bg


def load(result_id: str):
    r = json.loads((VAR / "results" / f"{result_id}.json").read_text(encoding="utf-8"))
    img = cv2.imread(str(VAR / "images" / f"{r['image_id']}.jpg"))
    boxes = [(e["bbox"], f["status"]) for f in r["field_verdicts"] for e in f["evidence"] if e["type"] == "photo" and e.get("bbox")]
    return img, boxes, r["overall"]["verdict"]


def ease(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    bg = background()
    path = OUT / "hero.webm"
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"VP90"), FPS, (W, H))
    n = int(SEG * FPS)
    poster = None
    for si, rid in enumerate(SEGMENTS):
        img, boxes, verdict = load(rid)
        h0, w0 = img.shape[:2]
        s = min(560 / h0, 640 / w0)
        img = cv2.resize(img, (int(w0 * s), int(h0 * s)), interpolation=cv2.INTER_AREA)
        h, w = img.shape[:2]
        x0, y0 = int(W * 0.70 - w / 2), int(H / 2 - h / 2)
        for k in range(n):
            t = k / n
            fr = bg.copy()
            a_in, a_out = ease(t / 0.18), 1 - ease((t - 0.88) / 0.12)
            alpha = min(a_in, a_out)
            dy = int((1 - a_in) * 40)
            lab = img.copy()
            # boxes appear one by one after the scan line passes
            scan = ease((t - 0.12) / 0.45)
            for bb, st in boxes:
                if bb["y"] + bb["h"] / 2 < scan:
                    p1 = (int(bb["x"] * w) - 3, int(bb["y"] * h) - 3)
                    p2 = (int((bb["x"] + bb["w"]) * w) + 3, int((bb["y"] + bb["h"]) * h) + 3)
                    cv2.rectangle(lab, p1, p2, COL.get(st, (180, 180, 180)), 2, cv2.LINE_AA)
            if 0 < scan < 1:
                yl = int(scan * h)
                band = lab[max(0, yl - 30):yl].astype(np.float32)
                band[..., 1] = np.minimum(255, band[..., 1] + 50)
                band[..., 0] = np.minimum(255, band[..., 0] + 25)
                lab[max(0, yl - 30):yl] = band.astype(np.uint8)
                cv2.line(lab, (0, yl), (w, yl), (164, 211, 55), 2, cv2.LINE_AA)
            # drop shadow + label
            ys, xs = y0 + dy, x0
            sh = fr[ys + 12:ys + h + 12, xs + 12:xs + w + 12].astype(np.float32) * (1 - 0.45 * alpha)
            fr[ys + 12:ys + h + 12, xs + 12:xs + w + 12] = sh.astype(np.uint8)
            roi = fr[ys:ys + h, xs:xs + w].astype(np.float32)
            fr[ys:ys + h, xs:xs + w] = (roi * (1 - alpha) + lab.astype(np.float32) * alpha).astype(np.uint8)
            # verdict stamp
            if t > 0.62:
                ts = ease((t - 0.62) / 0.08)
                col = (110, 200, 40) if verdict == "PASS" else (70, 70, 235) if verdict == "FAIL" else (66, 185, 245)
                txt = verdict.replace("_", " ")
                scale = 2.6 - 0.8 * ts
                (tw, th), _ = cv2.getTextSize(txt, cv2.FONT_HERSHEY_DUPLEX, scale, 5)
                cx, cy = xs + w // 2, ys + h // 2
                ov = fr.copy()
                cv2.rectangle(ov, (cx - tw // 2 - 22, cy - th // 2 - 22), (cx + tw // 2 + 22, cy + th // 2 + 22), col, 6, cv2.LINE_AA)
                cv2.putText(ov, txt, (cx - tw // 2, cy + th // 2), cv2.FONT_HERSHEY_DUPLEX, scale, col, 5, cv2.LINE_AA)
                a = ts * alpha
                fr = cv2.addWeighted(ov, a, fr, 1 - a, 0)
            vw.write(fr)
            if si == 0 and k == int(n * 0.75):
                poster = fr.copy()
    vw.release()
    cv2.imwrite(str(OUT / "hero.jpg"), poster, [cv2.IMWRITE_JPEG_QUALITY, 80])
    print(path, path.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
