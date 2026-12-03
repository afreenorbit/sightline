"""Load and validate project records (data/projects/<id>/project.json). Fails loudly."""
from __future__ import annotations

import functools
import json

from pydantic import ValidationError

from .config import settings
from .schemas import Project


class ProjectError(Exception):
    pass


@functools.lru_cache(maxsize=16)
def load(project_id: str) -> Project:
    if not project_id.replace("_", "").replace("-", "").isalnum():
        raise ProjectError(f"bad project id {project_id!r}")
    p = settings().data_dir / "projects" / project_id / "project.json"
    if not p.exists():
        raise ProjectError(f"unknown project {project_id!r}")
    raw = json.loads(p.read_text(encoding="utf-8"))
    try:
        proj = Project.model_validate(raw)
    except ValidationError as e:
        lines = [f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}" for err in e.errors()]
        raise ProjectError(f"{p} is invalid:\n  " + "\n  ".join(lines)) from e
    _check_refs(proj)
    return proj


def _check_refs(p: Project) -> None:
    sids = {s.submittal_id for s in p.submittals}
    locs = {l.location_id for l in p.locations}
    keys = set()
    for l in p.po_lines:
        if l.submittal_id and l.submittal_id not in sids:
            raise ProjectError(f"{l.po_id}/{l.line}: submittal {l.submittal_id} not found")
        if l.install_location and locs and l.install_location not in locs:
            raise ProjectError(f"{l.po_id}/{l.line}: location {l.install_location} not found")
        if (l.po_id, l.line) in keys:
            raise ProjectError(f"duplicate PO line {l.po_id}/{l.line}")
        keys.add((l.po_id, l.line))


def list_ids() -> list[str]:
    root = settings().data_dir / "projects"
    return sorted(d.name for d in root.iterdir() if (d / "project.json").exists()) if root.exists() else []
