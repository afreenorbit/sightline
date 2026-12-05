"""REST API (FastAPI) + the MCP endpoint at /mcp + the mobile web UI at /.

Local:  uvicorn sightline.api:app --port 8000
AWS:    Lambda (container image) behind CloudFront; handler = sightline.api.handler
"""
from __future__ import annotations

import asyncio
import json
import os
import pathlib
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import records, service
from .config import ROOT, settings
from .mcp_server import mcp, transport_security
from .perception.pipeline import PrivacyRejected
from .cache import OfflineMiss
from .decisions import transcript as transcripts
from .schemas import (DecisionLog, DeliveryCheck, LabelReading, NcrDraft, RoomStatus, SiteDecision, Transcript,
                      VerificationResult)

WEB = pathlib.Path(__file__).parent / "web"
SAMPLES_DIR = ROOT / "data" / "images"
ORIGIN_SECRET = os.getenv("ORIGIN_VERIFY_SECRET")  # set on Lambda: only CloudFront (which adds the header) may call

class McpEndpoint:
    """Mounts the MCP streamable-HTTP app (stateless, JSON responses).

    The SDK's session manager can be started only once and needs a task group on the running event loop.
    Lambda (via Mangum) and test clients may use more than one loop, so one manager is started per loop.
    """

    def __init__(self):
        self._by_loop: dict = {}

    async def _app(self):
        loop = asyncio.get_running_loop()
        fut = self._by_loop.get(loop)
        if fut is None:
            fut = self._by_loop[loop] = loop.create_future()
            sub = mcp.streamable_http_app(stateless_http=True, json_response=True, streamable_http_path="/",
                                          transport_security=transport_security())
            mgr = mcp.session_manager

            async def keep():
                async with mgr.run():
                    fut.set_result(sub)
                    await asyncio.Event().wait()

            self._task = loop.create_task(keep())
        return await asyncio.shield(fut)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return
        await (await self._app())(scope, receive, send)


app = FastAPI(title="SiteParakh API", version="1.0.0",
              description="Install-time equipment check: photo of a label -> is it the approved item, approved make, "
                          "listed ISI licence, right place? Every answer cites its evidence.")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def origin_guard(request: Request, call_next):
    if ORIGIN_SECRET and request.headers.get("x-origin-verify") != ORIGIN_SECRET:
        return JSONResponse({"error": "forbidden"}, status_code=403)
    if request.scope["path"] == "/mcp":  # accept the URL without a trailing slash (no redirect for POSTs)
        request.scope["path"] = "/mcp/"
    return await call_next(request)


app.mount("/mcp", McpEndpoint())


@app.exception_handler(service.NotFound)
async def _nf(_r, e):
    return JSONResponse({"error": "not_found", "message": str(e)}, status_code=404)


@app.exception_handler(records.ProjectError)
async def _pe(_r, e):
    return JSONResponse({"error": "project", "message": str(e)}, status_code=404)


@app.exception_handler(PrivacyRejected)
async def _pr(_r, e):
    return JSONResponse({"error": "privacy_rejected", "message": e.note}, status_code=422)


@app.exception_handler(OfflineMiss)
async def _om(_r, e):
    return JSONResponse({"error": "offline_no_recording", "message": str(e)}, status_code=503)


@app.exception_handler(ValueError)
async def _ve(_r, e):
    return JSONResponse({"error": "bad_request", "message": str(e)}, status_code=400)


@app.get("/healthz")
def healthz():
    s = settings()
    return {"ok": True, "store": s.store, "offline": s.offline, "model_read": s.model_read, "model_fallback": s.model_fallback,
            "ocr": s.ocr_provider, "bis_mode": s.bis_mode, "claude_key": bool(s.api_key)}


@app.get("/v1/projects")
def projects():
    return [{"project_id": pid, "name": records.load(pid).name} for pid in records.list_ids()]


@app.get("/v1/projects/{project_id}")
def project(project_id: str):
    p = records.load(project_id)
    return json.loads(p.model_dump_json())


@app.post("/v1/read", response_model=LabelReading)
async def read(file: UploadFile = File(...)):
    return service.read_label(image=await file.read())


@app.post("/v1/verify", response_model=VerificationResult)
async def verify(project_id: str = Form(...), file: Optional[UploadFile] = File(None), reading_id: Optional[str] = Form(None),
                 po_id: Optional[str] = Form(None), line: Optional[int] = Form(None), location_id: Optional[str] = Form(None),
                 sample: Optional[str] = Form(None), force: bool = Form(False)):
    data = await file.read() if file is not None else None
    if data is None and sample:
        data = _sample_path(sample).read_bytes()
    return service.verify_item(project_id, image=data, reading_id=reading_id, po_id=po_id or None, line=line,
                               location_id=location_id or None, force=force)


@app.get("/v1/results/{result_id}", response_model=VerificationResult)
def result(result_id: str):
    return service.get_result(result_id)


@app.get("/v1/results/{result_id}/ncr", response_model=NcrDraft)
def ncr(result_id: str):
    return service.draft_ncr(result_id)


@app.get("/v1/rooms/{location_id}", response_model=RoomStatus)
def room(location_id: str, project_id: str):
    return service.room_status(project_id, location_id)


@app.get("/v1/readings/{reading_id}", response_model=LabelReading)
def reading(reading_id: str):
    return service.get_reading(reading_id)


@app.get("/v1/images/{image_id}")
def image(image_id: str):
    if not image_id.replace("_", "").replace("-", "").isalnum():
        raise HTTPException(400, "bad id")
    from .store import get_store

    data = get_store().get_image(image_id)
    if data is None:
        raise HTTPException(404, "image not found")
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@app.get("/v1/review-queue")
def review_queue(project_id: str):
    return [json.loads(r.model_dump_json()) for r in service.review_queue(project_id)]


class ReviewIn(BaseModel):
    decision: str
    reviewer: str
    note: str = ""


@app.post("/v1/review/{result_id}", response_model=VerificationResult)
def review(result_id: str, body: ReviewIn):
    if body.decision not in {"CONFIRM_PASS", "CONFIRM_FAIL", "RESHOOT"}:
        raise HTTPException(400, "decision must be CONFIRM_PASS, CONFIRM_FAIL or RESHOOT")
    return service.review(result_id, body.decision, body.reviewer.strip()[:60] or "anonymous", body.note[:500])


@app.get("/v1/results")
def results(project_id: str, limit: int = 50):
    from .store import get_store

    out = []
    for r in get_store().list_results(project_id)[:limit]:
        out.append({"result_id": r.result_id, "image_id": r.image_id, "created_at": r.created_at, "verdict": r.overall.verdict,
                    "confidence": r.overall.confidence, "po": f"{r.match.po_id}/{r.match.line}" if r.match.po_id else None,
                    "equipment_type": r.equipment_type, "review": r.review.decision if r.review else None})
    return out


@app.get("/v1/asset-register")
def asset_register(project_id: str):
    return service.asset_register(project_id)


@app.get("/v1/asset-register.csv")
def asset_register_csv(project_id: str):
    return PlainTextResponse(service.asset_register_csv(project_id), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="asset_register_{project_id}.csv"'})


@app.get("/v1/action-log")
def action_log(ref: str):
    return [json.loads(e.model_dump_json()) for e in service.action_log(ref)]


class DeliveryIn(BaseModel):
    project_id: str
    po_id: str
    result_ids: list[str]


@app.post("/v1/check-delivery", response_model=DeliveryCheck)
def check_delivery(body: DeliveryIn):
    return service.check_delivery(body.project_id, body.po_id, body.result_ids)


@app.get("/v1/cml/{cml}")
def cml(cml: str, category: str = "mcb"):
    return json.loads(service.check_cml(cml, category).model_dump_json())


# ---------------------------------------------------------------- demo samples (synthetic images shipped with the repo)
def _samples() -> list[dict]:
    out = []
    for p in sorted((ROOT / "data" / "truth").glob("L*.json")):
        t = json.loads(p.read_text(encoding="utf-8"))
        for im in t["images"]:
            if im["variant"] in {"clean", "hard"}:
                out.append({"sample": im["file"], "label_id": t["label_id"], "variant": im["variant"], "item": t["item"],
                            "equipment_type": t["equipment_type"], "input": t["input"], "expected": t["expected_verdict"],
                            "mismatch_type": t["mismatch_type"]})
    for p in sorted((ROOT / "data" / "truth" / "adversarial").glob("*.json")):
        t = json.loads(p.read_text(encoding="utf-8"))
        out.append({"sample": t["image"], "label_id": t["id"], "variant": "adversarial", "item": t["what"], "equipment_type": "",
                    "input": t["input"], "expected": "/".join(t["acceptable_verdicts"]), "mismatch_type": "adversarial"})
    return out


def _sample_path(name: str) -> pathlib.Path:
    p = (SAMPLES_DIR / name).resolve()
    if SAMPLES_DIR.resolve() not in p.parents or p.suffix.lower() != ".jpg" or not p.exists():
        raise HTTPException(404, "unknown sample")
    return p


@app.get("/v1/projects/{project_id}/docs/{path:path}")
def project_doc(project_id: str, path: str):
    """The project documents that evidence cites (PO CSVs, submittals, delivery notes, location register)."""
    base = (ROOT / "data" / "projects" / project_id).resolve()
    p = (base / path).resolve()
    if base not in p.parents or p.suffix.lower() not in {".md", ".csv"} or not p.exists():
        raise HTTPException(404, "unknown document")
    return PlainTextResponse(p.read_text(encoding="utf-8"), media_type="text/plain; charset=utf-8")


class DecisionsIn(BaseModel):
    project_id: str
    recording_id: Optional[str] = None
    transcript_vtt: Optional[str] = None


@app.post("/v1/decisions/extract", response_model=DecisionLog)
def extract_decisions(body: DecisionsIn):
    if body.transcript_vtt and len(body.transcript_vtt) > 200_000:
        raise HTTPException(413, "transcript too long (200 kB max)")
    return service.extract_decisions(body.project_id, body.recording_id, body.transcript_vtt)


@app.get("/v1/decisions", response_model=DecisionLog)
def decisions(project_id: str, recording_id: Optional[str] = None):
    return service.decision_log(project_id, recording_id)


class ConfirmIn(BaseModel):
    confirm: bool
    reviewer: str
    note: str = ""


@app.post("/v1/decisions/{decision_id}/confirm", response_model=SiteDecision)
def confirm_decision(decision_id: str, body: ConfirmIn):
    return service.confirm_decision(decision_id, body.confirm, body.reviewer.strip()[:60] or "anonymous", body.note[:500])


@app.get("/v1/recordings")
def recordings():
    return [{"recording_id": r, "title": transcripts.load_recording(r).title} for r in transcripts.list_recordings()]


@app.get("/v1/recordings/{recording_id}", response_model=Transcript)
def recording(recording_id: str):
    try:
        return transcripts.load_recording(recording_id)
    except FileNotFoundError:
        raise HTTPException(404, "unknown recording") from None


@app.get("/v1/recordings/{recording_id}/audio")
def recording_audio(recording_id: str):
    try:
        t = transcripts.load_recording(recording_id)
    except FileNotFoundError:
        raise HTTPException(404, "unknown recording") from None
    p = (ROOT / (t.audio or "")).resolve()
    if transcripts.RECORDINGS not in p.parents or p.suffix.lower() != ".wav" or not p.exists():
        raise HTTPException(404, "no audio for this recording")
    return FileResponse(p, media_type="audio/wav")


@app.get("/v1/samples")
def samples():
    return _samples()


@app.get("/v1/samples/{name:path}")
def sample(name: str):
    return FileResponse(_sample_path(name), media_type="image/jpeg")


class _WebFiles(StaticFiles):
    """The UI's HTML, CSS and JS revalidate on every visit (ETag), so a deploy never leaves a stale page or a page
    paired with an older stylesheet. Images and video keep normal caching."""

    async def get_response(self, path, scope):
        resp = await super().get_response(path, scope)
        if path in ("", ".", "/") or path.endswith((".html", ".css", ".js")):
            resp.headers["Cache-Control"] = "no-cache"
        return resp


if WEB.exists():
    app.mount("/", _WebFiles(directory=WEB, html=True), name="web")


try:  # AWS Lambda entry point
    from mangum import Mangum

    handler = Mangum(app, lifespan="off")
except Exception:  # pragma: no cover
    handler = None
