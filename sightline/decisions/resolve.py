"""Plain code from candidate decisions to a decision log.

1. Guard: a candidate is kept only if its quote is really in the transcript; reference, destination, due and actor
   words must be in the segments it cites, or they are dropped. Nothing the model paraphrased reaches the record.
2. Resolve the spoken reference to order lines: asset tag, PO line, kind of equipment, make, location. One line ->
   MATCHED, several -> AMBIGUOUS (unless the words name a group), none -> UNMATCHED. Never a guess.
3. Link each line's latest check (verdict, NCR ref) and note where the decision conflicts with the checks.
"""
from __future__ import annotations

import hashlib
import re
from typing import Optional

from ..schemas import (DecisionLink, Evidence, PoLine, Project, SiteDecision, Transcript, TranscriptSegment,
                       VerificationResult)
from ..verify import actions

NUM = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
       "first": "1", "second": "2", "third": "3", "fourth": "4", "fifth": "5", "ground": "0"}
KINDS = {  # spoken words -> equipment category
    "mcb": "mcb", "mcbs": "mcb", "miniature breaker": "mcb", "rccb": "rccb", "rccbs": "rccb", "rcd": "rccb",
    "mccb": "mccb", "mccbs": "mccb", "dg": "dg_set", "dg set": "dg_set", "genset": "dg_set", "generator": "dg_set",
    "ups": "ups", "chiller": "chiller", "chillers": "chiller", "pump": "motor_pump", "pumps": "motor_pump",
    "motor": "motor_pump", "motors": "motor_pump", "cable": "cable", "cables": "cable", "cable drum": "cable",
    "transformer": "transformer", "transformers": "transformer", "panel": "panel", "panels": "panel",
    "ac unit": "ac_unit", "air conditioner": "ac_unit",
}
PLURALS = {"mcbs", "rccbs", "mccbs", "chillers", "pumps", "motors", "cables", "transformers", "panels"}
STOP = set("""a an the this that these those it its them they one ones in on at of for from to up down into by with and or
our we us you your all both each every some any which who whose there here is are was were be been on-site site
level floor room rooms area unit units item items set sets thing things same new old faded label labels came come
instead installed sitting lying kept keep ordered meant planned wrong right on near next by""".split())
TYPE_VERB = {"MOVE": "Move", "ACCEPT_BY_CONCESSION": "Accept by concession", "REJECT_AND_RETURN": "Reject and return",
             "REPLACE": "Replace", "HOLD": "Hold", "RELEASE_HOLD": "Release the hold on", "RESHOOT": "Re-photograph",
             "OTHER": "Decision on"}


def _n(s: str) -> str:
    s = re.sub(r"[‘’]", "'", (s or "").casefold())
    s = re.sub(r"[^\w\s'/-]", " ", s)
    for w, d in NUM.items():
        s = re.sub(rf"\b{w}\b", d, s)
    return re.sub(r"\s+", " ", s).strip()


def _alnum(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").casefold())


def _has(text: str, phrase: str) -> bool:
    return bool(phrase) and re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", text) is not None


# ---------- 1. guard ----------

def ground(cands: list[dict], t: Transcript) -> tuple[list[dict], list[dict]]:
    segs = {s.seg_id: s for s in t.segments}
    kept, dropped = [], []
    for c in cands:
        q = _n(c.get("quote", ""))
        home = next((s for s in t.segments if q and q in _n(s.text)), None)
        if home is None:
            dropped.append({**c, "dropped_because": "quote not found in the transcript"})
            continue
        cited = [segs[i] for i in c.get("seg_ids", []) if i in segs]
        if home not in cited:
            cited.append(home)
        cited.sort(key=lambda s: s.start_s)
        context = " ".join(_n(s.text) for s in cited)
        c = {**c, "home": home, "cited": cited, "ungrounded": []}
        # "I will take a new photo": the actor is the speaker. A speaker label ("S2") is in the transcript, so it is
        # grounded; it is written out in full ("S2 MEP supervisor") so the log names a role, not a code.
        spk = next((s.speaker for s in cited if c.get("actor_said") and
                    re.fullmatch(re.escape(_n(c["actor_said"])) + r"(\s.*)?", _n(s.speaker))), None)
        if spk:
            c["actor_said"] = spk
        for k in ("reference_said", "to_location_said", "due_said", "actor_said"):
            if c.get(k) and _n(c[k]) not in context and not (k == "actor_said" and c[k] == spk):
                c["ungrounded"].append(f"{k.removesuffix('_said')} '{c[k]}' is not in the cited words")
                c[k] = None
        kept.append(c)
    return kept, dropped


def fold_follow_ups(kept: list[dict], t: Transcript) -> tuple[list[dict], list[dict]]:
    """"Agreed. Procurement raises the return by Monday." names no item; it only adds who and when to the decision
    said just before it. The prompt asks the model to merge these, but models don't always, so code does it: a
    candidate with no grounded item, of the same type as a decision in the same or the previous segment, gives that
    decision its who/when (never overwriting one already said) and is not listed on its own."""
    order = {s.seg_id: k for k, s in enumerate(t.segments)}
    out, folded = [], []
    for c in kept:
        prev = next((p for p in reversed(out) if p["decision_type"] == c["decision_type"]
                     and 0 <= order[c["home"].seg_id] - order[p["home"].seg_id] <= 1), None)
        clash = prev and any(c.get(k) and prev.get(k) and _n(c[k]) != _n(prev[k]) for k in ("due_said", "actor_said"))
        if prev is None or c.get("reference_said") or clash:
            out.append(c)
            continue
        for k in ("due_said", "actor_said"):
            prev[k] = prev.get(k) or c.get(k)
        prev["cited"] = sorted({s.seg_id: s for s in prev["cited"] + c["cited"]}.values(), key=lambda s: s.start_s)
        folded.append({**c, "dropped_because": f"follow-up: its who/when were added to \"{prev['quote']}\""})
    return out, folded


# ---------- 2. resolve ----------

def _level(loc_id: str) -> Optional[str]:
    m = re.match(r"L(\d+)-", loc_id) or re.search(r"-L(\d+)-", loc_id)
    if m:
        return m.group(1)
    return "0" if loc_id.startswith("GF-") else None


def locations_in(text: str, project: Project) -> list[str]:
    """Location ids named in spoken words: by id, by name, or by level + room words ("level 4 plant room")."""
    t = _n(text)
    hits = []
    for loc in project.locations:
        name = _n(loc.name)
        if _has(t, _n(loc.location_id)) or _has(t, name):
            hits.append(loc.location_id)
            continue
        lvl = _level(loc.location_id)
        room = re.sub(r"^(level \d+|0 floor|basement|site|substation)\s*", "", name)   # "ground" is normalised to "0"
        room = re.sub(r"\s+[a-z]{2}-l\d+-\d+$", "", room)          # "distribution board db-l1-01" -> "distribution board"
        level_said = lvl is not None and (_has(t, f"level {lvl}") or _has(t, f"l{lvl}") or _has(t, f"{lvl} floor")
                                          or (lvl == "0" and _has(t, "0 floor")))
        if room and _has(t, room) and (level_said or lvl is None):
            hits.append(loc.location_id)
        elif "basement" in name and _has(t, "basement"):
            hits.append(loc.location_id)
    return hits


def _results_by_line(results: list[VerificationResult]) -> dict[tuple, list[VerificationResult]]:
    out: dict[tuple, list[VerificationResult]] = {}
    for r in sorted(results, key=lambda r: r.created_at, reverse=True):
        if r.match.status == "MATCHED":
            out.setdefault((r.match.po_id, r.match.line), []).append(r)
    return out


def _link(project: Project, l: PoLine, by_line: dict) -> DecisionLink:
    rs = by_line.get((l.po_id, l.line), [])
    latest = rs[0] if rs else None
    v = actions.final_verdict(latest) if latest else None
    return DecisionLink(po_id=l.po_id, line=l.line, item=l.item.split(" (")[0], asset_tag=l.asset_tag,
                        planned_location=l.install_location, result_id=latest.result_id if latest else None,
                        result_verdict=v, ncr_ref=actions.ncr_ref(latest) if v == "FAIL" else None)


def resolve(ref: Optional[str], dtype: str, to_locs: list[str], project: Project,
            results: list[VerificationResult]) -> tuple[str, list[PoLine], list[PoLine], str]:
    """-> (status, matched lines, candidate lines, note)."""
    if not ref:
        return "UNMATCHED", [], [], "the item was not named in the cited words"
    t = _n(ref)
    by_line = _results_by_line(results)
    tagged = [l for l in project.po_lines if l.asset_tag and _alnum(l.asset_tag) in _alnum(ref)]
    if tagged:
        return "MATCHED", tagged, [], f"asset tag {', '.join(l.asset_tag for l in tagged)} said"
    m = re.search(r"po[- ]?(\d{3,6})\D{0,12}?line (\d+)", t)
    if m:
        hit = [l for l in project.po_lines if _alnum(l.po_id).endswith(m.group(1)) and l.line == int(m.group(2))]
        if hit:
            return "MATCHED", hit, [], f"{hit[0].po_id} line {hit[0].line} said"
    # "that pump in the basement has a faded label": the words after the first verb describe the item, they don't
    # name it. They are cut, unless they carry a make or a place, which could narrow the item; then nothing is cut
    # and the extra words keep it unmatched rather than letting the cut widen the match.
    head, verb, tail = (x.strip() for x in (re.split(r"\b(has|have|had|is|are|was|were|came|come|got|needs?|looks?)\b", t, maxsplit=1) + ["", ""])[:3])
    makes_any = {_n(m) for a in project.approved_makes for m in a.makes} | {_n(l.make) for l in project.po_lines if l.make}
    if verb and head and not locations_in(tail, project) and not any(m and _has(tail, m) for m in makes_any):
        t = head
    kinds = {cat for word, cat in KINDS.items() if _has(t, word)}
    if not kinds:
        return "UNMATCHED", [], [], f"'{ref}' does not name a kind of equipment on this project"
    plural = any(_has(t, w) for w in PLURALS) or _has(t, "all")
    lines = [l for l in project.po_lines if l.category in kinds]

    makes_known = {_n(m) for a in project.approved_makes for m in a.makes} | {_n(l.make) for l in project.po_lines if l.make}
    makes_known |= {_n(r.make_check.observed_make) for r in results if r.make_check.observed_make}
    makes = {m for m in makes_known if m and _has(t, m)}
    words_used = set().union(*(set(w.split()) for w in KINDS if _has(t, w)), *(set(m.split()) for m in makes))
    locs = locations_in(ref, project)
    loc_words = set().union(*(set(_n(x).split()) for x in locs), *(set(_n(l.name).split()) for l in project.locations if l.location_id in locs))
    described = {w for l in lines for w in _n(l.item + " " + (l.make or "") + " " + (l.model or "")).split()}
    unexplained = [w for w in t.split() if w not in STOP and w not in words_used and w not in loc_words
                   and w not in described and not w.isdigit() and len(w) > 2]
    if unexplained:
        return "UNMATCHED", [], [], (f"no {' / '.join(sorted(kinds)).replace('_', ' ')} on the order is described as "
                                     f"'{' '.join(unexplained)}'")
    if makes:
        def has_make(l: PoLine) -> bool:
            seen = {_n(r.make_check.observed_make or "") for r in by_line.get((l.po_id, l.line), [])}
            return _n(l.make or "") in makes or bool(seen & makes)
        lines = [l for l in lines if has_make(l)]
        if not lines:
            return "UNMATCHED", [], [], f"no order line or check shows {' / '.join(sorted(makes))} for this kind of item"
    if dtype == "MOVE" and to_locs:
        going = [l for l in lines if l.install_location in to_locs]
        lines = going or lines
    if locs:
        here = [l for l in lines if any(r.location_check.scanned_location in locs for r in by_line.get((l.po_id, l.line), []))]
        planned_here = [l for l in lines if l.install_location in locs]
        lines = here or planned_here
        if not lines:
            return "UNMATCHED", [], [], f"nothing of this kind is planned for or was checked at {', '.join(locs)}"
    if len(lines) == 1 or (plural and lines):
        return "MATCHED", lines, [], ""
    if not lines:
        return "UNMATCHED", [], [], "no order line fits"
    return "AMBIGUOUS", [], lines, f"{len(lines)} order lines fit '{ref}'; say the asset tag or scan the item"


# ---------- 3. notes ----------

def notes_for(dtype: str, quote: str, links: list[DecisionLink], to_locs: list[str], by_line: dict, project: Project) -> list[str]:
    out = []
    if re.search(r"\b(if|unless|provided)\b", quote, re.I):
        out.append("Conditional: record the condition being met before acting on it.")
    for k in links:
        tag = k.asset_tag or f"{k.po_id} line {k.line}"
        latest = by_line.get((k.po_id, k.line), [None])[0]
        reasons = "; ".join(latest.overall.reasons[:2]) if latest else ""
        if dtype == "RELEASE_HOLD":
            if latest is None:
                out.append(f"No check of {tag} is on record, so nothing backs releasing its hold.")
            elif k.result_verdict != "PASS":
                out.append(f"The latest check of {tag} is {k.result_verdict} ({reasons}); releasing the hold contradicts it. "
                           "A person resolves this before the hold is lifted.")
        elif dtype == "ACCEPT_BY_CONCESSION" and k.result_verdict == "FAIL":
            out.append(f"{tag} failed its check ({reasons}). A concession needs the consultant's written approval attached to "
                       f"{k.ncr_ref} before it is released.")
        elif dtype in {"REJECT_AND_RETURN", "REPLACE"} and k.result_verdict == "PASS":
            out.append(f"The latest check of {tag} passed; rejecting it needs a reason on record.")
        elif dtype == "HOLD" and k.result_verdict == "PASS":
            out.append(f"The latest check of {tag} passed; say why it is held.")
        elif dtype == "MOVE" and to_locs:
            if k.planned_location and k.planned_location not in to_locs:
                out.append(f"The order plans {tag} for {k.planned_location}, not {', '.join(to_locs)}.")
            elif latest is not None and latest.location_check.status == "WRONG_PLACE":
                out.append(f"Agrees with the check: {tag} was found at {latest.location_check.scanned_location}, planned for "
                           f"{k.planned_location}.")
    return out


def refresh(d: SiteDecision, project: Project, results: list[VerificationResult]) -> SiteDecision:
    """Re-link a stored decision to the checks as they are now (a FAIL may since have been confirmed or re-checked)."""
    by_line = _results_by_line(results)
    lines = {(l.po_id, l.line): l for l in project.po_lines}
    links = [_link(project, lines[(k.po_id, k.line)], by_line) for k in d.links if (k.po_id, k.line) in lines]
    to_locs = [d.to_location] if d.to_location else []
    kept = [n for n in d.notes if "is not in the cited words" in n]
    return d.model_copy(update={"links": links, "notes": kept + notes_for(d.decision_type, d.quote, links, to_locs, by_line, project)})


def summarise(decisions: list[SiteDecision]) -> tuple[str, bool]:
    n = len(decisions)
    c = {s: sum(1 for d in decisions if d.resolution == s) for s in ("MATCHED", "AMBIGUOUS", "UNMATCHED")}
    conflicts = sum(1 for d in decisions if any(not x.startswith(("Agrees", "Conditional")) for x in d.notes))
    pending = sum(1 for d in decisions if d.status == "PENDING_CONFIRMATION")
    s = (f"{n} decision{'s' if n != 1 else ''}: {c['MATCHED']} linked to an item, {c['AMBIGUOUS']} ambiguous, "
         f"{c['UNMATCHED']} not matched to any order line; {conflicts} need{'s' if conflicts == 1 else ''} a look against the checks; "
         f"{pending} waiting for a person to confirm.")
    return s, bool(pending or c["AMBIGUOUS"] or c["UNMATCHED"] or conflicts)


# ---------- the log ----------

def build(cands: list[dict], t: Transcript, project: Project, results: list[VerificationResult]) -> tuple[list[SiteDecision], list[dict]]:
    kept, dropped = ground(cands, t)
    kept, folded = fold_follow_ups(kept, t)
    dropped += folded
    by_line = _results_by_line(results)
    out = []
    for c in kept:
        home: TranscriptSegment = c["home"]
        to_locs = locations_in(c["to_location_said"], project) if c.get("to_location_said") else []
        status, lines, cands_l, note = resolve(c.get("reference_said"), c["decision_type"], to_locs, project, results)
        links = [_link(project, l, by_line) for l in lines]
        cand_links = [_link(project, l, by_line) for l in cands_l]
        notes = c["ungrounded"] + notes_for(c["decision_type"], c["quote"], links, to_locs, by_line, project)
        what = c.get("reference_said") or "an unnamed item"
        if re.match(r"(The|That|This|These|Those|It|Them)\b", what):
            what = what[0].lower() + what[1:]
        tags = [k.asset_tag or f"{k.po_id} line {k.line}" for k in links]
        if tags and _alnum(what) != _alnum(" ".join(tags)):
            what += " (" + ", ".join(tags) + ")"
        summary = f"{TYPE_VERB[c['decision_type']]} {what}"
        if to_locs:
            summary += f" to {', '.join(actions._place(project, x) or x for x in to_locs)}"
        if c.get("due_said"):
            summary += f", {c['due_said']} (as said)"
        if c.get("actor_said"):
            summary += f"; by {c['actor_said']}"
        base = {"high": 0.9, "medium": 0.7, "low": 0.5}[c.get("confidence", "low")]
        conf = base * {"MATCHED": 1.0, "AMBIGUOUS": 0.6, "UNMATCHED": 0.5}[status] * (0.8 if c["ungrounded"] else 1.0)
        did = "dec_" + hashlib.sha256((t.recording_id + "|" + _n(c["quote"])).encode()).hexdigest()[:10]
        out.append(SiteDecision(
            decision_id=did, project_id=t.project_id, recording_id=t.recording_id, start_s=home.start_s, end_s=home.end_s,
            speaker=home.speaker, quote=c["quote"], seg_ids=[s.seg_id for s in c["cited"]], decision_type=c["decision_type"],
            summary=summary, actor_role=c.get("actor_said"), due_said=c.get("due_said"), reference_said=c.get("reference_said") or "",
            to_location=to_locs[0] if len(to_locs) == 1 else None, resolution=status, links=links, candidates=cand_links,
            resolution_note=note, notes=notes, confidence=round(conf, 3),
            evidence=[Evidence(type="recording", doc=t.audio or t.recording_id, start_s=s.start_s, end_s=s.end_s, raw_text=s.text,
                               note=f"{s.seg_id}, {s.speaker}") for s in c["cited"]]
                     + [Evidence(type="document", doc=l.source.doc, row=l.source.row, note=f"{l.po_id} line {l.line}") for l in lines],
        ))
    return out, [{k: v for k, v in d.items() if k not in {"home", "cited"}} for d in dropped]
