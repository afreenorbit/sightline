"""Claude reads a transcript into candidate decisions (structured output). It never resolves items or decides anything;
see resolve.py. Responses are recorded in cache/claude so OFFLINE=1 replays them with no key and no cost."""
from __future__ import annotations

import hashlib
import json
import pathlib
import time
from dataclasses import dataclass
from typing import Any

from .. import cache
from ..config import settings
from ..perception.vision import _client, _price
from ..schemas import ModelCall, Transcript

PROMPT = (pathlib.Path(__file__).parent / "prompts" / "extract_decisions.md").read_text(encoding="utf-8")
PROMPT_VERSION = hashlib.sha256(PROMPT.encode()).hexdigest()[:10]
TYPES = ["MOVE", "ACCEPT_BY_CONCESSION", "REJECT_AND_RETURN", "REPLACE", "HOLD", "RELEASE_HOLD", "RESHOOT", "OTHER"]
_STR = {"anyOf": [{"type": "string"}, {"type": "null"}]}

SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "decisions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "decision_type": {"type": "string", "enum": TYPES},
                    "quote": {"type": "string"},
                    "seg_ids": {"type": "array", "items": {"type": "string"}},
                    "reference_said": {"type": "string"},
                    "to_location_said": _STR,
                    "due_said": _STR,
                    "actor_said": _STR,
                    "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
                },
                "required": ["decision_type", "quote", "seg_ids", "reference_said", "to_location_said",
                             "due_said", "actor_said", "confidence"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["decisions"],
    "additionalProperties": False,
}


@dataclass
class DecisionRead:
    model: str
    data: dict[str, Any]
    call: ModelCall


def render(t: Transcript) -> str:
    return "\n".join(f"[{s.seg_id} {int(s.start_s // 60):02d}:{s.start_s % 60:04.1f} {s.speaker}] {s.text}" for s in t.segments)


def read(t: Transcript, model: str | None = None) -> DecisionRead:
    model = model or settings().model_read
    text = render(t)
    key = hashlib.sha256(("decisions" + model + PROMPT_VERSION + text).encode()).hexdigest()
    hit = cache.get("claude", key)
    if hit is not None:
        u = hit["usage"]
        return DecisionRead(model, hit["data"], ModelCall(model=model, purpose="extract_decisions", input_tokens=u["input_tokens"],
                                                         output_tokens=u["output_tokens"], cost_usd=_price(model, u["input_tokens"], u["output_tokens"]),
                                                         latency_ms=hit.get("latency_ms", 0), cached=True))
    if settings().offline or not settings().api_key:
        raise cache.OfflineMiss(f"no recorded Claude response for transcript {t.recording_id} ({key[:12]}); run once with a key")
    t0 = time.time()
    resp = _client().messages.create(
        model=model, max_tokens=4000, system=PROMPT,
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        messages=[{"role": "user", "content": "Transcript (one line per segment: [id mm:ss speaker] words):\n\n" + text}],
    )
    ms = int((time.time() - t0) * 1000)
    if resp.stop_reason == "refusal":
        raise RuntimeError("the model declined to read this transcript")
    data = json.loads(next((b.text for b in resp.content if b.type == "text"), "{}"))
    tin, tout = resp.usage.input_tokens, resp.usage.output_tokens
    cache.put("claude", key, {"model": model, "prompt_version": PROMPT_VERSION, "purpose": "extract_decisions", "data": data,
                              "usage": {"input_tokens": tin, "output_tokens": tout}, "latency_ms": ms})
    return DecisionRead(model, data, ModelCall(model=model, purpose="extract_decisions", input_tokens=tin, output_tokens=tout,
                                               cost_usd=_price(model, tin, tout), latency_ms=ms))
