"""Lab reports by email, for a household admin: the Google app, the address whose mail is read, whom reports start
with, the senders it takes mail from, and linking the mailbox (connect/mail.py)."""

from __future__ import annotations

import uuid
from datetime import datetime
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import admin_account, audit
from ..connect import mail, net
from ..db import get_db
from ..models import Account, Person

router = APIRouter(prefix="/api")


def _public(db: Session) -> dict:
    conf = mail.load(db)
    why = mail.why_not(db, conf)
    return {
        "why": why, "on": conf["on"], "client_id": conf["client_id"], "has_secret": bool(conf["client_secret"]),
        "address": conf["address"], "person_id": conf["person_id"], "senders": conf["senders"],
        "linked": bool(conf["refresh_token"]), "mailbox": conf["mailbox"], "hosts": mail.hosts(),
        "redirect_uri": mail.callback_uri() if get_public() else None, "checking": mail.queued(db),
        "last_ok_at": conf["last_ok_at"], "last_tried_at": conf["last_tried_at"], "next_at": conf["next_at"],
        "summary": conf["summary"], "error": conf["error"],
        "people": [{"id": str(p.id), "name": p.name} for p in db.scalars(select(Person).order_by(Person.created_at))],
    }


def get_public() -> bool:
    from ..connect import server_why

    return server_why() is None


@router.get("/settings/mail")
def get_mail(db: Session = Depends(get_db), _: Account = Depends(admin_account)) -> dict:
    return _public(db)


class MailIn(BaseModel):
    on: bool | None = None
    client_id: str | None = Field(default=None, max_length=300)
    client_secret: str | None = Field(default=None, max_length=500)  # None keeps the stored one, "" forgets it
    address: str | None = Field(default=None, max_length=200)
    person_id: uuid.UUID | None = None
    senders: list[str] | None = Field(default=None, max_length=50)


@router.put("/settings/mail")
def put_mail(body: MailIn, db: Session = Depends(get_db), acc: Account = Depends(admin_account)) -> dict:
    values = body.model_dump()
    values = {k: (v.strip() if isinstance(v, str) else v) for k, v in values.items()}
    if body.person_id:
        values["person_id"] = str(body.person_id)
    try:
        mail.save(db, values)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    audit(db, acc, None, "mail.settings", on=body.on)
    db.commit()
    return _public(db)


@router.post("/settings/mail/link")
def link(db: Session = Depends(get_db), acc: Account = Depends(admin_account)) -> dict:
    try:
        return {"url": mail.start(db, acc.id)}
    except net.Refused as e:
        raise HTTPException(409, str(e)) from e


def _back(**q: str) -> RedirectResponse:
    return RedirectResponse("/settings/connections?" + "&".join(f"{k}={quote(v)}" for k, v in q.items()), status_code=303)


@router.get("/mail/callback")
def callback(state: str = "", code: str = "", error: str = "", db: Session = Depends(get_db), acc: Account = Depends(admin_account)):
    """Where Google sends the browser back. The state must be the one this server gave out, within ten minutes."""
    if error or not code:
        return _back(mail_problem="Linking the mailbox was cancelled or refused, so nothing was linked.")
    try:
        mail.finish(db, state, code)
    except (net.Refused, net.Failed) as e:
        db.rollback()
        return _back(mail_problem=str(e)[:300])
    audit(db, acc, None, "mail.linked")
    mail.check_soon(db)
    db.commit()
    return _back(mail="linked")


@router.post("/settings/mail/check")
def check_now(db: Session = Depends(get_db), _: Account = Depends(admin_account)) -> dict:
    conf = mail.load(db)
    if not conf["refresh_token"]:
        raise HTTPException(409, "Link the mailbox first.")
    queued = mail.check_soon(db)
    db.commit()
    return {"queued": queued}


@router.delete("/settings/mail/link")
def unlink(db: Session = Depends(get_db), acc: Account = Depends(admin_account)) -> dict:
    told = mail.unlink(db)
    audit(db, acc, None, "mail.unlinked")
    db.commit()
    return {"ok": True, "revoked": told, "at": datetime.now().isoformat()}
