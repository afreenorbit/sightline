"""Track 02 "what should happen next?": next steps, the NCR draft and the room status. All plain rules over a finished
result; none of it may change a verdict, and nothing becomes 'issued' without a person."""
import pytest

from sightline import service
from sightline.schemas import ExtractedField, ImageQuality, LabelReading
from sightline.store import get_store
from sightline.verify import actions, engine


def _mcb(project, current="16", make="Siemens", location_id=None, quality=0.9, **kw):
    def f(n, v, u=None):
        return ExtractedField(name=n, value=v, raw_text=v, unit=u, ocr_confidence=0.99, agreement=True, vision_confidence="high")
    fields = [f("make", make), f("trip_curve", "C"), f("rated_voltage_v", "230/400", "V"), f("breaking_capacity_ka", "6000"),
              f("poles", "SP"), f("is_standard", "IS/IEC 60898-1"), f("isi_mark_present", "yes"), f("cml_number", "CM/L-9100004521")]
    if current is not None:
        fields.append(f("rated_current_a", current, "A"))
    r = LabelReading(reading_id="t", image_id="img_t", image_sha256="x", equipment_type="mcb", fields=fields,
                     image_quality=ImageQuality(blur=0, glare=0, score=quality))
    res = engine.verify(r, project, po_id="PO-1001", line_no=16, location_id=location_id, **kw)
    get_store().put_result(res)
    return res


def acts(res):
    return [s.action for s in res.next_steps]


def test_pass_says_install_and_where(project):
    res = _mcb(project, location_id="L1-ELEC")
    assert res.overall.verdict == "PASS"
    assert acts(res) == ["INSTALL"]
    assert "Level 1 electrical room" in res.next_steps[0].instruction
    assert not any(s.blocks_install for s in res.next_steps)
    with pytest.raises(ValueError):
        service.draft_ncr(res.result_id)


def test_wrong_rating_holds_and_drafts_an_ncr_that_waits_for_a_person(project):
    res = _mcb(project, current="32")
    assert res.overall.verdict == "FAIL"
    assert acts(res)[:2] == ["HOLD", "RAISE_NCR"] and res.next_steps[0].blocks_install
    assert "Confirm the FAIL" in res.next_steps[1].instruction
    ncr = service.draft_ncr(res.result_id)
    assert ncr.status == "DRAFT_AWAITING_CONFIRMATION" and ncr.confirmed_by is None
    item = next(i for i in ncr.non_conformances if i.check == "rated_current_a")
    assert (item.approved, item.found) == ("16", "32") and item.evidence
    assert any("Reject and replace" in o for o in ncr.disposition_options)

    after = service.review(res.result_id, "CONFIRM_FAIL", "QA engineer (demo)")
    assert after.overall.verdict == "FAIL"                     # a review never rewrites the agent's own verdict
    assert "Issue the NCR draft" in next(s for s in after.next_steps if s.action == "RAISE_NCR").instruction
    ready = service.draft_ncr(res.result_id)
    assert ready.status == "READY_TO_ISSUE" and ready.confirmed_by == "QA engineer (demo)"


def test_unapproved_make_ncr_cites_the_approved_makes_list(project):
    res = _mcb(project, make="Havells")
    assert res.overall.verdict == "FAIL"
    ncr = service.draft_ncr(res.result_id)
    make = next(i for i in ncr.non_conformances if i.check == "make")
    assert make.found == "Havells" and "Siemens" in make.approved
    assert sum(1 for i in ncr.non_conformances if i.check == "make") == 1
    assert any("IITK" in o for o in ncr.disposition_options)


def test_wrong_place_says_where_to_move_it(project):
    res = _mcb(project, location_id="DB-L2-01")
    assert res.location_check.status == "WRONG_PLACE" and res.overall.verdict == "FAIL"
    move = next(s for s in res.next_steps if s.action == "MOVE_TO_PLANNED_LOCATION")
    assert "L1-ELEC" in move.instruction and move.evidence
    assert "RAISE_NCR" not in acts(res)                         # nothing wrong with the item itself
    ncr = service.draft_ncr(res.result_id)
    assert [i.check for i in ncr.non_conformances] == ["location"]


def test_rating_out_of_frame_asks_for_the_whole_plate(project):
    res = _mcb(project, current=None)
    assert res.overall.verdict == "NEEDS_REVIEW"
    assert acts(res)[0] == "HOLD" and res.next_steps[0].blocks_install
    retake = next(s for s in res.next_steps if s.action == "RETAKE_PHOTO")
    assert "rated current" in retake.instruction


def test_blurry_photo_asks_for_a_retake(project):
    res = _mcb(project, quality=0.5)
    assert res.overall.verdict != "PASS"
    assert "RETAKE_PHOTO" in acts(res)


def test_reviewer_confirming_a_pass_turns_hold_into_install(project):
    res = _mcb(project, current=None)
    after = service.review(res.result_id, "CONFIRM_PASS", "QA engineer (demo)")
    assert [s.action for s in after.next_steps] == ["INSTALL"]


def test_every_non_pass_blocks_install_and_no_pass_does(project):
    for kw in [{}, {"current": "32"}, {"current": None}, {"make": "Havells"}, {"location_id": "DB-L2-01"}, {"make": "Seimens"}]:
        res = _mcb(project, **kw)
        blocked = any(s.blocks_install for s in res.next_steps)
        assert blocked == (res.overall.verdict != "PASS"), (kw, res.overall.verdict, acts(res))


def test_room_status_shows_what_is_planned_and_what_is_missing(project):
    _mcb(project, location_id="DB-L2-01")                       # line 16 scanned in the wrong room
    room = service.room_status("demo_dc_extension", "L1-ELEC")
    line16 = next(i for i in room.planned if (i.po_id, i.line) == ("PO-1001", 16))
    assert line16.status == "FOUND_ELSEWHERE" and "DB-L2-01" in line16.note
    assert {i.status for i in room.planned if (i.po_id, i.line) != ("PO-1001", 16)} == {"NOT_SEEN_YET"}
    assert room.needs_human_review and room.drawing is not None and line16.source.doc

    other = service.room_status("demo_dc_extension", "DB-L2-01")
    assert [m.po_line for m in other.belongs_elsewhere] == [16]
    assert "L1-ELEC" in other.belongs_elsewhere[0].planned_location

    _mcb(project, location_id="L1-ELEC")                        # moved and checked again: resolved in both rooms
    room = service.room_status("demo_dc_extension", "L1-ELEC")
    assert next(i for i in room.planned if (i.po_id, i.line) == ("PO-1001", 16)).status == "VERIFIED"
    assert service.room_status("demo_dc_extension", "DB-L2-01").belongs_elsewhere == []


def test_unknown_room_is_not_found():
    with pytest.raises(service.NotFound):
        service.room_status("demo_dc_extension", "L9-NOWHERE")


def test_steps_never_change_the_verdict(project):
    res = _mcb(project, current="32")
    again = actions.next_steps(res, project)
    assert res.overall.verdict == "FAIL" and [s.action for s in again] == acts(res)
