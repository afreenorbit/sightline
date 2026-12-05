"""SiteParakh contracts (frozen). Every API response and MCP tool output is one of these.

JSON Schema for each model is exported to schemas/*.schema.json by `python -m sightline.schemas`.
"""
from __future__ import annotations

import json
import pathlib
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

# Canonical field names a label reading may contain.
CANONICAL_FIELDS: tuple[str, ...] = (
    "make", "model", "serial_no", "rated_power_kva", "rated_power_kw", "rated_current_a",
    "rated_voltage_v", "phases", "frequency_hz", "power_factor", "breaking_capacity_ka",
    "trip_curve", "residual_current_ma", "poles", "cable_size_sqmm", "cores",
    "conductor_material", "vector_group", "cooling", "impedance_pct", "ip_rating",
    "year_of_mfg", "is_standard", "cml_number", "isi_mark_present", "bee_star_rating",
    "speed_rpm", "cooling_capacity_tr", "refrigerant", "battery_vdc", "backup_minutes",
)

EquipmentType = Literal[
    "dg_set", "mcb", "rccb", "mccb", "ups", "transformer", "motor_pump", "ac_unit",
    "chiller", "cable", "panel", "other",
]
VisionConfidence = Literal["high", "medium", "low"]
FieldStatus = Literal["MATCH", "MISMATCH", "UNSURE", "NOT_IN_SUBMITTAL", "NOT_ON_LABEL"]
MatchStatus = Literal["MATCHED", "AMBIGUOUS", "UNMATCHED"]
MakeStatus = Literal["APPROVED_MAKE", "UNAPPROVED_MAKE", "UNSURE", "NO_LIST"]
LookupStatus = Literal[
    "LISTED_ACTIVE", "LISTED_INACTIVE", "NOT_FOUND", "LOOKUP_UNAVAILABLE", "NOT_APPLICABLE",
]
LocationStatus = Literal["RIGHT_PLACE", "WRONG_PLACE", "NOT_CHECKED", "UNSURE"]
Verdict = Literal["PASS", "FAIL", "NEEDS_REVIEW"]
NextAction = Literal[
    "INSTALL", "HOLD", "MOVE_TO_PLANNED_LOCATION", "RAISE_NCR", "RETAKE_PHOTO", "CHECK_LICENCE_BY_HAND",
    "CONFIRM_PO_LINE", "ENGINEER_CHECK",
]
RoomItemStatus = Literal["VERIFIED", "NEEDS_ATTENTION", "FOUND_ELSEWHERE", "NOT_SEEN_YET"]


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BBox(_M):
    """Normalised 0-1 box, origin top-left."""
    x: float
    y: float
    w: float
    h: float


class OcrToken(_M):
    text: str
    bbox: BBox
    conf: float = Field(ge=0, le=1)


class ExtractedField(_M):
    name: str
    value: Optional[str] = None
    unit: Optional[str] = None
    raw_text: Optional[str] = None
    bbox: Optional[BBox] = None
    ocr_confidence: float = Field(0.0, ge=0, le=1)
    vision_confidence: VisionConfidence = "low"
    agreement: bool = False
    confusion_dependent: bool = False
    guarded: bool = False  # value was nulled by the no-invention guard
    source: Literal["photo"] = "photo"


class ImageQuality(_M):
    blur: float = Field(ge=0, le=1, description="0 sharp .. 1 very blurred")
    glare: float = Field(ge=0, le=1, description="fraction of saturated pixels, scaled")
    score: float = Field(ge=0, le=1)
    width: int = 0
    height: int = 0


class PrivacyReport(_M):
    faces_found: int = 0
    faces_blurred: int = 0
    rejected: bool = False
    detector: str = "none"
    note: Optional[str] = None


class ModelCall(_M):
    model: str
    purpose: str
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0
    cached: bool = False


class LabelReading(_M):
    reading_id: str
    image_id: str
    image_sha256: str
    equipment_type: EquipmentType = "other"
    fields: list[ExtractedField] = []
    unclear_fields: list[str] = []
    unreadable_regions: list[BBox] = []
    image_quality: ImageQuality
    privacy: PrivacyReport = PrivacyReport()
    ocr_tokens: list[OcrToken] = []
    injection_text_detected: bool = False
    models_used: list[str] = []
    calls: list[ModelCall] = []
    cost_usd: float = 0.0
    latency_ms: int = 0

    def field(self, name: str) -> Optional[ExtractedField]:
        for f in self.fields:
            if f.name == name:
                return f
        return None


# ---------- project records ----------
class SourceRef(_M):
    doc: str
    page: Optional[int] = None
    row: Optional[int] = None
    url: Optional[str] = None
    note: Optional[str] = None


class ApprovedMakes(_M):
    category: str
    item: str
    makes: list[str]
    source: SourceRef


class PoLine(_M):
    po_id: str
    line: int
    item: str
    category: EquipmentType
    qty: int = 1
    make: Optional[str] = None
    model: Optional[str] = None
    submittal_id: Optional[str] = None
    install_location: Optional[str] = None  # e.g. "B1/L4/PLANT-RM-4"
    asset_tag: Optional[str] = None
    expected_delivery: Optional[str] = None
    delivered_serials: list[str] = []          # from the delivery note / factory test certificate
    delivery_source: Optional[SourceRef] = None
    source: SourceRef


class Submittal(_M):
    submittal_id: str
    status: Literal["approved", "approved_as_noted", "pending", "rejected"]
    category: EquipmentType
    fields: dict[str, str]
    field_sources: dict[str, SourceRef] = {}
    doc: SourceRef


class Location(_M):
    location_id: str
    name: str
    level: Optional[str] = None
    drawing: Optional[SourceRef] = None


class Project(_M):
    project_id: str
    name: str
    description: str = ""
    disclosure: str = ""
    approved_makes: list[ApprovedMakes] = []
    po_lines: list[PoLine] = []
    submittals: list[Submittal] = []
    locations: list[Location] = []


# ---------- verification ----------
class Evidence(_M):
    type: Literal["photo", "document", "bis_record", "rule", "location_tag", "recording"]
    image_id: Optional[str] = None
    bbox: Optional[BBox] = None
    raw_text: Optional[str] = None
    doc: Optional[str] = None
    page: Optional[int] = None
    row: Optional[int] = None
    url: Optional[str] = None
    retrieved_at: Optional[str] = None
    start_s: Optional[float] = None     # recordings: the moment it was said
    end_s: Optional[float] = None
    note: Optional[str] = None


class FieldVerdict(_M):
    field: str
    observed: Optional[str] = None
    expected: Optional[str] = None
    status: FieldStatus
    critical: bool = False
    confidence: float = Field(ge=0, le=1)
    rule: str
    explanation: str = ""
    evidence: list[Evidence] = []


class MatchCandidate(_M):
    po_id: str
    line: int
    submittal_id: Optional[str] = None
    score: float
    model: Optional[str] = None
    make: Optional[str] = None


class MatchResult(_M):
    status: MatchStatus
    po_id: Optional[str] = None
    line: Optional[int] = None
    submittal_id: Optional[str] = None
    match_score: float = 0.0
    candidates: list[MatchCandidate] = []
    explanation: str = ""
    evidence: list[Evidence] = []


class MakeCheck(_M):
    status: MakeStatus
    observed_make: Optional[str] = None
    canonical_make: Optional[str] = None
    approved_makes: list[str] = []
    explanation: str = ""
    evidence: list[Evidence] = []


class Certification(_M):
    cml_number: Optional[str] = None
    format_valid: Optional[bool] = None
    isi_required: bool = False
    lookup_status: LookupStatus = "NOT_APPLICABLE"
    lookup_mode: str = "off"
    statement: str = ""
    source: Optional[Evidence] = None


class LocationCheck(_M):
    status: LocationStatus
    scanned_location: Optional[str] = None
    planned_location: Optional[str] = None
    explanation: str = ""
    evidence: list[Evidence] = []


class NextStep(_M):
    """One thing a role on site can do right away. Derived from the verdict by plain rules; never changes it."""
    action: NextAction
    owner: str                      # a role ("site engineer", "QA/QC engineer", "procurement"), never a named person
    instruction: str
    blocks_install: bool = False
    because: str = ""
    evidence: list[Evidence] = []


class Overall(_M):
    verdict: Verdict
    confidence: float = Field(ge=0, le=1)
    needs_human_review: bool
    reasons: list[str] = []
    next_action: str = ""


class AssetRegisterRow(_M):
    tag: Optional[str] = None
    project_id: str
    po_id: Optional[str] = None
    po_line: Optional[int] = None
    submittal_id: Optional[str] = None
    equipment_type: str
    make: Optional[str] = None
    model: Optional[str] = None
    serial_no: Optional[str] = None
    location: Optional[str] = None
    verdict: Verdict
    photo: str
    verified_at: str


class VerificationResult(_M):
    result_id: str
    reading_id: str
    project_id: str
    image_id: str
    created_at: str
    equipment_type: str = "other"
    match: MatchResult
    observed_fields: list[ExtractedField] = []
    field_verdicts: list[FieldVerdict] = []
    make_check: MakeCheck
    certification: Certification
    location_check: LocationCheck
    overall: Overall
    next_steps: list[NextStep] = []
    asset_register_row: Optional[AssetRegisterRow] = None
    review: Optional["ReviewDecision"] = None
    models_used: list[str] = []
    cost_usd: float = 0.0
    latency_ms: int = 0
    thresholds: dict[str, float] = {}


class ReviewDecision(_M):
    result_id: str
    decision: Literal["CONFIRM_PASS", "CONFIRM_FAIL", "RESHOOT"]
    reviewer: str
    note: str = ""
    decided_at: str


class ActionLogEntry(_M):
    ts: str
    actor: Literal["agent", "human"]
    action: Literal[
        "read_label", "find_record", "verify", "bis_lookup", "review_decision",
        "ocr", "vision", "privacy", "check_delivery", "location_check", "draft_ncr", "room_status",
        "extract_decisions", "decision_confirmation",
    ]
    input_ref: str
    output_ref: str = ""
    model: str = ""
    cost_usd: float = 0.0
    latency_ms: int = 0
    detail: dict[str, Any] = {}


class DeliveryLine(_M):
    po_id: str
    line: int
    item: str
    ordered_qty: int
    received_ok: int
    received_flagged: int
    status: Literal["COMPLETE", "SHORT", "OVER", "NEEDS_REVIEW"]
    result_ids: list[str] = []


class DeliveryCheck(_M):
    check_id: str
    project_id: str
    po_id: str
    lines: list[DeliveryLine]
    unmatched_result_ids: list[str] = []
    summary: str
    needs_human_review: bool


class NcrItem(_M):
    check: str                      # a field name, "make", "BIS licence" or "location"
    approved: Optional[str] = None
    found: Optional[str] = None
    confidence: float = Field(ge=0, le=1)
    evidence: list[Evidence] = []


class NcrDraft(_M):
    """A non-conformance report drafted from a FAIL. It is issued only after a person confirms the FAIL."""
    ncr_ref: str
    status: Literal["DRAFT_AWAITING_CONFIRMATION", "READY_TO_ISSUE"]
    project_id: str
    result_id: str
    drafted_at: str
    item: str
    equipment_type: str
    po_id: Optional[str] = None
    po_line: Optional[int] = None
    submittal_id: Optional[str] = None
    asset_tag: Optional[str] = None
    found_at: Optional[str] = None
    planned_at: Optional[str] = None
    summary: str
    non_conformances: list[NcrItem]
    disposition_options: list[str]
    photo: str
    confirmed_by: Optional[str] = None
    disclosure: str = ""


class RoomItem(_M):
    po_id: str
    line: int
    item: str
    asset_tag: Optional[str] = None
    qty: int
    verified: int
    status: RoomItemStatus
    note: str = ""
    result_ids: list[str] = []
    source: Evidence


class RoomMisplaced(_M):
    result_id: str
    item: str
    po_id: Optional[str] = None
    po_line: Optional[int] = None
    planned_location: Optional[str] = None


class RoomStatus(_M):
    """What is planned for one location (from its scanned tag), and what has been checked there."""
    project_id: str
    location_id: str
    location_name: str
    drawing: Optional[Evidence] = None
    planned: list[RoomItem]
    belongs_elsewhere: list[RoomMisplaced] = []
    unidentified_result_ids: list[str] = []
    summary: str
    needs_human_review: bool


DecisionType = Literal["MOVE", "ACCEPT_BY_CONCESSION", "REJECT_AND_RETURN", "REPLACE", "HOLD", "RELEASE_HOLD", "RESHOOT", "OTHER"]


class TranscriptSegment(_M):
    seg_id: str
    start_s: float
    end_s: float
    speaker: str                    # a role label ("S1 site engineer"), never a person's name
    text: str


class Transcript(_M):
    recording_id: str
    project_id: str
    title: str = ""
    source: str = ""                # how the text was made, e.g. "text-to-speech script (synthetic voice)"
    audio: Optional[str] = None
    segments: list[TranscriptSegment]


class DecisionLink(_M):
    po_id: str
    line: int
    item: str
    asset_tag: Optional[str] = None
    planned_location: Optional[str] = None
    result_id: Optional[str] = None
    result_verdict: Optional[str] = None
    ncr_ref: Optional[str] = None


class SiteDecision(_M):
    """A decision said out loud on site, tied to the moment it was said and, where code can resolve it, to the item."""
    decision_id: str
    project_id: str
    recording_id: str
    start_s: float
    end_s: float
    speaker: str
    quote: str                      # verbatim from the transcript; the guard drops any decision whose quote is not there
    seg_ids: list[str]
    decision_type: DecisionType
    summary: str
    actor_role: Optional[str] = None
    due_said: Optional[str] = None  # as said ("Thursday"); never turned into a date the speaker did not give
    reference_said: str
    to_location: Optional[str] = None
    resolution: MatchStatus
    links: list[DecisionLink] = []
    candidates: list[DecisionLink] = []
    resolution_note: str = ""
    notes: list[str] = []           # conflicts with the checks, e.g. a concession for an item that failed on a rating
    confidence: float = Field(ge=0, le=1)
    status: Literal["PENDING_CONFIRMATION", "CONFIRMED", "REJECTED"] = "PENDING_CONFIRMATION"
    confirmed_by: Optional[str] = None
    confirmed_at: Optional[str] = None
    evidence: list[Evidence] = []


class DecisionLog(_M):
    project_id: str
    recording_id: Optional[str] = None
    decisions: list[SiteDecision]
    dropped: list[dict[str, Any]] = []     # candidates the guard removed (quote not in the transcript), kept for audit
    models_used: list[str] = []
    cost_usd: float = 0.0
    latency_ms: int = 0
    summary: str
    needs_human_review: bool


VerificationResult.model_rebuild()

EXPORTED = {
    "BBox": BBox, "ExtractedField": ExtractedField, "LabelReading": LabelReading,
    "Project": Project, "FieldVerdict": FieldVerdict, "VerificationResult": VerificationResult,
    "ActionLogEntry": ActionLogEntry, "ReviewDecision": ReviewDecision,
    "DeliveryCheck": DeliveryCheck, "NcrDraft": NcrDraft, "RoomStatus": RoomStatus,
    "Transcript": Transcript, "SiteDecision": SiteDecision, "DecisionLog": DecisionLog,
}


def export(dest: pathlib.Path) -> list[pathlib.Path]:
    dest.mkdir(parents=True, exist_ok=True)
    out = []
    for name, model in EXPORTED.items():
        p = dest / f"{name}.schema.json"
        p.write_text(json.dumps(model.model_json_schema(), indent=2), encoding="utf-8")
        out.append(p)
    return out


if __name__ == "__main__":
    root = pathlib.Path(__file__).resolve().parents[1]
    for p in export(root / "schemas"):
        print(p.relative_to(root))
