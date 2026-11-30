"""A rule-based reader for lab report text.

It only accepts lines whose test name is in the catalog, so it is precise
but incomplete. It runs without any AI, and when an AI is configured it
cross-checks the AI's values: agreement raises confidence.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..analytes import catalog, norm_name, norm_unit

NUM = r"[<>]?\s?\d+(?:[.,]\d+)?"
LINE = re.compile(
    rf"^(?P<name>[A-Za-z0-9][A-Za-z0-9 ().,'/+\-]*?)\s*[:\-]?\s+(?P<value>{NUM})(?=\s|$)\s*(?P<flag>\b(?:H|L|High|Low|HIGH|LOW)\b|\*)?\s*(?P<rest>.*)$"
)
UNIT_TOKEN = re.compile(r"^[A-Za-zµμ%/^0-9.·²\-]+$")
SITE_CODE = re.compile(r"^0\d$")  # LabCorp's performing-lab code: 01, 02...
LEAD_NUM = re.compile(rf"^(?P<value>{NUM})(?=\s|$)")
PREVIOUS = re.compile(rf"^(?:{NUM}\s*(?:H|L|High|Low)?\s+)?\d{{1,2}}/\d{{1,2}}/\d{{2,4}}\s*")  # "92 06/01/2022"


@dataclass
class RuleHit:
    printed_name: str
    analyte: str
    value: float
    unit: str | None
    ref_text: str | None
    flag: str | None
    page: int
    line: int
    raw: str


_THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")


def to_float(s: str) -> float | None:
    s = s.replace(" ", "").lstrip("<>")
    s = _THOUSANDS.sub("", s).replace(",", ".")  # 7,200 is a count; 5,6 a decimal comma
    try:
        return float(s)
    except ValueError:
        return None


def parse_text(pages: list[str], learned: dict[str, str] | None = None, per_page: bool = False) -> list[RuleHit]:
    """What the rules can read: each test once, or once on each page it appears on."""
    cat = catalog()
    hits: list[RuleHit] = []
    seen: set = set()
    for pi, text in enumerate(pages):
        for li, raw in enumerate(text.splitlines()):
            line = raw.strip()
            m = LINE.match(line)
            if not m:
                continue
            name = m.group("name").strip()
            slug = cat.match(name, learned) or cat.match_common(name)
            key = (slug, pi) if per_page else slug
            if not slug or key in seen:
                continue
            v = to_float(m.group("value"))
            if v is None:
                continue
            rest = m.group("rest").strip()
            # LabCorp prints which of its labs did the test, "01", right after the name: the result comes after it.
            if SITE_CODE.match(m.group("value").strip()) and not m.group("flag") and (nxt := LEAD_NUM.match(rest)):
                v = to_float(nxt.group("value"))
                if v is None:
                    continue
                flag_m = re.match(r"\s*(?P<flag>\b(?:H|L|High|Low|HIGH|LOW)\b|\*)?\s*(?P<rest>.*)$", rest[nxt.end():])
                rest = flag_m.group("rest").strip()
                m_flag = flag_m.group("flag")
            else:
                m_flag = m.group("flag")
            # Beside it, LabCorp prints the last result and its date: not this result, and not a unit or a range.
            rest = PREVIOUS.sub("", rest).strip()
            unit = None
            ref = None
            if rest:
                first, _, tail = rest.partition(" ")
                if UNIT_TOKEN.match(first) and not re.match(r"^\d", first):
                    unit = norm_unit(first)
                    ref = tail.strip() or None
                else:
                    ref = rest
            flag = (m_flag or "").lower() or None
            hits.append(RuleHit(name, slug, v, unit, ref, flag, pi + 1, li + 1, line))
            seen.add(key)
    return hits


_RANGE = re.compile(rf"(?P<lo>{NUM})\s*(?:-|–|to)\s*(?P<hi>{NUM})")
_LT = re.compile(rf"(?:<|<=|≤|less than|upto|up to|below)\s*(?P<v>{NUM.replace('[<>]?', '')})", re.I)
_GT = re.compile(rf"(?:>|>=|≥|more than|greater than|above)\s*(?P<v>{NUM.replace('[<>]?', '')})", re.I)


def parse_range(text: str | None) -> tuple[float | None, float | None]:
    """'3.9 - 5.5', '< 100', '> 40', '30 to 100' -> (low, high) in the printed unit."""
    if not text:
        return None, None
    t = _THOUSANDS.sub("", text).replace(",", ".")
    m = _RANGE.search(t)
    if m:
        return to_float(m.group("lo")), to_float(m.group("hi"))
    m = _LT.search(t)
    if m:
        return None, to_float(m.group("v"))
    m = _GT.search(t)
    if m:
        return to_float(m.group("v")), None
    return None, None


def name_tokens(s: str | None) -> set[str]:
    return {t for t in re.split(r"[^a-z]+", norm_name(s or "")) if len(t) > 1}


# Titles labs print before a name; they say nothing about who it is.
_TITLES = {"mr", "mrs", "ms", "miss", "mx", "dr", "prof", "master", "baby", "shri", "sri", "smt"}


def name_parts(s: str | None) -> list[str]:
    """'Mr. EXAMPLE, Alex J.' -> ['example', 'alex', 'j']: letters only, titles dropped."""
    return [t for t in re.findall(r"[^\W\d_]+", (s or "").lower()) if t not in _TITLES]


def name_matches(printed: str | None, known: str | None) -> bool:
    """True when every part of the printed name is in the known name: whole
    words exactly, a lone letter as the initial of a word not used yet. Order
    is ignored, so 'EXAMPLE, ALEX J' matches 'Alex Jordan Example', but
    'Jamie Example' does not match it."""
    parts, left = name_parts(printed), name_parts(known)
    words = [t for t in parts if len(t) > 1]
    if not words or not left:
        return False
    for w in words:
        if w not in left:
            return False
        left.remove(w)
    for i in (t for t in parts if len(t) == 1):
        hit = next((w for w in left if w[0] == i), None)
        if hit is None:
            return False
        left.remove(hit)
    return True


def clean_names(names: list[str] | None, primary: str | None = None, limit: int = 20) -> list[str]:
    """Trim, drop blanks and repeats (also of the primary name), keep order."""
    seen = {" ".join(sorted(name_parts(primary)))} if primary else set()
    out = []
    for n in names or []:
        n = re.sub(r"\s+", " ", n or "").strip()[:200]
        key = " ".join(sorted(name_parts(n)))
        if key and key not in seen:
            seen.add(key)
            out.append(n)
    return out[:limit]
