"""End-to-end through the REST API and the MCP endpoint, replaying recorded Textract/Claude responses."""
import json

import jsonschema
import pytest
from fastapi.testclient import TestClient

from sightline.api import app
from sightline.schemas import VerificationResult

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
    assert {"verify_item", "read_label", "find_record", "check_cml_licence", "get_review_queue", "record_review_decision",
            "get_asset_register", "get_action_log", "check_delivery", "get_project"} <= names
    res = _rpc(client, "tools/call", {"name": "verify_item", "arguments": {
        "project_id": "demo_dc_extension", "image_path": "synthetic/img_synth_L31_chiller_carrier_100_clean.jpg", "location_id": "L3-PLANT"}})
    out = json.loads(res["result"]["content"][0]["text"])
    assert out["overall"]["verdict"] == "FAIL"


def test_mcp_refuses_paths_outside_samples(client):
    res = _rpc(client, "tools/call", {"name": "read_label", "arguments": {"image_path": "../../.env"}})
    assert res["result"]["isError"] is True
