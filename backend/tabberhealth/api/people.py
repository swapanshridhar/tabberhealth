"""People, accounts and who can see whom."""

from __future__ import annotations

import io
import shutil
import uuid
from datetime import date

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import admin_account, audit, current_account, hash_password, require_person, role_for
from ..calc import age_on
from ..db import get_db
from ..ingest import dicom, storage
from ..ingest.pipeline import recheck_documents
from ..ingest.rules import clean_names
from ..models import (
    Account,
    AuditEvent,
    Document,
    Grant,
    Paper,
    PaperFile,
    Person,
    Role,
    ScanImport,
)
from ..serialize import person

router = APIRouter(prefix="/api")
COLORS = ["#4F46E5", "#7C3AED", "#B45309", "#0F766E", "#BE185D", "#1D4ED8", "#15803D"]
MAX_PHOTO = 30 * 1024 * 1024  # a phone's own camera, at its largest
PHOTO_SIDE = 512  # twice the largest a face is shown, for sharp screens


class PersonIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    full_name: str | None = None
    other_names: list[str] = []
    birth_date: date | None = None
    sex: str | None = Field(default=None, pattern="^(female|male)$")
    blood_group: str | None = None
    color: str | None = None
    my_role: Role = Role.caregiver  # how the creating account relates to this person


@router.post("/people")
def create_person(body: PersonIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    n = len(db.scalars(select(Person.id)).all())
    if body.my_role == Role.self_ and db.scalar(select(Grant).where(Grant.account_id == acc.id, Grant.role == Role.self_)):
        raise HTTPException(409, "You already have your own record. Add this person as someone you look after.")
    full_name = body.full_name or body.name
    p = Person(name=body.name, full_name=full_name, other_names=clean_names(body.other_names, full_name),
               birth_date=body.birth_date, sex=body.sex,
               blood_group=body.blood_group, color=body.color or COLORS[n % len(COLORS)])
    db.add(p)
    db.flush()
    db.add(Grant(account_id=acc.id, person_id=p.id, role=body.my_role if body.my_role != Role.emergency else Role.caregiver))
    db.flush()
    recheck_documents(db)  # a report waiting to be placed may be theirs
    audit(db, acc, p.id, "person.create")
    db.commit()
    return person(p, body.my_role.value)


class PersonPatch(BaseModel):
    name: str | None = None
    full_name: str | None = None
    other_names: list[str] | None = None
    birth_date: date | None = None
    sex: str | None = Field(default=None, pattern="^(female|male)$")
    blood_group: str | None = None
    color: str | None = None


@router.patch("/people/{pid}")
def update_person(pid: uuid.UUID, body: PersonPatch, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    p = require_person(db, acc, pid, edit=True)
    vals = body.model_dump(exclude_unset=True)
    for k, v in vals.items():
        setattr(p, k, v)
    if {"name", "full_name", "other_names", "birth_date"} & vals.keys():
        p.other_names = clean_names(p.other_names, p.full_name)
        recheck_documents(db)
    audit(db, acc, p.id, "person.update")
    db.commit()
    return person(p, role_for(db, acc, pid).value)


@router.delete("/people/{pid}")
def delete_person(pid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    p = require_person(db, acc, pid, edit=True)
    if role_for(db, acc, pid) != Role.self_ and not p.is_demo and not acc.is_admin:
        raise HTTPException(403, "Only the person themselves or an admin can delete a record.")
    shas = [*db.scalars(select(Document.sha256).where(Document.person_id == pid)), *dicom.image_shas(db, person_id=pid),
            *db.scalars(select(PaperFile.sha256).join(Paper).where(Paper.person_id == pid)), p.photo_sha256]
    waiting = list(db.scalars(select(ScanImport.id).where(ScanImport.person_id == pid)))
    db.delete(p)
    db.flush()
    storage.forget(db, shas)
    db.commit()
    for iid in waiting:
        shutil.rmtree(dicom.folder_of(iid), ignore_errors=True)  # scan files still on their way in
    return {"ok": True}


# ---------------------------------------------------------------- their photo


def _small_photo(data: bytes) -> bytes:
    """Upright, small and a JPEG, whatever a phone made it. Saved from the pixels alone, so what the camera wrote into
    the file (where it was taken, for one) isn't kept."""
    from PIL import Image, ImageOps
    from pillow_heif import register_heif_opener

    register_heif_opener()  # iPhone photos are HEIC by default
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    img.thumbnail((PHOTO_SIDE, PHOTO_SIDE))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


def _set_photo(db: Session, p: Person, sha: str | None) -> None:
    """The old file goes too, unless something else still uses it."""
    old, p.photo_sha256 = p.photo_sha256, sha
    db.flush()
    if old != sha:
        storage.forget(db, [old])


@router.post("/people/{pid}/photo")
def set_photo(pid: uuid.UUID, photo: UploadFile = File(...), db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    p = require_person(db, acc, pid, edit=True)
    data = photo.file.read(MAX_PHOTO + 1)
    if len(data) > MAX_PHOTO:
        raise HTTPException(413, "That photo is larger than 30 MB.")
    if not storage.sniff_mime(data, photo.filename or "").startswith("image/"):
        raise HTTPException(415, "That isn't a photo. Choose a picture file, such as a JPEG or an iPhone photo.")
    try:
        small = _small_photo(data)
    except Exception:  # noqa: BLE001 - whatever is wrong with the file, the answer is the same
        raise HTTPException(415, "That picture couldn't be opened. Try another photo.") from None
    _set_photo(db, p, storage.store(small))
    audit(db, acc, pid, "person.photo", change="set")
    db.commit()
    return person(p, role_for(db, acc, pid).value)


@router.delete("/people/{pid}/photo")
def remove_photo(pid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    p = require_person(db, acc, pid, edit=True)
    if p.photo_sha256:
        _set_photo(db, p, None)
        audit(db, acc, pid, "person.photo", change="remove")
        db.commit()
    return person(p, role_for(db, acc, pid).value)


@router.get("/people/{pid}/photo")
def get_photo(pid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> Response:
    """For anyone with any access to the person, emergency-only too: their menu shows who they can see, as it does the
    name. Not noted as looking at the record, because every page's menu asks for it."""
    p = db.get(Person, pid)
    if not p or not role_for(db, acc, pid) or not p.photo_sha256:
        raise HTTPException(404, "No such photo")
    return Response(storage.read(p.photo_sha256), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


# ---------------------------------------------------------------- access


def _can_manage(db: Session, acc: Account, pid: uuid.UUID) -> bool:
    """Who decides who sees a record: its owner (the person themselves); a
    record with no owner yet, such as a parent without an account, is
    managed by the people who look after it."""
    grants = list(db.scalars(select(Grant).where(Grant.person_id == pid)))
    owner = next((g for g in grants if g.role == Role.self_), None)
    if owner:
        return owner.account_id == acc.id
    return any(g.account_id == acc.id and g.role == Role.caregiver for g in grants)


@router.get("/people/{pid}/access")
def list_access(pid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    require_person(db, acc, pid)
    rows = db.execute(select(Grant, Account).join(Account, Account.id == Grant.account_id).where(Grant.person_id == pid)).all()
    p = db.get(Person, pid)
    to = db.get(Account, p.handover_to) if p.handover_to else None
    return {"access": [{"account_id": str(a.id), "name": a.display_name, "email": a.email, "role": g.role.value,
                        "share_sensitive": g.share_sensitive, "reminders_allowed": g.reminders_allowed} for g, a in rows],
            "can_manage": _can_manage(db, acc, pid),
            "adult": bool(p.birth_date and age_on(p.birth_date, date.today()) >= 18),
            "handover": {"account_id": str(to.id), "name": to.display_name} if to else None}


# ---------------------------------------------------------------- handing a record over


class HandoverIn(BaseModel):
    account_id: uuid.UUID


class KeepIn(BaseModel):
    account_id: uuid.UUID
    role: Role
    share_sensitive: bool = False


class AcceptIn(BaseModel):
    keep: list[KeepIn] = []


def _offered(db: Session, acc: Account, pid: uuid.UUID) -> Person:
    p = db.get(Person, pid)
    if not p or p.handover_to != acc.id:
        raise HTTPException(404, "No such offer")
    return p


@router.post("/people/{pid}/handover")
def offer_handover(pid: uuid.UUID, body: HandoverIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """Offer a record to the person it's about. Nothing changes until they accept."""
    p = require_person(db, acc, pid, edit=True)
    if not _can_manage(db, acc, pid):
        raise HTTPException(403, "Only the person whose record this is, or who looks after it, can do this.")
    if any(g.role == Role.self_ for g in p.grants):
        raise HTTPException(409, "This record already belongs to someone.")
    if body.account_id == acc.id:
        raise HTTPException(422, "Offer it to the account of the person it's about.")
    if not db.get(Account, body.account_id):
        raise HTTPException(404, "No such account")
    p.handover_to, p.handover_from = body.account_id, acc.id
    audit(db, acc, pid, "handover.offer", account_id=body.account_id)
    db.commit()
    return {"ok": True}


@router.delete("/people/{pid}/handover")
def cancel_handover(pid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    p = require_person(db, acc, pid, edit=True)
    if not _can_manage(db, acc, pid):
        raise HTTPException(403, "Only the person whose record this is, or who looks after it, can do this.")
    p.handover_to = p.handover_from = None
    audit(db, acc, pid, "handover.cancel")
    db.commit()
    return {"ok": True}


@router.get("/handovers/{pid}")
def see_offer(pid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """What the person being offered a record may see before accepting: who has access, and nothing from the record."""
    p = _offered(db, acc, pid)
    rows = db.execute(select(Grant, Account).join(Account, Account.id == Grant.account_id).where(Grant.person_id == pid)).all()
    return {"person": p.name, "people": [{"account_id": str(a.id), "name": a.display_name, "role": g.role.value}
                                         for g, a in rows if a.id != acc.id]}


@router.post("/handovers/{pid}/accept")
def accept_handover(pid: uuid.UUID, body: AcceptIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """The record becomes theirs. Everyone else's access ends unless they choose to keep it, without private entries unless they say."""
    p = _offered(db, acc, pid)
    if any(g.role == Role.self_ for g in p.grants):
        raise HTTPException(409, "This record already belongs to someone.")
    keep = {k.account_id: k for k in body.keep}
    if any(k.role == Role.self_ for k in keep.values()):
        raise HTTPException(422, "A record has one owner.")
    for g in list(p.grants):
        if g.account_id == acc.id:
            continue
        k = keep.get(g.account_id)
        if k:
            g.role, g.share_sensitive = k.role, k.share_sensitive
            g.reminders_allowed = False  # whose phones get their reminders is now the new owner's to say
        else:
            db.delete(g)
    mine = db.get(Grant, (acc.id, pid))
    if mine:
        mine.role, mine.share_sensitive = Role.self_, True
    else:
        db.add(Grant(account_id=acc.id, person_id=pid, role=Role.self_, share_sensitive=True))
    p.handover_to = p.handover_from = None
    audit(db, acc, pid, "handover.accept", kept=",".join(str(k) for k in keep))
    db.commit()
    return {"ok": True}


@router.post("/handovers/{pid}/decline")
def decline_handover(pid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    p = _offered(db, acc, pid)
    p.handover_to = p.handover_from = None
    audit(db, acc, pid, "handover.decline")
    db.commit()
    return {"ok": True}


class GrantIn(BaseModel):
    account_id: uuid.UUID
    role: Role
    share_sensitive: bool = False


@router.put("/people/{pid}/access")
def set_access(pid: uuid.UUID, body: GrantIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    require_person(db, acc, pid, edit=True)
    if not _can_manage(db, acc, pid):
        raise HTTPException(403, "Only the person whose record this is can change who sees it.")
    if body.role == Role.self_ and any(g.role == Role.self_ for g in db.scalars(select(Grant).where(Grant.person_id == pid)) if g.account_id != body.account_id):
        raise HTTPException(409, "This record already belongs to someone.")
    existing = db.get(Grant, (body.account_id, pid))
    if existing and existing.role == Role.self_:
        raise HTTPException(409, "The person's own access can't be changed.")
    g = existing or Grant(account_id=body.account_id, person_id=pid)
    g.role, g.share_sensitive = body.role, body.share_sensitive
    if body.role == Role.emergency:
        g.reminders_wanted, g.reminders_allowed = None, False  # never for emergency-only; asked again if that changes
    db.merge(g)
    audit(db, acc, pid, "access.set", account_id=body.account_id, role=body.role.value)
    db.commit()
    return {"ok": True}


class RemindersIn(BaseModel):
    allowed: bool


@router.put("/people/{pid}/access/{account_id}/reminders")
def set_reminders_allowed(pid: uuid.UUID, account_id: uuid.UUID, body: RemindersIn, db: Session = Depends(get_db),
                          acc: Account = Depends(current_account)) -> dict:
    """"Their phone may get my reminders": the owner's half of sending a person's reminders to
    someone else's own topic (notify.gets_reminders). Whoever decides who sees the record decides
    this too: the person themselves, or with no login of their own, any caregiver."""
    require_person(db, acc, pid, edit=True)
    if not _can_manage(db, acc, pid):
        raise HTTPException(403, "Only the person whose record this is can choose who gets their reminders.")
    g = db.get(Grant, (account_id, pid))
    if not g:
        raise HTTPException(404, "They don't have access to this record.")
    if g.role == Role.self_:
        raise HTTPException(409, "The person’s own reminders are theirs to switch, in their own settings.")
    if g.role == Role.emergency:
        raise HTTPException(409, "Emergency-only access never gets reminders.")
    g.reminders_allowed = body.allowed
    audit(db, acc, pid, "access.reminders", account_id=account_id, allowed="on" if body.allowed else "off")
    db.commit()
    return {"ok": True}


@router.delete("/people/{pid}/access/{account_id}")
def remove_access(pid: uuid.UUID, account_id: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    require_person(db, acc, pid)
    g = db.get(Grant, (account_id, pid))
    if g:
        if g.role == Role.self_ and account_id != acc.id:
            raise HTTPException(403, "You can't remove the person's own access.")
        if account_id != acc.id and not _can_manage(db, acc, pid):
            raise HTTPException(403, "Only the person whose record this is can change who sees it.")
        db.delete(g)
        audit(db, acc, pid, "access.remove", account_id=account_id)
        db.commit()
    return {"ok": True}


@router.get("/people/{pid}/audit")
def audit_log(pid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    require_person(db, acc, pid, edit=True)
    rows = db.scalars(select(AuditEvent).where(AuditEvent.person_id == pid).order_by(AuditEvent.at.desc()).limit(200))
    names = {a.id: a.display_name for a in db.scalars(select(Account))}
    return {"events": [{"at": e.at.isoformat(), "who": names.get(e.account_id, "TabberHealth"), "action": e.action,
                        "detail": e.detail} for e in rows]}


# ---------------------------------------------------------------- accounts (admin)


@router.get("/accounts/directory")
def account_directory(db: Session = Depends(get_db), _: Account = Depends(current_account)) -> dict:
    """Names and emails only, so anyone who looks after a record can share it."""
    return {"accounts": [{"id": str(a.id), "name": a.display_name, "email": a.email} for a in db.scalars(select(Account))]}


@router.get("/accounts")
def list_accounts(db: Session = Depends(get_db), _: Account = Depends(admin_account)) -> dict:
    return {"accounts": [{"id": str(a.id), "name": a.display_name, "email": a.email, "is_admin": a.is_admin,
                          "simple_mode": a.simple_mode, "sso": bool(a.oidc_sub)} for a in db.scalars(select(Account))]}


class AccountIn(BaseModel):
    email: EmailStr
    name: str
    password: str | None = Field(default=None, min_length=10)
    is_admin: bool = False
    simple_mode: bool = False
    person_id: uuid.UUID | None = None  # their own record, if it exists already


@router.post("/accounts")
def create_account(body: AccountIn, db: Session = Depends(get_db), admin: Account = Depends(admin_account)) -> dict:
    if db.scalar(select(Account).where(Account.email == body.email.lower())):
        raise HTTPException(409, "There is already an account with that email.")
    a = Account(email=body.email.lower(), display_name=body.name, is_admin=body.is_admin, simple_mode=body.simple_mode,
                password_hash=hash_password(body.password) if body.password else None)
    if body.person_id:
        # Linking a new account to an existing record makes it that record's owner: only someone who
        # looks after the record may do it, and only while it has no owner. Being admin isn't enough.
        require_person(db, admin, body.person_id, edit=True)
        if db.scalar(select(Grant).where(Grant.person_id == body.person_id, Grant.role == Role.self_)):
            raise HTTPException(409, "That record already belongs to someone.")
    db.add(a)
    db.flush()
    if body.person_id:
        db.add(Grant(account_id=a.id, person_id=body.person_id, role=Role.self_))
    audit(db, admin, body.person_id, "account.create", email=a.email)
    db.commit()
    return {"id": str(a.id)}


@router.delete("/accounts/{aid}")
def delete_account(aid: uuid.UUID, db: Session = Depends(get_db), admin: Account = Depends(admin_account)) -> dict:
    if aid == admin.id:
        raise HTTPException(409, "You can't remove your own account.")
    a = db.get(Account, aid)
    if a:
        db.delete(a)
        db.commit()
    return {"ok": True}
