"""Exercise, per person: a log, the week's minutes, and the history. Refused while the section is off."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import exercise, sections
from ..auth import audit, current_account, require_person
from ..db import get_db
from ..models import Account, Workout

router = APIRouter(prefix="/api/people/{pid}/exercise")
Kind = Literal["walk", "run", "cycle", "swim", "strength", "yoga", "sport", "other"]
HISTORY = 500


def _person(db: Session, acc: Account, pid: uuid.UUID, edit: bool = False) -> None:
    sections.require(db, "exercise")
    require_person(db, acc, pid, edit=edit)


class WorkoutIn(BaseModel):
    kind: Kind
    day: date
    minutes: int = Field(ge=1, le=exercise.MAX_MINUTES)
    distance: float | None = Field(default=None, gt=0, le=1000)
    distance_unit: Literal["km", "mi"] | None = None
    effort: Literal["easy", "moderate", "hard"] | None = None
    notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = None

    @model_validator(mode="after")
    def _sense(self) -> WorkoutIn:
        if self.day > date.today() + timedelta(days=1):  # a day of slack for time zones
            raise ValueError("That day hasn't come yet")
        if self.distance is not None and not self.distance_unit:
            raise ValueError("Say whether the distance is in km or miles")
        if self.distance is None:
            self.distance_unit = None
        self.notes = self.notes or None
        return self


@router.get("")
def get_exercise(pid: uuid.UUID, week: date | None = None, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """One week's minutes, day by day (the week holding `week`, or this one), and every workout, newest first."""
    _person(db, acc, pid)
    start = exercise.week_of(week or datetime.now().date())
    rows = list(db.scalars(select(Workout).where(Workout.person_id == pid).order_by(Workout.day.desc(), Workout.created_at.desc()).limit(HISTORY)))
    in_week = list(db.scalars(select(Workout).where(Workout.person_id == pid, Workout.day >= start, Workout.day < start + timedelta(days=7))))
    first = db.scalar(select(Workout.day).where(Workout.person_id == pid).order_by(Workout.day).limit(1))
    return {"week": exercise.week(in_week, start), "first_day": first.isoformat() if first else None,
            "history": [exercise.serialize(w) for w in rows], "kinds": exercise.KINDS}


@router.post("")
def add_workout(pid: uuid.UUID, body: WorkoutIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _person(db, acc, pid, edit=True)
    w = Workout(person_id=pid, source="manual", **body.model_dump())
    db.add(w)
    audit(db, acc, pid, "exercise.add")
    db.commit()
    return exercise.serialize(w)


def _workout(db: Session, pid: uuid.UUID, wid: uuid.UUID) -> Workout:
    w = db.get(Workout, wid)
    if not w or w.person_id != pid:
        raise HTTPException(404, "No such workout")
    return w


@router.put("/{wid}")
def edit_workout(pid: uuid.UUID, wid: uuid.UUID, body: WorkoutIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _person(db, acc, pid, edit=True)
    w = _workout(db, pid, wid)
    for k, v in body.model_dump().items():
        setattr(w, k, v)
    audit(db, acc, pid, "exercise.edit")
    db.commit()
    return exercise.serialize(w)


@router.delete("/{wid}")
def delete_workout(pid: uuid.UUID, wid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _person(db, acc, pid, edit=True)
    w = db.get(Workout, wid)
    if w and w.person_id == pid:
        db.delete(w)  # an imported one comes back if the same file is imported again, as it should
        audit(db, acc, pid, "exercise.delete")
        db.commit()
    return {"ok": True}
