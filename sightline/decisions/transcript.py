"""Transcripts: WebVTT (with <v Speaker> tags) or the Transcript JSON, and the shipped demo recordings."""
from __future__ import annotations

import json
import re

from ..config import ROOT
from ..schemas import Transcript, TranscriptSegment

RECORDINGS = (ROOT / "data" / "recordings").resolve()
_CUE = re.compile(r"(\d+:)?(\d{1,2}):(\d{2})[.,](\d{3})")
_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _secs(ts: str) -> float:
    m = _CUE.fullmatch(ts.strip())
    if not m:
        raise ValueError(f"bad VTT timestamp {ts!r}")
    h = int(m.group(1)[:-1]) if m.group(1) else 0
    return h * 3600 + int(m.group(2)) * 60 + int(m.group(3)) + int(m.group(4)) / 1000


def parse_vtt(text: str, recording_id: str, project_id: str, source: str = "", title: str = "") -> Transcript:
    blocks = [b.strip("\r\n") for b in re.split(r"\r?\n\s*\r?\n", text.lstrip("﻿")) if b.strip()]
    if not blocks or not blocks[0].startswith("WEBVTT"):
        raise ValueError("not a WebVTT transcript (first line must be WEBVTT)")
    segs = []
    for b in blocks[1:]:
        lines = b.splitlines()
        i = next((k for k, l in enumerate(lines) if "-->" in l), None)
        if i is None:
            continue                                       # NOTE / STYLE blocks
        start, end = (p.split()[0] for p in lines[i].split("-->"))
        body = " ".join(l.strip() for l in lines[i + 1:])
        m = re.match(r"<v\s+([^>]+)>(.*)", body)
        speaker, said = (m.group(1).strip(), m.group(2)) if m else ("unknown speaker", body)
        said = re.sub(r"</?[a-z][^>]*>", "", said).strip()
        seg_id = lines[0].strip() if i == 1 else f"s{len(segs) + 1:02d}"
        segs.append(TranscriptSegment(seg_id=seg_id, start_s=_secs(start), end_s=_secs(end), speaker=speaker, text=said))
    if not segs:
        raise ValueError("the transcript has no cues")
    if len({s.seg_id for s in segs}) != len(segs):
        raise ValueError("cue identifiers must be unique")
    return Transcript(recording_id=recording_id, project_id=project_id, title=title, source=source or "uploaded WebVTT", segments=segs)


def load_recording(recording_id: str) -> Transcript:
    """A shipped demo recording (data/recordings/<id>.transcript.json). Ids are plain names, never paths."""
    if not _ID.match(recording_id):
        raise ValueError("recording_id must be a plain name such as walk_01")
    p = RECORDINGS / f"{recording_id}.transcript.json"
    if not p.exists():
        raise FileNotFoundError(f"no recording {recording_id}")
    return Transcript.model_validate(json.loads(p.read_text(encoding="utf-8")))


def list_recordings() -> list[str]:
    return sorted(p.name.removesuffix(".transcript.json") for p in RECORDINGS.glob("*.transcript.json"))
