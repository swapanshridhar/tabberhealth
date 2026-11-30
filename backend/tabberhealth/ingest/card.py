"""What a US health insurance card prints, read from the words Tesseract found on its front and back (ingest/paperwork.py).

On this server and by rules alone: no AI ever sees a card. A field is filled only when a label for it is printed right
beside a value of the right shape ("Member ID", "Group", "RxBIN"...), so a guess is never made from a number on its
own. What was read is marked, for someone to check against the pictures, and something typed is never overwritten.
"""

from __future__ import annotations

import re
from datetime import date

# Insurers and the companies that print cards for them, as their names appear on cards. Longest first, so "Blue Cross
# Blue Shield" wins over "Blue Cross".
INSURERS = sorted([
    "Aetna", "Anthem", "Blue Cross Blue Shield", "Blue Cross", "Blue Shield", "BCBS", "Cigna", "UnitedHealthcare",
    "United Healthcare", "UMR", "Humana", "Kaiser Permanente", "Medicare", "Medicaid", "Oscar", "Ambetter", "Molina",
    "Highmark", "Premera", "Regence", "Tricare", "TRICARE", "Delta Dental", "VSP", "EyeMed", "MetLife", "Guardian",
    "Optum", "Express Scripts", "CVS Caremark", "Caremark", "Harvard Pilgrim", "Tufts Health Plan", "WellCare",
    "Health Net", "Elevance", "Florida Blue", "Horizon", "Independence Blue Cross", "CareFirst", "Wellmark",
    "Excellus", "EmblemHealth", "Oxford", "Meritain", "Allegiance", "Sutter Health Plus", "Sharp Health Plan",
], key=len, reverse=True)

_ID = r"([A-Z0-9][A-Z0-9\-]{3,19})"
_SEP = r"\s*(?:#|no\.?|number|num\.?)?\s*[:#.]?\s*"
_MONEY = r"\$\s?(\d{1,4}(?:\.\d{2})?)"
_PHONE = r"((?:1[\s.\-]?)?\(?\d{3}\)?[\s.\-]?\d{3}[\s.\-]?\d{4})"

# field: (label pattern, value pattern). Each label must be followed, on the same line, by its value.
RULES: dict[str, tuple[str, str]] = {
    "rx_bin": (r"\b(?:rx\s*)?bin", r"(\d{6})\b"),
    "rx_pcn": (r"\b(?:rx\s*)?pcn", r"([A-Z0-9]{2,10})\b"),
    "rx_group": (r"\brx\s*(?:grp|group)", _ID),
    "group_number": (r"\b(?<!rx )(?<!rx)(?:group|grp)(?!\s*name)", _ID),
    "subscriber_id": (r"\bsubscriber\s*(?:id|#)", _ID),
    "member_id": (r"\b(?:member\s*id|member\s*#|id\s*(?:number|no\.?|#)|identification\s*(?:number|no\.?)?|member\s*number)", _ID),
    "payer_id": (r"\b(?:payer|payor)\s*(?:id)?", r"([A-Z0-9]{4,10})\b"),
    "copay_pcp": (r"\b(?:pcp|primary\s*care|office\s*visit|ov)\b[^$\n]{0,20}", _MONEY),
    "copay_specialist": (r"\b(?:specialist|spec|sp)\b[^$\n]{0,20}", _MONEY),
    "copay_urgent": (r"\b(?:urgent\s*care|uc)\b[^$\n]{0,20}", _MONEY),
    "copay_er": (r"\b(?:emergency\s*room|emergency|er)\b[^$\n]{0,20}", _MONEY),
    "phone": (r"\b(?:member\s*services|customer\s*service|member\s*service|members?\s*call|call)\b[^\d\n]{0,30}", _PHONE),
    "provider_phone": (r"\b(?:providers?|provider\s*services|for\s*providers)\b[^\d\n]{0,30}", _PHONE),
}
_NAME = r"([A-Z][A-Za-z.'\-]+(?:,?[ \t]+[A-Z][A-Za-z.'\-]+){1,3})\b(?![ \t]*\d)"
NAME_RULES = {
    "subscriber_name": r"\b(?i:subscriber)(?:[ \t]*(?i:name))?(?![ \t]*(?i:id|#|no\b|number))[ \t]*[:]?[ \t]*" + _NAME,
}
_PLAN = r"\b(PPO|HMO|EPO|POS|HDHP|HSA|Medicare Advantage|Choice Plus|Open Access Plus|Select Plus|Navigate|Core)\b"
_EFFECTIVE = r"\b(?:effective|eff\.?|coverage\s*date|start\s*date)\s*(?:date)?\s*[:]?\s*(\d{1,2})[/\-](\d{1,2})[/\-](\d{2,4})"


def _lines(text: str) -> list[str]:
    return [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.splitlines() if ln.strip()]


def _clean_phone(v: str) -> str:
    d = re.sub(r"\D", "", v)
    d = d[1:] if len(d) == 11 and d.startswith("1") else d
    return f"{d[:3]}-{d[3:6]}-{d[6:]}" if len(d) == 10 else v.strip()


def read(texts: list[str]) -> dict[str, str]:
    """The fields found on a card's pictures (front, back...). Only those found; values as printed, tidied."""
    lines = [ln for t in texts for ln in _lines(t or "")]
    out: dict[str, str] = {}
    for field, (label, value) in RULES.items():
        rx = re.compile(label + _SEP + r"[^\S\n]*" + value, re.I)
        for ln in lines:
            m = rx.search(ln)
            if m:
                v = m.group(m.lastindex).strip().rstrip(".-")
                if field.startswith("copay_"):
                    v = f"${v}"
                elif field in ("phone", "provider_phone"):
                    v = _clean_phone(v)
                elif not any(c.isdigit() for c in v) and field not in ("rx_pcn", "rx_group"):
                    continue  # "Member ID" followed by a word, not an id
                out[field] = v
                break
    if out.get("subscriber_id") and out.get("member_id") == out["subscriber_id"]:
        out.pop("subscriber_id")
    whole = "\n".join(lines)
    for field, rule in NAME_RULES.items():
        m = re.search(rule, whole)
        if m:
            out[field] = m.group(1).strip()
    for name in INSURERS:
        if re.search(rf"\b{re.escape(name)}\b", whole, re.I):
            out["insurer"] = name
            break
    if m := re.search(_PLAN, whole, re.I):
        out["plan"] = m.group(1)
    low = whole.lower()
    out["coverage"] = ("dental" if "dental" in low else "vision" if re.search(r"\b(vision|vsp|eyemed)\b", low)
                       else "pharmacy" if ("rx_bin" in out and not any(k in out for k in ("group_number", "copay_pcp")) and "medical" not in low)
                       else "medical")
    if m := re.search(_EFFECTIVE, whole, re.I):
        mm, dd, yy = (int(x) for x in m.groups())
        yy = yy + 2000 if yy < 100 else yy
        try:
            out["effective"] = date(yy, mm, dd).isoformat()
        except ValueError:
            pass
    return out
