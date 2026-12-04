"""Privacy pass (Track 02 rule: no tracking or recording of real people).

Faces are detected with Amazon Rekognition DetectFaces when AWS is reachable, otherwise with
OpenCV's Haar cascade. Every face is blurred before the image is stored or sent to a model.
An upload where a face fills more than FACE_REJECT_FRAC of the frame is rejected outright.
"""
from __future__ import annotations

import time

import cv2
import numpy as np
from PIL import Image

from ..config import settings, thresholds
from ..schemas import ModelCall, PrivacyReport
from .imageio import to_jpeg


def _rekognition_boxes(img: Image.Image) -> list[tuple[float, float, float, float]]:
    import boto3

    client = boto3.client("rekognition", region_name=settings().aws_region)
    resp = client.detect_faces(Image={"Bytes": to_jpeg(img, 85)}, Attributes=["DEFAULT"])
    out = []
    for fd in resp.get("FaceDetails", []):
        if fd.get("Confidence", 0) < 80:
            continue
        b = fd["BoundingBox"]
        out.append((b["Left"], b["Top"], b["Width"], b["Height"]))
    return out


def _opencv_boxes(img: Image.Image) -> list[tuple[float, float, float, float]]:
    arr = np.asarray(img)
    gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)
    cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    h, w = gray.shape
    faces = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=8, minSize=(max(40, w // 25), max(40, h // 25)))
    return [(x / w, y / h, fw / w, fh / h) for (x, y, fw, fh) in faces]


def protect(img: Image.Image) -> tuple[Image.Image, PrivacyReport, list[ModelCall]]:
    mode = settings().privacy_provider
    calls: list[ModelCall] = []
    boxes: list[tuple[float, float, float, float]] = []
    detector = "none"
    if mode in {"rekognition", "auto"} and not settings().offline:
        t0 = time.time()
        try:
            boxes = _rekognition_boxes(img)
            detector = "amazon-rekognition-detect-faces"
            calls.append(ModelCall(model="amazon-rekognition", purpose="privacy_face_detect",
                                   cost_usd=0.001, latency_ms=int((time.time() - t0) * 1000)))
        except Exception:
            # Fail closed. The Haar cascade misses small faces (adversarial A08), so falling back to it
            # silently would store and send a photo with a face in it. Refuse the photo instead.
            return img, PrivacyReport(rejected=True, detector="none",
                                      note="The face check is unavailable right now, so the photo was not stored or read. "
                                           "Try again in a minute."), calls
    if detector == "none" and mode in {"opencv", "auto", "rekognition"}:
        boxes = _opencv_boxes(img)
        detector = "opencv-haar"

    if not boxes:
        return img, PrivacyReport(detector=detector), calls

    largest = max(bw * bh for (_, _, bw, bh) in boxes)
    if largest > thresholds()["FACE_REJECT_FRAC"]:
        return img, PrivacyReport(faces_found=len(boxes), rejected=True, detector=detector,
                                  note="A person's face fills a large part of the photo. Retake the photo of the label only."), calls

    arr = np.asarray(img).copy()
    H, W = arr.shape[:2]
    for (x, y, bw, bh) in boxes:
        x0, y0 = max(0, int((x - bw * 0.15) * W)), max(0, int((y - bh * 0.2) * H))
        x1, y1 = min(W, int((x + bw * 1.15) * W)), min(H, int((y + bh * 1.2) * H))
        roi = arr[y0:y1, x0:x1]
        if roi.size:
            k = max(31, (min(roi.shape[:2]) // 2) | 1)
            arr[y0:y1, x0:x1] = cv2.GaussianBlur(roi, (k, k), 0)
    return Image.fromarray(arr), PrivacyReport(faces_found=len(boxes), faces_blurred=len(boxes), detector=detector,
                                               note="Faces blurred before storage and model calls."), calls
