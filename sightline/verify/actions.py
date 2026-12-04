"""What should happen next. Plain rules over a VerificationResult: no model call, and nothing here changes a verdict.

Three things, each answering a question a site team asks after a check:
- next_steps: who does what now (install, hold, move it, retake the photo, look up the licence, raise an NCR).
- draft_ncr: a non-conformance report for a FAIL, every line citing the photo or document it came from. It stays a
  draft until a person confirms the FAIL; the agent never issues one on its own.
- room_status: for a scanned location tag, what is planned there, what has been verified, what was found somewhere
  else, and what is sitting there that belongs elsewhere.
"""
from __future__ import annotations

import datetime as dt
from typing import Optional

from ..schemas import (Evidence, NcrDraft, NcrItem, NextStep, PoLine, Project, RoomItem, RoomMisplaced, RoomStatus,
                       VerificationResult)

SITE = "site engineer"
QA = "QA/QC engineer"
PROCUREMENT = "procurement"

_REVIEW_TO_VERDICT = {"CONFIRM_PASS": "PASS", "CONFIRM_FAIL": "FAIL", "RESHOOT": "NEEDS_REVIEW"}


def final_verdict(r: VerificationResult) -> str:
    """The verdict that counts: a person's decision, when there is one, overrides the agent's."""
    return _REVIEW_TO_VERDICT[r.review.decision] if r.review else r.overall.verdict


def _line(project: Project, r: VerificationResult) -> Optional[PoLine]:
    if r.match.status != "MATCHED":
        return None
    return next((l for l in project.po_lines if l.po_id == r.match.po_id and l.line == r.match.line), None)


def _place(project: Project, location_id: Optional[str]) -> Optional[str]:
    if not location_id:
        return None
    loc = next((l for l in project.locations if l.location_id == location_id), None)
    if loc is None or location_id in loc.name:
        return loc.name if loc else location_id
    return f"{loc.name} ({location_id})"


_LABELS = {"rated_current_a": "rated current (A)", "rated_voltage_v": "rated voltage (V)", "rated_power_kw": "rated power (kW)",
           "rated_power_kva": "rated power (kVA)", "breaking_capacity_ka": "breaking capacity (kA)",
           "residual_current_ma": "residual current (mA)", "cooling_capacity_tr": "cooling capacity (TR)",
           "cable_size_sqmm": "cable size (sq mm)", "cml_number": "CM/L licence number", "serial_no": "serial number"}


def _label(field: str) -> str:
    return _LABELS.get(field, field.replace("_", " "))


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _what(r: VerificationResult, line: Optional[PoLine]) -> str:
    if line is None:
        return f"this {r.equipment_type.replace('_', ' ')}"
    return f"{line.item.split(' (')[0]}" + (f" {line.asset_tag}" if line.asset_tag else "")


def _t_fail(r: VerificationResult) -> float:
    return r.thresholds.get("T_FAIL", 0.70)


# ---------- next steps ----------

def next_steps(r: VerificationResult, project: Project, photo_quality: Optional[float] = None,
               injection: bool = False) -> list[NextStep]:
    v = final_verdict(r)
    line = _line(project, r)
    what = _what(r, line)
    loc = r.location_check
    if v == "PASS":
        where = _place(project, loc.scanned_location or (line.install_location if line else None))
        who = f"confirmed by {r.review.reviewer}" if r.review else "every critical check passed"
        return [NextStep(action="INSTALL", owner=SITE, instruction=f"Install {what}" + (f" at {where}" if where else "") + ".",
                         because=who + ("; asset register row written" if r.asset_register_row else ""))]

    if v == "FAIL":
        return _fail_steps(r, project, line, what)

    # NEEDS_REVIEW: hold, then one step per open question, each owned by the role that can close it.
    steps = [NextStep(action="HOLD", owner=SITE, blocks_install=True,
                      instruction=f"Hold installation of {what} until the points below are cleared.",
                      because="the check could not confirm it is the approved item")]
    if r.review and r.review.decision == "RESHOOT":
        steps.append(NextStep(action="RETAKE_PHOTO", owner=SITE, instruction="Retake the label photo; the reviewer asked for a new one.",
                              because=r.review.note or f"reviewer {r.review.reviewer} chose RESHOOT"))
        return steps
    q_ref = r.thresholds.get("Q_REF", 0.70)
    if photo_quality is not None and photo_quality < q_ref:
        steps.append(NextStep(action="RETAKE_PHOTO", owner=SITE,
                              instruction="Retake the photo closer, square to the label, without glare or shadow.",
                              because=f"photo quality {photo_quality:.2f} is below {q_ref:.2f}"))
    model_ok = any(f.field == "model" and f.status == "MATCH" for f in r.field_verdicts)
    unseen = [f.field for f in r.field_verdicts if f.critical and f.status == "NOT_ON_LABEL" and f.field not in {"make", "model"}]
    if unseen and not model_ok and r.match.status == "MATCHED":
        steps.append(NextStep(action="RETAKE_PHOTO", owner=SITE,
                              instruction=f"Photograph the whole rating plate so the {', '.join(map(_label, unseen))} "
                                          f"{'is' if len(unseen) == 1 else 'are'} in frame.",
                              because="the label has no model number, so every approved rating must be read"))
    mk = r.make_check
    make_step = mk.status == "UNSURE" or (mk.status == "UNAPPROVED_MAKE" and v != "FAIL")
    for f in r.field_verdicts:
        if not f.critical or (f.field == "make" and make_step):   # the make gets one step, below
            continue
        if f.status == "UNSURE" or (f.status == "MISMATCH" and f.confidence < _t_fail(r)):
            steps.append(NextStep(action="ENGINEER_CHECK", owner=QA, evidence=f.evidence,
                                  instruction=f"Read the {_label(f.field)} on the item and compare it with the approved {f.expected}.",
                                  because=f.explanation or f"{_label(f.field)} could not be read with confidence"))
    if make_step:
        steps.append(NextStep(action="ENGINEER_CHECK", owner=QA, evidence=mk.evidence,
                              instruction=f"Check the make on the item (read as '{mk.observed_make}'). A name one letter off an "
                                          "approved make can be a counterfeit.",
                              because=mk.explanation))
    c = r.certification
    if c.isi_required and (c.lookup_status in {"NOT_FOUND", "LOOKUP_UNAVAILABLE"} or c.format_valid is False):
        steps.append(NextStep(action="CHECK_LICENCE_BY_HAND", owner=QA, evidence=[c.source] if c.source else [],
                              instruction=(f"Look up {c.cml_number} on the BIS licence portal by hand." if c.cml_number
                                           else "Find the ISI mark and CM/L number on the item and look it up on the BIS portal by hand.")
                                          + " The portal needs a CAPTCHA, so the agent does not do this.",
                              because=c.statement))
    if r.match.status == "AMBIGUOUS":
        cands = ", ".join(f"{c.po_id} line {c.line}" for c in r.match.candidates[:3])
        steps.append(NextStep(action="CONFIRM_PO_LINE", owner=SITE, evidence=r.match.evidence,
                              instruction=f"Say which order line this is ({cands}), or scan the item's asset tag.",
                              because=r.match.explanation))
    elif r.match.status == "UNMATCHED":
        steps.append(NextStep(action="CONFIRM_PO_LINE", owner=PROCUREMENT, evidence=r.match.evidence,
                              instruction="No order line matches this item. Check whether it was ordered, or whether it was sent by mistake.",
                              because=r.match.explanation))
    if loc.status == "UNSURE" and r.match.status == "MATCHED":
        steps.append(NextStep(action="ENGINEER_CHECK", owner=SITE, evidence=loc.evidence,
                              instruction="Confirm where this item is meant to go.", because=loc.explanation))
    if injection:
        steps.append(NextStep(action="ENGINEER_CHECK", owner=QA,
                              instruction="The label carries text addressed to an AI or a reviewer. Check that the label is genuine.",
                              because="instruction-like text on a label is treated as data, and the item is never auto-passed"))
    if len(steps) == 1:
        steps.append(NextStep(action="ENGINEER_CHECK", owner=QA, instruction="Review the reasons in the review queue and decide.",
                              because="; ".join(r.overall.reasons)))
    return steps


def _fail_steps(r: VerificationResult, project: Project, line: Optional[PoLine], what: str) -> list[NextStep]:
    loc = r.location_check
    confirmed = r.review is not None and r.review.decision == "CONFIRM_FAIL"
    items = ncr_items(r, project)
    reasons = "; ".join(f"{_label(i.check)}: approved {i.approved}, found {i.found}" for i in items) or "; ".join(r.overall.reasons)
    steps = [NextStep(action="HOLD", owner=SITE, blocks_install=True,
                      instruction=f"Do not install {what}. Tag it on hold where it is"
                                  + (f" ({_place(project, loc.scanned_location)})" if loc.scanned_location else "") + ".",
                      because=reasons)]
    if loc.status == "WRONG_PLACE":
        steps.append(NextStep(action="MOVE_TO_PLANNED_LOCATION", owner=SITE, evidence=loc.evidence,
                              instruction=f"Move it to {_place(project, loc.planned_location)} and scan the location tag there.",
                              because=loc.explanation))
    if any(i.check != "location" for i in items):
        steps.append(NextStep(action="RAISE_NCR", owner=QA,
                              instruction=("Issue the NCR draft to the vendor." if confirmed
                                           else "Confirm the FAIL in the review queue, then issue the NCR draft."),
                              because=_plural(sum(1 for i in items if i.check != 'location'), "non-conformance")
                              + " against the approved records"))
    elif not confirmed:
        steps.append(NextStep(action="ENGINEER_CHECK", owner=QA, instruction="Confirm the FAIL in the review queue.",
                              because="a person has the last word on every FAIL"))
    return steps


# ---------- NCR ----------

def ncr_items(r: VerificationResult, project: Project) -> list[NcrItem]:
    out: list[NcrItem] = []
    mk = r.make_check
    for f in r.field_verdicts:
        if not (f.critical and f.status == "MISMATCH" and f.confidence >= _t_fail(r)):
            continue
        if f.field == "make" and mk.status == "UNAPPROVED_MAKE":
            continue                                    # reported once, against the approved-makes list below
        out.append(NcrItem(check=f.field, approved=f.expected, found=f.observed, confidence=f.confidence, evidence=f.evidence))
    if mk.status == "UNAPPROVED_MAKE":
        conf = next((f.confidence for f in r.field_verdicts if f.field == "make"), r.overall.confidence)
        out.append(NcrItem(check="make", approved=f"one of {', '.join(mk.approved_makes)}", found=mk.observed_make,
                           confidence=conf, evidence=mk.evidence))
    c = r.certification
    if c.lookup_status == "LISTED_INACTIVE":
        out.append(NcrItem(check="BIS licence", approved="licence listed active", found=f"{c.cml_number} listed as not active",
                           confidence=0.9, evidence=[c.source] if c.source else []))
    loc = r.location_check
    if loc.status == "WRONG_PLACE":
        out.append(NcrItem(check="location", approved=_place(project, loc.planned_location), found=_place(project, loc.scanned_location),
                           confidence=r.match.match_score, evidence=loc.evidence))
    return out


def ncr_ref(r: VerificationResult) -> str:
    return f"NCR-DRAFT-{r.result_id.split('_')[-1].upper()}"


def draft_ncr(r: VerificationResult, project: Project) -> NcrDraft:
    v = final_verdict(r)
    if v != "FAIL":
        raise ValueError(f"No NCR for {r.result_id}: its verdict is {v}. An NCR is drafted only for a FAIL.")
    items = ncr_items(r, project)
    if not items:
        raise ValueError(f"No NCR for {r.result_id}: the FAIL has no single deviation to report; see the review queue.")
    line = _line(project, r)
    checks = {i.check for i in items}
    options: list[str] = []
    if "make" in checks:
        mk = r.make_check
        src = mk.evidence[0] if mk.evidence else None
        options.append(f"Reject and return to the vendor; supply one of the approved makes ({', '.join(mk.approved_makes)})"
                       + (f" per {src.doc}" + (f", page {src.page}" if src.page else "") + (f", row {src.row}" if src.row else "") if src and src.doc else "")
                       + ".")
    ratings = [i for i in items if i.check not in {"make", "BIS licence", "location"}]
    if ratings:
        options.append("Reject and replace with a unit that matches the approved submittal"
                       + (f" {line.submittal_id}" if line and line.submittal_id else "") + ": "
                       + ", ".join(f"{_label(i.check)} {i.approved}" for i in ratings) + ".")
    if "make" in checks or ratings:
        options.append("Or accept by concession, only with the consultant's written approval of the deviation.")
    if "BIS licence" in checks:
        options.append("Quarantine the item and ask the vendor for proof of a valid BIS licence, or replace it.")
    if "location" in checks:
        options.append(f"Move the unit to {_place(project, r.location_check.planned_location)} and check it again there."
                       + (" If it passes there, no change to the order is needed." if checks == {"location"} else ""))
    confirmed = r.review is not None and r.review.decision == "CONFIRM_FAIL"
    what = _what(r, line)
    return NcrDraft(
        ncr_ref=ncr_ref(r),
        status="READY_TO_ISSUE" if confirmed else "DRAFT_AWAITING_CONFIRMATION",
        project_id=r.project_id, result_id=r.result_id,
        drafted_at=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        item=line.item if line else r.equipment_type, equipment_type=r.equipment_type,
        po_id=r.match.po_id, po_line=r.match.line, submittal_id=r.match.submittal_id,
        asset_tag=line.asset_tag if line else None,
        found_at=_place(project, r.location_check.scanned_location), planned_at=_place(project, r.location_check.planned_location),
        summary=f"{what[0].upper() + what[1:]}: {_plural(len(items), 'non-conformance')} against "
                + (f"{r.match.po_id} line {r.match.line}" if r.match.po_id else "the approved records")
                + ("" if confirmed else ". Draft: a QA/QC engineer confirms the FAIL before it is issued") + ".",
        non_conformances=items, disposition_options=options, photo=r.image_id,
        confirmed_by=r.review.reviewer if confirmed else None, disclosure=project.disclosure,
    )


# ---------- room status ----------

def room_status(project: Project, location_id: str, results: list[VerificationResult]) -> RoomStatus:
    loc = next((l for l in project.locations if l.location_id == location_id), None)
    if loc is None:
        raise KeyError(f"location {location_id} is not in project {project.project_id}")
    drawing = Evidence(type="document", doc=loc.drawing.doc, page=loc.drawing.page, note=loc.drawing.note) if loc.drawing else None
    matched = [r for r in results if r.match.status == "MATCHED"]
    passed_lines = {(r.match.po_id, r.match.line) for r in matched if final_verdict(r) == "PASS"}

    planned: list[RoomItem] = []
    for l in (l for l in project.po_lines if l.install_location == location_id):
        mine = [r for r in matched if r.match.po_id == l.po_id and r.match.line == l.line]
        here = [r for r in mine if r.location_check.scanned_location in {location_id, None}]
        away = [r for r in mine if r.location_check.scanned_location not in {location_id, None}]
        ok = [r for r in here if final_verdict(r) == "PASS"]
        flagged = [r for r in here if final_verdict(r) != "PASS"]
        if len(ok) >= l.qty:
            status, note = "VERIFIED", f"{len(ok)} of {l.qty} verified"
        elif away:
            status = "FOUND_ELSEWHERE"
            note = "scanned at " + ", ".join(sorted({_place(project, r.location_check.scanned_location) or "" for r in away}))
        elif flagged:
            status, note = "NEEDS_ATTENTION", f"{len(flagged)} check(s) waiting for a person or failed"
        else:
            status, note = "NOT_SEEN_YET", "no photo of this item yet"
        planned.append(RoomItem(po_id=l.po_id, line=l.line, item=l.item, asset_tag=l.asset_tag, qty=l.qty, verified=len(ok),
                                status=status, note=note, result_ids=[r.result_id for r in mine],
                                source=Evidence(type="document", doc=l.source.doc, row=l.source.row,
                                                note=f"{l.po_id} line {l.line} install location")))

    misplaced = [RoomMisplaced(result_id=r.result_id, item=(_line(project, r).item if _line(project, r) else r.equipment_type),
                               po_id=r.match.po_id, po_line=r.match.line, planned_location=_place(project, r.location_check.planned_location))
                 for r in results
                 if r.location_check.status == "WRONG_PLACE" and r.location_check.scanned_location == location_id
                 and (r.match.po_id, r.match.line) not in passed_lines]
    unidentified = [r.result_id for r in results
                    if r.match.status != "MATCHED" and r.location_check.scanned_location == location_id and final_verdict(r) != "PASS"]

    count = {s: sum(1 for p in planned if p.status == s) for s in ("VERIFIED", "NEEDS_ATTENTION", "FOUND_ELSEWHERE", "NOT_SEEN_YET")}
    summary = (f"{loc.name}: {len(planned)} item{'s' if len(planned) != 1 else ''} planned; {count['VERIFIED']} verified, "
               f"{count['NEEDS_ATTENTION']} need attention, {count['FOUND_ELSEWHERE']} found somewhere else, "
               f"{count['NOT_SEEN_YET']} not seen yet")
    if misplaced:
        summary += f"; {len(misplaced)} item{'s' if len(misplaced) != 1 else ''} here belong{'s' if len(misplaced) == 1 else ''} elsewhere"
    if unidentified:
        summary += f"; {len(unidentified)} scanned here could not be matched to an order"
    return RoomStatus(project_id=project.project_id, location_id=location_id, location_name=loc.name, drawing=drawing,
                      planned=planned, belongs_elsewhere=misplaced, unidentified_result_ids=unidentified, summary=summary + ".",
                      needs_human_review=bool(count["NEEDS_ATTENTION"] or count["FOUND_ELSEWHERE"] or misplaced or unidentified))
