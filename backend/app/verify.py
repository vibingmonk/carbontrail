"""Deterministic checks on what the model extracted, and the confidence score.

The model's own confidence is only one input. The score mostly comes from things
code can check: is the quote really in the cited chunk, does the number appear in
the quote, does the value parse and convert, do cross-field rules hold.
"""
from __future__ import annotations

import re
from typing import Optional

from rapidfuzz import fuzz

from .models import Chunk, FieldDef, FieldResult, FormDef

# ------------------------------------------------------------------ units
_UNIT_FACTORS = {
    # mass of CO2e, to tonnes
    "tco2e": ("tCO2e", 1.0), "t": ("tCO2e", 1.0), "tonnes": ("tCO2e", 1.0), "tons": ("tCO2e", 1.0),
    "metric tons co2e": ("tCO2e", 1.0), "tonnes co2e": ("tCO2e", 1.0), "t co2e": ("tCO2e", 1.0),
    "kgco2e": ("tCO2e", 1e-3), "kg": ("tCO2e", 1e-3), "kg co2e": ("tCO2e", 1e-3),
    "ktco2e": ("tCO2e", 1e3), "kt": ("tCO2e", 1e3), "kt co2e": ("tCO2e", 1e3),
    "million tonnes co2e": ("tCO2e", 1e6), "million tonnes": ("tCO2e", 1e6),
    "million t co2e": ("tCO2e", 1e6), "megatonnes co2e": ("tCO2e", 1e6), "megatonnes": ("tCO2e", 1e6),
    # "mtCO2e" is NOT listed: it means metric tonnes for some reporters and million tonnes for
    # others, so it is resolved from the evidence in _resolve_mt() instead of a fixed factor.
    # energy, to MWh
    "mwh": ("MWh", 1.0), "kwh": ("MWh", 1e-3), "gwh": ("MWh", 1e3), "twh": ("MWh", 1e6),
    "gj": ("MWh", 1 / 3.6), "tj": ("MWh", 1000 / 3.6),
    "%": ("%", 1.0), "percent": ("%", 1.0),
}


# Sanity bounds: no single company reports more than this. A value above it is a unit or
# scaling error, whatever the cause (consistent scaling passes the sum rules, so this is
# the check that catches it). For reference, the largest corporate footprints are ~1-2 Gt.
PLAUSIBLE_MAX = {"tCO2e": 2e9, "MWh": 5e9}

_AMBIGUOUS_MT = {"mt", "mtco2e", "mt co2e", "mtco2", "mt co2", "mtco2 e", "mt co2 e"}


def _resolve_mt(n: float, raw_unit: str, quote: str) -> tuple[float, str, Optional[str]]:
    """Pick the factor for an 'mt' unit: metric tonnes (1) or million tonnes (1e6).
    Returns (factor, reason, issue); issue is set when the reading had to be inferred."""
    text = f"{raw_unit} {quote}".lower()
    if re.search(r"\bmillion\b|\bmio\b|\bmega", text):
        factor, how = 1e6, "the source says million"
    elif re.match(r"^\s*Mt", raw_unit):  # SI spelling: capital M, lower-case t = megatonnes
        factor, how = 1e6, "'Mt' is the SI symbol for megatonnes"
    else:
        factor, how = 1e6, None
    if n * factor > PLAUSIBLE_MAX["tCO2e"]:
        # As million tonnes this would be impossible: the unit means metric tonnes,
        # or the model already converted the number. Either way, take it as tonnes.
        return 1.0, f"Read '{raw_unit}' as metric tonnes (as million tonnes it would be implausibly large).", \
            f"Unit '{raw_unit}' can mean metric or million tonnes; read as metric tonnes – please confirm."
    if how:
        return factor, f"Read '{raw_unit}' as million tonnes ({how}).", None
    return factor, f"Read '{raw_unit}' as million tonnes.", \
        f"Unit '{raw_unit}' can mean metric or million tonnes; read as million tonnes – please confirm."


def _unit_key(u: str) -> str:
    u = u.lower().replace("₂", "2").replace("-", " ").replace("_", " ")
    u = re.sub(r"\s+", " ", u).strip().rstrip(".")
    return u


def convert(value: float, from_unit: Optional[str], to_unit: Optional[str]) -> tuple[Optional[float], Optional[str]]:
    """Returns (converted value, problem). Unknown/absent source unit is assumed to be the target unit."""
    if not to_unit:
        return value, None
    if not from_unit or _unit_key(from_unit) == _unit_key(to_unit):
        return value, None
    src = _UNIT_FACTORS.get(_unit_key(from_unit)) or _UNIT_FACTORS.get(_unit_key(from_unit).replace(" ", ""))
    dst = _UNIT_FACTORS.get(_unit_key(to_unit)) or _UNIT_FACTORS.get(_unit_key(to_unit).replace(" ", ""))
    if not src or not dst:
        return value, f"Unrecognised unit '{from_unit}'; value not converted."
    if src[0] != dst[0]:
        return None, f"Unit '{from_unit}' is not compatible with '{to_unit}'."
    return value * src[1] / dst[1], None


_NUM_RE = re.compile(r"[-+]?\d[\d,\s]*(?:\.\d+)?|[-+]?\.\d+")


def parse_number(s: str) -> Optional[float]:
    if s is None:
        return None
    s = str(s).strip().replace(" ", "").replace(" ", "")
    m = _NUM_RE.search(s)
    if not m:
        return None
    num = m.group(0).replace(",", "").replace(" ", "")
    try:
        val = float(num)
    except ValueError:
        return None
    tail = s[m.end():].strip().lower()
    if tail.startswith(("k ", "k ")) or tail == "k" or tail.startswith("thousand"):
        val *= 1e3
    elif tail.startswith(("m ", "mn", "million")) or tail == "m":
        val *= 1e6
    return val


def _fmt_num(v: float) -> str:
    if abs(v - round(v)) < 1e-9:
        return str(int(round(v)))
    return f"{v:.4f}".rstrip("0").rstrip(".")


def normalize(field: FieldDef, r: FieldResult) -> None:
    """Fill r.value/unit in the field's canonical form; record problems in r.issues."""
    if r.status == "not_found" or r.raw_value in (None, ""):
        r.value, r.unit = None, field.unit
        return
    raw = str(r.raw_value).strip()
    if field.type in ("number", "percent"):
        n = parse_number(raw)
        if n is None:
            r.issues.append(f"'{raw}' is not a number.")
            r.value = raw
            return
        unit_in = r.raw_unit or ("%" if field.type == "percent" else None)
        if unit_in and field.unit == "tCO2e" and _unit_key(unit_in) in _AMBIGUOUS_MT:
            factor, why, issue = _resolve_mt(n, unit_in, r.quote or "")
            conv, problem = n * factor, None
            r.reasons.append(why)
            if issue:
                r.issues.append(issue)
        else:
            conv, problem = convert(n, unit_in, field.unit)
        if problem:
            r.issues.append(problem)
        if conv is None:
            r.value = raw
            return
        if conv != n:
            r.reasons.append(f"Converted {_fmt_num(n)} {unit_in} → {_fmt_num(conv)} {field.unit}.")
        limit = PLAUSIBLE_MAX.get(field.unit or "")
        if limit and abs(conv) > limit:
            r.issues.append(f"{_fmt_num(conv)} {field.unit} is implausibly large for one company; "
                            "check the unit (e.g. kg vs t, metric vs million tonnes).")
        if field.type == "percent" and not (0 <= conv <= 100):
            r.issues.append("Percentage outside 0–100.")
        if field.type == "number" and conv < 0:
            r.issues.append("Negative value.")
        r.value, r.unit = _fmt_num(conv), field.unit
    elif field.type == "year":
        m = re.search(r"(19|20)\d{2}", raw)
        r.value = m.group(0) if m else raw
        if not m:
            r.issues.append(f"'{raw}' is not a year.")
    elif field.type == "date":
        m = re.search(r"(\d{4})-(\d{2})-(\d{2})", raw)
        r.value = m.group(0) if m else raw
        if not m:
            r.issues.append("Date is not in YYYY-MM-DD form; please check.")
    elif field.type == "boolean":
        low = raw.lower()
        r.value = "Yes" if low in ("yes", "true", "y", "1") else "No" if low in ("no", "false", "n", "0") else raw
        if r.value not in ("Yes", "No"):
            r.issues.append(f"'{raw}' is not yes/no.")
    elif field.type == "enum":
        match = next((o for o in field.options if o.lower() == raw.lower()), None)
        r.value = match or raw
        if not match:
            r.issues.append(f"'{raw}' is not one of the allowed options.")
    else:
        r.value = raw


# ------------------------------------------------------------------ evidence
def _norm_text(s: str) -> str:
    return re.sub(r"\s+", " ", s.lower().replace(" ", " ").replace(" ", " ")).strip()


def verify_evidence(r: FieldResult, chunks: dict[str, Chunk], field_type: str = "text") -> None:
    if r.status == "not_found":
        return
    cited = [chunks[c] for c in r.source_chunk_ids if c in chunks]
    unknown = [c for c in r.source_chunk_ids if c not in chunks]
    if unknown:
        r.issues.append(f"Cited source(s) {', '.join(unknown)} do not exist.")
    if not cited:
        r.issues.append("No valid source cited.")
        return
    if all(c.kind == "image" for c in cited):
        r.reasons.append("Read from a page image; quote cannot be checked automatically.")
        r.evidence_verified = False
        return
    quote = _norm_text(r.quote or "")
    if len(quote) < 2:
        r.issues.append("No supporting quote given.")
        return
    best = max(fuzz.partial_ratio(quote, _norm_text(c.text)) for c in cited)
    if best >= 90:
        r.evidence_verified = True
        r.reasons.append("Quote found in the cited source.")
    else:
        r.issues.append("Quote could not be found in the cited source.")
    if r.status not in ("found", "conflicting") or not r.raw_value:
        return
    # a stated number must appear in the quote itself (a row/paragraph often holds several
    # numbers, e.g. FY2023 next to FY2024, so "somewhere in the chunk" is not enough)
    if field_type in ("number", "percent") and parse_number(str(r.raw_value)) is not None:
        want = parse_number(str(r.raw_value))
        in_quote = [parse_number(m.group(0)) for m in _NUM_RE.finditer(r.quote or "")]
        if not any(n is not None and abs(n - want) <= 1e-9 * max(1, abs(want)) for n in in_quote):
            r.issues.append("The extracted number is not in the quoted text.")
            r.evidence_verified = False
    # short text values should be visible in the cited source (catches invented names)
    elif field_type in ("text", "year"):
        src = _norm_text(" ".join(c.text for c in cited))
        if fuzz.partial_ratio(_norm_text(str(r.raw_value)), src) < 85:
            r.issues.append("The extracted value does not appear in the cited source.")
            r.evidence_verified = False


# ------------------------------------------------------------------ rules
def apply_rules(form: FormDef, results: dict[str, FieldResult]) -> None:
    def num(key: str) -> Optional[float]:
        r = results.get(key)
        if not r or r.value is None:
            return None
        try:
            return float(r.value)
        except ValueError:
            return None

    for rule in form.rules:
        target = num(rule.target)
        vals = [num(k) for k in rule.fields]
        if target is None or any(v is None for v in vals):
            continue
        msg = rule.message or f"Rule {rule.type} failed."
        if rule.type == "sum_approx":
            total = sum(vals)  # type: ignore[arg-type]
            ok = abs(total - target) <= rule.tolerance * max(abs(target), 1e-9)
            detail = f" (sum {_fmt_num(total)} vs {_fmt_num(target)})"
        else:  # lte
            ok = vals[0] <= target * (1 + rule.tolerance)  # type: ignore[operator]
            detail = f" ({_fmt_num(vals[0])} vs {_fmt_num(target)})"  # type: ignore[arg-type]
        for k in [*rule.fields, rule.target]:
            if k in results:
                if ok:
                    results[k].reasons.append(f"Consistent with related fields: {msg.split(' should')[0].split(' cannot')[0]}.")
                else:
                    results[k].issues.append(msg + detail)


# ------------------------------------------------------------------ scoring
_STATUS_BASE = {"found": 0.95, "derived": 0.75, "conflicting": 0.45}
_MODEL_MULT = {"high": 1.0, "medium": 0.85, "low": 0.6}


def score(r: FieldResult, chunks: dict[str, Chunk]) -> None:
    if r.status == "not_found" or r.value in (None, ""):
        r.confidence, r.band = 0.0, "missing"
        return
    s = _STATUS_BASE.get(r.status, 0.5) * _MODEL_MULT.get(r.model_confidence, 0.6)
    cited = [chunks[c] for c in r.source_chunk_ids if c in chunks]
    if cited and all(c.kind == "image" for c in cited):
        s = min(s, 0.7)
    elif not r.evidence_verified:
        s = min(s, 0.4)
    if r.status == "derived":
        r.reasons.append("Value was calculated from other figures, not stated directly.")
    if r.status == "conflicting" or r.alternatives:
        r.reasons.append(f"{len(r.alternatives)} other candidate value(s) found in the files.")
        s = min(s, 0.6)
    # each validation issue lowers confidence
    s *= 0.75 ** len(r.issues)
    if any("implausibly large" in i for i in r.issues):
        s = min(s, 0.4)  # an impossible magnitude is never more than Low
    r.confidence = round(max(0.0, min(1.0, s)), 2)
    r.band = "high" if r.confidence >= 0.85 else "medium" if r.confidence >= 0.6 else "low"
