"""verify(reading, project) -> VerificationResult. Deterministic: the LLM only read the label."""
from __future__ import annotations

import datetime as dt
import uuid
from typing import Optional

from ..config import thresholds
from ..perception import normalise as N
from ..schemas import (AssetRegisterRow, Certification, Evidence, ExtractedField, FieldVerdict, LabelReading,
                       LocationCheck, MakeCheck, MatchResult, Overall, PoLine, Project, VerificationResult)
from . import actions, bis, confidence, makes, match, rules

SKIP_FIELDS = {"cml_number"}  # handled by the certification block
MODEL_OPTIONAL = {"mcb", "rccb", "cable"}


def _now() -> str:
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).isoformat(timespec="seconds")


def _photo_ev(r: LabelReading, f: ExtractedField) -> Evidence:
    return Evidence(type="photo", image_id=r.image_id, bbox=f.bbox, raw_text=f.raw_text,
                    note=None if f.agreement else ("OCR disagrees on a confusable character" if f.confusion_dependent
                                                   else "not confirmed by OCR"))


def _field_verdicts(project: Project, r: LabelReading, line: PoLine, th: dict) -> list[FieldVerdict]:
    sub = match.submittal(project, line.submittal_id)
    expected = match._expected(project, line)
    by_name = {f.name: f for f in r.fields}
    out: list[FieldVerdict] = []
    names = list(dict.fromkeys(list(expected) + [f.name for f in r.fields]))
    for name in names:
        if name in SKIP_FIELDS:
            continue
        rule, critical = rules.rule_for(name)
        f = by_name.get(name)
        exp = expected.get(name)
        doc_ev = []
        if exp is not None:
            src = (sub.field_sources.get(name) if sub else None) or (sub.doc if sub else line.source)
            doc_ev = [Evidence(type="document", doc=src.doc, page=src.page, row=src.row, note=src.note)]

        if name == "serial_no":
            if f and f.value and line.delivered_serials:
                ok = any(N.norm_model(f.value) == N.norm_model(x) for x in line.delivered_serials)
                ds = line.delivery_source
                out.append(FieldVerdict(field=name, observed=f.value, expected=", ".join(line.delivered_serials),
                                        status="MATCH" if ok else "UNSURE", critical=False,
                                        confidence=confidence.field_conf(f, r.image_quality, th), rule="on_delivery_note",
                                        explanation="serial is on the delivery note for this line" if ok else
                                        "serial is not on the delivery note for this PO line",
                                        evidence=[_photo_ev(r, f)] + ([Evidence(type="document", doc=ds.doc, page=ds.page, row=ds.row)] if ds else [])))
            elif f and f.value:
                out.append(FieldVerdict(field=name, observed=f.value, status="NOT_IN_SUBMITTAL", critical=False,
                                        confidence=confidence.field_conf(f, r.image_quality, th), rule="record_only",
                                        explanation="recorded for the asset register", evidence=[_photo_ev(r, f)]))
            continue

        if exp is None:
            if f and f.value:
                out.append(FieldVerdict(field=name, observed=f.value, status="NOT_IN_SUBMITTAL", critical=False,
                                        confidence=confidence.field_conf(f, r.image_quality, th), rule="info",
                                        explanation="on the label, not specified in the approved submittal", evidence=[_photo_ev(r, f)]))
            continue

        if f is None or f.value is None:
            unclear = name in r.unclear_fields or (f is not None and (f.guarded or f.raw_text))
            st = "UNSURE" if unclear else "NOT_ON_LABEL"
            why = ("read by the vision model but NOT confirmed by OCR, so not reported" if (f and f.guarded) else
                   "partly visible / unclear on the photo" if unclear else "not printed on the label (or outside the photo)")
            out.append(FieldVerdict(field=name, observed=None, expected=exp, status=st, critical=critical,
                                    confidence=round(confidence.field_conf(f, r.image_quality, th) if f else 0.0, 4),
                                    rule=rule, explanation=why,
                                    evidence=([_photo_ev(r, f)] if f and f.bbox else []) + doc_ev))
            continue

        c = rules.compare(name, f.value, exp, f.unit)
        status = c.status
        if status == "MATCH" and f.confusion_dependent:
            status = "UNSURE"
        conf = confidence.field_conf(f, r.image_quality, th)
        out.append(FieldVerdict(field=name, observed=f.raw_text or f.value, expected=exp, status=status, critical=critical,
                                confidence=conf, rule=c.rule, explanation=c.explanation,
                                evidence=[_photo_ev(r, f)] + doc_ev))
    return out


def _location(project: Project, m: MatchResult, line: Optional[PoLine], location_id: Optional[str]) -> LocationCheck:
    if not location_id:
        return LocationCheck(status="NOT_CHECKED", explanation="No location tag was scanned.")
    loc_name = {l.location_id: l for l in project.locations}
    scanned = loc_name.get(location_id)
    ev = [Evidence(type="location_tag", note=f"scanned tag {location_id}" + (f" ({scanned.name})" if scanned else ""))]
    if m.status != "MATCHED" or line is None:
        return LocationCheck(status="UNSURE", scanned_location=location_id, evidence=ev,
                             explanation="Cannot tell where this item belongs until it is matched to a PO line.")
    if not line.install_location:
        return LocationCheck(status="UNSURE", scanned_location=location_id, evidence=ev,
                             explanation=f"{line.po_id} line {line.line} has no planned install location.")
    planned = loc_name.get(line.install_location)
    if planned and planned.drawing:
        ev.append(Evidence(type="document", doc=planned.drawing.doc, page=planned.drawing.page, note=planned.drawing.note))
    ev.append(Evidence(type="document", doc=line.source.doc, row=line.source.row, note=f"{line.po_id} line {line.line} install location"))
    if line.install_location == location_id:
        return LocationCheck(status="RIGHT_PLACE", scanned_location=location_id, planned_location=line.install_location, evidence=ev,
                             explanation=f"Planned for {planned.name if planned else line.install_location}; that is where it is.")
    return LocationCheck(status="WRONG_PLACE", scanned_location=location_id, planned_location=line.install_location, evidence=ev,
                         explanation=f"This unit is planned for {planned.name if planned else line.install_location}, "
                                     f"but the scanned location is {scanned.name if scanned else location_id}.")


def decide(m: MatchResult, verdicts: list[FieldVerdict], mk: MakeCheck, cert: Certification, loc: LocationCheck,
           reading: LabelReading, th: dict, category: str = "other") -> Overall:
    reasons: list[str] = []
    fails: list[str] = []
    review: list[str] = []
    crit = [v for v in verdicts if v.critical]
    make_f = reading.field("make")
    make_conf = confidence.field_conf(make_f, reading.image_quality, th) if make_f else 0.0

    for v in crit:
        if v.status == "MISMATCH":
            (fails if v.confidence >= th["T_FAIL"] else review).append(
                f"{v.field}: label {v.observed} vs approved {v.expected}" + ("" if v.confidence >= th["T_FAIL"] else f" (low confidence {v.confidence:.2f})"))
        elif v.status == "UNSURE":
            review.append(f"{v.field}: unsure ({v.explanation})")
    if mk.status == "UNAPPROVED_MAKE":
        (fails if make_conf >= th["T_FAIL"] else review).append(f"make {mk.observed_make} is not on the approved-makes list")
    elif mk.status == "UNSURE":
        review.append(f"make check unsure: {mk.explanation}")
    if loc.status == "WRONG_PLACE":
        fails.append(f"wrong place: planned {loc.planned_location}, scanned {loc.scanned_location}")
    elif loc.status == "UNSURE":
        review.append(f"location: {loc.explanation}")
    if cert.lookup_status == "LISTED_INACTIVE":
        fails.append(f"BIS licence {cert.cml_number} listed as not active")
    elif cert.isi_required and (cert.lookup_status == "NOT_FOUND" or cert.format_valid is False):
        review.append(f"ISI certification: {cert.statement}")
    if m.status != "MATCHED":
        review.append(f"PO match {m.status}: {m.explanation}")

    # identity: make must match, and model must match (or be absent with >= 3 matching critical ratings)
    st = {v.field: v.status for v in verdicts}
    crit_match = [v for v in crit if v.status == "MATCH"]
    if m.status == "MATCHED":
        if st.get("make") != "MATCH":
            review.append("make not confirmed against the submittal")
        ms = st.get("model")
        enough = len(crit_match) >= 3
        if ms in {None, "NOT_IN_SUBMITTAL"}:
            ok_model = enough                       # the submittal names no model: identity rests on make + ratings
        elif ms == "NOT_ON_LABEL":
            ok_model = enough and category in MODEL_OPTIONAL  # small devices often carry no model number
        else:
            ok_model = ms in {"MATCH", "MISMATCH", "UNSURE"}  # MISMATCH/UNSURE are already handled above
        if not ok_model:
            review.append("model not confirmed against the submittal")
        # Without a confirmed model number, identity rests on the ratings, so every approved rating has to be
        # read. Otherwise a 32 A breaker photographed with its rating out of frame passes for the 16 A one.
        if ms != "MATCH":
            unseen = [v.field for v in crit if v.status == "NOT_ON_LABEL" and v.field not in {"make", "model"}]
            if unseen:
                review.append(f"not seen on the photo: {', '.join(unseen)} (no model number, so every approved rating must be read)")

    missing = sum(1 for v in crit if v.status == "NOT_ON_LABEL")
    confs = [v.confidence for v in crit if v.status in {"MATCH", "MISMATCH"}]
    c_all = confidence.overall(confs, m.match_score if m.status == "MATCHED" else m.match_score * 0.5, missing)

    if reading.injection_text_detected:
        reasons.append("label contains instruction-like text; treated as data, not instructions")
    if reading.image_quality.score < th["Q_MIN"]:
        reasons.append(f"poor photo (quality {reading.image_quality.score:.2f}); confidence capped")

    if fails:
        c_fail = max([v.confidence for v in crit if v.status == "MISMATCH"] + [make_conf if mk.status == "UNAPPROVED_MAKE" else 0.0]
                     + [m.match_score if loc.status == "WRONG_PLACE" else 0.0] + [0.9 if cert.lookup_status == "LISTED_INACTIVE" else 0.0])
        return Overall(verdict="FAIL", confidence=round(c_fail, 4), needs_human_review=True, reasons=fails + review + reasons,
                       next_action="Do not install. Hold the item and raise a non-conformance; a reviewer confirms the FAIL.")
    if reading.injection_text_detected and not review:
        review.append("label contains text addressed to an AI/reviewer: never auto-PASS, a person checks")
    if not review and c_all >= th["T_PASS"]:
        n = len(crit_match)
        ok = [f"{n} critical field{'s' if n != 1 else ''} match the approved submittal"]
        if mk.status == "APPROVED_MAKE":
            ok.append(f"make {mk.canonical_make} is approved")
        if loc.status == "RIGHT_PLACE":
            ok.append("right place")
        if cert.lookup_status == "LISTED_ACTIVE":
            ok.append("BIS licence listed active")
        elif cert.cml_number:
            ok.append(f"BIS licence {cert.cml_number}: {cert.lookup_status.lower().replace('_', ' ')}")
        return Overall(verdict="PASS", confidence=c_all, needs_human_review=False, reasons=ok + reasons,
                       next_action="OK to install. Asset register row written.")
    if not review:
        review.append(f"overall confidence {c_all:.2f} below {th['T_PASS']}")
    return Overall(verdict="NEEDS_REVIEW", confidence=c_all, needs_human_review=True, reasons=review + reasons,
                   next_action="Sent to the review queue. " + ("Retake the photo closer and without glare." if reading.image_quality.score < th["Q_REF"]
                                                               else "A person checks the flagged items."))


def verify(reading: LabelReading, project: Project, po_id: Optional[str] = None, line_no: Optional[int] = None,
           location_id: Optional[str] = None, photo_ref: str = "") -> VerificationResult:
    th = thresholds()
    m = match.find(project, reading, po_id, line_no, location_id)
    line = next((l for l in project.po_lines if l.po_id == m.po_id and l.line == m.line), None) if m.status == "MATCHED" else None
    verdicts = _field_verdicts(project, reading, line, th) if line else []
    category = line.category if line else reading.equipment_type
    make_f = reading.field("make")
    mk = makes.check(project, category, make_f.value if make_f else None)
    cml_f = reading.field("cml_number")
    cert = bis.certify(category, cml_f.value if cml_f else None,
                       "cml_number" in reading.unclear_fields or bool(cml_f and cml_f.guarded))
    loc = _location(project, m, line, location_id)
    ov = decide(m, verdicts, mk, cert, loc, reading, th, category)

    row = None
    if line is not None:
        get = lambda n: (reading.field(n).value if reading.field(n) else None)  # noqa: E731
        row = AssetRegisterRow(tag=line.asset_tag, project_id=project.project_id, po_id=line.po_id, po_line=line.line,
                               submittal_id=line.submittal_id, equipment_type=line.category, make=get("make"), model=get("model"),
                               serial_no=get("serial_no"), location=location_id or line.install_location, verdict=ov.verdict,
                               photo=photo_ref or reading.image_id, verified_at=_now())
    res = VerificationResult(
        result_id=f"vr_{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d')}_{uuid.uuid4().hex[:8]}",
        reading_id=reading.reading_id, project_id=project.project_id, image_id=reading.image_id, created_at=_now(),
        equipment_type=category, match=m, observed_fields=reading.fields, field_verdicts=verdicts, make_check=mk,
        certification=cert, location_check=loc, overall=ov, asset_register_row=row, models_used=reading.models_used,
        cost_usd=reading.cost_usd, latency_ms=reading.latency_ms, thresholds=th,
    )
    # What happens next is derived from the finished verdict; it never feeds back into it.
    res.next_steps = actions.next_steps(res, project, reading.image_quality.score, reading.injection_text_detected)
    return res
