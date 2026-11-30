"""Adding reports from an iPhone. iOS web apps can't be a share target, so a
Shortcut posts the shared file here with a key made for that phone: no password
in the Shortcut, and a key that can add reports but read nothing.

The key lives on a phone, which can be lost, so what it can do is small on every
side: the answers name nobody and don't say what's already there, every report it
sends waits in review, a file can't be bigger than a report needs to be, and
there's a limit on how many in an hour."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.formparsers import MultiPartException

from ..auth import EDIT_ROLES, LoginLimiter, accessible_people, audit, current_account
from ..db import get_db
from ..ingest.uploads import NOT_A_REPORT, add_reports
from ..models import Account, PhoneKey

router = APIRouter(prefix="/api")

MAX_BODY = 50_000_000  # a phone's photo or PDF; bigger goes through the app, as a person who is signed in
MAX_FILES = 5
wrong_keys = LoginLimiter(limit=8, window=900)  # per address
key_uses = LoginLimiter(limit=30, window=3600)  # files per key


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _say(text: str, status: int = 200) -> PlainTextResponse:
    return PlainTextResponse(text, status_code=status)


class KeyIn(BaseModel):
    name: str = Field(default="My phone", max_length=60)


@router.get("/phone-keys")
def list_keys(db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    keys = db.scalars(select(PhoneKey).where(PhoneKey.account_id == acc.id).order_by(PhoneKey.created_at))
    return {"keys": [{"id": str(k.id), "name": k.name, "created": k.created_at.isoformat(),
                      "last_used": k.last_used_at.isoformat() if k.last_used_at else None} for k in keys]}


@router.post("/phone-keys")
def create_key(body: KeyIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    if not any(role in EDIT_ROLES for _, role in accessible_people(db, acc)):
        raise HTTPException(403, "You can view these records but not add to them. Ask the person or their caregiver to upload.")
    token = "thp_" + secrets.token_urlsafe(32)
    name = body.name.strip() or "My phone"
    db.add(PhoneKey(token_hash=_digest(token), account_id=acc.id, name=name))
    audit(db, acc, None, "phone_key.create", name=name)
    db.commit()
    return {"token": token, "url": "/api/phone/reports"}


@router.delete("/phone-keys/{kid}")
def delete_key(kid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    k = db.get(PhoneKey, kid)
    if k and k.account_id == acc.id:
        db.delete(k)
        audit(db, acc, None, "phone_key.delete", name=k.name)
        db.commit()
    return {"ok": True}


class _TooLarge(Exception):
    pass


def _limited(request: Request) -> Request:
    """The same request, stopping at MAX_BODY whatever its Content-Length said or didn't."""
    seen = 0

    async def receive():
        nonlocal seen
        message = await request.receive()
        seen += len(message.get("body", b""))
        if seen > MAX_BODY:
            raise _TooLarge
        return message

    return Request(request.scope, receive)


TOO_LARGE = "That file is larger than 50 MB, so TabberHealth didn’t take it. Add it in TabberHealth itself."


@router.post("/phone/reports", response_class=PlainTextResponse)
async def add_from_phone(request: Request, db: Session = Depends(get_db)) -> PlainTextResponse:
    """Answers in a sentence, not JSON: the Shortcut shows the answer as it is, on a
    lock screen perhaps. It names nobody, because the key can't read the record.

    No File() parameter: FastAPI would take in the whole body before anything here
    ran, and a stranger with no key could fill the disk with it."""
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    key = db.scalar(select(PhoneKey).where(PhoneKey.token_hash == _digest(token.strip()))) if scheme.lower() == "bearer" else None
    if not key:
        # A key is 256 random bits, so nobody guesses one: this is to quieten a stale Shortcut or a scanner, and
        # it comes after looking, so that behind a reverse proxy, where everyone has one address, it can't lock out a good key.
        where = "ip:" + (request.client.host if request.client else "?")
        if wrong_keys.blocked(where):
            return _say("Too many tries with the wrong key. Wait 15 minutes and try again.", 429)
        wrong_keys.failed(where)
        return _say("TabberHealth doesn’t know this phone. Make a new key in TabberHealth: Settings, You and display.", 401)
    if key_uses.blocked(str(key.id)):
        return _say("That’s a lot of reports for one hour. Wait a while and try again.", 429)
    if int(request.headers.get("content-length") or 0) > MAX_BODY:
        return _say(TOO_LARGE, 413)
    try:
        async with _limited(request).form(max_files=MAX_FILES, max_fields=MAX_FILES) as form:
            files = [v for v in form.getlist("files") if isinstance(v, UploadFile)]
            items = [(f.filename or "file", await f.read()) for f in files]
    except _TooLarge:
        return _say(TOO_LARGE, 413)
    except (MultiPartException, StarletteHTTPException):
        return _say("Share one report at a time, as a PDF or a photo.", 422)
    if not items:
        return _say("Nothing came through. Share a PDF or a photo to this Shortcut.", 422)
    acc = db.get(Account, key.account_id)
    person, added, skipped = add_reports(db, acc, items, source="phone")
    if not person:
        return _say("You can view records in TabberHealth but not add to them. Ask your household admin.", 403)
    for _ in items:
        key_uses.failed(str(key.id))
    key.last_used_at = datetime.now(UTC)
    audit(db, acc, person.id, "documents.upload", count=len(added), source="phone", key=key.name)
    db.commit()
    if not added and all(s["reason"] == NOT_A_REPORT for s in skipped):
        return _say("TabberHealth takes PDFs and photos. Share one of those to this Shortcut.", 415)
    # The same words whether it's new or already there: otherwise a lost key could ask whether a given file is on record.
    return _say("TabberHealth has it. Today will show anything to check.")
