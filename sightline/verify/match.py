"""Find the PO line + submittal a label belongs to (BUILD_PLAN 7.3). Never auto-picks when unsure."""
from __future__ import annotations

from typing import Optional

from rapidfuzz import fuzz

from ..config import thresholds
from ..perception import normalise as N
from ..schemas import Evidence, LabelReading, MatchCandidate, MatchResult, PoLine, Project, Submittal
from . import makes, rules


def submittal(project: Project, sid: Optional[str]) -> Optional[Submittal]:
    return next((s for s in project.submittals if s.submittal_id == sid), None)


def _family(cat: str) -> set[str]:
    for fam in rules.rule_table()["families"].values():
        if cat in fam:
            return set(fam)
    return {cat}


def _expected(project: Project, line: PoLine) -> dict[str, str]:
    sub = submittal(project, line.submittal_id)
    exp = dict(sub.fields) if sub else {}
    if line.make and "make" not in exp:
        exp["make"] = line.make
    if line.model and "model" not in exp:
        exp["model"] = line.model
    return exp


def score_line(project: Project, reading: LabelReading, line: PoLine) -> float:
    exp = _expected(project, line)
    obs = {f.name: f.value for f in reading.fields if f.value}
    units = {f.name: f.unit for f in reading.fields if f.value}
    # model similarity (0.6)
    m_obs, m_exp = obs.get("model"), exp.get("model")
    model_sim = fuzz.ratio(N.norm_model(m_obs), N.norm_model(m_exp)) / 100 if (m_obs and m_exp) else 0.0
    # make equality (0.2)
    mk_o, mk_e = makes.canonical(obs.get("make")), makes.canonical(exp.get("make"), "document")
    make_eq = 1.0 if (mk_o and mk_o == mk_e) else 0.0
    # ratings (0.2)
    keys = [k for k in rules.rule_table()["match_ratings"] if k in obs and k in exp]
    if keys:
        eq = sum(1 for k in keys if rules.compare(k, obs[k], exp[k], units.get(k)).status == "MATCH")
        ratings = eq / len(keys)
    else:
        ratings = 0.0
    if not m_obs or not m_exp:
        # Label shows no model (common on MCBs): lean on make + ratings, but cap below MATCH_MIN unless
        # at least three ratings agree.
        s = 0.35 * make_eq + 0.65 * ratings
        return round(min(s, 0.95) if len(keys) >= 3 else min(s, 0.8), 4)
    return round(0.6 * model_sim + 0.2 * make_eq + 0.2 * ratings, 4)


def find(project: Project, reading: LabelReading, po_id: Optional[str] = None, line_no: Optional[int] = None,
         location_id: Optional[str] = None) -> MatchResult:
    th = thresholds()
    lines = project.po_lines
    if po_id:
        lines = [l for l in lines if l.po_id == po_id and (line_no is None or l.line == line_no)]
        if not lines:
            return MatchResult(status="UNMATCHED", explanation=f"No PO line {po_id}{'/' + str(line_no) if line_no else ''} in project.")
    cat = reading.equipment_type
    if cat != "other":
        same = [l for l in lines if l.category == cat]
        lines = same or [l for l in lines if l.category in _family(cat)]
    if not lines:
        return MatchResult(status="UNMATCHED", explanation=f"No PO line for equipment type '{cat}' in this project.")

    serial = reading.field("serial_no")
    serial_v = N.norm_model(serial.value) if (serial and serial.value) else None

    scored: list[tuple[float, PoLine]] = []
    for l in lines:
        s = score_line(project, reading, l)
        scored.append((s, l))
    scored.sort(key=lambda t: -t[0])
    cands = [MatchCandidate(po_id=l.po_id, line=l.line, submittal_id=l.submittal_id, score=s,
                            model=_expected(project, l).get("model"), make=_expected(project, l).get("make"))
             for s, l in scored[:5]]

    def result(status: str, l: Optional[PoLine], s: float, why: str) -> MatchResult:
        ev = []
        if l is not None:
            ev.append(Evidence(type="document", doc=l.source.doc, row=l.source.row, page=l.source.page,
                               note=f"{l.po_id} line {l.line}: {l.item}"))
            sub = submittal(project, l.submittal_id)
            if sub:
                ev.append(Evidence(type="document", doc=sub.doc.doc, page=sub.doc.page,
                                   note=f"Submittal {sub.submittal_id} ({sub.status})"))
        return MatchResult(status=status, po_id=l.po_id if l else None, line=l.line if l else None,
                           submittal_id=l.submittal_id if l else None, match_score=round(s, 4),
                           candidates=cands, explanation=why, evidence=ev)

    # 0) The engineer scanned the PO line tag: no search, but every field is still verified.
    if po_id and line_no is not None and len(scored) == 1:
        s, l = scored[0]
        return result("MATCHED", l, max(s, th["MATCH_MIN"]), f"PO line {po_id}/{line_no} given by the user (scanned tag); "
                                                             f"label-to-record similarity {s:.2f}.")

    # 1) Serial number on a delivery note is decisive (it identifies the physical unit).
    if serial_v:
        by_serial = [(s, l) for s, l in scored if any(N.norm_model(x) == serial_v for x in (l.delivered_serials or []))]
        if len(by_serial) == 1 and by_serial[0][0] >= 0.6:
            s, l = by_serial[0]
            return result("MATCHED", l, max(s, 0.97),
                          f"Serial {serial.value} is on the delivery record for {l.po_id} line {l.line}.")

    top_s, top_l = scored[0]
    second_s = scored[1][0] if len(scored) > 1 else 0.0
    if top_s < th["MATCH_MIN"]:
        return result("UNMATCHED", None, top_s,
                      f"No PO line matches well enough (best {top_s:.2f} < {th['MATCH_MIN']}). Flagged, not guessed.")
    if top_s - second_s < th["MATCH_GAP"]:
        tied = [(s, l) for s, l in scored if top_s - s < th["MATCH_GAP"]]
        # 2) A scanned location can separate identical lines planned for different rooms - but not for
        #    serialised units whose serial we could not confirm (that unit may belong to another room).
        serialised = any(l.delivered_serials for _, l in tied)
        if location_id and serialised and not serial_v:
            return result("AMBIGUOUS", None, top_s,
                          f"{len(tied)} identical serialised units on the PO and the serial number could not be confirmed "
                          "from the photo. Photograph the serial plate; the agent does not pick by location alone.")
        if location_id:
            here = [(s, l) for s, l in tied if l.install_location == location_id]
            if len(here) == 1:
                s, l = here[0]
                return result("MATCHED", l, s, f"{len(tied)} PO lines look alike; the scanned location {location_id} "
                                               f"selects {l.po_id} line {l.line}.")
        # 3) One exact model match among look-alikes (others differ by a character) is acceptable only if
        #    that model value was confirmed by OCR and has no confusable characters in play.
        mf = reading.field("model")
        if mf and mf.value and mf.agreement and not mf.confusion_dependent:
            exact = [(s, l) for s, l in tied if N.norm_model(_expected(project, l).get("model")) == N.norm_model(mf.value)]
            models = {N.norm_model(_expected(project, l).get("model")) for _, l in tied}
            if len(exact) == 1 and len(models) == len(tied):
                s, l = exact[0]
                return result("MATCHED", l, s, f"Exact model {mf.value} among {len(tied)} look-alike PO lines.")
        return result("AMBIGUOUS", None, top_s,
                      f"{len(tied)} PO lines fit almost equally (gap {top_s - second_s:.2f} < {th['MATCH_GAP']}). "
                      "A person must choose; the agent does not pick.")
    return result("MATCHED", top_l, top_s, f"Best match {top_l.po_id} line {top_l.line} (score {top_s:.2f}, next {second_s:.2f}).")
