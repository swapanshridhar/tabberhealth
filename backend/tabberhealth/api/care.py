"""A person's care team and how to reach them: their primary care doctor and the others they see regularly (a dentist,
an eye doctor...), their own address, phone and email, and their pharmacy. Always on, unlike Paperwork.

The care team is a history. Each doctor has the day they started and, once they've stopped, their last day. A person has
one primary care doctor at a time: a new one gives the last one an end date, and both stay. The others can be several."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import audit, current_account, require_person
from ..db import get_db
from ..models import Account, CareProvider, Person

router = APIRouter(prefix="/api/people/{pid}/care")

ROLES = {
    "primary_care": "Primary care doctor",
    "dentist": "Dentist",
    "eye": "Eye doctor",
    "obgyn": "OB-GYN",
    "pediatrician": "Pediatrician",
    "specialist": "Specialist",
    "therapist": "Therapist or counsellor",
    "other": "Other",
}
Role = Literal["primary_care", "dentist", "eye", "obgyn", "pediatrician", "specialist", "therapist", "other"]
Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]
CONTACT = ("home_address", "phone", "email", "pharmacy_name", "pharmacy_phone", "pharmacy_address")


def current(c: CareProvider, today: date | None = None) -> bool:
    today = today or datetime.now().date()
    return not (c.until and c.until < today)


def provider(c: CareProvider) -> dict:
    return {"id": str(c.id), "role": c.role, "role_name": ROLES.get(c.role, "Other"), "name": c.name, "practice": c.practice,
            "specialty": c.specialty, "phone": c.phone, "address": c.address, "notes": c.notes,
            "since": c.since.isoformat() if c.since else None, "until": c.until.isoformat() if c.until else None,
            "current": current(c)}


def contact(p: Person) -> dict:
    return {k: getattr(p, k) for k in CONTACT}


def team(db: Session, pid: uuid.UUID) -> list[CareProvider]:
    """Current first (primary care first among them), then past, newest first."""
    rows = list(db.scalars(select(CareProvider).where(CareProvider.person_id == pid)))
    order = list(ROLES)
    return sorted(rows, key=lambda c: (not current(c), order.index(c.role) if c.role in order else 99,
                                       -(c.since or date.min).toordinal(), c.created_at or datetime.min))


def primary(db: Session, pid: uuid.UUID) -> CareProvider | None:
    return next((c for c in team(db, pid) if c.role == "primary_care" and current(c)), None)


class ProviderIn(BaseModel):
    role: Role = "primary_care"
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    practice: Text | None = None
    specialty: Text | None = None
    phone: Text | None = None
    address: Text | None = None
    notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = None
    since: date | None = None
    until: date | None = None


class ProviderPatch(BaseModel):
    role: Role | None = None
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] | None = None
    practice: Text | None = None
    specialty: Text | None = None
    phone: Text | None = None
    address: Text | None = None
    notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = None
    since: date | None = None
    until: date | None = None


class ContactIn(BaseModel):
    home_address: Text | None = None
    phone: Text | None = None
    email: Text | None = None
    pharmacy_name: Text | None = None
    pharmacy_phone: Text | None = None
    pharmacy_address: Text | None = None


def _dates(since: date | None, until: date | None) -> None:
    if since and until and until < since:
        raise HTTPException(422, "They can’t stop before they started.")


@router.get("")
def get_care(pid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    p = require_person(db, acc, pid)
    return {"providers": [provider(c) for c in team(db, pid)], "contact": contact(p), "roles": ROLES}


@router.post("")
def add_provider(pid: uuid.UUID, body: ProviderIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """A new primary care doctor takes over from the current one, who stays, with their last day the day before."""
    require_person(db, acc, pid, edit=True)
    _dates(body.since, body.until)
    vals = {k: (v or None) if isinstance(v, str) else v for k, v in body.model_dump().items()}
    c = CareProvider(person_id=pid, **vals)
    ended = None
    if body.role == "primary_care" and not body.until:
        old = primary(db, pid)
        if old:
            starts = body.since or datetime.now().date()
            old.until = max(starts - timedelta(days=1), old.since or date.min)
            ended = provider(old)
    db.add(c)
    audit(db, acc, pid, "care.add", role=body.role)
    db.commit()
    return {"provider": provider(c), "ended": ended}


def _get(db: Session, pid: uuid.UUID, cid: uuid.UUID) -> CareProvider:
    c = db.get(CareProvider, cid)
    if not c or c.person_id != pid:
        raise HTTPException(404, "No such doctor")
    return c


@router.patch("/{cid}")
def edit_provider(pid: uuid.UUID, cid: uuid.UUID, body: ProviderPatch, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    require_person(db, acc, pid, edit=True)
    c = _get(db, pid, cid)
    for k, v in body.model_dump(exclude_unset=True).items():
        if k == "name" and not v:
            continue
        setattr(c, k, (v or None) if isinstance(v, str) else v)
    _dates(c.since, c.until)
    audit(db, acc, pid, "care.edit")
    db.commit()
    return provider(c)


@router.delete("/{cid}")
def remove_provider(pid: uuid.UUID, cid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """For one added by mistake. Someone they stopped seeing is ended, not removed, so the history stays."""
    require_person(db, acc, pid, edit=True)
    db.delete(_get(db, pid, cid))
    audit(db, acc, pid, "care.remove")
    db.commit()
    return {"ok": True}


@router.put("/contact")
def put_contact(pid: uuid.UUID, body: ContactIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """Only what was sent changes; an empty value clears it."""
    p = require_person(db, acc, pid, edit=True)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(p, k, v or None)
    audit(db, acc, pid, "care.contact")
    db.commit()
    return contact(p)
