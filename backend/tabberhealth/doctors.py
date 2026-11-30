"""Every doctor and clinic a person has dealt with, and what connects each one to their record.

Nothing here is a second copy. Each connection is a name already on a record: who a visit was with, who ordered or did
a test, who prescribed a medicine, who diagnosed a condition, who referred them. The page is worked out from those when
it's opened, so correcting a record corrects the page, and each line can link back to where it came from.

Connections are printed, sent by a hospital or made by hand, and never worked out. Two spellings count as one name only
when they differ in capitals, spaces or punctuation. "Dr. A. Rao" and "Anil Rao MD" stay apart until someone says they're
the same person (DoctorMerge), and that can be undone. Whether a person is at a clinic isn't claimed either: a line says
which clinic that record names, and no more.
"""

from __future__ import annotations

import unicodedata
import uuid
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from .ingest.imaging import study_name
from .models import (
    ConnectionItem,
    DoctorMerge,
    Document,
    ImagingStudy,
    Medication,
    Person,
    ProfileItem,
    Visit,
)

DOCTOR, CLINIC = "doctor", "clinic"
_NOT_A_NAME = {"self", "na", "n a", "nil", "none", "unknown", "not printed", "not available", "not known"}
_NOT_FILED = ("queued", "processing", "failed", "duplicate")
_WHOSE_UNSURE = ("mismatch", "unknown")


def name_key(name: str | None) -> str:
    """A name with its capitals, spacing and punctuation set aside, and nothing else. Marks stay: in Hindi they're vowels."""
    kept = "".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in unicodedata.normalize("NFC", name or "").casefold())
    return " ".join(kept.split())[:200]


def _is_name(key: str) -> bool:
    return bool(key) and key not in _NOT_A_NAME and any(c.isalpha() for c in key)


def _iso(d: date | datetime | str | None) -> str | None:
    if isinstance(d, datetime):
        return d.date().isoformat()
    return d.isoformat() if isinstance(d, date) else d


@dataclass
class Fact:
    kind: str  # doctor | clinic
    name: str
    role: str  # visit | upcoming | referred | referred_to | ordered | performed | prescribed | diagnosed | care_team | at
    what: str
    on: date | datetime | str | None
    record: dict | None = None  # {"type": visit | scan | report | medicine | diagnosis, "id": ...}; None if nothing here to open
    to_check: bool = False
    place: str | None = None  # the clinic this record names
    address: str | None = None
    ordered_on: date | str | None = None
    follow_up: list[str] | None = None
    came_from: str | None = None  # the hospital, for what has no page of its own here


def _report_facts(what: str, record: dict, on, to_check: bool, ordered_by, performed_by, clinic, address, ordered_on, follow_up=None) -> Iterator[Fact]:
    follow = [follow_up] if follow_up else None
    if ordered_by:
        yield Fact(DOCTOR, ordered_by, "ordered", what, on, record, to_check, clinic, ordered_on=ordered_on)
    if performed_by:
        yield Fact(DOCTOR, performed_by, "performed", what, on, record, to_check, clinic, follow_up=follow)
    if clinic:
        yield Fact(CLINIC, clinic, "at", what, on, record, to_check, address=address)


def _facts(db: Session, pid: uuid.UUID, sensitive: bool, now: datetime) -> Iterator[Fact]:
    for v in db.scalars(select(Visit).where(Visit.person_id == pid)):
        rec = {"type": "visit", "id": str(v.id)}
        what = v.reason or v.specialty or "Visit"
        yield Fact(DOCTOR, v.provider, "upcoming" if v.at > now else "visit", what, v.at, rec,
                   follow_up=[f["text"] for f in v.followups or [] if f.get("text")] or None)
        if v.referred_by:
            yield Fact(DOCTOR, v.referred_by, "referred", f"To {v.provider}", v.at, rec)
    docs = {d.id: d for d in db.scalars(select(Document).where(Document.person_id == pid))}
    with_study = set()
    for s in db.scalars(select(ImagingStudy).where(ImagingStudy.person_id == pid)):
        d = docs.get(s.document_id)
        with_study.add(s.document_id)
        if d and (d.person_check in _WHOSE_UNSURE or d.status in _NOT_FILED):
            continue  # it may be someone else's, and then so are the names on it
        what = " · ".join(x for x in (study_name(s), s.body_part) if x)
        yield from _report_facts(what, {"type": "scan", "id": str(s.id)}, s.studied_on, s.details_checked_at is None, s.ordered_by, s.performed_by,
                                 s.facility, s.clinic_address, s.ordered_on, s.follow_up)
    for d in docs.values():
        if d.id in with_study or d.person_check in _WHOSE_UNSURE or d.status in _NOT_FILED:
            continue
        yield from _report_facts(d.title or d.filename, {"type": "report", "id": str(d.id)}, d.collected_on, d.details_checked_at is None, d.ordering_doctor,
                                 d.performed_by, d.lab_name, d.clinic_address, d.ordered_on)
    for m in db.scalars(select(Medication).where(Medication.person_id == pid, Medication.prescriber.is_not(None))):
        yield Fact(DOCTOR, m.prescriber, "prescribed", " ".join(x for x in (m.name, m.dose) if x), m.started_on, {"type": "medicine", "id": str(m.id)})
    for i in db.scalars(select(ProfileItem).where(ProfileItem.person_id == pid, ProfileItem.kind == "condition", ProfileItem.diagnosed_by.is_not(None))):
        if sensitive or not i.sensitive:
            yield Fact(DOCTOR, i.diagnosed_by, "diagnosed", i.name, i.date_from, {"type": "diagnosis", "id": str(i.id)})
    for item in db.scalars(select(ConnectionItem).where(ConnectionItem.person_id == pid, ConnectionItem.people.is_not(None))):
        yield from _sent_by_hospital(item.people)


def _sent_by_hospital(p: dict) -> Iterator[Fact]:
    """A hospital's record with no page of its own here, such as a report whose values are on Labs."""
    what, on, source, org = p.get("what") or "Report", p.get("on"), p.get("from"), p.get("org")
    role = {"visit": "visit", "care_team": "care_team", "referral": "referred_to"}.get(p.get("kind"), "performed")
    asked = "referred" if p.get("kind") == "referral" else "ordered"  # who referred them, and to whom
    for name in p.get("did") or []:
        yield Fact(DOCTOR, name, role, what, on, place=org, came_from=source)
    for name in p.get("ordered") or []:
        yield Fact(DOCTOR, name, asked, what, on, place=org, ordered_on=p.get("ordered_on"), came_from=source)
    if org:
        yield Fact(CLINIC, org, "at", what, on, came_from=source)


def _entry(f: Fact) -> dict:
    return {"role": f.role, "what": f.what, "on": _iso(f.on), "record": f.record, "to_check": f.to_check, "place": f.place,
            "ordered_on": _iso(f.ordered_on), "follow_up": f.follow_up or [], "from": f.came_from}


def _merges(db: Session, pid: uuid.UUID) -> dict[tuple[str, str], str]:
    return {(m.kind, m.name_key): m.into_key for m in db.scalars(select(DoctorMerge).where(DoctorMerge.person_id == pid))}


def _groups(facts: list[Fact], merges: dict[tuple[str, str], str]) -> list[dict]:
    by: dict[tuple[str, str], list[tuple[str, Fact]]] = {}
    for f in facts:
        key = name_key(f.name)
        if _is_name(key):
            by.setdefault((f.kind, merges.get((f.kind, key), key)), []).append((key, f))
    out = []
    for (kind, root), rows in by.items():
        spellings: dict[str, Counter] = {}
        for key, f in rows:
            spellings.setdefault(key, Counter())[f.name.strip()] += 1
        printed = {key: c.most_common(1)[0][0] for key, c in spellings.items()}
        entries = sorted((f for _, f in rows), key=lambda f: _iso(f.on) or "", reverse=True)
        dated = [e for e in entries if e.on]
        out.append({"kind": kind, "key": root, "name": printed.get(root) or next(iter(printed.values())),
                    "names": [{"key": k, "name": n, "merged": k != root} for k, n in sorted(printed.items(), key=lambda x: x[0] != root)],
                    "last_on": _iso(dated[0].on) if dated else None, "address": next((f.address for f in entries if f.address), None),
                    "to_check": any(f.to_check for f in entries), "entries": [_entry(f) for f in entries]})
    return sorted(out, key=lambda g: (g["last_on"] or "", g["name"]), reverse=True)


def _not_connected(db: Session, pid: uuid.UUID, sensitive: bool) -> list[dict]:
    """What has no doctor against it yet, for someone to connect by hand."""
    out = [{"type": "diagnosis", "id": str(i.id), "label": i.name, "on": _iso(i.date_from)}
           for i in db.scalars(select(ProfileItem).where(ProfileItem.person_id == pid, ProfileItem.kind == "condition", ProfileItem.diagnosed_by.is_(None)))
           if sensitive or not i.sensitive]
    out += [{"type": "medicine", "id": str(m.id), "label": " ".join(x for x in (m.name, m.dose) if x), "on": _iso(m.started_on)}
            for m in db.scalars(select(Medication).where(Medication.person_id == pid, Medication.prescriber.is_(None), Medication.kind == "rx"))]
    studies = list(db.scalars(select(ImagingStudy).where(ImagingStudy.person_id == pid)))
    out += [{"type": "scan", "id": str(s.id), "label": " · ".join(x for x in (study_name(s), s.body_part) if x), "on": _iso(s.studied_on)} for s in studies if not s.ordered_by]
    have_study = {s.document_id for s in studies}
    out += [{"type": "report", "id": str(d.id), "label": d.title or d.filename, "on": _iso(d.collected_on)}
            for d in db.scalars(select(Document).where(Document.person_id == pid, Document.ordering_doctor.is_(None), Document.status.not_in(_NOT_FILED)))
            if d.id not in have_study and d.person_check not in _WHOSE_UNSURE]
    return out


def history(db: Session, person: Person, sensitive: bool, now: datetime) -> dict:
    groups = _groups(list(_facts(db, person.id, sensitive, now)), _merges(db, person.id))
    return {"doctors": [g for g in groups if g["kind"] == DOCTOR], "clinics": [g for g in groups if g["kind"] == CLINIC],
            "not_connected": _not_connected(db, person.id, sensitive)}


def merge(db: Session, pid: uuid.UUID, kind: str, key: str, into: str) -> None:
    """Someone says these are the same. Whatever was already under `key` moves with it, so there's only ever one step."""
    merges = _merges(db, pid)
    if (kind, into) in merges:
        into = merges[(kind, into)]
    if key == into:
        return
    for m in db.scalars(select(DoctorMerge).where(DoctorMerge.person_id == pid, DoctorMerge.kind == kind, DoctorMerge.into_key == key)):
        m.into_key = into
    db.merge(DoctorMerge(person_id=pid, kind=kind, name_key=key, into_key=into))


def unmerge(db: Session, pid: uuid.UUID, kind: str, key: str) -> bool:
    row = db.get(DoctorMerge, (pid, kind, key))
    if row:
        db.delete(row)
    return bool(row)
