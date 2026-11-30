"""A person's doctors and clinics: what connects each to the record, merging names by hand, and connecting by hand."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import doctors
from ..auth import audit, current_account, require_person
from ..db import get_db
from ..models import Account, Document, Grant, ImagingStudy, Medication, ProfileItem, Role

router = APIRouter(prefix="/api/people/{pid}/doctors")

Kind = Literal["doctor", "clinic"]
Thing = Literal["diagnosis", "medicine", "report", "scan"]


def _sensitive_ok(db: Session, acc: Account, pid: uuid.UUID) -> bool:
    g = db.get(Grant, (acc.id, pid))
    return bool(g and (g.role == Role.self_ or g.share_sensitive))


@router.get("")
def list_doctors(pid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    person = require_person(db, acc, pid)
    return doctors.history(db, person, _sensitive_ok(db, acc, pid), datetime.now(UTC))


class MergeIn(BaseModel):
    kind: Kind
    key: str = Field(min_length=1, max_length=200)
    into: str = Field(min_length=1, max_length=200)


class UnmergeIn(BaseModel):
    kind: Kind
    key: str = Field(min_length=1, max_length=200)


@router.post("/merge")
def merge(pid: uuid.UUID, body: MergeIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    person = require_person(db, acc, pid, edit=True)
    known = {g["key"] for g in doctors.history(db, person, _sensitive_ok(db, acc, pid), datetime.now(UTC))["doctors" if body.kind == "doctor" else "clinics"]}
    if body.key not in known or body.into not in known:
        raise HTTPException(404, "That name isn’t on this record any more.")
    doctors.merge(db, pid, body.kind, body.key, body.into)
    audit(db, acc, pid, "doctors.merge", kind=body.kind)
    db.commit()
    return {"ok": True}


@router.post("/unmerge")
def unmerge(pid: uuid.UUID, body: UnmergeIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    require_person(db, acc, pid, edit=True)
    if not doctors.unmerge(db, pid, body.kind, body.key):
        raise HTTPException(404, "Those names aren’t joined.")
    audit(db, acc, pid, "doctors.unmerge", kind=body.kind)
    db.commit()
    return {"ok": True}


class ConnectIn(BaseModel):
    type: Thing
    id: uuid.UUID
    name: str = Field(min_length=1, max_length=200)


class DisconnectIn(BaseModel):
    type: Literal["diagnosis", "medicine"]
    id: uuid.UUID


def _thing(db: Session, acc: Account, pid: uuid.UUID, kind: str, rid: uuid.UUID) -> tuple[object, str]:
    """The record, and which of its fields names the doctor. A sensitive diagnosis is only for those who can see it."""
    model, field = {"diagnosis": (ProfileItem, "diagnosed_by"), "medicine": (Medication, "prescriber"),
                    "report": (Document, "ordering_doctor"), "scan": (ImagingStudy, "ordered_by")}[kind]
    row = db.get(model, rid)
    if not row or row.person_id != pid or (kind == "diagnosis" and (row.kind != "condition" or (row.sensitive and not _sensitive_ok(db, acc, pid)))):
        raise HTTPException(404, "That isn’t on this record.")
    return row, field


@router.post("/connect")
def connect(pid: uuid.UUID, body: ConnectIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """Say which doctor something goes with, where nothing says already. A name a report printed isn't replaced from here."""
    require_person(db, acc, pid, edit=True)
    row, field = _thing(db, acc, pid, body.type, body.id)
    if getattr(row, field):
        raise HTTPException(409, f"This already says {getattr(row, field)}. Change it on its own page.")
    setattr(row, field, body.name.strip())
    if body.type == "scan" and row.document_id and (d := db.get(Document, row.document_id)):
        d.ordering_doctor = row.ordered_by
    audit(db, acc, pid, "doctors.connect", what=body.type)
    db.commit()
    return {"ok": True}


@router.post("/disconnect")
def disconnect(pid: uuid.UUID, body: DisconnectIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    require_person(db, acc, pid, edit=True)
    row, field = _thing(db, acc, pid, body.type, body.id)
    setattr(row, field, None)
    audit(db, acc, pid, "doctors.disconnect", what=body.type)
    db.commit()
    return {"ok": True}
