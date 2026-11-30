"""Quick entry: what a typed sentence holds, for someone to tick. Adding what they tick goes through the usual
endpoints (vitals, journal, a medicine's dose), so it's checked the same way. And two readings against each other
(correlate.py)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import correlate, quick
from ..auth import current_account, require_person
from ..db import get_db
from ..models import Account

router = APIRouter(prefix="/api/people/{pid}")


class QuickIn(BaseModel):
    text: str = Field(min_length=1, max_length=quick.MOST)


@router.post("/quick")
def read_quick(pid: uuid.UUID, body: QuickIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    return quick.read(db, require_person(db, acc, pid, edit=True), body.text)


@router.get("/correlate/options")
def correlate_options(pid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    return {"options": correlate.options(db, require_person(db, acc, pid)), "caution": correlate.CAUTION}


@router.get("/correlate")
def correlate_pairs(pid: uuid.UUID, x: str, y: str, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    out = correlate.pairs(db, require_person(db, acc, pid), x, y)
    if out is None:
        raise HTTPException(404, "There are no values of one of those for this person.")
    return out
