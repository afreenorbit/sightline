"""Track 02 "what was decided?": site-walk transcript -> decision log. The model's candidate list is stubbed here so
the plain-code half (guard, resolution, links, conflicts, confirmation) is tested offline and without cost."""
import json

import pytest

from sightline import service
from sightline.config import ROOT
from sightline.decisions import reader, transcript
from sightline.schemas import ModelCall

TRUTH = json.loads((ROOT / "data" / "recordings" / "truth" / "walk_01.json").read_text(encoding="utf-8"))


def cand(dtype, quote, segs, ref, to=None, due=None, actor=None, conf="high"):
    return {"decision_type": dtype, "quote": quote, "seg_ids": segs, "reference_said": ref, "to_location_said": to,
            "due_said": due, "actor_said": actor, "confidence": conf}


MODEL_SAYS = [  # what a careful reader returns for walk_01, plus one invented decision the guard must drop
    cand("MOVE", "We move that chiller up to the level four plant room on Thursday.", ["s02", "s03"], "that chiller",
         to="the level four plant room", due="Thursday"),
    cand("HOLD", "Until it is moved, keep it on hold.", ["s02", "s04"], "The chiller in the level three plant room"),
    cand("REJECT_AND_RETURN", "Reject them and return them to the vendor.", ["s05", "s06", "s07"], "the Havells MCBs",
         due="Monday", actor="Procurement"),
    cand("RESHOOT", "I will take a new photo tomorrow.", ["s08"], "That pump in the basement", due="tomorrow"),
    cand("ACCEPT_BY_CONCESSION", "we accept it on concession if the consultant signs off", ["s09"], "the fire pump jockey set"),
    cand("RELEASE_HOLD", "Release the hold on DGSET-0203 in the DG yard, it passed.", ["s10"], "DGSET-0203"),
    cand("HOLD", "Hold the UPS until Friday.", ["s07"], "the UPS"),
]


@pytest.fixture
def stub_reader(monkeypatch):
    def fake(t, model=None):
        return reader.DecisionRead("claude-haiku-5-5", {"decisions": MODEL_SAYS},
                                   ModelCall(model="claude-haiku-5-5", purpose="extract_decisions", cached=True))
    monkeypatch.setattr(reader, "read", fake)


@pytest.fixture
def checked():
    """The demo flow checks L25 (Havells MCB), L26 (Mahindra DG set) and L31 (chiller on L3) before the walk."""
    for label in TRUTH["assumes_checked"]:
        t = json.loads((ROOT / "data" / "truth" / f"{label}.json").read_text(encoding="utf-8"))
        inp = t["input"]
        service.verify_item("demo_dc_extension", image_path=str(ROOT / "data" / "images" / t["images"][0]["file"]),
                            po_id=inp.get("po_id"), line=inp.get("line"), location_id=inp.get("location_id"))



def test_vtt_round_trip():
    vtt = (ROOT / "data" / "recordings" / "walk_01.vtt").read_text(encoding="utf-8")
    t = transcript.parse_vtt(vtt, "walk_01", "demo_dc_extension")
    shipped = transcript.load_recording("walk_01")
    assert [(s.seg_id, s.speaker, s.text) for s in t.segments] == [(s.seg_id, s.speaker, s.text) for s in shipped.segments]
    assert all(abs(a.start_s - b.start_s) < 0.01 for a, b in zip(t.segments, shipped.segments))
    assert "SYNTHETIC" in shipped.source


def test_recording_ids_are_names_not_paths():
    with pytest.raises(ValueError):
        transcript.load_recording("../../.env")


def test_invented_decision_is_dropped(stub_reader, checked):
    log = service.extract_decisions("demo_dc_extension", "walk_01")
    assert not any("UPS" in d.quote for d in log.decisions)
    assert [d["quote"] for d in log.dropped] == ["Hold the UPS until Friday."]
    t = transcript.load_recording("walk_01")
    said = " ".join(s.text for s in t.segments)
    assert all(d.quote in said for d in log.decisions)


def test_resolutions_match_the_truth(stub_reader, checked):
    log = service.extract_decisions("demo_dc_extension", "walk_01")
    got = {(d.decision_type, d.resolution, tuple(sorted(f"{k.po_id}/{k.line}" for k in (d.links or d.candidates))))
           for d in log.decisions}
    want = {(x["type"], x["resolution"], tuple(sorted(x["po"]))) for x in TRUTH["decisions"]}
    assert got == want


def test_each_decision_points_at_the_moment_it_was_said(stub_reader, checked):
    log = service.extract_decisions("demo_dc_extension", "walk_01")
    t = {s.seg_id: s for s in transcript.load_recording("walk_01").segments}
    for d in log.decisions:
        home = next(s for s in t.values() if d.quote in s.text)
        assert (d.start_s, d.end_s, d.speaker) == (home.start_s, home.end_s, home.speaker)
        assert any(e.type == "recording" and e.start_s == home.start_s for e in d.evidence)
        assert d.status == "PENDING_CONFIRMATION"


def test_conflicts_with_the_checks_are_flagged(stub_reader, checked):
    log = service.extract_decisions("demo_dc_extension", "walk_01")
    release = next(d for d in log.decisions if d.decision_type == "RELEASE_HOLD")
    assert release.links[0].result_verdict == "FAIL" and "contradicts" in " ".join(release.notes)
    move = next(d for d in log.decisions if d.decision_type == "MOVE")
    assert move.to_location == "L4-PLANT" and move.due_said == "Thursday" and move.notes[0].startswith("Agrees with the check")
    reject = next(d for d in log.decisions if d.decision_type == "REJECT_AND_RETURN")
    assert reject.links[0].ncr_ref and reject.actor_role == "Procurement"
    conc = next(d for d in log.decisions if d.decision_type == "ACCEPT_BY_CONCESSION")
    assert conc.resolution == "UNMATCHED" and "fire" in conc.resolution_note and conc.notes[0].startswith("Conditional")
    assert log.needs_human_review


def test_without_checks_the_havells_reference_is_not_guessed(stub_reader):
    log = service.extract_decisions("demo_dc_extension", "walk_01")
    reject = next(d for d in log.decisions if d.decision_type == "REJECT_AND_RETURN")
    assert reject.resolution == "UNMATCHED" and reject.links == []


def test_ungrounded_reference_is_dropped_not_used(monkeypatch):
    def fake(t, model=None):
        return reader.DecisionRead("m", {"decisions": [cand("RESHOOT", "I will take a new photo tomorrow.", ["s08"], "the UPS in level two")]},
                                   ModelCall(model="m", purpose="extract_decisions"))
    monkeypatch.setattr(reader, "read", fake)
    d = service.extract_decisions("demo_dc_extension", "walk_01").decisions[0]
    assert d.resolution == "UNMATCHED" and d.links == [] and any("not in the cited words" in n for n in d.notes)


def test_confirmation_is_a_person_and_survives_re_extraction(stub_reader, checked):
    log = service.extract_decisions("demo_dc_extension", "walk_01")
    move = next(d for d in log.decisions if d.decision_type == "MOVE")
    service.confirm_decision(move.decision_id, True, "site engineer (demo)")
    with pytest.raises(ValueError):
        service.confirm_decision(move.decision_id, False, "someone else")
    again = service.extract_decisions("demo_dc_extension", "walk_01")
    assert next(d for d in again.decisions if d.decision_id == move.decision_id).status == "CONFIRMED"
    assert next(d for d in service.decision_log("demo_dc_extension").decisions if d.decision_id == move.decision_id).confirmed_by


def test_uploaded_vtt_works(stub_reader):
    vtt = (ROOT / "data" / "recordings" / "walk_01.vtt").read_text(encoding="utf-8")
    log = service.extract_decisions("demo_dc_extension", transcript_vtt=vtt)
    assert log.recording_id.startswith("upload_") and log.decisions
    with pytest.raises(ValueError):
        service.extract_decisions("demo_dc_extension", transcript_vtt="not a transcript")


def test_follow_up_said_as_its_own_line_is_folded_in(monkeypatch, checked):
    """Live Haiku returned "Procurement raises the return by Monday." as a second reject; code folds it back."""
    said = [cand("REJECT_AND_RETURN", "Reject them and return them to the vendor.", ["s05", "s06"], "the Havells MCBs"),
            cand("REJECT_AND_RETURN", "Procurement raises the return by Monday.", ["s07"], "the Havells MCBs",
                 due="Monday", actor="Procurement")]
    monkeypatch.setattr(reader, "read", lambda t, model=None: reader.DecisionRead(
        "m", {"decisions": said}, ModelCall(model="m", purpose="extract_decisions")))
    log = service.extract_decisions("demo_dc_extension", "walk_01")
    assert len(log.decisions) == 1
    d = log.decisions[0]
    assert d.resolution == "MATCHED" and (d.due_said, d.actor_role) == ("Monday", "Procurement")
    assert d.seg_ids == ["s05", "s06", "s07"] and abs(d.start_s - 38.0) < .1
    assert log.dropped[0]["dropped_because"].startswith("follow-up")


def _one(monkeypatch, c):
    monkeypatch.setattr(reader, "read", lambda t, model=None: reader.DecisionRead(
        "m", {"decisions": [c]}, ModelCall(model="m", purpose="extract_decisions")))
    return service.extract_decisions("demo_dc_extension", "walk_01").decisions[0]


def test_description_after_the_verb_does_not_block_the_match(monkeypatch):
    """Live Haiku said the item was 'That pump in the basement has a faded label'; the item is the pump."""
    d = _one(monkeypatch, cand("RESHOOT", "I will take a new photo tomorrow.", ["s08"],
                               "That pump in the basement has a faded label", due="tomorrow"))
    assert d.resolution == "AMBIGUOUS" and sorted(f"{k.po_id}/{k.line}" for k in d.candidates) == ["PO-1006/1", "PO-1006/2"]


def test_a_make_after_the_verb_is_not_cut_away():
    """Cutting 'is the Kirloskar one' would drop a make that narrows the item; the words stay, so it is not matched."""
    from sightline.decisions import resolve
    from sightline import records
    p = records.load("demo_dc_extension")
    assert resolve.resolve("the pump in the basement has a faded label", "RESHOOT", [], p, [])[0] == "AMBIGUOUS"
    assert resolve.resolve("the pump in the basement is the Kirloskar one", "RESHOOT", [], p, [])[0] == "UNMATCHED"


def test_a_new_run_drops_stale_pending_decisions_but_keeps_human_ones(monkeypatch, stub_reader, checked):
    first = service.extract_decisions("demo_dc_extension", "walk_01").decisions
    move = next(d for d in first if d.decision_type == "MOVE")
    hold = next(d for d in first if d.decision_type == "HOLD")
    service.confirm_decision(move.decision_id, True, "site engineer (demo)")
    rest = [c for c in MODEL_SAYS if c["decision_type"] not in ("MOVE", "HOLD")]
    monkeypatch.setattr(reader, "read", lambda t, model=None: reader.DecisionRead(
        "m", {"decisions": rest}, ModelCall(model="m", purpose="extract_decisions")))
    again = {d.decision_id: d for d in service.extract_decisions("demo_dc_extension", "walk_01").decisions}
    assert again[move.decision_id].status == "CONFIRMED"           # a person's decision stays
    assert hold.decision_id not in again                           # a pending one this run did not find is gone
    stored = {d.decision_id for d in service.decision_log("demo_dc_extension", "walk_01").decisions}
    assert stored == set(again)
