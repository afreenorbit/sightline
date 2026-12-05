"""Approved-make check against the project's approved-makes list (alias-aware)."""
from __future__ import annotations

import re
from typing import Optional

from rapidfuzz import fuzz

from ..config import load_yaml
from ..schemas import ApprovedMakes, Evidence, MakeCheck, Project


def _k(s: str) -> str:
    return re.sub(r"[^A-Z0-9&]", "", s.upper())


def _alias_index(side: str = "label") -> dict[str, str]:
    idx = {}
    table = load_yaml("sightline/verify/make_aliases.yaml")
    for canon, aliases in table.items():
        if canon.startswith("_"):
            continue
        idx[_k(canon)] = canon
        for a in aliases:
            idx[_k(a)] = canon
    if side == "document":          # typos in tender documents; never applied to a label
        for typo, canon in (table.get("_document_typos") or {}).items():
            idx[_k(typo)] = canon
    return idx


def canonical(make: Optional[str], side: str = "label") -> Optional[str]:
    """Exact alias lookup only. Unknown spellings return None (never guessed).

    side="label" for what was read off the equipment, "document" for project records (which may
    carry known typos). A misspelt brand on a label is a look-alike until a person says otherwise.
    """
    if not make:
        return None
    idx = _alias_index(side)
    k = _k(make)
    if k in idx:
        return idx[k]
    # Labels often print 'Schneider Electric India Pvt Ltd': accept a known alias as the leading words.
    words = make.split()
    for n in range(len(words) - 1, 0, -1):
        kk = _k(" ".join(words[:n]))
        if kk in idx and len(kk) >= 3:
            return idx[kk]
    return None


def looks_like(make: str, candidates: list[str]) -> Optional[str]:
    """A make that is *almost* an approved make (one letter off) - suspicious, never auto-approved."""
    best, score = None, 0.0
    for c in candidates:
        s = fuzz.ratio(_k(make), _k(c))
        if s > score:
            best, score = c, s
    return best if score >= 80 else None


def entry_for(project: Project, category: str) -> Optional[ApprovedMakes]:
    for e in project.approved_makes:
        if e.category == category:
            return e
    return None


def check(project: Project, category: str, observed_make: Optional[str]) -> MakeCheck:
    entry = entry_for(project, category)
    if entry is None:
        return MakeCheck(status="NO_LIST", observed_make=observed_make, canonical_make=canonical(observed_make),
                         explanation=f"The project has no approved-makes list for category '{category}'.")
    ev = [Evidence(type="document", doc=entry.source.doc, page=entry.source.page, row=entry.source.row,
                   url=entry.source.url, note=f"Approved makes for '{entry.item}': {', '.join(entry.makes)}")]
    approved_canon = {canonical(m, "document") or m: m for m in entry.makes}
    if not observed_make:
        return MakeCheck(status="UNSURE", approved_makes=entry.makes, evidence=ev,
                         explanation="The make could not be read from the photo (or was not confirmed by OCR).")
    canon = canonical(observed_make)
    if canon and canon in approved_canon:
        return MakeCheck(status="APPROVED_MAKE", observed_make=observed_make, canonical_make=canon, approved_makes=entry.makes,
                         evidence=ev, explanation=f"'{observed_make}' is {canon}, which is on the approved list (row {entry.source.row}).")
    # New projects can approve makes absent from our alias file. An exact name on both the
    # physical label and the approved list is sufficient; never extend this to fuzzy matches
    # or to document-side typo aliases (for example Kirlosker for Kirloskar).
    exact = next((m for m in entry.makes if canonical(m, "document") is None and _k(m) == _k(observed_make)), None)
    if canon is None and exact:
        return MakeCheck(status="APPROVED_MAKE", observed_make=observed_make, canonical_make=exact,
                         approved_makes=entry.makes, evidence=ev,
                         explanation=f"'{observed_make}' exactly matches the approved-makes list (row {entry.source.row}).")
    if canon is None:
        near = looks_like(observed_make, list(approved_canon))   # real brand names, not document typos
        if near:
            return MakeCheck(status="UNSURE", observed_make=observed_make, approved_makes=entry.makes, evidence=ev,
                             explanation=f"'{observed_make}' looks like approved make '{near}' but is not the same spelling. "
                                         "Could be a look-alike brand or an OCR error: a person must check.")
    return MakeCheck(status="UNAPPROVED_MAKE", observed_make=observed_make, canonical_make=canon, approved_makes=entry.makes,
                     evidence=ev, explanation=f"'{observed_make}' is not on the approved list for {entry.item}: {', '.join(entry.makes)}.")
