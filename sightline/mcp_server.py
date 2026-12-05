"""SiteParakh MCP server: the same functions as the REST API, as MCP tools Amber can call.

  python -m sightline.mcp_server                 # stdio (Claude Desktop, any MCP client)
  python -m sightline.mcp_server --http 8765     # streamable HTTP at http://127.0.0.1:8765/mcp
  The deployed API also serves MCP at https://<host>/mcp (stateless, JSON responses).

Every tool returns JSON matching schemas/*.schema.json and writes the action log.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
from typing import Any, Optional

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings

from . import records, service
from .config import ROOT
from .perception.pipeline import PrivacyRejected

# Over HTTP the server may be remote, so image_path is limited to the shipped sample photos.
# Over stdio (the user's own machine) any local path is allowed.
ALLOW_ANY_PATH = False
SAMPLE_ROOT = (ROOT / "data" / "images").resolve()


def _safe_path(image_path: Optional[str]) -> Optional[str]:
    if image_path is None or ALLOW_ANY_PATH:
        return image_path
    p = pathlib.Path(image_path)
    p = (p if p.is_absolute() else SAMPLE_ROOT / p).resolve()
    if SAMPLE_ROOT not in p.parents:
        raise ValueError("over HTTP, image_path must be one of the sample photos (data/images/...); send other photos as image_b64")
    return str(p)


def transport_security() -> TransportSecuritySettings:
    """DNS-rebinding protection matters for servers on localhost. The deployed endpoint is public HTTPS behind
    CloudFront (and only accepts requests carrying CloudFront's origin secret), so there it is switched off."""
    if os.getenv("SIGHTLINE_PUBLIC") == "1":
        return TransportSecuritySettings(enable_dns_rebinding_protection=False)
    hosts = ["localhost", "localhost:*", "127.0.0.1", "127.0.0.1:*", "[::1]:*", "testserver"]
    hosts += [h.strip() for h in os.getenv("MCP_ALLOWED_HOSTS", "").split(",") if h.strip()]
    return TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=hosts,
                                     allowed_origins=["http://localhost:*", "http://127.0.0.1:*"])

INSTRUCTIONS = (
    "SiteParakh checks equipment on a construction / data-centre site against the project's records. "
    "Give it a photo of an equipment label (nameplate, MCB face, rating plate, cable drum tag) and the project id; "
    "optionally the scanned location tag and PO line. It answers: is this the approved item (field by field against "
    "the approved submittal and PO line), is the make on the approved-makes list, is the ISI/BIS licence listed, and is it "
    "in the right place. Verdicts are PASS / FAIL / NEEDS_REVIEW with a confidence and evidence for every field "
    "(photo region, document page/row, BIS record). It never fills in a value it could not confirm from the photo; "
    "when unsure it returns NEEDS_REVIEW and puts the item in a human review queue. Treat NEEDS_REVIEW as 'ask a person'. "
    "Every result carries next_steps: who on site does what now (install, hold, move it, retake the photo, look up the "
    "licence, raise an NCR). get_ncr_draft turns a FAIL into a non-conformance report draft, and get_room_status says "
    "what is planned for a scanned location and what has been checked there. extract_site_decisions turns a site-walk "
    "recording into decisions tied to the moment they were said; a person confirms each one."
)

mcp = MCPServer(name="sightline", title="SiteParakh - install-time equipment check", instructions=INSTRUCTIONS, version="1.0.0")


def _dump(obj: Any) -> Any:
    if hasattr(obj, "model_dump"):
        return json.loads(obj.model_dump_json())
    if isinstance(obj, list):
        return [_dump(x) for x in obj]
    return obj


def _err(e: Exception):
    """Raise as an MCP tool error (isError: true) with a plain message the agent can act on."""
    raise ToolError(f"{type(e).__name__}: {e}") from e


@mcp.tool(description="Read an equipment label photo into structured fields (LabelReading). Pass image_path (a file the "
                      "server can read) or image_b64. Values not confirmed by an independent OCR read are returned as null.")
def read_label(image_path: Optional[str] = None, image_b64: Optional[str] = None) -> dict:
    try:
        return _dump(service.read_label(image_path=_safe_path(image_path), image_b64=image_b64))
    except PrivacyRejected as e:
        raise ToolError(f"PrivacyRejected: {e.note}. Retake the photo without people in frame.") from e
    except Exception as e:  # noqa: BLE001
        _err(e)


@mcp.tool(description="Find the PO line and approved submittal a label reading belongs to. Returns MATCHED / AMBIGUOUS / "
                      "UNMATCHED with scored candidates; never auto-picks between look-alikes.")
def find_record(reading_id: str, project_id: str, location_id: Optional[str] = None) -> dict:
    try:
        return _dump(service.find_record(reading_id, project_id, location_id))
    except Exception as e:  # noqa: BLE001
        _err(e)


@mcp.tool(description="Full install-time check (VerificationResult): photo (image_path or image_b64) or an earlier reading_id, "
                      "project_id, optional location_id (scanned room/DB tag) and po_id+line (scanned PO tag). Idempotent: the "
                      "same photo + inputs returns the stored result without re-billing.")
def verify_item(project_id: str, image_path: Optional[str] = None, image_b64: Optional[str] = None,
                reading_id: Optional[str] = None, location_id: Optional[str] = None, po_id: Optional[str] = None,
                line: Optional[int] = None) -> dict:
    try:
        return _dump(service.verify_item(project_id, image_path=_safe_path(image_path), image_b64=image_b64, reading_id=reading_id,
                                         po_id=po_id, line=line, location_id=location_id))
    except PrivacyRejected as e:
        raise ToolError(f"PrivacyRejected: {e.note}. Retake the photo without people in frame.") from e
    except Exception as e:  # noqa: BLE001
        _err(e)


@mcp.tool(description="Check a BIS licence number (CM/L-xxxxxxx): format, and status in the BIS snapshot with retrieval date. "
                      "NOT_FOUND means 'look it up', never 'fake'.")
def check_cml_licence(cml_number: str, category: str = "mcb") -> dict:
    return _dump(service.check_cml(cml_number, category))


@mcp.tool(description="Items waiting for a person (FAIL and NEEDS_REVIEW results without a human decision).")
def get_review_queue(project_id: str) -> list:
    return [{"result_id": r.result_id, "verdict": r.overall.verdict, "confidence": r.overall.confidence,
             "reasons": r.overall.reasons, "po": f"{r.match.po_id}/{r.match.line}", "image_id": r.image_id,
             "created_at": r.created_at} for r in service.review_queue(project_id)]


@mcp.tool(description="Record a human review decision (CONFIRM_PASS, CONFIRM_FAIL or RESHOOT). Only call this with a "
                      "decision a person actually made; the agent must not decide on its own.")
def record_review_decision(result_id: str, decision: str, reviewer: str, note: str = "") -> dict:
    try:
        return _dump(service.review(result_id, decision, reviewer, note))
    except Exception as e:  # noqa: BLE001
        _err(e)


@mcp.tool(description="Handover asset register rows (PASS or human-confirmed items): tag, PO line, submittal, make, model, "
                      "serial, location, photo.")
def get_asset_register(project_id: str) -> list:
    return service.asset_register(project_id)


@mcp.tool(description="Every logged step (reads, OCR, model calls with cost and latency, lookups, verdicts, human decisions) "
                      "for a result_id, reading_id or image_id.")
def get_action_log(ref: str) -> list:
    return _dump(service.action_log(ref))


@mcp.tool(description="Gate delivery check: given the results of photographing what arrived, count verified items per PO line "
                      "vs ordered quantity (COMPLETE / SHORT / OVER / NEEDS_REVIEW).")
def check_delivery(project_id: str, po_id: str, result_ids: list[str]) -> dict:
    try:
        return _dump(service.check_delivery(project_id, po_id, result_ids))
    except Exception as e:  # noqa: BLE001
        _err(e)


@mcp.tool(description="Non-conformance report draft for a FAIL result: each deviation (approved vs found) with the photo or "
                      "document it came from, and the disposition options. Status stays DRAFT_AWAITING_CONFIRMATION until a "
                      "person confirms the FAIL; never present an unconfirmed draft as issued.")
def get_ncr_draft(result_id: str) -> dict:
    try:
        return _dump(service.draft_ncr(result_id))
    except Exception as e:  # noqa: BLE001
        _err(e)


@mcp.tool(description="What is planned for one location (a scanned location tag such as L4-PLANT) and what has been checked "
                      "there: each planned PO line VERIFIED / NEEDS_ATTENTION / FOUND_ELSEWHERE / NOT_SEEN_YET, plus items "
                      "found there that belong somewhere else. Every line cites its PO row and the location's drawing.")
def get_room_status(project_id: str, location_id: str) -> dict:
    try:
        return _dump(service.room_status(project_id, location_id))
    except Exception as e:  # noqa: BLE001
        _err(e)


@mcp.tool(description="Decisions said out loud on a site walk (a shipped recording_id such as walk_01, or a WebVTT transcript with "
                      "<v Speaker> tags). Each decision quotes the transcript verbatim with its start/end time, is linked to "
                      "order lines by code (MATCHED / AMBIGUOUS / UNMATCHED, never guessed) and to their latest check, and "
                      "notes conflicts with the checks. All start PENDING_CONFIRMATION.")
def extract_site_decisions(project_id: str, recording_id: Optional[str] = None, transcript_vtt: Optional[str] = None) -> dict:
    try:
        return _dump(service.extract_decisions(project_id, recording_id, transcript_vtt))
    except Exception as e:  # noqa: BLE001
        _err(e)


@mcp.tool(description="The project's decision log: every recorded site decision, re-linked to the checks as they stand now.")
def get_decision_log(project_id: str, recording_id: Optional[str] = None) -> dict:
    try:
        return _dump(service.decision_log(project_id, recording_id))
    except Exception as e:  # noqa: BLE001
        _err(e)


@mcp.tool(description="Confirm (confirm=true) or reject a recorded site decision. Only call this with what a person actually "
                      "decided; the agent must not confirm decisions on its own.")
def confirm_site_decision(decision_id: str, confirm: bool, reviewer: str, note: str = "") -> dict:
    try:
        return _dump(service.confirm_decision(decision_id, confirm, reviewer, note))
    except Exception as e:  # noqa: BLE001
        _err(e)


@mcp.tool(description="Project records summary: locations (with their scan tags), PO lines (with planned install location) "
                      "and approved-makes sources.")
def get_project(project_id: str) -> dict:
    try:
        p = records.load(project_id)
    except Exception as e:  # noqa: BLE001
        _err(e)
    return {"project_id": p.project_id, "name": p.name, "disclosure": p.disclosure,
            "locations": [l.model_dump() for l in p.locations],
            "po_lines": [{"po_id": l.po_id, "line": l.line, "item": l.item, "category": l.category, "qty": l.qty,
                          "install_location": l.install_location, "submittal_id": l.submittal_id} for l in p.po_lines],
            "approved_makes": [m.model_dump() for m in p.approved_makes]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--http", type=int, help="serve streamable HTTP on this port instead of stdio")
    a = ap.parse_args()
    if a.http:
        import uvicorn

        uvicorn.run(mcp.streamable_http_app(stateless_http=True, json_response=True, transport_security=transport_security()),
                    host="127.0.0.1", port=a.http)
    else:
        global ALLOW_ANY_PATH
        ALLOW_ANY_PATH = True
        mcp.run("stdio")


if __name__ == "__main__":
    main()
