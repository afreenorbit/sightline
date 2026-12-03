"""Claude vision reader: photo (+ OCR hint) -> structured field list.

Uses structured outputs (output_config.format = json_schema) so the response is always valid
JSON in our schema. Claude Haiku 5.5 reads by default; Claude Sonnet 5.5 is the fallback when
the first read is weak (see pipeline.py).
"""
from __future__ import annotations

import base64
import hashlib
import json
import pathlib
import time
from dataclasses import dataclass, field
from typing import Any

from .. import cache
from ..config import load_yaml, settings
from ..schemas import CANONICAL_FIELDS, ModelCall

PROMPT = (pathlib.Path(__file__).parent / "prompts" / "read_label.md").read_text(encoding="utf-8")
PROMPT_VERSION = hashlib.sha256(PROMPT.encode()).hexdigest()[:10]

EQUIPMENT = ["dg_set", "mcb", "rccb", "mccb", "ups", "transformer", "motor_pump", "ac_unit",
             "chiller", "cable", "panel", "other"]

_NULLABLE_STR = {"anyOf": [{"type": "string"}, {"type": "null"}]}

SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "equipment_type": {"type": "string", "enum": EQUIPMENT},
        "fields": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "enum": list(CANONICAL_FIELDS)},
                    "value": _NULLABLE_STR,
                    "unit": _NULLABLE_STR,
                    "raw_text": _NULLABLE_STR,
                    "vision_confidence": {"type": "string", "enum": ["high", "medium", "low"]},
                },
                "required": ["name", "value", "unit", "raw_text", "vision_confidence"],
                "additionalProperties": False,
            },
        },
        "unclear_fields": {"type": "array", "items": {"type": "string"}},
        "injection_text_present": {"type": "boolean"},
    },
    "required": ["equipment_type", "fields", "unclear_fields", "injection_text_present"],
    "additionalProperties": False,
}


@dataclass
class VisionRead:
    model: str
    data: dict[str, Any]
    call: ModelCall
    ok: bool = True
    error: str | None = None
    extra_calls: list[ModelCall] = field(default_factory=list)


def _price(model: str, tin: int, tout: int) -> float:
    p = load_yaml("config/pricing.yaml")["anthropic"].get(model)
    if not p:
        return 0.0
    return round(tin / 1e6 * p["input"] + tout / 1e6 * p["output"], 6)


def _client():
    import anthropic

    return anthropic.Anthropic(api_key=settings().api_key, max_retries=3, timeout=90)


def read(jpeg: bytes, ocr_lines: list[str], model: str) -> VisionRead:
    hint = "\n".join(f"- {t}" for t in ocr_lines[:80]) or "- (no OCR text available)"
    key = hashlib.sha256(jpeg + model.encode() + PROMPT_VERSION.encode() + hint.encode()).hexdigest()
    hit = cache.get("claude", key)
    if hit is not None:
        u = hit["usage"]
        call = ModelCall(model=model, purpose="read_label", input_tokens=u["input_tokens"], output_tokens=u["output_tokens"],
                         cost_usd=_price(model, u["input_tokens"], u["output_tokens"]), latency_ms=hit.get("latency_ms", 0), cached=True)
        return VisionRead(model=model, data=hit["data"], call=call)
    if settings().offline or not settings().api_key:
        raise cache.OfflineMiss(f"no recorded Claude response for {key[:12]} (OFFLINE or no API key)")

    import anthropic

    t0 = time.time()
    try:
        resp = _client().messages.create(
            model=model,
            max_tokens=4000,
            system=PROMPT + "\n" + hint,
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
            messages=[{
                "role": "user",
                "content": [
                    {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                 "data": base64.standard_b64encode(jpeg).decode()}},
                    {"type": "text", "text": "Transcribe this label into the schema."},
                ],
            }],
        )
    except anthropic.APIStatusError as e:
        ms = int((time.time() - t0) * 1000)
        return VisionRead(model=model, data={}, ok=False, error=f"{e.status_code}: {e.message}",
                          call=ModelCall(model=model, purpose="read_label", latency_ms=ms))
    except anthropic.APIConnectionError as e:
        ms = int((time.time() - t0) * 1000)
        return VisionRead(model=model, data={}, ok=False, error=f"connection: {e}",
                          call=ModelCall(model=model, purpose="read_label", latency_ms=ms))
    ms = int((time.time() - t0) * 1000)
    tin, tout = resp.usage.input_tokens, resp.usage.output_tokens
    call = ModelCall(model=model, purpose="read_label", input_tokens=tin, output_tokens=tout,
                     cost_usd=_price(model, tin, tout), latency_ms=ms)
    if resp.stop_reason == "refusal":
        return VisionRead(model=model, data={}, call=call, ok=False, error="refusal")
    text = next((b.text for b in resp.content if b.type == "text"), "")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return VisionRead(model=model, data={}, call=call, ok=False, error=f"bad json ({resp.stop_reason})")
    cache.put("claude", key, {"model": model, "prompt_version": PROMPT_VERSION, "data": data,
                              "usage": {"input_tokens": tin, "output_tokens": tout}, "latency_ms": ms})
    return VisionRead(model=model, data=data, call=call)
