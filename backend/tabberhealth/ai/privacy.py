"""Hiding who you are from an AI outside the house.

When the AI is a cloud service (or anywhere off this network), TabberHealth can
send it what a question needs, the values, without what identifies the
person: names (theirs and the family's), birth date and exact age, contact
details, record numbers, and the names of labs and doctors. Labs and doctors
become "Lab 1", "Doctor 1" on the way out and are put back in the answer.

This makes what the provider stores far harder to tie to a person. It is not
anonymity: the provider still knows the account the API key belongs to, the
address requests come from, and the health values themselves.

Household settings (Setting "ai_privacy"):
- hide_identity: shield questions and answers (default on);
- reports: "local" never sends report pages to an outside AI (read here, with
  the built-in rules); "redacted" sends page text with identifiers removed;
- confirm: ask before each question goes out (default on).
"""

from __future__ import annotations

import re
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..calc import age_on
from ..models import (
    Account,
    Document,
    ImagingStudy,
    LabResult,
    Medication,
    Person,
    ProfileItem,
    Setting,
    Visit,
)
from . import providers
from .llm import LLMConfig

DEFAULTS = {"hide_identity": True, "reports": "local", "confirm": True}

# Tools that hand over free text a person wrote, how they feel, or a whole page: never to an outside AI.
WITHHELD_TOOLS = {"cycle", "imaging", "journal", "search_documents", "wellbeing"}


def load(db: Session) -> dict:
    s = db.get(Setting, "ai_privacy")
    v = s.value if s and isinstance(s.value, dict) else {}
    return {**DEFAULTS, **{k: v[k] for k in DEFAULTS if k in v}}


def save(db: Session, values: dict) -> dict:
    cur = load(db)
    cur.update({k: values[k] for k in DEFAULTS if values.get(k) is not None})
    if cur["reports"] not in ("local", "redacted"):
        cur["reports"] = "local"
    db.merge(Setting(key="ai_privacy", value=cur))
    db.commit()
    return cur


def outside(cfg: LLMConfig) -> bool:
    """Whether this AI is outside the house. An address that can't be told
    apart counts as outside: better one confirmation too many."""
    if not cfg.enabled:
        return False
    p = providers.get(cfg.provider)
    if p and p.where == "cloud":
        return True
    if providers.cloud_model(cfg.model) or providers.cloud_model(cfg.vision_model):
        return True
    return providers.is_local_url(cfg.base_url) is not True


def age_band(birth: date | None) -> str | None:
    if not birth:
        return None
    a = age_on(birth, date.today())
    return "a child" if a < 13 else "a teenager" if a < 20 else f"in their {a // 10 * 10}s"


# Record numbers and contact details, by the words that introduce them, plus phone numbers and emails.
_ID_LABEL = re.compile(r"(?i)\b(patient\s*id|mrn|uhid|reg(?:istration)?\.?\s*no\.?|lab\s*no\.?|sample\s*id|accession(?:\s*no\.?)?|"
                       r"barcode|visit\s*id|policy\s*no\.?|aadhaar|ssn)\s*[:#.]?\s*[A-Za-z0-9\-/]+")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_PHONE = re.compile(r"\+\d[\d\s\-()]{7,}\d|\b\d{3}[\s\-]\d{3}[\s\-]\d{4}\b|\b\d{5}\s\d{5}\b")


def _first(name: str) -> str:
    """The first name in "Alex Jordan Example" or "EXAMPLE, ALEX J"."""
    parts = [w for w in re.split(r"[\s,]+", name.strip()) if w]
    if "," in name and len(parts) > 1:
        return parts[1]
    return parts[0] if parts else ""


def _phrase(s: str) -> re.Pattern:
    return re.compile(r"(?<![\w])" + r"[\s,.]+".join(re.escape(w) for w in s.split()) + r"(?![\w])", re.I)


class Shield:
    """What to take out of everything sent about one person, and how to put
    labs and doctors back into the answer."""

    def __init__(self, db: Session, person: Person, account: Account | None = None) -> None:
        self.person = person
        swaps: list[tuple[str, str]] = []
        words: list[tuple[str, str]] = []  # first names on their own: only in what people type (see text)
        own = {person.name, person.full_name, *(person.other_names or [])}
        for n in filter(None, own):
            swaps.append((n, "the person"))
        words += [(_first(n), "the person") for n in filter(None, own)]
        for p in db.scalars(select(Person).where(Person.id != person.id)):
            for n in filter(None, {p.name, p.full_name, *(p.other_names or [])}):
                swaps.append((n, "a relative"))
                words.append((_first(n), "a relative"))
        if account:
            swaps.append((account.display_name, "the user"))
        self.labs: dict[str, str] = {}
        self.doctors: dict[str, str] = {}
        labs = set(db.scalars(select(LabResult.lab_name).where(LabResult.person_id == person.id, LabResult.lab_name.is_not(None))))
        labs |= set(db.scalars(select(Document.lab_name).where(Document.person_id == person.id, Document.lab_name.is_not(None))))
        labs |= set(db.scalars(select(ImagingStudy.facility).where(ImagingStudy.person_id == person.id, ImagingStudy.facility.is_not(None))))
        for i, lab in enumerate(sorted(filter(None, labs)), 1):
            self.labs[lab] = f"Lab {i}"
        docs = set(db.scalars(select(Visit.provider).where(Visit.person_id == person.id)))
        docs |= set(db.scalars(select(Medication.prescriber).where(Medication.person_id == person.id, Medication.prescriber.is_not(None))))
        docs |= set(db.scalars(select(Document.ordering_doctor).where(Document.person_id == person.id,
                                                                      Document.ordering_doctor.is_not(None))))
        docs |= set(db.scalars(select(Document.performed_by).where(Document.person_id == person.id, Document.performed_by.is_not(None))))
        docs |= set(db.scalars(select(ImagingStudy.ordered_by).where(ImagingStudy.person_id == person.id, ImagingStudy.ordered_by.is_not(None))))
        docs |= set(db.scalars(select(ImagingStudy.performed_by).where(ImagingStudy.person_id == person.id, ImagingStudy.performed_by.is_not(None))))
        docs |= set(db.scalars(select(Visit.referred_by).where(Visit.person_id == person.id, Visit.referred_by.is_not(None))))
        docs |= set(db.scalars(select(ProfileItem.diagnosed_by).where(ProfileItem.person_id == person.id, ProfileItem.diagnosed_by.is_not(None))))
        for i, d in enumerate(sorted(filter(None, docs)), 1):
            self.doctors[d] = f"Doctor {i}"
        for p in db.scalars(select(ProfileItem).where(ProfileItem.person_id == person.id, ProfileItem.kind == "contact")):
            for n in filter(None, (p.name, p.detail)):
                swaps.append((n, "a contact"))
        swaps += list(self.labs.items()) + list(self.doctors.items())
        # Longest first, so "Dr Morgan Demo" goes before "Morgan".
        self._swaps = [(_phrase(a), b) for a, b in sorted(swaps, key=lambda x: len(x[0]), reverse=True) if len(a.strip()) >= 3]
        self._words = [(_phrase(a), b) for a, b in set(words) if a and len(a) >= 3]
        self._back = {v: k for k, v in {**self.labs, **self.doctors}.items()}

    def describe(self) -> str:
        """Who the answer is about, without saying who."""
        p = self.person
        bits = [b for b in ({"male": "male", "female": "female"}.get(p.sex or ""), age_band(p.birth_date)) if b]
        return "the person" + (f" ({', '.join(bits)})" if bits else "")

    def text(self, s: str, typed: bool = False) -> str:
        """Identifiers out of a text. `typed`: something a person wrote (a
        question), where a first name on its own is also taken out; in record
        data a lone word like a surname could be part of a test name."""
        # Contact details and record numbers first, while they are still whole ("alex@example.com").
        s = _ID_LABEL.sub(lambda m: m.group(1) + ": [removed]", s)
        s = _EMAIL.sub("[email]", s)
        s = _PHONE.sub("[phone]", s)
        for pat, repl in self._swaps:
            s = pat.sub(repl, s)
        if typed:
            for pat, repl in self._words:
                s = pat.sub(repl, s)
        if self.person.birth_date:
            for form in _date_forms(self.person.birth_date):
                s = re.sub(re.escape(form), "[birth date]", s, flags=re.I)
        return s

    def obj(self, o):
        """Tool output, with the same things taken out. An exact age becomes a band."""
        if isinstance(o, dict):
            out = {}
            for k, v in o.items():
                if k == "age" and isinstance(v, int):
                    out[k] = age_band(self.person.birth_date)
                elif k in ("lab", "lab_name", "facility") and isinstance(v, str):
                    out[k] = self.labs.get(v) or self.text(v)
                elif k in ("provider", "prescriber", "ordering_doctor", "ordered_by", "performed_by", "referred_by", "diagnosed_by") and isinstance(v, str):
                    out[k] = self.doctors.get(v) or self.text(v)
                else:
                    out[k] = self.obj(v)
            return out
        if isinstance(o, list):
            return [self.obj(v) for v in o]
        return self.text(o) if isinstance(o, str) else o

    def restore(self, answer: str) -> str:
        """Put real names back for whoever reads the answer here: the person's,
        and the labs' and doctors'."""
        for placeholder, real in sorted(self._back.items(), key=lambda x: len(x[0]), reverse=True):
            answer = re.sub(rf"\b{re.escape(placeholder)}\b", real, answer)
        return re.sub(r"\b[Tt]he person\b", self.person.name, answer)


def _date_forms(d: date) -> list[str]:
    """How a birth date may be printed."""
    mon = d.strftime("%b")
    return [d.isoformat(), d.strftime("%d/%m/%Y"), d.strftime("%m/%d/%Y"), d.strftime("%d-%m-%Y"), d.strftime("%m-%d-%Y"),
            d.strftime("%d.%m.%Y"), f"{d.day} {mon} {d.year}", f"{d.day:02d} {mon} {d.year}", f"{mon} {d.day}, {d.year}",
            d.strftime("%d %B %Y"), d.strftime("%B %d, %Y"), d.strftime("%d-%b-%Y")]


# Report lines that carry who the patient is: their value is removed before a page goes out.
# A birth date too: the household's are taken out by value, but only for whose record it's on, and a shared
# report starts on the record on screen, which needn't be whose it is.
_HEADER_LINE = re.compile(r"(?im)^(.*?\b(?:patient(?:\s*name)?|name|address|addr|mobile|phone|tel|e-?mail|ref\.?\s*by|referred\s*by|"
                          r"ordering\s*physician|consultant|doctor|d\.?o\.?b\.?|date\s*of\s*birth|birth\s*date)\b\s*[:\-])[^\n]*$")


def redact_report(page: str, shield: Shield) -> str:
    """A report page as it may go to an outside AI: the results, without the
    patient's identity, contact details, record numbers or doctor."""
    page = _HEADER_LINE.sub(lambda m: m.group(1) + " [removed]", page)
    return shield.text(page)
