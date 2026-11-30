"""A login's own address for reminders, and whose reminders it gets there.

The address is a topic on the household's ntfy server (notify.login_url), so
someone who isn't an admin can't point the server anywhere else. Whose
reminders go there takes two switches: this login asks for a person's here,
and whoever decides who sees that record allows it (people.set_reminders_allowed).
A person's own record needs only the first, and it starts on."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import notify
from ..auth import accessible_people, current_account, role_for
from ..db import get_db
from ..models import Account, Grant, Role

router = APIRouter(prefix="/api/me/reminders")

NO_SERVER = "Your household has no ntfy address yet. A household admin sets it in Settings → Notifications."


def _state(db: Session, acc: Account) -> dict:
    people = []
    for p, role in accessible_people(db, acc):
        if role == Role.emergency:
            continue  # emergency-only access never gets reminders, so there's nothing to switch
        g = db.get(Grant, (acc.id, p.id))
        people.append({"person_id": str(p.id), "name": p.name, "own": role == Role.self_,
                       "on": g.reminders_wanted is not False if role == Role.self_ else bool(g.reminders_wanted),
                       "allowed": role == Role.self_ or g.reminders_allowed})
    return {"server": notify.server_shown(db), "topic": acc.ntfy_topic or "", "people": people}


@router.get("")
def get_reminders(db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    return _state(db, acc)


class TopicIn(BaseModel):
    topic: str = ""


def _topic(db: Session, raw: str) -> str:
    if not notify.server_shown(db):
        raise HTTPException(409, NO_SERVER)
    try:
        return notify.clean_topic(raw)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None


@router.put("/topic")
def put_topic(body: TopicIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """Set this login's topic, or with an empty one stop sending to it."""
    acc.ntfy_topic = _topic(db, body.topic) if body.topic.strip() else None
    db.commit()
    return _state(db, acc)


class OnIn(BaseModel):
    on: bool


@router.put("/people/{pid}")
def put_person(pid: uuid.UUID, body: OnIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """"Send me their reminders", for one person this login can see."""
    role = role_for(db, acc, pid)
    if role is None or role == Role.emergency:
        raise HTTPException(404, "No such person")  # as for any record that isn't theirs to see
    db.get(Grant, (acc.id, pid)).reminders_wanted = body.on
    db.commit()
    return _state(db, acc)


@router.post("/test")
def test_message(body: TopicIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """A test message to the topic being typed, or the one saved."""
    topic = _topic(db, body.topic or acc.ntfy_topic or "")
    return {"ok": bool(notify.try_topic(db, topic))}
