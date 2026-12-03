"""Deterministic per-field comparison. The LLM never decides MATCH or MISMATCH."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from ..config import load_yaml
from ..perception import normalise as N
from . import makes


@dataclass
class Cmp:
    status: str          # MATCH | MISMATCH | UNSURE
    rule: str
    explanation: str
    confusion: bool = False


def rule_table() -> dict:
    return load_yaml("sightline/verify/rules.yaml")


def rule_for(field: str) -> tuple[str, bool]:
    r = rule_table()["fields"].get(field)
    if not r:
        return "text_equal", False
    return r["rule"], bool(r["critical"])


def _num(field: str, s: str, unit: Optional[str] = None) -> N.NumValue:
    return N.parse_numeric(s, field, unit)


def compare(field: str, observed: str, expected: str, observed_unit: Optional[str] = None) -> Cmp:
    rule, _ = rule_for(field)
    o, e = str(observed).strip(), str(expected).strip()

    if rule == "alias_equal":
        co, ce = makes.canonical(o), makes.canonical(e)
        if co and ce:
            return Cmp("MATCH" if co == ce else "MISMATCH", rule,
                       f"label make '{o}' = {co}; submittal make '{e}' = {ce}")
        if N.norm_text(o) == N.norm_text(e):
            return Cmp("MATCH", rule, "same spelling")
        return Cmp("UNSURE", rule, f"make '{o}' is not in the alias table; cannot be compared safely with '{e}'")

    if rule == "model_exact":
        no, ne = N.norm_model(o), N.norm_model(e)
        if no == ne:
            return Cmp("MATCH", rule, f"'{o}' = '{e}' (ignoring spaces/hyphens/dots)")
        if N.confusion_equal(o, e):
            return Cmp("UNSURE", rule, f"'{o}' vs '{e}' differ only in OCR-confusable characters (O/0, I/1, S/5, B/8, Z/2)", True)
        if no.startswith(ne) or ne.startswith(no):
            return Cmp("MISMATCH", rule, f"model suffix differs: label '{o}', approved '{e}'")
        return Cmp("MISMATCH", rule, f"label model '{o}' is not the approved model '{e}'")

    if rule in {"numeric_equal", "numeric_tol_2pct"}:
        vo, ve = _num(field, o, observed_unit), _num(field, e)
        so, se = vo.single(), ve.single()
        if so is None or se is None:
            if vo.ok and se is not None and vo.contains(se):
                return Cmp("MATCH", rule, f"label {vo.display()} includes {N.fmt_num(se)}")
            return Cmp("UNSURE", rule, f"could not parse a single number from '{o}' / '{e}'")
        tol = abs(se) * 0.02 if rule == "numeric_tol_2pct" else 1e-6
        ok = abs(so - se) <= tol
        unit = ve.unit or ""
        return Cmp("MATCH" if ok else "MISMATCH", rule,
                   f"label {N.fmt_num(so)} {unit} {'=' if ok else '≠'} approved {N.fmt_num(se)} {unit}".strip())

    if rule == "spec_within_label":
        vo, ve = _num(field, o, observed_unit), _num(field, e)
        if not vo.ok or not ve.ok:
            return Cmp("UNSURE", rule, f"could not parse '{o}' / '{e}'")
        spec = ve.single()
        if spec is not None:
            ok = vo.contains(spec)
            return Cmp("MATCH" if ok else "MISMATCH", rule,
                       f"approved {N.fmt_num(spec)} {ve.unit or ''} {'is' if ok else 'is not'} within label {vo.display()}")
        # spec itself is a set/range: every spec value must be covered by the label
        specs = list(ve.values) + ([ve.lo, ve.hi] if ve.lo is not None else [])
        ok = all(vo.contains(x) for x in specs)
        return Cmp("MATCH" if ok else "MISMATCH", rule, f"approved {ve.display()} vs label {vo.display()}")

    if rule == "label_gte_spec":
        vo, ve = _num(field, o, observed_unit), _num(field, e)
        so, se = vo.single(), ve.single()
        if so is None or se is None:
            return Cmp("UNSURE", rule, f"could not parse '{o}' / '{e}'")
        ok = so >= se - 1e-9
        return Cmp("MATCH" if ok else "MISMATCH", rule,
                   f"label {N.fmt_num(so)} {'≥' if ok else '<'} required {N.fmt_num(se)} {ve.unit or ''}".strip())

    if rule == "phases_equal":
        po, pe = N.parse_phases(o), N.parse_phases(e)
        if po is None or pe is None:
            return Cmp("UNSURE", rule, f"could not read phases from '{o}' / '{e}'")
        return Cmp("MATCH" if po == pe else "MISMATCH", rule, f"label {po}-phase vs approved {pe}-phase")

    if rule == "poles_equal":
        po, pe = N.parse_poles(o), N.parse_poles(e)
        if po is None or pe is None:
            return Cmp("UNSURE", rule, f"could not read poles from '{o}' / '{e}'")
        return Cmp("MATCH" if po == pe else "MISMATCH", rule, f"label {po}P vs approved {pe}P")

    if rule == "letter_equal":
        co, _ = N.parse_trip_curve(o)
        ce, _ = N.parse_trip_curve(e)
        co = co or (o.upper() if len(o) == 1 else None)
        ce = ce or (e.upper() if len(e) == 1 else None)
        if not co or not ce:
            return Cmp("UNSURE", rule, f"could not read trip curve from '{o}' / '{e}'")
        return Cmp("MATCH" if co == ce else "MISMATCH", rule, f"label curve {co} vs approved curve {ce}")

    if rule == "ip_gte":
        io, ie = N.parse_ip(o), N.parse_ip(e)
        if not io or not ie:
            return Cmp("UNSURE", rule, f"could not read IP rating from '{o}' / '{e}'")
        ok = io[0] >= ie[0] and io[1] >= ie[1]
        return Cmp("MATCH" if ok else "MISMATCH", rule, f"label IP{io[0]}{io[1]} vs required IP{ie[0]}{ie[1]}")

    if rule == "boolean_required":
        yes = {"YES", "TRUE", "1", "PRESENT", "Y"}
        bo, be = N.norm_text(o) in yes, N.norm_text(e) in yes
        if be and not bo:
            return Cmp("MISMATCH", rule, "required mark not visible on the label")
        return Cmp("MATCH", rule, "mark present as required" if bo else "not required")

    # text_equal / record_only fallback
    if N.norm_model(o) == N.norm_model(e):
        return Cmp("MATCH", rule, f"'{o}' = '{e}'")
    if N.confusion_equal(o, e):
        return Cmp("UNSURE", rule, f"'{o}' vs '{e}' differ only in OCR-confusable characters", True)
    return Cmp("MISMATCH", rule, f"label '{o}' ≠ approved '{e}'")
