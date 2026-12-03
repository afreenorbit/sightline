"""Recorded responses (Textract, Claude) keyed by content hash, so every run can be replayed
offline (OFFLINE=1) without API keys and without re-billing."""
from __future__ import annotations

import json
import pathlib
from typing import Any, Optional

from .config import settings


def _path(kind: str, key: str) -> pathlib.Path:
    return settings().cache_dir / kind / f"{key}.json"


def get(kind: str, key: str) -> Optional[Any]:
    p = _path(kind, key)
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return None


def put(kind: str, key: str, value: Any) -> None:
    if not settings().cache_write:
        return
    p = _path(kind, key)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(value, indent=1, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass  # read-only filesystem (Lambda): caching is best-effort


class OfflineMiss(RuntimeError):
    """OFFLINE=1 and no recorded response exists for this input."""
