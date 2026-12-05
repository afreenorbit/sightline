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
from .decisions import reader as decision_reader
from .decisions import resolve as decision_resolve
from .decisions import transcript as transcripts
from .schemas import (Certification, DecisionLog, DeliveryCheck, DeliveryLine, LabelReading, NcrDraft, ReviewDecision,
                      RoomStatus, SiteDecision, VerificationResult)
from .store import get_store, log
from .verify import actions, bis, engine, match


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


def _with_next_steps(r: VerificationResult, st, project=None) -> VerificationResult:
    """Fill action guidance on results stored before the next_steps field existed."""
    if not r.next_steps:
        r = r.model_copy(update={"next_steps": actions.next_steps(r, project or records.load(r.project_id))})
        st.put_result(r)
    return r


def verify_item(project_id: str, image: bytes | None = None, image_path: str | None = None, image_b64: str | None = None,
                reading_id: str | None = None, po_id: Optional[str] = None, line: Optional[int] = None,
                location_id: Optional[str] = None, force: bool = False) -> VerificationResult:
    project = records.load(project_id)  # fail fast on a bad project id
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
                r = _with_next_steps(r, st, project)
                log("agent", "verify", "idempotent:" + key, r.result_id, note="repeat call: stored result returned, nothing re-billed")
                return r
    reading = read_label(image=data)
    res = verify_reading(reading, project_id, po_id, line, location_id)
    st.put_idem(key, res.result_id)
    return res


def get_result(result_id: str) -> VerificationResult:
    st = get_store()
    r = st.get_result(result_id)
    if r is None:
        raise NotFound(f"result {result_id} not found")
    return _with_next_steps(r, st)


def check_cml(cml_number: str, category: str = "mcb") -> Certification:
    c = bis.certify(category, cml_number, False)
    log("agent", "bis_lookup", cml_number, "", mode=c.lookup_mode, status=c.lookup_status)
    return c


def review_queue(project_id: str) -> list[VerificationResult]:
    st = get_store()
    project = records.load(project_id)
    return [_with_next_steps(r, st, project) for r in st.list_results(project_id)
            if r.overall.verdict in {"FAIL", "NEEDS_REVIEW"} and r.review is None]


def review(result_id: str, decision: str, reviewer: str, note: str = "") -> VerificationResult:
    r = get_result(result_id)
    if r.review is not None:
        raise ValueError(f"{result_id} already decided by {r.review.reviewer}; the agent never changes a human decision")
    d = ReviewDecision(result_id=result_id, decision=decision, reviewer=reviewer, note=note,
                       decided_at=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"))
    r = r.model_copy(update={"review": d})
    r = r.model_copy(update={"next_steps": actions.next_steps(r, records.load(r.project_id))})
    get_store().put_result(r)
    log("human", "review_decision", result_id, decision, reviewer=reviewer, note=note)
    return r


_final = actions.final_verdict


def draft_ncr(result_id: str) -> NcrDraft:
    """Non-conformance report for a FAIL. A draft until a person confirms the FAIL; the agent never issues it."""
    r = get_result(result_id)
    ncr = actions.draft_ncr(r, records.load(r.project_id))
    log("agent", "draft_ncr", result_id, ncr.ncr_ref, status=ncr.status, items=len(ncr.non_conformances))
    return ncr


def room_status(project_id: str, location_id: str) -> RoomStatus:
    """What is planned for a scanned location, and what has been checked there."""
    p = records.load(project_id)
    try:
        rs = actions.room_status(p, location_id, get_store().list_results(project_id))
    except KeyError as e:
        raise NotFound(str(e).strip("'\"")) from None
    log("agent", "room_status", location_id, project_id, summary=rs.summary)
    return rs


def extract_decisions(project_id: str, recording_id: Optional[str] = None, transcript_vtt: Optional[str] = None) -> DecisionLog:
    """Decisions said out loud on a site walk, each tied to the moment and (where code can resolve it) the item."""
    p = records.load(project_id)
    if transcript_vtt:
        rid = recording_id or "upload_" + hashlib.sha256(transcript_vtt.encode()).hexdigest()[:8]
        t = transcripts.parse_vtt(transcript_vtt, rid, project_id)
    elif recording_id:
        try:
            t = transcripts.load_recording(recording_id)
        except FileNotFoundError as e:
            raise NotFound(str(e)) from None
        if t.project_id != project_id:
            raise ValueError(f"recording {recording_id} belongs to project {t.project_id}")
    else:
        raise ValueError("give a recording_id or a transcript_vtt")
    rd = decision_reader.read(t)
    st = get_store()
    found, dropped = decision_resolve.build(rd.data.get("decisions", []), t, p, st.list_results(project_id))
    out = []
    for d in found:
        prev = st.get_decision(d.decision_id)
        if prev is not None and prev.status != "PENDING_CONFIRMATION":   # never undo a person's confirmation
            d = d.model_copy(update={"status": prev.status, "confirmed_by": prev.confirmed_by, "confirmed_at": prev.confirmed_at})
        st.put_decision(d)
        out.append(d)
    # A decision an earlier run listed but this run does not is removed while it is still pending; one a person has
    # already confirmed or rejected stays in the log, because the agent never undoes a human decision.
    ids = {d.decision_id for d in out}
    for old in st.list_decisions(project_id):
        if old.recording_id != t.recording_id or old.decision_id in ids:
            continue
        if old.status == "PENDING_CONFIRMATION":
            st.delete_decision(old)
        else:
            out.append(old)
    out.sort(key=lambda d: d.start_s)
    summary, review = decision_resolve.summarise(out)
    log("agent", "extract_decisions", t.recording_id, project_id, model=rd.model, cost_usd=rd.call.cost_usd,
        latency_ms=rd.call.latency_ms, decisions=len(out), dropped=len(dropped), summary=summary)
    return DecisionLog(project_id=project_id, recording_id=t.recording_id, decisions=out, dropped=dropped, models_used=[rd.model],
                       cost_usd=rd.call.cost_usd, latency_ms=rd.call.latency_ms, summary=summary, needs_human_review=review)


def decision_log(project_id: str, recording_id: Optional[str] = None) -> DecisionLog:
    p = records.load(project_id)
    st = get_store()
    results = st.list_results(project_id)
    ds = [decision_resolve.refresh(d, p, results) for d in st.list_decisions(project_id)
          if recording_id is None or d.recording_id == recording_id]
    summary, review = decision_resolve.summarise(ds)
    return DecisionLog(project_id=project_id, recording_id=recording_id, decisions=ds, summary=summary, needs_human_review=review)


def confirm_decision(decision_id: str, confirm: bool, reviewer: str, note: str = "") -> SiteDecision:
    st = get_store()
    d = st.get_decision(decision_id)
    if d is None:
        raise NotFound(f"decision {decision_id} not found")
    if d.status != "PENDING_CONFIRMATION":
        raise ValueError(f"{decision_id} already {d.status.lower()} by {d.confirmed_by}; the agent never changes a human decision")
    d = d.model_copy(update={"status": "CONFIRMED" if confirm else "REJECTED", "confirmed_by": reviewer,
                             "confirmed_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")})
    st.put_decision(d)
    log("human", "decision_confirmation", decision_id, d.status, reviewer=reviewer, note=note)
    return d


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
