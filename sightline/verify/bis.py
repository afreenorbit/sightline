"""BIS licence (CM/L) check.

Feasibility spike (data/bis_snapshot/NOTES.md): the public Manakonline licence reports sit behind a
CAPTCHA, so there is no `live` mode - we do not automate around a CAPTCHA. Modes:

- snapshot: a person looks the licence up on Manakonline / BIS Care and records status + date in
  data/bis_snapshot/records.csv. Output cites that record and its retrieval date.
- off: LOOKUP_UNAVAILABLE.

Wording rule: never "genuine". Only "listed as active in BIS records (retrieved <date>)".
A missing record is NOT_FOUND -> human review, never "fake".
"""
from __future__ import annotations

import csv
import functools
from typing import Optional

from ..config import load_yaml, settings
from ..perception.normalise import parse_cml
from ..schemas import Certification, Evidence


def isi_required(category: str) -> Optional[dict]:
    return load_yaml("sightline/verify/isi_required.yaml")["categories"].get(category)


@functools.lru_cache(maxsize=1)
def _snapshot() -> dict[str, dict]:
    p = settings().data_dir / "bis_snapshot" / "records.csv"
    out: dict[str, dict] = {}
    if p.exists():
        with open(p, encoding="utf-8") as f:
            for row in csv.DictReader(line for line in f if not line.startswith("#")):
                cml, _ = parse_cml(row["cml_number"])
                if cml:
                    out[cml] = row
    return out


def lookup(cml_text: Optional[str]) -> tuple[Optional[str], bool, str, Optional[Evidence], str]:
    cml, valid = parse_cml(cml_text)
    mode = settings().bis_mode
    if cml is None:
        return None, False, "NOT_FOUND", None, mode
    if not valid:
        return cml, False, "LOOKUP_UNAVAILABLE", None, mode
    if mode != "snapshot":
        return cml, True, "LOOKUP_UNAVAILABLE", None, mode
    row = _snapshot().get(cml)
    if row is None:
        return cml, True, "NOT_FOUND", None, mode
    status = "LISTED_ACTIVE" if row["status"].strip().lower() == "active" else "LISTED_INACTIVE"
    ev = Evidence(type="bis_record", url=row.get("source_url") or None, retrieved_at=row.get("retrieved_at"),
                  note=f"{row.get('record_type', 'manual')}: licensee '{row.get('licensee', '')}', IS {row.get('is_standard', '')}, "
                       f"status {row['status']}" + (f" - {row['note']}" if row.get("note") else ""))
    return cml, True, status, ev, mode


def certify(category: str, cml_value: Optional[str], cml_unclear: bool) -> Certification:
    req = isi_required(category)
    if not cml_value:
        if req:
            return Certification(isi_required=True, lookup_status="NOT_FOUND", lookup_mode=settings().bis_mode,
                                 statement=("The ISI licence number could not be read" if cml_unclear else
                                            "No ISI licence number (CM/L) found on the label") +
                                           f", but {req['standard']} certification is mandatory for this category. Needs a person.")
        return Certification(isi_required=False, lookup_status="NOT_APPLICABLE", lookup_mode=settings().bis_mode,
                             statement="No CM/L number on the label; ISI marking is not mandatory for this category in our cited list.")
    cml, valid, status, ev, mode = lookup(cml_value)
    if not valid:
        return Certification(cml_number=cml, format_valid=False, isi_required=bool(req), lookup_status="LOOKUP_UNAVAILABLE",
                             lookup_mode=mode, statement=f"'{cml_value}' is not a valid CM/L format (CM/L- followed by 7-10 digits). Needs a person.")
    if status == "LISTED_ACTIVE":
        stmt = f"Licence {cml} is listed as active in BIS records (retrieved {ev.retrieved_at}). This confirms the licence, not the individual unit."
        if ev and ev.note and ev.note.startswith("demo_fixture"):
            stmt = f"Licence {cml} is listed as active in the DEMO snapshot (synthetic test record, not a real BIS record)."
    elif status == "LISTED_INACTIVE":
        stmt = f"Licence {cml} is listed in BIS records as NOT active (retrieved {ev.retrieved_at}). Needs a person."
    elif status == "NOT_FOUND":
        stmt = f"Licence {cml} is not in our BIS snapshot. That does not mean it is fake: a person should look it up on Manakonline / BIS Care."
    else:
        stmt = f"BIS lookup is off; licence {cml} was read but not checked."
    return Certification(cml_number=cml, format_valid=True, isi_required=bool(req), lookup_status=status, lookup_mode=mode,
                         statement=stmt, source=ev)
