"""Unit-aware normalisation of nameplate values.

Rules:
- Keep the original string for display; compare normalised forms.
- Numbers with units become floats in a base unit for that field.
- Ranges ("380-415 V") and alternatives ("230/400 V", "50/60 Hz") become a set of allowed values
  plus an optional closed interval.
- OCR-confusable characters (O/0, I/1/l, S/5, B/8, Z/2, G/6) are *flagged*, never silently fixed.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

_NUM = r"[-+]?\d+(?:[.,]\d+)?"

# OCR confusion classes: each char maps to a class representative.
CONFUSION_CLASSES = {
    "O": "0", "0": "0", "Q": "0", "D": "0",
    "I": "1", "1": "1", "L": "1", "|": "1",
    "S": "5", "5": "5",
    "B": "8", "8": "8",
    "Z": "2", "2": "2",
    "G": "6", "6": "6",
}

PHASE_WORDS = {
    "single": 1, "one": 1, "1": 1, "1ph": 1, "1phase": 1, "1~": 1, "sp": 1,
    "three": 3, "3": 3, "3ph": 3, "3phase": 3, "3~": 3, "tp": 3, "3φ": 3, "1φ": 1,
}

POLE_WORDS = {
    "1p": 1, "sp": 1, "1": 1, "2p": 2, "dp": 2, "1p+n": 2, "1pn": 2, "2": 2,
    "3p": 3, "tp": 3, "3": 3, "4p": 4, "fp": 4, "tpn": 4, "3p+n": 4, "3pn": 4, "4": 4,
}


def _f(s: str) -> float:
    return float(s.replace(",", "."))


def fmt_num(x: float) -> str:
    return ("%f" % x).rstrip("0").rstrip(".") if x != int(x) else str(int(x))


@dataclass
class NumValue:
    """A normalised numeric spec: any of `values` or within [lo, hi]."""
    values: set[float] = field(default_factory=set)
    lo: Optional[float] = None
    hi: Optional[float] = None
    unit: Optional[str] = None

    @property
    def ok(self) -> bool:
        return bool(self.values) or (self.lo is not None and self.hi is not None)

    def contains(self, x: float, tol: float = 1e-6) -> bool:
        if any(abs(v - x) <= tol for v in self.values):
            return True
        if self.lo is not None and self.hi is not None:
            return self.lo - tol <= x <= self.hi + tol
        return False

    def single(self) -> Optional[float]:
        if len(self.values) == 1 and self.lo is None:
            return next(iter(self.values))
        return None

    def display(self) -> str:
        parts = []
        if self.lo is not None:
            parts.append(f"{fmt_num(self.lo)}-{fmt_num(self.hi)}")
        parts += [fmt_num(v) for v in sorted(self.values)]
        return "/".join(parts) + (f" {self.unit}" if self.unit else "")


# Base unit and scale factors per field family.
UNIT_SCALES: dict[str, dict[str, float]] = {
    "kVA": {"kva": 1, "va": 0.001, "mva": 1000},
    "kW": {"kw": 1, "w": 0.001, "mw": 1000, "hp": 0.7457},
    "A": {"a": 1, "amp": 1, "amps": 1, "ma": 0.001, "ka": 1000},
    "V": {"v": 1, "volt": 1, "volts": 1, "kv": 1000, "vac": 1, "vdc": 1},
    "Hz": {"hz": 1},
    "mA": {"ma": 1, "a": 1000},
    "kA": {"ka": 1, "a": 0.001},
    "sqmm": {"sqmm": 1, "mm2": 1, "mm²": 1, "sq.mm": 1, "sqmm.": 1, "sq": 1},
    "%": {"%": 1},
    "rpm": {"rpm": 1, "r/min": 1, "min-1": 1, "/min": 1},
    "TR": {"tr": 1, "ton": 1, "tons": 1},
    "min": {"min": 1, "mins": 1, "minutes": 1},
}

FIELD_UNITS = {
    "rated_power_kva": "kVA", "rated_power_kw": "kW", "rated_current_a": "A",
    "rated_voltage_v": "V", "frequency_hz": "Hz", "residual_current_ma": "mA",
    "breaking_capacity_ka": "kA", "cable_size_sqmm": "sqmm", "impedance_pct": "%",
    "speed_rpm": "rpm", "cooling_capacity_tr": "TR", "battery_vdc": "V", "backup_minutes": "min",
    "power_factor": None, "year_of_mfg": None, "cores": None, "bee_star_rating": None,
}

NUMERIC_FIELDS = set(FIELD_UNITS)


def _unit_token(s: str) -> str:
    s = s.strip().lower().replace(" ", "")
    s = s.replace("²", "2").replace("sq.mm", "sqmm").replace("sq mm", "sqmm")
    return s.replace(".", "")          # 'H.P.' -> 'hp', 'Amp.' -> 'amp'


# Suffixes that qualify a value without changing its unit: delta/star windings ('415D', '690Y'), AC/DC.
_QUALIFIERS = {"d", "y", "delta", "star", "δ", "△", "ac", "dc"}
_TOLERANCE = re.compile(r"\+\s*/?\s*-\s*\d+(?:[.,]\d+)?\s*%")              # '±10%', '+/-10 %'
_THOUSANDS = re.compile(r"(?<![\d.,])([1-9]\d{0,2}(?:,\d{3})+)(?![\d,])")    # '10,000', '1,250' (not '0,75')
# Keep compound units together: H.P., r/min and min-1 must not become H, r or a second number.
_UNIT_SUFFIX = r"min-1(?!\d)|(?:[a-zA-Z%²]+\.?)+(?:/[a-zA-Z]+)?|/[a-zA-Z]+"


def parse_numeric(text: Optional[str], field_name: str, unit_hint: Optional[str] = None) -> NumValue:
    """Parse '415V', '380-415 V', '230/400V', '0.415kV', '62.5 KVA', '30mA', '50/60Hz', '10000A'."""
    base = FIELD_UNITS.get(field_name)
    nv = NumValue(unit=base)
    if text is None:
        return nv
    s = str(text).strip()
    if unit_hint and not re.search(r"[a-zA-Z%]", s):
        s = f"{s} {unit_hint}"
    s = s.replace("–", "-").replace("—", "-").replace("~", " ").replace("±", "+-")
    s = _TOLERANCE.sub(" ", s)                                    # a tolerance is not a rated value
    s = re.sub(r"sq\.?\s*mm\.?|mm\s*2(?!\d)|mm²", "sqmm", s, flags=re.I)  # 'sq mm', 'sq. mm', 'mm 2' are one unit
    s = _THOUSANDS.sub(lambda m: m.group(1).replace(",", ""), s)  # digit grouping, not a decimal comma
    scales = UNIT_SCALES.get(base or "", {})
    if field_name == "cable_size_sqmm":
        # Sheaths print '3.5C x 95 sqmm': the size is the number next to the unit, not the core count.
        m = re.search(rf"({_NUM})\s*sqmm", s, re.I)
        if m:
            nv.values.add(round(_f(m.group(1)), 6))
            return nv

    # Find a trailing unit applying to the whole expression.
    unit_m = re.search(r"([a-zA-Z%²/\-.]+\d?)\s*$", s)
    whole_scale = 1.0
    if base and unit_m:
        tok = _unit_token(unit_m.group(1))
        tok_clean = tok.rstrip(".")
        if tok_clean in scales:
            whole_scale = scales[tok_clean]
        elif (tok_clean.endswith("ac") or tok_clean.endswith("dc")) and tok_clean[:-2] in scales:
            whole_scale = scales[tok_clean[:-2]]
        elif tok_clean not in _QUALIFIERS and re.search(r"[a-z]", tok_clean):
            # A unit we do not know (e.g. a new spelling of HP) must never be read as the base unit:
            # '30 H.P.' taken as 30 kW would pass a 22 kW motor. Unparsed -> UNSURE -> a person.
            return nv

    nums = re.findall(rf"({_NUM})\s*({_UNIT_SUFFIX})?", s, re.I)
    # Validate every explicit unit, including those before a range separator or annotation. Checking
    # only the final unit lets '16 xyz / 32 A' silently become '16/32 A' and pass for a 16 A breaker.
    for _, u in nums:
        ut = _unit_token(u) if u else ""
        if base and ut and ut not in scales and ut not in _QUALIFIERS:
            if not ((ut.endswith("ac") or ut.endswith("dc")) and ut[:-2] in scales):
                return nv

    # Range lo-hi
    rng = re.search(rf"({_NUM})\s*(?:[a-zA-Z]*)\s*(?:-|to)\s*({_NUM})", s)
    if rng and field_name in {"rated_voltage_v", "frequency_hz", "battery_vdc"}:
        lo, hi = _f(rng.group(1)) * whole_scale, _f(rng.group(2)) * whole_scale
        if lo > hi:
            lo, hi = hi, lo
        nv.lo, nv.hi = lo, hi
        return nv

    for n, u in nums:
        if n.startswith("-"):
            n = n[1:]
        scale = whole_scale
        ut = _unit_token(u) if u else ""
        if base and ut in scales:
            scale = scales[ut]
        elif base and (ut.endswith("ac") or ut.endswith("dc")) and ut[:-2] in scales:
            scale = scales[ut[:-2]]
        try:
            nv.values.add(round(_f(n) * scale, 6))
        except ValueError:
            continue
        if "/" not in s:
            break  # single value: first number only
    # MCB faces print the short-circuit capacity in amperes inside a box ("6000"), with no unit.
    if field_name == "breaking_capacity_ka" and len(nv.values) == 1 and not re.search(r"k\s*a", s, re.I):
        v = next(iter(nv.values))
        if v >= 1000:
            nv.values = {round(v / 1000, 6)}
    return nv


def parse_phases(text: Optional[str]) -> Optional[int]:
    if text is None:
        return None
    s = str(text).lower().strip()
    s2 = re.sub(r"[\s\-_]", "", s)
    for k in sorted(PHASE_WORDS, key=len, reverse=True):
        if s2 == k or s2.startswith(k + "ph") or s2 == k + "phase" or s2.startswith(k + "phase"):
            return PHASE_WORDS[k]
    m = re.match(r"^(\d)", s2)
    if m and m.group(1) in {"1", "3"}:
        return int(m.group(1))
    if "three" in s:
        return 3
    if "single" in s:
        return 1
    return None


def parse_poles(text: Optional[str]) -> Optional[int]:
    if text is None:
        return None
    s = re.sub(r"[\s\-_]", "", str(text).lower()).replace("pole", "p").replace("poles", "p")
    s = s.replace("ps", "p")
    if s in POLE_WORDS:
        return POLE_WORDS[s]
    m = re.match(r"^(\d)p?$", s)
    return int(m.group(1)) if m else None


def parse_trip_curve(text: Optional[str]) -> tuple[Optional[str], Optional[float]]:
    """'C16' -> ('C', 16); 'Type C' -> ('C', None); 'B 32A' -> ('B', 32)."""
    if text is None:
        return None, None
    s = str(text).upper().replace("TYPE", "").replace("CURVE", "").strip()
    m = re.match(r"^([BCDKZ])\s*(\d+(?:\.\d+)?)?\s*A?$", s)
    if m:
        return m.group(1), (float(m.group(2)) if m.group(2) else None)
    return None, None


def parse_ip(text: Optional[str]) -> Optional[tuple[int, int]]:
    if text is None:
        return None
    m = re.search(r"IP\s*([0-6X])([0-9X])", str(text).upper())
    if not m:
        return None
    a = -1 if m.group(1) == "X" else int(m.group(1))
    b = -1 if m.group(2) == "X" else int(m.group(2))
    return a, b


def norm_model(text: Optional[str]) -> str:
    """Uppercase and drop separators: 'KG-62.5 / B' -> 'KG625B'."""
    if text is None:
        return ""
    return re.sub(r"[\s\-_./()]", "", str(text).upper())


def confusion_key(s: str) -> str:
    return "".join(CONFUSION_CLASSES.get(c, c) for c in s.upper())


def confusion_equal(a: str, b: str) -> bool:
    """True when a != b but they are equal once OCR-confusable characters are merged."""
    na, nb = norm_model(a), norm_model(b)
    return na != nb and confusion_key(na) == confusion_key(nb)


def has_confusable(s: str) -> bool:
    return any(c in "O0IL1SBZG" for c in norm_model(s))


CML_RE = re.compile(r"CM\s*/?\s*L\s*[-:\s]?\s*(\d[\d\s]{5,12}\d)", re.I)


def parse_cml(text: Optional[str]) -> tuple[Optional[str], bool]:
    """Return (canonical 'CM/L-XXXXXXXXXX', format_valid). Accepts 7-10 digits."""
    if not text:
        return None, False
    s = str(text).strip()
    m = CML_RE.search(s)
    digits = None
    if m:
        digits = re.sub(r"\s", "", m.group(1))
    else:
        d = re.sub(r"\D", "", s)
        if d:
            digits = d
    if not digits:
        return None, False
    valid = 7 <= len(digits) <= 10 and bool(m or re.fullmatch(r"[\d\s-]+", s))
    return f"CM/L-{digits}", valid


def norm_text(s: Optional[str]) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip().upper()
