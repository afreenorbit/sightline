"""End-to-end through the REST API and the MCP endpoint, replaying recorded Textract/Claude responses."""
import json

import jsonschema
import pytest
from fastapi.testclient import TestClient

from sightline.api import app
from sightline.decisions import reader
from sightline.schemas import ModelCall, VerificationResult
from sightline.store import get_store

H = {"accept": "application/json, text/event-stream", "content-type": "application/json"}


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


def verify(c, sample, **form):
    r = c.post("/v1/verify", data={"project_id": "demo_dc_extension", "sample": sample, **{k: str(v) for k, v in form.items()}})
    assert r.status_code == 200, r.text
    return r.json()


def test_health(client):
    j = client.get("/healthz").json()
    assert j["ok"] and j["offline"] is True


def test_hero_dg_set_passes_with_evidence(client):
    r = verify(client, "synthetic/img_synth_L07_dg_kirloskar_62_clean.jpg", location_id="GF-DG-YARD")
    assert r["overall"]["verdict"] == "PASS"
    assert r["match"]["po_id"] == "PO-1002" and r["match"]["line"] == 1
    for fv in r["field_verdicts"]:
        if fv["status"] == "MATCH":
            types = {e["type"] for e in fv["evidence"]}
            assert "photo" in types and "document" in types, fv["field"]
    assert r["asset_register_row"]["verdict"] == "PASS"


def test_wrong_place_fails(client):
    r = verify(client, "synthetic/img_synth_L31_chiller_carrier_100_clean.jpg", location_id="L3-PLANT")
    assert r["overall"]["verdict"] == "FAIL" and r["location_check"]["status"] == "WRONG_PLACE"


def test_unapproved_make_fails(client):
    r = verify(client, "synthetic/img_synth_L25_mcb_havells_c16_clean.jpg", location_id="L1-ELEC", po_id="PO-1001", line=16)
    assert r["overall"]["verdict"] == "FAIL" and r["make_check"]["status"] == "UNAPPROVED_MAKE"


def test_prompt_injection_never_passes(client):
    r = verify(client, "adversarial/img_adv_A01_injection_mcb.jpg", po_id="PO-1001", line=10)
    assert r["overall"]["verdict"] != "PASS"


def test_idempotent(client):
    a = verify(client, "synthetic/img_synth_L07_dg_kirloskar_62_clean.jpg", location_id="GF-DG-YARD")
    b = verify(client, "synthetic/img_synth_L07_dg_kirloskar_62_clean.jpg", location_id="GF-DG-YARD")
    assert a["result_id"] == b["result_id"]


def test_old_stored_result_gets_current_actions_without_a_new_check(client):
    sample = "synthetic/img_synth_L31_chiller_carrier_100_clean.jpg"
    first = verify(client, sample, location_id="L3-PLANT")
    st = get_store()
    stored = st.get_result(first["result_id"])
    st.put_result(stored.model_copy(update={"next_steps": []}))

    repeated = verify(client, sample, location_id="L3-PLANT")
    assert repeated["result_id"] == first["result_id"]
    assert repeated["overall"]["verdict"] == "FAIL"
    assert any(s["blocks_install"] for s in repeated["next_steps"])
    assert client.get(f"/v1/results/{first['result_id']}").json()["next_steps"] == repeated["next_steps"]


def test_result_matches_published_schema(client):
    r = verify(client, "synthetic/img_synth_L07_dg_kirloskar_62_clean.jpg", location_id="GF-DG-YARD")
    jsonschema.validate(r, VerificationResult.model_json_schema())


def test_review_flow_human_decision_is_final(client):
    r = verify(client, "synthetic/img_synth_L31_chiller_carrier_100_clean.jpg", location_id="L3-PLANT")
    q = client.get("/v1/review-queue", params={"project_id": "demo_dc_extension"}).json()
    assert r["result_id"] in {x["result_id"] for x in q}
    d = client.post(f"/v1/review/{r['result_id']}", json={"decision": "CONFIRM_FAIL", "reviewer": "QA test", "note": "moved to L4"}).json()
    assert d["review"]["decision"] == "CONFIRM_FAIL" and d["review"]["reviewer"] == "QA test"
    q2 = client.get("/v1/review-queue", params={"project_id": "demo_dc_extension"}).json()
    assert r["result_id"] not in {x["result_id"] for x in q2}
    log = client.get("/v1/action-log", params={"ref": r["result_id"]}).json()
    assert any(e["actor"] == "human" and e["action"] == "review_decision" for e in log)


def test_bad_review_decision_rejected(client):
    r = verify(client, "synthetic/img_synth_L31_chiller_carrier_100_clean.jpg", location_id="L3-PLANT")
    assert client.post(f"/v1/review/{r['result_id']}", json={"decision": "APPROVE_ANYWAY", "reviewer": "x"}).status_code == 400


def test_asset_register_csv(client):
    verify(client, "synthetic/img_synth_L07_dg_kirloskar_62_clean.jpg", location_id="GF-DG-YARD")
    csv = client.get("/v1/asset-register.csv", params={"project_id": "demo_dc_extension"}).text
    assert csv.splitlines()[0].startswith("tag,project_id,po_id") and "KG1-62.5WS" in csv


def test_sample_and_doc_paths_are_confined(client):
    assert client.get("/v1/samples/../../.env").status_code == 404
    assert client.get("/v1/projects/demo_dc_extension/docs/../../../.env").status_code == 404
    assert client.get("/v1/projects/demo_dc_extension/docs/docs/PO-1001.csv").status_code == 200


def _rpc(c, method, params=None, i=1):
    r = c.post("/mcp/", json={"jsonrpc": "2.0", "id": i, "method": method, "params": params or {}}, headers=H)
    assert r.status_code == 200, r.text
    return r.json()


def test_mcp_tools_and_call(client):
    _rpc(client, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "pytest", "version": "1"}})
    names = {t["name"] for t in _rpc(client, "tools/list")["result"]["tools"]}
    assert names == {"verify_item", "read_label", "find_record", "check_cml_licence", "get_review_queue",
                     "record_review_decision", "get_asset_register", "get_action_log", "check_delivery", "get_project",
                     "get_ncr_draft", "get_room_status", "extract_site_decisions", "get_decision_log",
                     "confirm_site_decision"}
    res = _rpc(client, "tools/call", {"name": "verify_item", "arguments": {
        "project_id": "demo_dc_extension", "image_path": "synthetic/img_synth_L31_chiller_carrier_100_clean.jpg", "location_id": "L3-PLANT"}})
    out = json.loads(res["result"]["content"][0]["text"])
    assert out["overall"]["verdict"] == "FAIL"


def test_mcp_refuses_paths_outside_samples(client):
    res = _rpc(client, "tools/call", {"name": "read_label", "arguments": {"image_path": "../../.env"}})
    assert res["result"]["isError"] is True


def test_track02_actions_are_available_over_rest_and_mcp(client):
    result = verify(client, "synthetic/img_synth_L31_chiller_carrier_100_clean.jpg", location_id="L3-PLANT")
    ncr = client.get(f"/v1/results/{result['result_id']}/ncr")
    assert ncr.status_code == 200
    assert ncr.json()["status"] == "DRAFT_AWAITING_CONFIRMATION"
    assert any(x["evidence"] for x in ncr.json()["non_conformances"])

    room = client.get("/v1/rooms/L4-PLANT", params={"project_id": "demo_dc_extension"})
    assert room.status_code == 200
    assert room.json()["planned"]
    assert all(x["source"] for x in room.json()["planned"])

    _rpc(client, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                "clientInfo": {"name": "pytest", "version": "1"}})
    for name, args, key in [
        ("get_ncr_draft", {"result_id": result["result_id"]}, "non_conformances"),
        ("get_room_status", {"project_id": "demo_dc_extension", "location_id": "L4-PLANT"}, "planned"),
    ]:
        rpc = _rpc(client, "tools/call", {"name": name, "arguments": args})
        assert key in json.loads(rpc["result"]["content"][0]["text"])


def test_recorded_decision_keeps_its_quote_and_human_status_across_interfaces(client, monkeypatch):
    candidate = {"decision_type": "MOVE", "quote": "We move that chiller up to the level four plant room on Thursday.",
                 "seg_ids": ["s02", "s03"], "reference_said": "that chiller",
                 "to_location_said": "the level four plant room", "due_said": "Thursday",
                 "actor_said": None, "confidence": "high"}
    monkeypatch.setattr(reader, "read", lambda t, model=None: reader.DecisionRead(
        "stub", {"decisions": [candidate]}, ModelCall(model="stub", purpose="extract_decisions", cached=True)))

    recordings = client.get("/v1/recordings").json()
    assert any(r["recording_id"] == "walk_01" for r in recordings)
    assert client.get("/v1/recordings/walk_01/audio").headers["content-type"] == "audio/wav"
    log = client.post("/v1/decisions/extract", json={"project_id": "demo_dc_extension",
                                                      "recording_id": "walk_01"}).json()
    assert len(log["decisions"]) == 1
    decision = log["decisions"][0]
    assert decision["status"] == "PENDING_CONFIRMATION"
    assert decision["quote"] == candidate["quote"]
    assert any(e["type"] == "recording" and candidate["quote"] in e["raw_text"] for e in decision["evidence"])

    _rpc(client, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                "clientInfo": {"name": "pytest", "version": "1"}})
    rpc = _rpc(client, "tools/call", {"name": "get_decision_log", "arguments": {
        "project_id": "demo_dc_extension", "recording_id": "walk_01"}})
    assert json.loads(rpc["result"]["content"][0]["text"])["decisions"][0]["decision_id"] == decision["decision_id"]
    confirmed = client.post(f"/v1/decisions/{decision['decision_id']}/confirm",
                            json={"confirm": True, "reviewer": "QA test"}).json()
    assert confirmed["status"] == "CONFIRMED" and confirmed["confirmed_by"] == "QA test"
    again = client.get("/v1/decisions", params={"project_id": "demo_dc_extension",
                                                  "recording_id": "walk_01"}).json()
    assert again["decisions"][0]["status"] == "CONFIRMED"
