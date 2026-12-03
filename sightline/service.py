"""The functions behind both the REST API and the MCP server. Every call writes the action log."""
from __future__ import annotations

import base64
import csv
import datetime as dt
import hashlib
import io
import pathlib
import uuid
from typing import Optional

from . import records
from .perception import pipeline
from .perception.imageio import sha256
from .schemas import (Certification, DeliveryCheck, DeliveryLine, LabelReading, ReviewDecision, VerificationResult)
from .store import get_store, log
from .verify import bis, engine, match


class NotFound(Exception):
    pass


def _image_bytes(image: bytes | None = None, image_path: str | None = None, image_b64: str | None = None) -> bytes:
    if image is not None:
        return image
    if image_b64:
        s = image_b64.split(",", 1)[-1] if image_b64.startswith("data:") else image_b64
        return base64.b64decode(s)
    if image_path:
        p = pathlib.Path(image_path).expanduser().resolve()
        if not p.is_file():
            raise NotFound(f"image not found: {image_path}")
        if p.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp", ".bmp"}:
            raise ValueError("image_path must be a .jpg/.jpeg/.png/.webp/.bmp file")
        return p.read_bytes()
    raise ValueError("provide an image (upload, image_path or image_b64)")


def read_label(image: bytes | None = None, image_path: str | None = None, image_b64: str | None = None,
               image_id: str | None = None) -> LabelReading:
    data = _image_bytes(image, image_path, image_b64)
    out = pipeline.read_label(data, image_id)
    st = get_store()
    ref = st.put_image(out.reading.image_id, out.jpeg)
    st.put_reading(out.reading)
    for c in out.reading.calls:
        log("agent", "privacy" if c.purpose.startswith("privacy") else "ocr" if c.purpose.startswith("ocr") else "vision",
            out.reading.image_id, out.reading.reading_id, model=c.model, cost_usd=c.cost_usd, latency_ms=c.latency_ms,
            cached=c.cached, input_tokens=c.input_tokens, output_tokens=c.output_tokens)
    log("agent", "read_label", out.reading.image_id, out.reading.reading_id, model=",".join(out.reading.models_used),
        cost_usd=out.reading.cost_usd, latency_ms=out.reading.latency_ms, photo=ref,
        fields=len(out.reading.fields), guarded=[d for d in out.debug if "unconfirmed_value" in d])
    return out.reading


def get_reading(reading_id: str) -> LabelReading:
    r = get_store().get_reading(reading_id)
    if r is None:
        raise NotFound(f"reading {reading_id} not found")
    return r


def find_record(reading_id: str, project_id: str, location_id: Optional[str] = None):
    r = get_reading(reading_id)
    p = records.load(project_id)
    m = match.find(p, r, location_id=location_id)
    log("agent", "find_record", reading_id, f"{m.po_id or ''}/{m.line or ''}", status=m.status, score=m.match_score)
    return m


def verify_reading(reading: LabelReading, project_id: str, po_id: Optional[str] = None, line: Optional[int] = None,
                   location_id: Optional[str] = None) -> VerificationResult:
    p = records.load(project_id)
    res = engine.verify(reading, p, po_id, line, location_id, photo_ref=reading.image_id)
    st = get_store()
    st.put_result(res)
    log("agent", "verify", reading.reading_id, res.result_id, verdict=res.overall.verdict, confidence=res.overall.confidence,
        match=res.match.status, po=f"{res.match.po_id}/{res.match.line}", location=res.location_check.status)
    if res.certification.cml_number:
        log("agent", "bis_lookup", res.certification.cml_number, res.result_id, mode=res.certification.lookup_mode,
            status=res.certification.lookup_status)
    return res


def _idem_key(sha: str, project_id: str, po_id, line, location_id) -> str:
    return hashlib.sha256(f"{sha}|{project_id}|{po_id}|{line}|{location_id}".encode()).hexdigest()[:32]


def verify_item(project_id: str, image: bytes | None = None, image_path: str | None = None, image_b64: str | None = None,
                reading_id: str | None = None, po_id: Optional[str] = None, line: Optional[int] = None,
                location_id: Optional[str] = None, force: bool = False) -> VerificationResult:
    records.load(project_id)  # fail fast on a bad project id
    st = get_store()
    if reading_id:
        return verify_reading(get_reading(reading_id), project_id, po_id, line, location_id)
    data = _image_bytes(image, image_path, image_b64)
    key = _idem_key(sha256(data), project_id, po_id, line, location_id)
    if not force:
        prev = st.get_idem(key)
        if prev:
            r = st.get_result(prev)
            if r is not None:
                log("agent", "verify", "idempotent:" + key, r.result_id, note="repeat call: stored result returned, nothing re-billed")
                return r
    reading = read_label(image=data)
    res = verify_reading(reading, project_id, po_id, line, location_id)
    st.put_idem(key, res.result_id)
    return res


def get_result(result_id: str) -> VerificationResult:
    r = get_store().get_result(result_id)
    if r is None:
        raise NotFound(f"result {result_id} not found")
    return r


def check_cml(cml_number: str, category: str = "mcb") -> Certification:
    c = bis.certify(category, cml_number, False)
    log("agent", "bis_lookup", cml_number, "", mode=c.lookup_mode, status=c.lookup_status)
    return c


def review_queue(project_id: str) -> list[VerificationResult]:
    return [r for r in get_store().list_results(project_id) if r.overall.verdict in {"FAIL", "NEEDS_REVIEW"} and r.review is None]


def review(result_id: str, decision: str, reviewer: str, note: str = "") -> VerificationResult:
    r = get_result(result_id)
    if r.review is not None:
        raise ValueError(f"{result_id} already decided by {r.review.reviewer}; the agent never changes a human decision")
    d = ReviewDecision(result_id=result_id, decision=decision, reviewer=reviewer, note=note,
                       decided_at=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"))
    r = r.model_copy(update={"review": d})
    get_store().put_result(r)
    log("human", "review_decision", result_id, decision, reviewer=reviewer, note=note)
    return r


def _final(r: VerificationResult) -> str:
    if r.review:
        return {"CONFIRM_PASS": "PASS", "CONFIRM_FAIL": "FAIL", "RESHOOT": "NEEDS_REVIEW"}[r.review.decision]
    return r.overall.verdict


def asset_register(project_id: str) -> list[dict]:
    rows = []
    for r in get_store().list_results(project_id):
        if r.asset_register_row and _final(r) == "PASS":
            row = r.asset_register_row.model_dump()
            row["verdict"] = "PASS" + (" (human confirmed)" if r.review else "")
            row["result_id"] = r.result_id
            rows.append(row)
    return rows


def asset_register_csv(project_id: str) -> str:
    rows = asset_register(project_id)
    buf = io.StringIO()
    cols = ["tag", "project_id", "po_id", "po_line", "submittal_id", "equipment_type", "make", "model", "serial_no",
            "location", "verdict", "photo", "verified_at", "result_id"]
    w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    w.writeheader()
    for r in rows:
        w.writerow(r)
    return buf.getvalue()


def action_log(ref: str) -> list:
    return get_store().list_logs(ref)


def check_delivery(project_id: str, po_id: str, result_ids: list[str]) -> DeliveryCheck:
    """Gate check: photos of what arrived vs the PO. Counts only items verified PASS (or human-confirmed)."""
    p = records.load(project_id)
    lines = [l for l in p.po_lines if l.po_id == po_id]
    if not lines:
        raise NotFound(f"PO {po_id} not in project {project_id}")
    results = [get_result(rid) for rid in result_ids]
    out, unmatched = [], []
    for l in lines:
        mine = [r for r in results if r.match.po_id == po_id and r.match.line == l.line]
        ok = sum(1 for r in mine if _final(r) == "PASS")
        flagged = len(mine) - ok
        status = "NEEDS_REVIEW" if flagged else ("COMPLETE" if ok == l.qty else "SHORT" if ok < l.qty else "OVER")
        out.append(DeliveryLine(po_id=po_id, line=l.line, item=l.item, ordered_qty=l.qty, received_ok=ok,
                                received_flagged=flagged, status=status, result_ids=[r.result_id for r in mine]))
    for r in results:
        if r.match.po_id != po_id:
            unmatched.append(r.result_id)
    short = [d for d in out if d.status == "SHORT"]
    summary = (f"{len(out)} lines on {po_id}: " + ", ".join(f"line {d.line} {d.status.lower()} ({d.received_ok}/{d.ordered_qty})" for d in out)
               + (f"; {len(unmatched)} photo(s) did not match this PO" if unmatched else ""))
    dc = DeliveryCheck(check_id=f"dc_{uuid.uuid4().hex[:8]}", project_id=project_id, po_id=po_id, lines=out,
                       unmatched_result_ids=unmatched, summary=summary,
                       needs_human_review=bool(short or unmatched or any(d.status == "NEEDS_REVIEW" for d in out)))
    log("agent", "check_delivery", po_id, dc.check_id, summary=summary)
    return dc
