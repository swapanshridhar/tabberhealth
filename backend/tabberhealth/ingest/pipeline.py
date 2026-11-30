"""From an uploaded file to pending lab values.

Order of trust: structured records (coded) > text layer > OCR > vision.
Every AI-read value is checked in code: it must appear in the page text,
its name must map to the catalog, its unit must convert, and it must be
plausible. Anything that fails waits for a person.
"""

from __future__ import annotations

import base64
import binascii
import io
import logging
import re
import time
import uuid
import zipfile
import zlib
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import notify, problems
from ..ai import privacy, providers
from ..ai.llm import LLM, LLMError, load_config
from ..analytes import (
    AS_PRINTED,
    NO_AMOUNT,
    WORDED_ITEMS,
    Analyte,
    UnitError,
    catalog,
    classify,
    norm_unit,
    same_words,
    to_standard,
    worded,
)
from ..auth import audit
from ..calc import age_on, under_18
from ..models import (
    AnalyteAlias,
    Document,
    Grant,
    ImagingStudy,
    LabResult,
    Person,
    ProfileItem,
    Role,
    Setting,
    Vital,
)
from . import copies, health_connect, imaging, pdf, storage, structured, whoop
from .extract import extract_image, extract_text
from .rules import RuleHit, clean_names, name_matches, name_parts, parse_range, parse_text, to_float

log = logging.getLogger("tabberhealth.ingest")

ISSUE_TEXT = {
    "new_name": "New test name for TabberHealth. Check the mapping; it will be remembered.",
    "unmapped": "TabberHealth doesn't know this test yet. Choose which test it is, or keep it as printed.",
    "converted": "Converted from {unit}. The original is kept.",
    "unit_unknown": "Unit {unit} isn't one TabberHealth can convert for this test.",
    "implausible": "This value is far outside what is usual for this test. Check the page.",
    "not_in_text": "This value could not be found in the page text. Check it against the page.",
    "rules_disagree": "Two readers disagree on this value ({other}). Check the page.",
    "ai_left_out": "The AI left this out, but the built-in rules read it on the page. Check it.",
    "duplicate": "Looks like a value already on file for this date.",
    "low_confidence": "Read from a photo or scan. Check it against the page.",
    "critical": "Labs treat this value as urgent. Contact your doctor today.",
    "flagged": "The hospital marked this result as abnormal. Check it, then keep it.",
    "unusual": "“{value}” isn’t the usual result for this test. Check it, then keep it.",
    "no_date": "No test date was found for this value. Add the date, or it can’t go on the charts.",
}


RANGE_ONLY = re.compile(r"^\s*[<>]?\s*\d+(?:[.,]\d+)?\s*(?:-|–|to)\s*\d+(?:[.,]\d+)?\s*$")


@dataclass
class Candidate:
    printed: str
    value: float | None
    value_text: str | None
    unit: str | None
    ref_low: float | None
    ref_high: float | None
    ref_text: str | None
    page: int | None
    line: int | None
    method: str
    analyte_hint: str | None = None  # LOINC-mapped slug
    on: date | None = None
    lab: str | None = None
    ai_left_out: bool = False
    flagged: str | None = None  # the source's own verdict: abnormal | urgent


# ---------------------------------------------------------------- small parsers

_THOUSANDS = re.compile(r"^\d{1,3}(,\d{3})+(\.\d+)?$|^\d{1,2}(,\d{2})+,\d{3}$")
_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def parse_value(s: str | None) -> tuple[float | None, str | None]:
    v, text, _unit = parse_value_unit(s)
    return v, text


def parse_value_unit(s: str | None) -> tuple[float | None, str | None, str | None]:
    """'5.9' -> 5.9; '2.5 lakhs/cumm' -> (2.5, None, 'lakhs/cumm'); 'Negative' -> text."""
    if s is None:
        return None, None, None
    t = str(s).strip()
    m = re.match(r"^([<>]?\s?\d[\d,]*(?:\.\d+)?)\s*([A-Za-zµμ%/^0-9.·²\-]*)$", t)
    if m:
        num, unit = m.group(1), m.group(2) or None
        if _THOUSANDS.match(num.lstrip("<> ")):
            num = num.replace(",", "")
        v = to_float(num)
        if v is not None:
            return v, None, unit
    return None, t[:100] or None, None


def parse_date(s: str | None, prefer_dmy: bool = True) -> date | None:
    if not s:
        return None
    s = s.strip()
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        pass
    m = re.search(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})", s)
    if m:
        a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        d, mo = (a, b) if prefer_dmy or a > 12 else (b, a)
        if mo > 12:
            d, mo = mo, d
        try:
            return date(y, mo, d)
        except ValueError:
            return None
    m = re.search(r"(\d{4})[\s\-]+([A-Za-z]{3})[a-z]*[\s\-]+(\d{1,2})", s)  # 2023-Apr-29
    if m and m.group(2).lower() in _MONTHS:
        try:
            return date(int(m.group(1)), _MONTHS[m.group(2).lower()], int(m.group(3)))
        except ValueError:
            return None
    m = re.search(r"(\d{1,2})[\s\-]*([A-Za-z]{3})[a-z]*[\s,\-]+(\d{4})", s)
    if m and m.group(2).lower() in _MONTHS:
        try:
            return date(int(m.group(3)), _MONTHS[m.group(2).lower()], int(m.group(1)))
        except ValueError:
            return None
    m = re.search(r"([A-Za-z]{3})[a-z]*\s+(\d{1,2}),?\s+(\d{4})", s)
    if m and m.group(1).lower() in _MONTHS:
        try:
            return date(int(m.group(3)), _MONTHS[m.group(1).lower()], int(m.group(2)))
        except ValueError:
            return None
    return None


_STATES = ("AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND "
           "OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY PR").split()
# Signs of an American report: a "City, ST 12345" address or wording US labs use.
US_REPORT = re.compile(rf",\s*(?:{'|'.join(_STATES)})\s+\d{{5}}(?:-\d{{4}})?\b"
                       r"|(?i:\bmm/dd/yyyy\b|ordering physician|reference interval|\bclia\b)")


def _prefers_dmy(text: str) -> bool:
    """Day-first unless a date on the page can only be month-first (02/14/1981),
    or, when every date reads either way, the report is plainly American."""
    for m in re.finditer(r"\b(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})\b", text):
        a, b = int(m.group(1)), int(m.group(2))
        if a > 12 >= b:
            return True
        if b > 12 >= a:
            return False
    return not US_REPORT.search(text)


def _page_order(read: date | None, text: str) -> date | None:
    """A model reads 04/11/2025 either way. If what it says is a date on the page with
    the day and month swapped, the date is the printed one, in the order this page uses."""
    if read:
        dmy = _prefers_dmy(text)
        printed = {parse_date(m.group(0), prefer_dmy=dmy) for m in re.finditer(r"\b\d{1,2}[/.\-]\d{1,2}[/.\-]\d{4}\b", text)}
        if read not in printed:
            for d in printed:
                if d and (d.month, d.day, d.year) == (read.day, read.month, read.year):
                    return d
    return read


_COLLECTED = re.compile(r"(?:date collected|date drawn|date of service|service date|date of collection|sample date|specimen collected|collect(?:ed|ion)(?:\s+date)?)"
                        r"(?:\s*(?:/|&|and)\s*time)?\s*(?:on|at)?\s*[:\-]?\s*([0-9A-Za-z/.\- ,]{6,20})", re.I)


def find_header(text: str, prefer_dmy: bool | None = None) -> dict:
    """Fallback header reading without AI: patient, birth date, collection date."""
    out: dict = {}
    dmy = _prefers_dmy(text) if prefer_dmy is None else prefer_dmy
    m = re.search(r"(?:patient(?:\s*name)?|name)\s*[:\-]\s*([A-Za-z][A-Za-z .,']{2,60}?)(?:\s{2,}|\s+(?:dob|age|sex|gender|date|collected|ref)|$)", text, re.I | re.M)
    if m:
        out["patient_name"] = m.group(1).strip(" ,")
    m = re.search(r"(?:dob|date of birth|birth date)\s*[:\-]?\s*([0-9A-Za-z/.\- ,]{6,20})", text, re.I)
    if m:
        out["birth_date"] = parse_date(m.group(1), prefer_dmy=dmy)
    for m in _COLLECTED.finditer(text):  # the first that holds a date: "Collection site: ..." doesn't
        if on := parse_date(m.group(1), prefer_dmy=dmy):
            out["collected_on"] = on
            break
    # "Age/Sex : 45 Y / M", "Age: 45". A range is a table of ages, and months or days are too rough to compare.
    m = re.search(r"\bage(?:\s*/\s*(?:sex|gender))?\s*[:\-]\s*(\d{1,3})\b(?!\s*[-–]\s*\d)\s*(mo|mth|month|wk|week|day|d\b)?", text, re.I)
    if m and not m.group(2) and 0 < int(m.group(1)) < 130:
        out["age"] = int(m.group(1))
    m = re.search(r"fasting\s*[:\-]?\s*(yes|no|\d+\s*h)", text, re.I)
    if m:
        out["fasting"] = not m.group(1).lower().startswith("no")
    return out


def page_dates(pages: list[str]) -> dict[int, date]:
    """Each page's collection date when a report covers more than one visit, a page with none going with the page
    before it. Empty for the usual report with a single date."""
    dmy = _prefers_dmy("\n".join(pages))
    out, current = {}, None
    for number, text in enumerate(pages, 1):
        current = find_header(text, prefer_dmy=dmy).get("collected_on") or current
        if current:
            out[number] = current
    return out if len(set(out.values())) > 1 else {}


def learned_aliases(db: Session) -> dict[str, str]:
    """Printed names a person mapped to a test. Not the ones kept as printed: those have no test to map to."""
    return {a.alias: a.analyte for a in db.scalars(select(AnalyteAlias).where(AnalyteAlias.analyte != AS_PRINTED))}


def kept_as_printed(db: Session, printed: str | None) -> bool:
    """A test the household keeps under the name the report gives it, so it isn't asked about again."""
    alias = db.get(AnalyteAlias, _norm(printed)[:200]) if printed else None
    return bool(alias and alias.analyte == AS_PRINTED)


_NUMS = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)?")


def _in_text(value: float, pages: list[str], page: int | None) -> bool:
    """Is this number printed on the page (as 2.1, 2.10 or 2,1)?"""
    hay = [pages[page - 1]] if page and 0 < page <= len(pages) else pages
    for p in hay:
        for m in _NUMS.finditer(p):
            try:
                if abs(float(m.group().replace(",", ".")) - value) < 1e-9:
                    return True
            except ValueError:
                continue
    return False


# ---------------------------------------------------------------- results


def coded_range(low: float | None, high: float | None, text: str | None) -> tuple[float | None, float | None]:
    """Some hospitals send the range only in words. Any more numbers than a low and a high isn't one range."""
    if low is None and high is None and len(re.findall(r"\d+(?:\.\d+)?", text or "")) <= 2:
        return parse_range(text)
    return low, high


def build_result(
    db: Session, person: Person, doc: Document | None, c: Candidate, *,
    learned: dict[str, str], pages: list[str] | None, rule_hits: dict[tuple[str, int], RuleHit],
) -> LabResult | None:
    cat = catalog()
    issues: list[dict] = []
    named = c.analyte_hint or cat.match(c.printed, learned)
    slug = named or cat.match_by_unit(c.printed, c.unit) or cat.match_common(c.printed)
    analyte: Analyte | None = cat.get(slug)
    coded = c.method == "structured"
    no_amount = c.value is None and (bool(NO_AMOUNT.fullmatch((c.value_text or "").strip())) or worded.kind(c.value_text) is not None)
    if no_amount:
        slug, analyte = None, None
    ref_low, ref_high = coded_range(c.ref_low, c.ref_high, c.ref_text) if coded else (c.ref_low, c.ref_high)
    if not analyte:
        if not coded and not (no_amount or (c.value is None and _norm(c.printed) in WORDED_ITEMS) or kept_as_printed(db, c.printed)):  # a record's own coded name, a plain worded answer, or a name kept as printed before, is clear enough to keep as it is
            issues.append({"code": "unmapped"})
    # Asked about only when a name was stretched to fit: not when the unit settled it, or for a "(Calculated)" on a known name.
    elif named and not c.analyte_hint and c.printed and re.sub(r"\s*\((calculated|calc)\)", "", _norm(c.printed)) not in {_norm(x) for x in (analyte.name, *analyte.aliases)} and _norm(c.printed) not in learned \
            and not same_words(c.printed, analyte):  # "Lymphs (Absolute)" is "absolute lymphocytes" in other words: not stretched
        issues.append({"code": "new_name"})

    value_std = ref_lo = ref_hi = None
    unit_std = None
    if analyte and c.value is not None:
        try:
            value_std = round(to_standard(analyte, c.value, c.unit), 4)
            unit_std = (norm_unit(c.unit) or analyte.unit or None) if analyte.loose else analyte.unit
            if c.unit and norm_unit(c.unit) != analyte.unit and value_std != c.value:
                issues.append({"code": "converted", "unit": c.unit})
                value_std = _sig3(value_std)  # 4.19 mmol/L is 162 mg/dL, not 162.0273
            if ref_low is not None:
                ref_lo = round(to_standard(analyte, ref_low, c.unit), 4)
            if ref_high is not None:
                ref_hi = round(to_standard(analyte, ref_high, c.unit), 4)
        except UnitError:
            issues.append({"code": "unit_unknown", "unit": c.unit})
    elif not analyte and coded and c.value is not None:  # no catalog entry, so judged only by the range the hospital sent with it
        value_std, unit_std, ref_lo, ref_hi = c.value, (c.unit or "")[:40] or None, ref_low, ref_high

    if ref_lo is not None and ref_hi is not None and ref_lo >= ref_hi:
        ref_lo = ref_hi = None  # a misread range (often OCR): fall back to the typical one
    if analyte and value_std is not None:
        r = analyte.default_range(person.sex)
        for b in (ref_lo, ref_hi):
            if b is not None and ((r.high and b > r.high * 10) or (r.low and r.low > 0 and b < r.low / 10)):
                ref_lo = ref_hi = None  # implausible printed range
                break
        if (r.high and value_std > r.high * 10) or (r.low and r.low > 0 and value_std < r.low / 10):
            issues.append({"code": "implausible"})

    confidence = {"structured": 0.99, "text": 0.93, "ocr": 0.8, "vision": 0.7, "rules": 0.9}.get(c.method, 0.8)
    if c.method in ("ocr", "vision"):
        issues.append({"code": "low_confidence"})
    # Read from the image, OCR is a second reader that can catch an invented value, if it found anything.
    second_reader = c.method in ("text", "ocr") or (
        c.method == "vision" and bool(c.page) and 0 < c.page <= len(pages or [])
        and len(pages[c.page - 1].strip()) >= pdf.MIN_TEXT_CHARS)
    if pages and second_reader and c.value is not None:
        if not _in_text(c.value, pages, c.page):
            issues.append({"code": "not_in_text"})
            confidence -= 0.3
    # The same test can be on two pages of a report with different values: a value is checked against its own page.
    hit = rule_hits.get((slug or "", c.page)) if c.page else next((h for (s, _), h in rule_hits.items() if s == slug), None)
    if hit and second_reader and c.value is not None:
        if abs(hit.value - c.value) < 1e-9:
            confidence = min(0.99, confidence + 0.05)
        else:
            issues.append({"code": "rules_disagree", "other": _fmt_raw(hit.value)})
            confidence -= 0.3

    on = c.on or (doc.collected_on if doc else None)
    if slug and value_std is not None and not on:
        issues.append({"code": "no_date"})
    if slug and on and value_std is not None:
        q = select(LabResult).where(
            LabResult.person_id == person.id, LabResult.analyte == slug, LabResult.collected_on == on,
            LabResult.status.in_(["confirmed", "auto", "pending"]),
        )
        if doc is not None:
            q = q.where((LabResult.document_id != doc.id) | LabResult.document_id.is_(None))
        dup = db.scalar(q.limit(1))
        if dup and dup.value_std is not None and abs(dup.value_std - value_std) < 1e-6:
            # An ABHA record's own PDF prints what its coded values already said: read once, not twice over.
            if c.method == "structured" or (doc is not None and doc.source == "abha"):
                return None  # already on file: skip silently
            issues.append({"code": "duplicate"})
    elif c.method == "structured" and on and _same_printed(db, person, doc, c, on):
        return None  # a value with no number or no known test, already here from an earlier file

    if c.ai_left_out:
        issues.append({"code": "ai_left_out"})
    flag = classify(analyte, value_std, ref_lo, ref_hi, person.sex, child=under_18(person.birth_date, on))
    if not analyte and c.value is None and flag is None and not c.flagged:  # "Negative", judged by what the test usually shows
        flag = worded.judge(c.printed, c.value_text, c.ref_text)
        if flag in ("abnormal", "border"):
            issues.append({"code": "unusual", "value": c.value_text})
    if not analyte and c.flagged == "urgent":
        flag = "critical"  # nothing here knows this test's limits, so the hospital's word is the only warning there is
    elif not analyte and c.flagged and flag is None:
        issues.append({"code": "flagged"})  # abnormal, with no number and range to show it: "Positive", say
    if flag == "critical":
        issues.append({"code": "critical"})

    for i in issues:
        i["text"] = ISSUE_TEXT[i["code"]].format(**{k: v for k, v in i.items() if k != "code"})
    blocking = [i for i in issues if i["code"] not in ("converted",)]
    confidence = max(0.05, round(confidence - 0.1 * len(blocking), 2))

    status = "pending"
    placed = doc is None or doc.person_check == "match"  # never file values while it's unclear whose they are
    if c.method == "structured" and not blocking and placed:
        status = "auto"
    elif doc and doc.auto_accept and not blocking and confidence >= 0.9 and placed and not doc.date_other and not doc.reading_gaps:
        status = "auto"

    return LabResult(
        person_id=person.id, document_id=doc.id if doc else None, analyte=slug,
        printed_name=c.printed[:200], value=c.value, value_text=c.value_text,
        unit=c.unit, value_std=value_std, unit_std=unit_std,
        ref_low=ref_lo, ref_high=ref_hi, ref_text=c.ref_text, flag=flag,
        collected_on=on, lab_name=(c.lab or (doc.lab_name if doc else None) or "")[:200] or None,
        page=c.page, line=c.line, status=status, confidence=confidence, issues=issues,
    )


def _same_printed(db: Session, person: Person, doc: Document | None, c: Candidate, on: date) -> bool:
    q = select(LabResult.id).where(
        LabResult.person_id == person.id, LabResult.printed_name == c.printed[:200], LabResult.collected_on == on,
        LabResult.value == c.value if c.value is not None else LabResult.value.is_(None),
        LabResult.value_text == c.value_text if c.value_text is not None else LabResult.value_text.is_(None),
        LabResult.status.in_(["confirmed", "auto", "pending"]),
    )
    if doc is not None:
        q = q.where((LabResult.document_id != doc.id) | LabResult.document_id.is_(None))
    return db.scalar(q.limit(1)) is not None


def _norm(s: str) -> str:
    from ..analytes import norm_name
    return norm_name(s)


def _sig3(v: float) -> float:
    """Three significant figures: a converted value can't be more precise than the printed one."""
    import math
    if v == 0:
        return 0.0
    return round(v, max(0, 2 - int(math.floor(math.log10(abs(v))))))


def _fmt_raw(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else f"{v:g}"


def person_verdict(person: Person, printed_name: str | None, printed_birth: date | None,
                   printed_age: int | None = None, on: date | None = None) -> tuple[str, str | None, bool]:
    """Does a report printed with this name and birth date belong to `person`?

    Many reports print an age, not a birth date. An age can't confirm anyone, but
    one that doesn't fit, by more than a year to allow for how labs count, rules them out.

    Returns (check, reason, strong): check is match, mismatch or unknown;
    reason says why it isn't a plain match (name_differs, birth_differs,
    age_differs, no_name, one_word); strong is True when both name and birth date agree.
    """
    age_off = (not printed_birth and printed_age is not None and on and person.birth_date
               and abs(age_on(person.birth_date, on) - printed_age) > 1)
    parts = name_parts(printed_name)
    full_name = len(parts) > 1 and any(len(t) > 1 for t in parts)
    birth = _same_birth(printed_birth, person.birth_date) if printed_birth and person.birth_date else None
    if full_name:
        if not any(name_matches(printed_name, n) for n in report_names(person)):
            return "mismatch", "name_differs", False
        if birth is False:
            return "mismatch", "birth_differs", False
        if age_off:
            return "mismatch", "age_differs", False
        return "match", None, birth is True and printed_birth == person.birth_date
    # No usable name: a lone word ('EXAMPLE') could be anyone in the family; only the birth date can tell.
    if birth is True:
        return "match", None, False
    if birth is False:
        return "mismatch", "birth_differs", False
    if age_off:
        return "mismatch", "age_differs", False
    return "unknown", "one_word" if parts else "no_name", False


def _same_birth(printed: date, actual: date) -> bool:
    """06/02/1983 reads as 6 February or 2 June: a date whose day could be a
    month counts either way (as a weaker match: see person_verdict)."""
    if printed == actual:
        return True
    return printed.day <= 12 and printed.day != printed.month and (printed.year, printed.day, printed.month) == (
        actual.year, actual.month, actual.day)


def check_person(person: Person, printed_name: str | None, printed_birth: date | None) -> str:
    return person_verdict(person, printed_name, printed_birth)[0]


def _family(db: Session, doc: Document) -> list[Person]:
    """Everyone the report could be moved to: people the uploader can edit,
    or everyone when it came from the watch folder."""
    if doc.uploaded_by:
        q = (select(Person).join(Grant, Grant.person_id == Person.id)
             .where(Grant.account_id == doc.uploaded_by, Grant.role.in_([Role.self_, Role.caregiver])))
    else:
        q = select(Person)
    return list(db.scalars(q.order_by(Person.created_at)))


def identify(db: Session, doc: Document, person: Person) -> None:
    """Decide whether the report is `person`'s, comparing with the rest of the
    family too, and set doc.person_check and doc.person_hint (why it isn't a
    plain match, and who it looks like instead). Anything short of a match
    is held for someone to say whose report it is."""
    check, reason, strong = person_verdict(person, doc.printed_name, doc.printed_birth_date, doc.printed_age, doc.collected_on)
    fits = []  # (strong, person) for others it matches
    for p in _family(db, doc):
        if p.id == person.id:
            continue
        c, _, s = person_verdict(p, doc.printed_name, doc.printed_birth_date, doc.printed_age, doc.collected_on)
        if c == "match":
            fits.append((s, p))
    fits.sort(key=lambda f: not f[0])
    if check == "match" and not strong and fits:
        if fits[0][0]:
            check, reason = "mismatch", "fits_other"  # someone else matches on name and birth date
        else:
            check, reason = "unknown", "several"  # name only, and it fits more than one person
    if check == "match":
        doc.person_check, doc.person_hint = "match", None
        return
    doc.person_check = check
    doc.person_hint = {"reason": reason, "suggest": [str(p.id) for _, p in fits]}


# Ways in with no form: nobody chose a person first, so the report says whose it is.
UNCHOSEN = ("share", "camera", "phone", "mail")


def _file_by_name(db: Session, doc: Document, person: Person) -> Person:
    """Nobody chose `person`, they were only where it started. If the report clearly
    isn't theirs and exactly one other person fits, it goes to them. Anything less
    stays where it is, held for someone to say whose it is (see identify). Only on
    the first reading: read again later, it may be where someone has since put it."""
    suggest = (doc.person_hint or {}).get("suggest") or []
    if (doc.source not in UNCHOSEN or (not doc.uploaded_by and doc.source != "mail") or doc.read_seconds is not None
            or doc.person_check != "mismatch" or len(suggest) != 1):
        return person
    other = db.get(Person, uuid.UUID(suggest[0]))
    identify(db, doc, other)
    if doc.person_check != "match":
        identify(db, doc, person)
        return person
    doc.person_id = other.id
    audit(db, None, other.id, "document.filed", document=doc.id)
    return other


def _a_picture_of_a_scan(doc: Document, data: bytes, pages: list[str], method: str, lab_values: int) -> bool:
    """Nobody said what this is, so it must not be taken for a lab report if it's a picture of a film
    or an ultrasound: main's rule is that those go to no AI, and a model would answer about one anyway.
    It has no lab values and isn't a page of a PDF with its own text, and either it's named for a scan
    or it's mostly dark, which paper isn't. A pale picture with a plain name still goes on to be read
    as a report, where nothing is filed until a person has looked."""
    if doc.source not in UNCHOSEN or lab_values or method == "text" or len(pages) != 1:
        return False
    if doc.mime.startswith("image/") and imaging.modality_in(re.sub(r"[_\-.]+", " ", doc.filename)):
        return True
    try:
        return imaging.mostly_dark(pdf.render_page(data, 0) if doc.mime == "application/pdf" else _to_png(data))
    except Exception:  # noqa: BLE001 - a damaged picture says so when it is read, not here
        log.info("couldn't look at a picture")
        return False


def report_names(person: Person) -> list[str]:
    """Every way this person's name may be printed on a report."""
    return [n for n in (person.full_name, *(person.other_names or []), person.name) if n]


def learn_name(person: Person, printed_name: str | None) -> bool:
    """Someone confirmed this report is the person's: remember how its name
    was printed, so the next report from that lab matches on its own."""
    parts = name_parts(printed_name)
    if len(parts) < 2 or not any(len(t) > 1 for t in parts):
        return False
    if any(name_matches(printed_name, n) for n in report_names(person)):
        return False
    person.other_names = clean_names([*(person.other_names or []), printed_name], person.full_name)
    return True


def recheck_documents(db: Session) -> None:
    """Someone's names or birth date changed, or a person was added: reports
    waiting to be placed may now match, or fit someone else."""
    for d in db.scalars(select(Document).where(Document.status == "review",
                                               Document.person_check.in_(["mismatch", "unknown"]))):
        identify(db, d, db.get(Person, d.person_id))
        if d.person_check == "match":
            pending = db.scalar(select(func.count()).select_from(LabResult)
                                .where(LabResult.document_id == d.id, LabResult.status == "pending"))
            if not pending:
                d.status = "done"
    from .dicom import recheck_held

    recheck_held(db)


# ---------------------------------------------------------------- the job


def process_document(db: Session, doc_id: uuid.UUID) -> None:
    doc = db.get(Document, doc_id)
    if not doc or doc.status not in ("queued", "processing", "failed"):
        return
    doc.status = "processing"
    doc.error = None
    doc.reading_gaps = None
    db.commit()
    started = time.monotonic()
    try:
        _process(db, doc)
        doc = db.get(Document, doc_id)
        doc.read_seconds = round(time.monotonic() - started, 2)
        db.commit()
    except Exception as e:  # keep the job loop alive; the document says what failed
        log.exception("processing %s failed", doc_id)
        db.rollback()
        doc = db.get(Document, doc_id)
        if not doc:  # removed while it was being read
            return
        doc.status = "failed"
        doc.error = str(e)[:500]
        db.commit()
        problems.record("report_failed", f"A report added {problems.when(doc.created_at)} couldn’t be read.", document_id=doc.id)
    else:
        problems.resolve("report_failed", document_id=doc_id)
        try:
            notify.reports_ready(db, doc.person_id)
        except Exception:  # noqa: BLE001 - the report has been read; a message that didn't go changes nothing
            log.exception("telling phones a report is ready failed")
            db.rollback()


def _process(db: Session, doc: Document) -> None:
    person = db.get(Person, doc.person_id) if doc.person_id else None
    if not person:
        doc.status = "failed"
        doc.error = "Choose whose record this is."
        db.commit()
        return
    try:
        if not _read_into_record(db, doc, person):
            doc.status = "failed"
            doc.error = "TabberHealth can't read this kind of file yet."
            db.commit()
            return
    except structured.UnreadableFile as e:  # the file's trouble, not ours: nothing is filed and the person is told
        db.rollback()
        doc = db.get(Document, doc.id)
        doc.status, doc.error = "failed", str(e)
        db.commit()
        return

    pending = db.scalar(select(LabResult.id).where(LabResult.document_id == doc.id, LabResult.status == "pending").limit(1)) or db.scalar(
        select(ImagingStudy.id).where(ImagingStudy.document_id == doc.id, ImagingStudy.status == "pending").limit(1))
    if doc.status == "processing":
        has_values = db.scalar(select(LabResult.id).where(LabResult.document_id == doc.id).limit(1))
        held = (doc.import_report or {}).get("held") and doc.person_check != "match"
        doc.status = "review" if pending or held or (has_values and doc.person_check != "match") else "done"
    _spot_copy(db, doc)
    db.commit()
    if getattr(doc, "_replaced", None):
        storage.forget(db, [doc._replaced])


def _spot_copy(db: Session, doc: Document) -> None:
    """A report already in the record, as a new photo or a fresh download: asked about on its review page."""
    doc.duplicate_of = None
    if doc.copy_kept or doc.status not in ("review", "done") or not (doc.mime == "application/pdf" or doc.mime.startswith("image/")):
        return
    twin = copies.find_copy(db, doc)
    if twin:
        doc.duplicate_of = twin.id
        doc.status = "review"  # nothing from it is quietly filed twice


def _read_into_record(db: Session, doc: Document, person: Person) -> bool:
    """False if it's no kind of file TabberHealth reads. Files that can be hundreds of MB are never read into memory."""
    path = storage.path_for(doc.sha256)
    if doc.mime == "application/zip":
        _process_zip(db, doc, person, path)
        return True
    if doc.mime == storage.SQLITE:
        _apply_device_import(db, doc, person, health_connect.parse_file(path), "Health Connect export")
        return True
    data = storage.read(doc.sha256)
    learned = learned_aliases(db)
    if doc.mime == "application/xml" and structured.is_ccda(data):
        _apply_structured(db, doc, person, structured.parse_ccda(data), learned)
    elif doc.mime == "application/json" and structured.is_fhir(data):
        try:
            parsed = structured.parse_fhir(data)
        except (TypeError, AttributeError, KeyError) as e:  # valid JSON in no shape FHIR has
            raise structured.UnreadableFile("This file isn’t a health record TabberHealth can read.") from e
        _apply_structured(db, doc, person, parsed, learned)
    elif doc.mime == "text/csv":
        kind = whoop.kind_of_bytes(data[:8192])
        if kind:
            if kind == "journal":
                _keep_instead(db, doc, whoop.header_only(data))
            _apply_device_import(db, doc, person, whoop.parse_csv(data), "Whoop export")
        else:
            _process_csv(db, doc, person, data, learned)
    elif doc.mime == "application/pdf" or doc.mime.startswith("image/"):
        _process_report(db, doc, person, data, learned)
    else:
        return False
    return True


def privacy_provider(cfg) -> str:
    p = providers.get(cfg.provider)
    return p.name if p else "an AI outside your network"


def _process_report(db: Session, doc: Document, person: Person, data: bytes, learned: dict[str, str]) -> None:
    cfg = load_config(db)
    llm = LLM(cfg) if cfg.enabled else None
    shield = None
    if llm and privacy.outside(cfg) and doc.kind == "note":
        llm = None  # a hospital's visit note is a doctor's own account of a visit: read here, whatever the household chose
    if llm and privacy.outside(cfg):
        # An AI outside the house sees report pages only if the household chose that, and then without
        # the patient's identity; otherwise reports are read here, with the built-in rules.
        if privacy.load(db)["reports"] == "redacted":
            shield = privacy.Shield(db, person)
        else:
            llm = None
    if doc.mime == "application/pdf":
        pages, method = pdf.texts_with_ocr(data)
        doc.pages = len(pages)
    else:
        pages, method = ([pdf.ocr_image(_to_png(data))], "ocr") if pdf.tesseract_available() else ([""], "vision")
        doc.pages = 1
    doc.text = "\n\f\n".join(pages)[:200000]
    header = find_header(pages[0] if pages else "")
    if person.birth_date and header.get("birth_date") not in (None, person.birth_date):
        # dates that read either way (03/12/1974): use the order that gives the person's birth date
        other = find_header(pages[0], prefer_dmy=not _prefers_dmy(pages[0]))
        if other.get("birth_date") == person.birth_date:
            header = other
    rule_hits = {h.analyte: h for h in parse_text(pages, learned)}
    if doc.kind == "imaging" or (doc.kind != "note" and (imaging.looks_like_report("\n".join(pages), len(rule_hits))
                                                         or _a_picture_of_a_scan(doc, data, pages, method, len(rule_hits)))):
        _process_imaging(db, doc, person, pages, method, llm, shield, header, data)
        return

    candidates: list[Candidate] = []
    report: dict = {}
    used = "rules"
    unread: list[int] = []  # pages not read at all
    cut_off: list[int] = []  # pages read only partway
    if llm:
        is_pdf = doc.mime == "application/pdf"
        # pages with no text layer of their own: only these are scans, in a PDF that mixes both
        scanned = [len(t.strip()) < pdf.MIN_TEXT_CHARS for t in pdf.page_texts(data)] if is_pdf and method == "ocr" else [not is_pdf] * len(pages)
        try:
            for i, text in enumerate(pages):
                readable = len(text.strip()) >= pdf.MIN_TEXT_CHARS
                out = None
                # a page image would show who the patient is: never sent with a shield
                if not shield and (not readable or (cfg.reads_images and scanned[i])):
                    try:
                        out = extract_image(llm, pdf.render_page(data, i) if is_pdf else _to_png(data))
                        m = "vision"
                    except LLMError as e:
                        if not readable:
                            raise
                        log.warning("Couldn't read a page image, using its OCR text: %s", problems.llm_reason(e))
                    if readable and out is not None and not out.get("results"):
                        out = None  # saw nothing, though OCR found text
                if out is None:
                    if not readable:
                        unread.append(i + 1)
                        continue
                    out = extract_text(llm, privacy.redact_report(text, shield) if shield else text)
                    m = "text" if method == "text" else "ocr"
                if not readable and not out.get("results"):
                    unread.append(i + 1)  # blank, or the model saw nothing: only a person can tell
                if out.get("cut_off"):
                    cut_off.append(i + 1)
                if not report:
                    report = out.get("report") or {}
                    if shield:  # who the report is for comes from reading the page here, not the redacted copy
                        for k in ("patient_name", "birth_date", "ordering_doctor", "performed_by", "clinic_address"):
                            report.pop(k, None)
                for r in out.get("results", []):
                    v, vt, vunit = parse_value_unit(r.get("value"))
                    unit, rng = r.get("unit") or vunit, r.get("range")
                    if unit and not rng and RANGE_ONLY.match(unit):
                        unit, rng = None, unit  # a ratio has no unit column: its range was read into it ("9-20")
                    lo, hi = parse_range(rng)
                    candidates.append(Candidate(
                        printed=(r.get("test") or "?").strip(), value=v, value_text=vt, unit=unit,
                        ref_low=lo, ref_high=hi, ref_text=rng, page=i + 1, line=None, method=m,
                    ))
            used = "ai"
            # A model can skip a line, or be told to by text on the page: what the rules read still gets looked at.
            found = {catalog().match(c.printed, learned) for c in candidates}
            for h in rule_hits.values():
                if h.analyte not in found:
                    lo, hi = parse_range(h.ref_text)
                    candidates.append(Candidate(h.printed_name, h.value, None, h.unit, lo, hi, h.ref_text, h.page, h.line,
                                                "ocr" if method == "ocr" else "rules", ai_left_out=True))
        except LLMError as e:
            reason = problems.llm_reason(e)
            log.warning("AI extraction failed, falling back to rules: %s", reason)  # never the model's output
            doc.error = f"The AI couldn’t read this report, so the built-in rules did. {reason}"[:500]
            problems.record("ai_unreachable", f"While reading a report on {problems.when()}: {reason}")
            candidates = []
        else:
            if used == "ai":
                problems.resolve("ai_unreachable")
            if shield:
                audit(db, None, person.id, "ai.report_sent", provider=privacy_provider(cfg), identity="hidden")
    if not candidates:
        # read from OCR text, a rule's value is only as good as the OCR: marked like any value from a scan
        how = "ocr" if method == "ocr" else "rules"
        for h in rule_hits.values():
            lo, hi = parse_range(h.ref_text)
            candidates.append(Candidate(h.printed_name, h.value, None, h.unit, lo, hi, h.ref_text, h.page, h.line, how))
        used = "rules"
        unread, cut_off = [i + 1 for i, t in enumerate(pages) if len(t.strip()) < pdf.MIN_TEXT_CHARS], []

    doc.method = ("vision" if any(c.method == "vision" for c in candidates) else method) if used == "ai" else "rules"
    # On a text page the labelled lines say whose report this is, not the model, which text on the page can talk round.
    # OCR garbles names, so on a scan the model's reading comes first.
    printed = header if method == "text" else {}
    doc.printed_name = printed.get("patient_name") or report.get("patient_name") or header.get("patient_name")
    doc.printed_birth_date = printed.get("birth_date") or parse_date(report.get("birth_date")) or header.get("birth_date")
    doc.printed_age = header.get("age")
    if not doc.collected_on:
        # The rules read the labelled date in the page's own order; models swap day and month on it.
        read = parse_date(report.get("collected_on"))
        doc.collected_on = header.get("collected_on") or _page_order(read, pages[0] if pages else "")
        doc.date_other = read if read and read != doc.collected_on else None
    text_of_it = "\n".join(pages)
    printed_details = imaging.details_in(text_of_it)  # labelled lines first, as for whose report it is
    said = {k: report.get(k) if imaging.on_the_page(report.get(k), text_of_it) else None for k in ("clinic_address", "performed_by")}
    doc.lab_name = doc.lab_name or printed_details["facility"] or report.get("lab_name")
    doc.ordering_doctor = doc.ordering_doctor or printed_details["ordered_by"] or report.get("ordering_doctor")
    doc.clinic_address = doc.clinic_address or printed_details["clinic_address"] or (said["clinic_address"] or "")[:500] or None
    doc.performed_by = doc.performed_by or printed_details["performed_by"] or (said["performed_by"] or "")[:200] or None
    doc.ordered_on = doc.ordered_on or printed_details["ordered_on"] or parse_date(report.get("ordered_on"))
    doc.fasting = report.get("fasting") if report.get("fasting") is not None else header.get("fasting")
    if report.get("kind") and report["kind"] != "lab" and doc.kind != "note":
        doc.kind = report["kind"]
    if doc.kind == "imaging" and not candidates:  # a scan's report that didn't look like one by its headings
        _process_imaging(db, doc, person, pages, method, llm, shield, header, data)
        return
    if looks_like_a_test(candidates, learned):  # a foot scan's widths and angles: one test to check, not 90 lab values to map
        identify(db, doc, person)
        person = _file_by_name(db, doc, person)
        file_as_test(db, doc, person, [_figure(c, pages) for c in sorted(candidates, key=lambda c: (c.page or 0, c.line or 0))], text_of_it)
        return
    if unread or cut_off:
        doc.reading_gaps = {"unread": unread, "cut_off": cut_off}  # nothing on this report is filed on its own
    identify(db, doc, person)
    person = _file_by_name(db, doc, person)
    _attach_lines(candidates, pages)

    seen: set[tuple] = set()
    page_hits = {(h.analyte, h.page): h for h in parse_text(pages, learned, per_page=True)}
    visits = page_dates(pages)
    for c in candidates:
        c.on = visits.get(c.page) or c.on  # the same value at two visits is two results
        key = (c.printed.lower(), c.value, c.value_text, c.on)
        if key in seen:
            continue
        seen.add(key)
        res = build_result(db, person, doc, c, learned=learned, pages=pages, rule_hits=page_hits if used == "ai" else {})
        if res:
            db.add(res)


def _paper_pages(doc: Document, data: bytes, pages: list[str], method: str) -> list[str]:
    """What's on the pages that are paper. OCR makes words of anything, such as the letters on a film, and a film is dark."""
    if method != "ocr":
        return pages
    kept = []
    for i, text in enumerate(pages):
        try:
            if not imaging.mostly_dark(pdf.render_page(data, i) if doc.mime == "application/pdf" else _to_png(data)):
                kept.append(text)
        except Exception:  # noqa: BLE001 - a page that can't be looked at isn't read
            log.info("couldn't look at a page")
    return kept


def _process_imaging(db: Session, doc: Document, person: Person, pages: list[str], method: str, llm, shield, header: dict, data: bytes) -> None:
    """Read a test's or scan's written report into a record for a person to confirm. Its pictures never go to an AI:
    a photo of a film gets a record with nothing read, for a person to fill in. Nor does this free text
    go to an AI outside the house, even with names removed: it's the printed headings then."""
    doc.kind = "imaging"
    if db.scalar(select(ImagingStudy.id).where(ImagingStudy.document_id == doc.id).limit(1)):
        return  # read again, but someone has already confirmed what it says
    text = "\n".join(_paper_pages(doc, data, pages, method))
    # From a picture, only pale pages that say what a report says count: a photographed printout does, a film doesn't.
    readable = len(text.strip()) >= pdf.MIN_TEXT_CHARS and (method != "ocr" or bool(imaging.sections(text)) or imaging.looks_printed(text))
    read = {"modality": "other", "test_name": None, "studied_on": None, "body_part": None, "facility": None, "clinic_address": None, "performed_by": None,
            "ordered_by": None, "ordered_on": None, "findings": None, "impression": None, "follow_up": None, "measurements": [], "not_on_page": []}
    if readable:
        try:
            read = imaging.read_report(None if shield else llm, text)
        except LLMError as e:
            doc.error = f"The AI couldn’t read this report, so its printed headings were used. {problems.llm_reason(e)}"[:500]
            read = imaging.read_report(None, text)
    doc.method = method if readable else None
    doc.printed_name = header.get("patient_name")
    doc.printed_birth_date = header.get("birth_date")
    doc.printed_age = header.get("age")
    studied_on = read.pop("studied_on")
    if len(pages) > 1:  # two printouts read together: which one each figure came from
        read["measurements"] = imaging.with_pages(read["measurements"], pages)
    doc.collected_on = doc.collected_on or studied_on or header.get("collected_on")
    doc.lab_name = doc.lab_name or read["facility"]
    doc.ordering_doctor = doc.ordering_doctor or read["ordered_by"]
    # A hospital's own record of who did it, set when it came in, counts over what the page is read as.
    read["facility"], read["ordered_by"] = doc.lab_name, doc.ordering_doctor
    read["performed_by"] = doc.performed_by or read["performed_by"]
    read["ordered_on"] = doc.ordered_on or read["ordered_on"]
    identify(db, doc, person)
    person = _file_by_name(db, doc, person)
    study = ImagingStudy(person_id=person.id, document_id=doc.id, studied_on=doc.collected_on, status="pending", report_text=text[:40000] if readable else None,
                         my_understanding=doc.my_understanding, doctor_said=doc.doctor_said, **read)
    db.add(study)
    if doc.person_check == "match":
        from .dicom import adopt_pictures

        adopt_pictures(db, study)  # its pictures may have come first


# What a test measures with, and a lab doesn't: a foot scan's widths, angles and pressures.
MEASURED = re.compile(r"(?<![a-z/])(?:mm|cm|mm2|cm2|mm²|cm²|deg|degrees?|kpa|n/cm2|n/cm²|m/s|cm/s|ms|hz|db)(?![a-z/])|°", re.I)  # not mm/hr: an ESR


def looks_like_a_test(cands: list[Candidate], learned: dict[str, str]) -> bool:
    """Figures that are a test's own measurements, read as if they were lab values: few known tests, most in mm or degrees."""
    numbers = [c for c in cands if c.value is not None]
    if len(numbers) < 6:
        return False
    cat = catalog()
    known = sum(1 for c in numbers if c.analyte_hint or cat.match(c.printed, learned) or cat.match_by_unit(c.printed, c.unit)
                or cat.match_common(c.printed))
    measured = sum(1 for c in numbers if MEASURED.search(f"{c.unit or ''} {c.printed}"))
    return known <= len(numbers) * 0.2 and measured >= len(numbers) * 0.5


def _figure(c: Candidate, pages: list[str]) -> dict:
    figure = {"label": c.printed[:120], "value": _fmt_raw(c.value) if c.value is not None else (c.value_text or "")[:60], "unit": c.unit, "page": c.page}
    if c.value is not None and not _in_text(c.value, pages, c.page):
        figure["unchecked"] = True  # read from the picture of the page, and not in its text
    return figure


def file_as_test(db: Session, doc: Document, person: Person, figures: list[dict], text: str | None) -> ImagingStudy:
    """A report's figures as one test for a person to check, such as a foot scan's widths and angles."""
    doc.kind = "imaging"
    study = ImagingStudy(person_id=person.id, document_id=doc.id, studied_on=doc.collected_on, status="pending", modality="other",
                         facility=doc.lab_name, ordered_by=doc.ordering_doctor, performed_by=doc.performed_by, ordered_on=doc.ordered_on,
                         clinic_address=doc.clinic_address, report_text=(text or "")[:40000] or None, measurements=figures[:200],
                         my_understanding=doc.my_understanding, doctor_said=doc.doctor_said)
    db.add(study)
    if doc.person_check == "match":
        from .dicom import adopt_pictures

        adopt_pictures(db, study)
    return study


def _attach_lines(cands: list[Candidate], pages: list[str]) -> None:
    """Find the printed line of each value so the review screen can highlight it."""
    for c in cands:
        if c.page is None or c.line is not None or not (0 < c.page <= len(pages)):
            continue
        name = c.printed.lower()[:12]
        raw = None
        if c.value is not None:
            raw = re.compile(r"(?<![\d.])" + re.escape(_fmt_raw(c.value)) + r"(?![\d])")
        for li, line in enumerate(pages[c.page - 1].splitlines()):
            if name and name in line.lower():
                if c.line is None:
                    c.line = li + 1  # first line with the name, unless a later one also has the value
                if raw is None or raw.search(line):
                    c.line = li + 1  # "Hemoglobin 14.8", not the "Hemoglobin A1c" heading above it
                    break


def _apply_structured(db: Session, doc: Document, person: Person, s: structured.Structured, learned: dict[str, str]) -> None:
    cat = catalog()
    doc.method = "structured"
    doc.kind = "record"
    doc.printed_name = s.patient_name and s.patient_name[:200]
    doc.printed_birth_date = s.birth_date
    doc.title = doc.title or (s.title and s.title[:300])
    identify(db, doc, person)
    dates = [r.on for r in s.results if r.on]
    if not doc.collected_on and (dates or s.record_date):
        doc.collected_on = max(dates) if dates else s.record_date
    # Read again, what's already filed isn't brought in a second time, though it may move to the test it's now known to be.
    filed = {(x.printed_name, x.collected_on, x.value, x.value_text): x for x in db.scalars(select(LabResult).where(LabResult.document_id == doc.id))}
    for r in s.results:
        hint = cat.match_loinc(r.loinc) or cat.match(r.printed_name, learned) or cat.match_by_unit(r.printed_name, r.unit) \
            or cat.match_common(r.printed_name)
        if x := filed.get((r.printed_name[:200], r.on, r.value, r.value_text)):
            _refile(x, hint, r, person, learned)
            continue
        c = Candidate(r.printed_name, r.value, r.value_text, r.unit, r.ref_low, r.ref_high, r.ref_text,
                      None, None, "structured", analyte_hint=hint, on=r.on, lab=r.lab, flagged=r.flagged)
        res = build_result(db, person, doc, c, learned=learned, pages=None, rule_hits={})
        if res:
            db.add(res)
    source = s.source or (doc.source if doc.source != "upload" else "record")
    if s.document_bundle:
        _apply_document_bundle(db, doc, person, s, source, dates)
    else:
        _add_vitals(db, person, s.vitals, source=source, origin=origin_of(doc))


def _refile(x: LabResult, slug: str | None, r: structured.SResult, person: Person, learned: dict[str, str]) -> None:
    """A result filed under a test it's now known not to be moves to the right one. Its value and whether someone
    confirmed it stay. One that someone rejected or placed by hand stays where they left it."""
    a = catalog().get(slug)
    if not a or slug == x.analyte or x.value is None or x.status == "rejected" or "analyte" in (x.corrected or []) or _norm(x.printed_name) in learned:
        return
    low, high = coded_range(r.ref_low, r.ref_high, r.ref_text)
    try:
        x.value_std, x.unit_std = round(to_standard(a, x.value, x.unit), 4), a.unit
        x.ref_low = round(to_standard(a, low, x.unit), 4) if low is not None else None
        x.ref_high = round(to_standard(a, high, x.unit), 4) if high is not None else None
    except UnitError:
        return
    x.analyte = slug
    x.flag = classify(a, x.value_std, x.ref_low, x.ref_high, person.sex, child=under_18(person.birth_date, x.collected_on))


def _file_vitals(db: Session, person: Person, vitals: list[structured.SVital], source: str,
                 origin: str | None = None) -> tuple[Counter, int]:
    """File readings a file has, never one twice: (how many of each kind are new, how many were here already).
    A day's figure from a device is the exception: a later file from the same source can correct it (today's steps
    were still counting when the last export was made)."""
    existing = {}
    same_day: set[tuple] = set()
    for v in db.scalars(select(Vital).where(Vital.person_id == person.id)):
        existing[(v.metric, v.at)] = v
        same_day.add((v.metric, v.at.astimezone(UTC).date(), v.value))
    added: Counter = Counter()
    already = 0
    for v in vitals:
        at = v.at if v.at.tzinfo else v.at.replace(tzinfo=UTC)
        here = existing.get((v.metric, at))
        if here is not None:
            if v.summary and here.source == source and (here.value, here.unit) != (v.value, v.unit):
                here.value, here.unit = v.value, v.unit
            if here.source == source and origin and not here.origin:
                here.origin = origin[:200]
            already += 1
            continue
        if v.date_only and (v.metric, at.astimezone(UTC).date(), v.value) in same_day:
            already += 1
            continue
        row = Vital(person_id=person.id, metric=v.metric, value=v.value, value2=v.value2, unit=v.unit, at=at, source=source,
                    origin=(origin or None) and origin[:200])
        db.add(row)
        existing[(v.metric, at)] = row
        added[v.metric] += 1
    return added, already


_STAMP = re.compile(r"\s+\d{4}-\d{2}-\d{2}(?:\s+\d{4})?\.json$")


def origin_of(doc: Document | None) -> str | None:
    """Where a document's readings came from, by name: the hospital a connection downloaded it from ("Example Health
    2026-01-15 0930.json" is from Example Health), or the file someone added."""
    if not doc:
        return None
    if doc.source == "smart" and _STAMP.search(doc.filename or ""):
        return _STAMP.sub("", doc.filename)
    if doc.source == "abha":
        return "ABHA record"
    return doc.filename or doc.lab_name


def _add_vitals(db: Session, person: Person, vitals: list[structured.SVital], source: str, origin: str | None = None) -> int:
    return sum(_file_vitals(db, person, vitals, source, origin)[0].values())


# How each kind of reading reads in a sentence: one, many
KIND_WORDS = {
    "weight": ("weight reading", "weight readings"), "bp": ("blood pressure reading", "blood pressure readings"),
    "heart_rate": ("resting heart rate reading", "resting heart rate readings"), "hrv": ("heart rate variability reading", "heart rate variability readings"),
    "hrv_rmssd": ("heart rate variability reading", "heart rate variability readings"), "sleep": ("day of sleep", "days of sleep"), "steps": ("day of steps", "days of steps"),
    "waist": ("waist reading", "waist readings"), "height": ("height reading", "height readings"), "body_fat": ("body fat reading", "body fat readings"),
    "glucose_home": ("glucose reading", "glucose readings"), "temperature": ("temperature reading", "temperature readings"),
    "spo2": ("oxygen reading", "oxygen readings"), "respiratory_rate": ("breathing rate reading", "breathing rate readings"),
    "skin_temp": ("skin temperature reading", "skin temperature readings"), "sleep_efficiency": ("day of sleep efficiency", "days of sleep efficiency"),
    "sleep_performance": ("Whoop sleep performance score", "Whoop sleep performance scores"), "whoop_recovery": ("Whoop recovery score", "Whoop recovery scores"),
    "whoop_strain": ("Whoop strain score", "Whoop strain scores"),
    "sleep_deep": ("night of deep sleep", "nights of deep sleep"), "sleep_rem": ("night of REM sleep", "nights of REM sleep"),
    "sleep_light": ("night of light sleep", "nights of light sleep"), "sleep_awake": ("night of time awake", "nights of time awake"),
    "sleep_need": ("Whoop sleep need", "Whoop sleep needs"), "sleep_disturbances": ("night of wake-ups", "nights of wake-ups"),
    "sleep_consistency": ("Whoop sleep consistency score", "Whoop sleep consistency scores"),
    "energy": ("day of energy burned", "days of energy burned"), "max_heart_rate": ("max heart rate", "max heart rates"),
}


def _words(n: int, one: str, many: str | None = None) -> str:
    return f"{n:,} {one if n == 1 else many or one + 's'}"


def _listed(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}"


def _when(d: date) -> str:
    return f"{d.day} {d:%b %Y}"


def _span(days: list[date]) -> str | None:
    if not days:
        return None
    first, last = min(days), max(days)
    return f"On {_when(first)}." if first == last else f"From {_when(first)} to {_when(last)}."


def _came_in(added: Counter, already: int, s: structured.Structured, days: list[date]) -> list[str]:
    """What the import's note says first: what came in, of what kinds and from when, what didn't and why."""
    lines = []
    if already and not added:
        lines.append("Nothing new: everything in it was already here.")
    if added:
        order = sorted(added, key=lambda m: list(KIND_WORDS).index(m) if m in KIND_WORDS else 99)
        lines.append("Added " + _listed([_words(added[m], *KIND_WORDS.get(m, ("reading", "readings"))) for m in order]) + ".")
    if days and (added or already):
        lines.append(_span(days))
    if already:
        lines.append(f"Already on file, so not added again: {_words(already, 'reading')}.")
    dropped = sum(s.dropped.values())
    if dropped:
        lines.append(f"Left out {_words(dropped, 'reading')} that can’t be right, such as a heart rate of 900 or a weight of 0.")
    return lines


def _file_workouts(db: Session, person: Person, s: structured.Structured) -> tuple[int, list[str]]:
    """A device's workouts into Exercise, each once (exercise.add_imported knows them by the export's own name for them).
    They're kept even while Exercise is switched off, so switching it on shows them; the note says which."""
    if not s.workouts:
        return 0, []
    from .. import exercise, sections

    new = sum(1 for w in s.workouts if exercise.add_imported(
        db, person.id, source=s.source or "import", external_id=w.external_id, kind=w.kind, day=w.day, minutes=w.minutes,
        distance=w.distance, distance_unit=w.distance_unit, started_at=w.started_at,
        **{k: getattr(w, k) for k in exercise.DETAIL}))
    lines = []
    if new:
        lines.append(f"{_words(new, 'workout')} added to Exercise." if sections.is_on(db, "exercise")
                     else f"{_words(new, 'workout')} kept; switch on Exercise in Settings to see them.")
    if len(s.workouts) > new:
        lines.append(f"Already in Exercise, so not added again: {_words(len(s.workouts) - new, 'workout')}.")
    return new, lines


def _apply_device_import(db: Session, doc: Document, person: Person, s: structured.Structured, what: str) -> None:
    """A device's readings: no name on them to check, and nothing a person needs to confirm one by one."""
    added, already = _file_vitals(db, person, s.vitals, s.source, origin_of(doc))
    lines = _came_in(added, already, s, [v.at.date() for v in s.vitals]) if s.vitals or not s.workouts else []
    new_workouts, workout_lines = _file_workouts(db, person, s)
    if not added and not already and not s.workouts:
        lines.insert(0, "Nothing in this file could be added.")
    doc.import_report = {"lines": [*lines, *workout_lines, *s.notes]}
    doc.title = f"{what} · {_words(sum(added.values()), 'new reading')}" + (f", {_words(new_workouts, 'workout')}" if new_workouts else "")
    doc.kind = "record"
    doc.method = "structured"
    doc.person_check = doc.person_check or "unknown"


def _apply_document_bundle(db: Session, doc: Document, person: Person, s: structured.Structured, source: str, dates: list[date]) -> None:
    """Whose it is matters more than for anything else that comes in whole: if that's unclear, readings and vaccinations
    wait with the document (as its lab values do) and are filed when someone says, on whoever they say."""
    days = [*dates, *(v.at.date() for v in s.vitals)]
    lines = [f"{_words(len(s.results), 'lab value')} to go through." ] if s.results else []
    held = None
    if doc.person_check == "match":
        added, already = _file_vitals(db, person, s.vitals, source, origin_of(doc))
        vaccinations = _file_vaccinations(db, person, [(n, d.isoformat() if d else None, lot) for n, d, lot in s.vaccinations])
        lines = _came_in(added, already, s, days) + lines
        if vaccinations:
            lines.append(f"Added {_words(vaccinations, 'vaccination')} to the profile.")
    else:
        count = len(s.vitals) + len(s.vaccinations)
        if count:
            held = {"source": source, "vaccinations": [[n, d.isoformat() if d else None, lot] for n, d, lot in s.vaccinations],
                    "vitals": [[v.metric, v.value, v.value2, v.unit, v.at.isoformat(), v.date_only] for v in s.vitals]}
            lines.append(f"{HOLDING} {_words(count, 'reading')}.")
        if days:
            lines.append(_span(days))
        if sum(s.dropped.values()):
            lines += _came_in(Counter(), 0, s, [])
    if s.medicines:
        names = _listed(s.medicines[:10]) + (" and more" if len(s.medicines) > 10 else "")
        lines.append(f"Medicines in this record: {names}. They aren’t added on their own, so an old prescription doesn’t look current. Add any still being taken on the Medicines page.")
    pdfs = _file_attachments(db, doc, person, s, max(dates) if dates else None)
    doc.import_report = {"lines": [*lines, *pdfs, *s.notes], **({"held": held} if held else {})}
    if s.source == "abha":
        doc.title = f"ABHA record · {s.title}" if s.title else "ABHA record"


HOLDING = "Waiting until you say whose record this is:"
MAX_ATTACHMENT = 50_000_000  # as for a file inside a ZIP
READABLE_ATTACHMENTS = {"application/pdf", "image/png", "image/jpeg", "image/tiff", "image/webp"}
_EXT = {"application/pdf": ".pdf", "image/png": ".png", "image/jpeg": ".jpg", "image/tiff": ".tif", "image/webp": ".webp"}


def _file_attachments(db: Session, doc: Document, person: Person, s: structured.Structured, coded_on: date | None) -> list[str]:
    """Each file carried in a bundle joins the normal queue to be read like any upload. The same file twice is one
    document, whichever part of the bundle it was in. When the bundle has coded values, it's dated as they are so its
    printed copy of them is seen for what it is, in build_result."""
    from .uploads import add_document

    sent = too_big = unusable = 0
    for a in s.attachments:
        if len(a.data) // 4 * 3 > MAX_ATTACHMENT:  # known before decoding it
            too_big += 1
            continue
        try:
            raw = base64.b64decode(a.data, validate=False)
        except (binascii.Error, ValueError):
            unusable += 1
            continue
        mime = storage.sniff_mime(raw, "")
        if mime not in READABLE_ATTACHMENTS:
            unusable += 1
            continue
        title = re.sub(r"[^\w .()\-]", "_", a.title or "Report")[:80]
        child = add_document(db, person.id, raw, f"{title}{_EXT[mime]}", source="abha", uploaded_by=doc.uploaded_by,
                             auto_accept=doc.auto_accept, kind=s.report_kind)
        if child:
            sent += 1
            child.collected_on = coded_on
    lines = []
    if sent:
        lines.append(f"{_words(sent, 'file')} inside it went to be read, like any report you add.")
    if too_big:
        lines.append(f"{_words(too_big, 'file')} inside it {'was' if too_big == 1 else 'were'} over 50 MB, so left out.")
    if unusable:
        lines.append(f"{_words(unusable, 'file')} inside it couldn’t be read, so left out.")
    return lines


def _file_vaccinations(db: Session, person: Person, items: list) -> int:
    have = {(p.name.lower(), p.date_from) for p in db.scalars(select(ProfileItem).where(ProfileItem.person_id == person.id, ProfileItem.kind == "vaccination"))}
    n = 0
    for name, on, lot in items:
        when = date.fromisoformat(on) if on else None
        if (name.lower(), when) in have:
            continue
        have.add((name.lower(), when))
        db.add(ProfileItem(person_id=person.id, kind="vaccination", name=name[:200], date_from=when, detail=f"Lot {lot}"[:300] if lot else None))
        n += 1
    return n


def file_what_was_held(db: Session, doc: Document) -> None:
    """Someone said whose this record is: what waited for that is filed on them."""
    report = doc.import_report or {}
    held = report.get("held")
    if not held or not doc.person_id:
        return
    person = db.get(Person, doc.person_id)
    vitals = [structured.SVital(m, value, value2, unit, datetime.fromisoformat(at), date_only=only) for m, value, value2, unit, at, only in held["vitals"]]
    added, already = _file_vitals(db, person, vitals, held["source"], origin_of(doc))
    n = _file_vaccinations(db, person, held["vaccinations"])
    lines = _came_in(added, already, structured.Structured(kind="record"), [])
    if n:
        lines.append(f"Added {_words(n, 'vaccination')} to the profile.")
    doc.import_report = {"lines": [*lines, *(ln for ln in report.get("lines", []) if not ln.startswith(HOLDING))]}


def _keep_instead(db: Session, doc: Document, data: bytes) -> None:
    """Keep this in place of what was uploaded. The upload itself goes once that's saved (see _process),
    unless another document has the same file."""
    doc._replaced = doc.sha256
    doc.sha256, doc.size = storage.store(data), len(data)


def _open_zip(path: Path) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(path)
    except zipfile.BadZipFile as e:
        raise structured.UnreadableFile("This ZIP file is damaged or incomplete, so it couldn’t be read. Download it again and add the new file.") from e


def _process_zip(db: Session, doc: Document, person: Person, path: Path) -> None:
    try:
        with _open_zip(path) as z:
            _read_zip(db, doc, person, z)
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError, zlib.error) as e:
        # A member that won't open: encrypted, an unknown compression, or cut short
        log.info("couldn't read a ZIP: %s", type(e).__name__)  # never its names
        raise structured.UnreadableFile("This ZIP file couldn’t be opened. It may be damaged or password protected. Download it again and add the new file.") from e


def _read_zip(db: Session, doc: Document, person: Person, z: zipfile.ZipFile) -> None:
    from .uploads import add_document

    apple_xml, clinical = structured.apple_zip_members(z)
    doc.kind = "record"
    if apple_xml:
        with z.open(apple_xml) as f:
            s = structured.parse_apple_export_xml(f)
        n = _add_vitals(db, person, s.vitals, source="apple", origin=origin_of(doc))
        doc.title = f"Apple Health export · {_words(n, 'reading')}"
        learned = learned_aliases(db)
        for name in clinical:
            try:
                _apply_structured(db, doc, person, structured.parse_fhir(z.read(name)), learned)
            except (ValueError, KeyError):
                continue
        doc.method = "structured"
        doc.person_check = doc.person_check or "unknown"
        return
    database = health_connect.member(z)
    if database:
        with z.open(database) as f:
            _apply_device_import(db, doc, person, health_connect.parse_stream(f, database.file_size), "Health Connect export")
        return
    found = whoop.members(z)
    if found:
        _apply_device_import(db, doc, person, whoop.parse_zip(z, found), "Whoop export")
        trimmed = whoop.without_journal(z, found)
        if trimmed:
            _keep_instead(db, doc, trimmed)
        return
    # anything else: each readable member becomes its own document
    children = usable = 0
    for info in z.infolist():
        if info.is_dir() or info.file_size == 0 or info.file_size > 50_000_000:
            continue
        name = info.filename
        low = name.lower()
        if "__macosx" in low or low.endswith((".xsl", ".css", ".htm", ".html", ".txt")) or "/." in name:
            continue
        if not low.endswith((".pdf", ".xml", ".json", ".png", ".jpg", ".jpeg", ".csv")):
            continue
        if low.endswith("metadata.xml"):
            continue
        usable += 1
        child = add_document(db, person.id, z.read(info), name.rsplit("/", 1)[-1], source="zip",
                             uploaded_by=doc.uploaded_by, auto_accept=doc.auto_accept)
        if child:
            children += 1
    if not usable:
        raise structured.UnreadableFile("Nothing in this ZIP is something TabberHealth can read, so nothing was added.")
    # A portal's summary downloaded again is a new ZIP around the same files: say they're already here, not "0 files".
    already = usable - children
    if not children:
        doc.title = f"{doc.filename} · already in this record"
    elif already:
        doc.title = f"{doc.filename} · {_words(children, 'new file')}, {already} already in this record"
    else:
        doc.title = f"{doc.filename} · {_words(children, 'file')}"
    doc.method = "zip"
    doc.status = "done"


def _process_csv(db: Session, doc: Document, person: Person, data: bytes, learned: dict[str, str]) -> None:
    import csv

    rows = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig", "replace"))))
    keys = {k.lower().strip(): k for k in (rows[0].keys() if rows else [])}

    def col(row: dict, *names: str) -> str | None:
        for n in names:
            if n in keys:
                return (row.get(keys[n]) or "").strip() or None
        return None

    doc.method = "csv"
    dates: list[date] = []
    for row in rows:
        test = col(row, "test", "name", "analyte", "marker")
        if not test:
            continue
        v, vt = parse_value(col(row, "value", "result"))
        rtext = col(row, "range", "reference", "reference range", "ref")
        lo, hi = parse_range(rtext)
        c = Candidate(test, v, vt, col(row, "unit", "units"), lo, hi, rtext, None, None, "rules",
                      on=parse_date(col(row, "date", "collected", "collected_on")), lab=col(row, "lab"))
        res = build_result(db, person, doc, c, learned=learned, pages=None, rule_hits={})
        if res:
            db.add(res)
        if c.on:
            dates.append(c.on)
    if not doc.collected_on and dates:
        doc.collected_on = max(dates)  # the report's place on the Timeline: when its tests were, not when it was added


def _to_png(data: bytes) -> bytes:
    from PIL import Image, ImageOps
    from pillow_heif import register_heif_opener

    register_heif_opener()  # iPhone photos are HEIC by default
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    img.thumbnail((2400, 2400))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def now() -> datetime:
    return datetime.now(UTC)


# ---------------------------------------------------------------- when the vocabulary changes

VOCABULARY_KEY = "vocabulary"
MATCHER_VERSION = 2  # raise when the matching itself changes (catalog.canon, match_common), not only the lists


def vocabulary_version() -> str:
    import hashlib

    from ..analytes import CATALOG_PATH, LOINC_PATH

    h = hashlib.sha256(str(MATCHER_VERSION).encode())
    for p in (CATALOG_PATH, LOINC_PATH):
        if p.exists():
            h.update(p.read_bytes())
    return h.hexdigest()[:16]


def rematch_unknown(db: Session) -> int:
    """Results filed before TabberHealth knew their test's name, named now if it does: converted, ranged and judged
    as a new reading would be. Rejected ones stay as they are. What a person confirmed stays confirmed: only the name
    is added. Also clears what LabCorp's lab code ("01" after each name) made look like a disagreement on its reports."""
    cat = catalog()
    learned = learned_aliases(db)
    named = 0
    for r in db.scalars(select(LabResult).where(LabResult.analyte.is_(None), LabResult.value.is_not(None), LabResult.status != "rejected")):
        slug = cat.match(r.printed_name, learned) or cat.match_by_unit(r.printed_name, r.unit) or cat.match_common(r.printed_name)
        a = cat.get(slug)
        if not a:
            continue
        issues = [i for i in (r.issues or []) if i.get("code") not in ("unmapped", "new_name", "unit_unknown")]
        lo, hi = parse_range(r.ref_text)
        try:
            r.value_std = round(to_standard(a, r.value, r.unit), 4)
            r.unit_std = (norm_unit(r.unit) or a.unit or None) if a.loose else a.unit
            r.ref_low = round(to_standard(a, lo, r.unit), 4) if lo is not None else None
            r.ref_high = round(to_standard(a, hi, r.unit), 4) if hi is not None else None
        except UnitError:
            issues.append({"code": "unit_unknown", "unit": r.unit, "text": ISSUE_TEXT["unit_unknown"].format(unit=r.unit)})
        r.analyte, r.issues = slug, issues
        person = db.get(Person, r.person_id)
        r.flag = classify(a, r.value_std, r.ref_low, r.ref_high, person.sex if person else None,
                          child=under_18(person.birth_date, r.collected_on) if person else False)
        named += 1
    # LabCorp's "01": a report where the rules read 1 for many values against the AI's reading of them.
    by_doc: dict = {}
    for r in db.scalars(select(LabResult).where(LabResult.status == "pending")):
        if any(i.get("code") == "rules_disagree" and str(i.get("other")) in ("1", "01") for i in (r.issues or [])):
            by_doc.setdefault(r.document_id, []).append(r)
    for rows in by_doc.values():
        if len(rows) >= 5:
            for r in rows:
                r.issues = [i for i in r.issues if not (i.get("code") == "rules_disagree" and str(i.get("other")) in ("1", "01"))]
                r.confidence = min(0.93, (r.confidence or 0.6) + 0.3)
    db.commit()
    return named


def vocabulary_check(db: Session) -> None:
    """From the worker, every 30 seconds: once after each new vocabulary, look again at what wasn't named."""
    v = vocabulary_version()
    s = db.get(Setting, VOCABULARY_KEY)
    if s and isinstance(s.value, dict) and s.value.get("version") == v:
        return
    n = rematch_unknown(db)
    db.merge(Setting(key=VOCABULARY_KEY, value={"version": v, "named": n, "at": datetime.now(UTC).isoformat()}))
    db.commit()
    log.info("vocabulary %s: %d results named that weren't before", v, n)


ORIGINS_KEY = "vital_origins"


def name_vital_origins(db: Session) -> int:
    """Once: readings filed before each kept where it came from by name. A hospital connection's readings are found
    again in the downloads it kept (each named for its hospital); a connection's other readings take its name; and one
    typed in keeps no name, which the page shows as typed in."""
    from ..models import Connection

    s = db.get(Setting, ORIGINS_KEY)
    if s and isinstance(s.value, dict) and s.value.get("done"):
        return 0
    named = 0
    for doc in db.scalars(select(Document).where(Document.source == "smart", Document.person_id.is_not(None))):
        origin = origin_of(doc)
        if not origin or not (doc.filename or "").endswith(".json"):
            continue
        try:
            parsed = structured.parse_fhir(storage.read(doc.sha256))
        except Exception:  # a download that can't be read again: its readings stay as they are
            continue
        for v in parsed.vitals:
            at = v.at if v.at.tzinfo else v.at.replace(tzinfo=UTC)
            for row in db.scalars(select(Vital).where(Vital.person_id == doc.person_id, Vital.metric == v.metric, Vital.at == at,
                                                      Vital.origin.is_(None), Vital.source != "manual")):
                row.origin = origin[:200]
                named += 1
    for conn in db.scalars(select(Connection).where(Connection.service.in_(["whoop", "wyze"]))):
        for row in db.scalars(select(Vital).where(Vital.person_id == conn.person_id, Vital.source == conn.service, Vital.origin.is_(None))):
            row.origin = conn.name[:200]
            named += 1
    db.merge(Setting(key=ORIGINS_KEY, value={"done": True, "named": named, "at": datetime.now(UTC).isoformat()}))
    db.commit()
    log.info("named where %d earlier readings came from", named)
    return named
