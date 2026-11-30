"""Paperwork, per person: insurance cards, doctors' letters, bills and other papers a family needs to find
quickly. Kept, searched by their words, viewed and downloaded; never read for lab values and never sent to an AI
(no Ask or MCP tool reads this table). A lab report added here by mistake moves to Records to be read.
Refused while the section is off (sections.py).

Insurance and medical cards are always on, Paperwork or not: they're a person's coverage, shown on their Profile, and
read on this server from the card's pictures (ingest/card.py, by rules, never an AI). Insurance and medical cards are a history. Each has the dates it applied: `dated_on` to `expires_on`, the end empty
while it's current. Whether one is in force is worked out from them each time (`standing`), so several can be at once
and none has a flag to go stale. A new card replacing an old one only ever gives the old one an end date."""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import Response
from pydantic import BaseModel, StringConstraints, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import sections
from ..auth import audit, current_account, require_person
from ..db import get_db
from ..ingest import dicom, pdf, storage
from ..ingest.uploads import add_document
from ..jobs import enqueue
from ..models import Account, Paper, PaperFile, Person, Reminder
from ..serialize import reminder
from .records import INLINE_TYPES, MAX_UPLOAD

router = APIRouter(prefix="/api/people/{pid}/paperwork")

KINDS = {
    "insurance": "Insurance or medical card",
    "letter": "Letter from a doctor",
    "referral": "Referral",
    "bill": "Bill or receipt",
    "prescription": "Prescription on paper",
    "vaccination": "Vaccination certificate",
    "form": "Form",
    "other": "Other",
}
Kind = Literal["insurance", "letter", "referral", "bill", "prescription", "vaccination", "form", "other"]
MAX_FILES = 10
Detail = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
DETAILS = ("insurer", "plan", "member_id", "group_number", "phone", "subscriber_name", "subscriber_id", "relation",
           "rx_bin", "rx_pcn", "rx_group", "payer_id", "copay_pcp", "copay_specialist", "copay_urgent", "copay_er",
           "provider_phone")  # an insurance card's: read off it, or typed in
Coverage = Literal["medical", "dental", "vision", "pharmacy"]
REMIND_BEFORE = timedelta(days=30)


def _person(db: Session, acc: Account, pid: uuid.UUID, edit: bool = False, insurance: bool = False) -> Person:
    """Paperwork's own papers need the section on. Insurance cards don't: they're also the Profile's coverage."""
    if not insurance:
        sections.require(db, "paperwork")
    return require_person(db, acc, pid, edit=edit)


def _kind_of(db: Session, pid: uuid.UUID, paper_id: uuid.UUID) -> bool:
    """Is this paper an insurance card? Asked before the section is checked, so a card stays reachable with it off."""
    p = db.get(Paper, paper_id)
    return bool(p and p.person_id == pid and p.kind == "insurance")


class PaperIn(BaseModel):
    kind: Kind = "other"
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    dated_on: date | None = None
    expires_on: date | None = None
    notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)] | None = None
    remind: bool = False  # a reminder a month before it runs out
    insurer: Detail | None = None
    plan: Detail | None = None
    member_id: Detail | None = None
    group_number: Detail | None = None
    phone: Detail | None = None
    coverage: Coverage | None = None
    on_emergency_card: bool = False  # an insurance card only
    replaces: uuid.UUID | None = None  # the card this one takes over from, which stays, with an end date
    old_ends_on: date | None = None  # that card's last day; the day before this one starts if not said


class PaperPatch(BaseModel):
    kind: Kind | None = None
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] | None = None
    dated_on: date | None = None
    expires_on: date | None = None
    notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)] | None = None
    remind: bool | None = None
    insurer: Detail | None = None
    plan: Detail | None = None
    member_id: Detail | None = None
    group_number: Detail | None = None
    phone: Detail | None = None
    subscriber_name: Detail | None = None
    subscriber_id: Detail | None = None
    relation: Detail | None = None
    rx_bin: Detail | None = None
    rx_pcn: Detail | None = None
    rx_group: Detail | None = None
    payer_id: Detail | None = None
    copay_pcp: Detail | None = None
    copay_specialist: Detail | None = None
    copay_urgent: Detail | None = None
    copay_er: Detail | None = None
    provider_phone: Detail | None = None
    coverage: Coverage | None = None
    on_emergency_card: bool | None = None
    checked: bool | None = None  # what was read off the card has been looked at


def standing(p: Paper, today: date | None = None) -> str | None:
    """Where an insurance card stands today: "active", "upcoming" or "expired". Its last day still counts. None for
    any other kind of paper."""
    if p.kind != "insurance":
        return None
    today = today or datetime.now().date()
    if p.expires_on and p.expires_on < today:
        return "expired"
    return "upcoming" if p.dated_on and p.dated_on > today else "active"


def _card_dates(kind: str, starts: date | None, ends: date | None) -> None:
    if kind != "insurance":
        return
    if not starts:
        raise HTTPException(422, "Say from which date this card applied.")
    if ends and ends < starts:
        raise HTTPException(422, "A card can’t end before it starts.")


def _linked(db: Session, paper_id: uuid.UUID) -> Reminder | None:
    return db.scalar(select(Reminder).where(Reminder.paper_id == paper_id).order_by(Reminder.done, Reminder.created_at.desc()).limit(1))


def _remind_on(expires: date) -> date:
    return max(expires - REMIND_BEFORE, datetime.now().date())


def _sync_reminder(db: Session, p: Paper, remind: bool) -> None:
    """At most one open reminder per paper, a month before it runs out (or today, if that's sooner). Saving
    again moves it with the date; unticking, or taking the date off, removes it. One already done stays done."""
    r = _linked(db, p.id)
    wanted = remind and p.expires_on is not None and p.expires_on >= datetime.now().date()
    words = f"{p.title}: runs out on {p.expires_on:%-d %B %Y}"[:300] if p.expires_on else ""
    if r and r.done:
        if wanted and r.due_on != _remind_on(p.expires_on):
            r = None  # a new expiry date: the old reminder was for the old card
        else:
            return
    if not wanted:
        if r:
            db.delete(r)
        return
    if r:
        r.text, r.due_on = words, _remind_on(p.expires_on)
    else:
        db.add(Reminder(person_id=p.person_id, text=words, due_on=_remind_on(p.expires_on), paper_id=p.id))


def _out(db: Session, p: Paper, snippet: str | None = None) -> dict:
    r = _linked(db, p.id)
    return {"id": str(p.id), "kind": p.kind, "kind_name": KINDS.get(p.kind, "Other"), "title": p.title,
            "dated_on": p.dated_on.isoformat() if p.dated_on else None, "expires_on": p.expires_on.isoformat() if p.expires_on else None,
            "notes": p.notes, "created_at": p.created_at.isoformat() if p.created_at else None,
            **{k: getattr(p, k) for k in DETAILS}, "coverage": p.coverage, "on_emergency_card": p.on_emergency_card, "standing": standing(p),
            "read_fields": list(p.read_fields or []), "details_to_check": bool(p.read_fields) and p.details_checked_at is None,
            "reading": any(f.text_status == "queued" for f in p.files),
            "files": [{"n": f.position, "filename": f.filename, "mime": f.mime, "size": f.size, "text_status": f.text_status} for f in p.files],
            "reminder": reminder(r) if r else None, "found": snippet}


def _words(q: str) -> list[str]:
    return [w for w in re.findall(r"\w+", q.lower()) if w]


def _match(p: Paper, words: list[str]) -> tuple[bool, str | None]:
    """Every word somewhere in it. The text is encrypted in the database, so this is done here, per person."""
    texts = [f.text or "" for f in p.files]
    hay = " ".join([p.title, p.notes or "", KINDS.get(p.kind, ""), *(f.filename for f in p.files), *texts]).lower()
    if not all(w in hay for w in words):
        return False, None
    for t in texts:
        i = t.lower().find(words[0])
        if i >= 0:
            return True, re.sub(r"\s+", " ", t[max(0, i - 60): i + 120]).strip()
    return True, None


@router.get("")
def list_papers(pid: uuid.UUID, kind: str | None = None, q: str | None = None, db: Session = Depends(get_db),
                acc: Account = Depends(current_account)) -> dict:
    _person(db, acc, pid, insurance=kind == "insurance")
    rows = list(db.scalars(select(Paper).where(Paper.person_id == pid).order_by(Paper.dated_on.desc().nullslast(), Paper.created_at.desc())))
    present = sorted({p.kind for p in rows}, key=list(KINDS).index)
    reading = any(f.text_status == "queued" for p in rows for f in p.files)  # a search may find more once it's done
    if kind:
        rows = [p for p in rows if p.kind == kind]
    words = _words(q or "")
    out = []
    for p in rows:
        hit, snippet = _match(p, words) if words else (True, None)
        if hit:
            out.append(_out(db, p, snippet))
    return {"papers": out, "kinds": KINDS, "present": present, "reading": reading}


def _file_bodies(files: list[UploadFile]) -> None:
    if not files:
        raise HTTPException(422, "Add a file or a photo.")
    if len(files) > MAX_FILES:
        raise HTTPException(422, f"Up to {MAX_FILES} files at a time.")


@router.post("")
async def add_paper(
    pid: uuid.UUID,
    files: list[UploadFile] = File(...),
    kind: str = Form("other"),
    title: str = Form(""),
    dated_on: str | None = Form(None),
    expires_on: str | None = Form(None),
    notes: str | None = Form(None),
    remind: bool = Form(False),
    insurer: str | None = Form(None),
    plan: str | None = Form(None),
    member_id: str | None = Form(None),
    group_number: str | None = Form(None),
    phone: str | None = Form(None),
    coverage: str | None = Form(None),
    on_emergency_card: bool = Form(False),
    replaces: str | None = Form(None),
    old_ends_on: str | None = Form(None),
    db: Session = Depends(get_db),
    acc: Account = Depends(current_account),
) -> dict:
    person = _person(db, acc, pid, edit=True, insurance=kind == "insurance")
    try:
        body = PaperIn(kind=kind, title=title, dated_on=dated_on or None, expires_on=expires_on or None, notes=notes or None, remind=remind,
                       insurer=insurer, plan=plan, member_id=member_id, group_number=group_number, phone=phone, coverage=coverage or None,
                       on_emergency_card=on_emergency_card, replaces=replaces or None, old_ends_on=old_ends_on or None)
    except ValidationError as e:
        raise RequestValidationError(e.errors()) from None
    _file_bodies(files)
    _card_dates(body.kind, body.dated_on, body.expires_on)
    old, old_ends = _replacing(db, pid, body)
    datas: list[tuple[str, bytes, str]] = []
    for f in files:
        data = await f.read()
        name = (f.filename or "file")[:300]
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, f"{name} is larger than 200 MB.")
        if dicom.looks_like_scans(data):  # a scan's own files are kept and viewed on Scans, never as a paper
            raise HTTPException(415, f"{name} is a scan’s own file, not paperwork. Add it on the Scans page, where it can be viewed.")
        mime = storage.sniff_mime(data, name)
        if mime != "application/pdf" and not mime.startswith("image/"):
            raise HTTPException(415, f"{name} isn't a PDF or a photo. Add a PDF, or a photo of the paper.")
        datas.append((name, data, mime))
    stored = []
    seen: set[str] = set()
    for name, data, mime in datas:
        sha = storage.store(data)
        if sha in seen:
            continue  # the same photo chosen twice
        seen.add(sha)
        same = select(Paper).join(PaperFile).where(Paper.person_id == pid, PaperFile.sha256 == sha)
        twin = db.scalar((same.where(Paper.kind != "insurance") if old else same).limit(1))  # a renewed card can look just like the last
        if twin:
            for s in seen:
                if not storage.in_use(db, s):
                    storage.path_for(s).unlink(missing_ok=True)
            raise HTTPException(409, f"{name} is already in {person.name}'s paperwork, as “{twin.title}”.")
        stored.append((name, sha, mime, len(data)))
    p = Paper(person_id=pid, kind=body.kind, title=body.title, dated_on=body.dated_on, expires_on=body.expires_on,
              notes=body.notes, added_by=acc.id, coverage=body.coverage if body.kind == "insurance" else None,
              **{k: getattr(body, k, None) or None for k in DETAILS})
    _card(p, body.on_emergency_card)
    p.files = [PaperFile(position=i, sha256=sha, filename=name, mime=mime, size=size, text_status="queued")
               for i, (name, sha, mime, size) in enumerate(stored)]
    db.add(p)
    db.flush()
    for f in p.files:
        enqueue(db, "read_paper", {"paper_file_id": str(f.id)})
    _sync_reminder(db, p, body.remind)
    audit(db, acc, pid, "paperwork.add", kind=p.kind, files=len(p.files))
    if old:
        old.expires_on = old_ends
        _sync_reminder(db, old, False)  # no reminder to renew a card already replaced
        audit(db, acc, pid, "paperwork.replace", ended=old_ends)
    db.commit()
    return _out(db, p)


def _replacing(db: Session, pid: uuid.UUID, body: PaperIn) -> tuple[Paper | None, date | None]:
    """The card a new one takes over from, and its last day. The old card and its pictures are kept."""
    if not body.replaces:
        return None, None
    old = _paper(db, pid, body.replaces)
    if body.kind != "insurance" or old.kind != "insurance":
        raise HTTPException(422, "Only an insurance or medical card can replace another.")
    before = body.dated_on - timedelta(days=1)
    ends = body.old_ends_on or (min(before, old.expires_on) if old.expires_on else before)  # one already over stays as it was
    if old.dated_on and ends < old.dated_on:
        raise HTTPException(422, "The old card can’t end before it started.")
    return old, ends


def _card(p: Paper, on: bool) -> None:
    """Only an insurance card goes on the emergency card: one changed into another kind of paper comes off it."""
    if on and p.kind != "insurance":
        raise HTTPException(422, "Only an insurance card can be shown on the emergency card.")
    p.on_emergency_card = on


def _paper(db: Session, pid: uuid.UUID, paper_id: uuid.UUID) -> Paper:
    p = db.get(Paper, paper_id)
    if not p or p.person_id != pid:
        raise HTTPException(404, "No such paper")
    return p


@router.patch("/{paper_id}")
def edit_paper(pid: uuid.UUID, paper_id: uuid.UUID, body: PaperPatch, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _person(db, acc, pid, edit=True, insurance=_kind_of(db, pid, paper_id))
    p = _paper(db, pid, paper_id)
    vals = body.model_dump(exclude_unset=True)
    if vals.pop("checked", None) or (set(vals) & set(DETAILS)):
        p.details_checked_at = datetime.now().astimezone()  # looked at, or corrected by hand
    for k in ("kind", "title"):
        if k in vals and vals[k] is None:
            raise HTTPException(422, "A paper needs its kind and a title.")
    remind = vals.pop("remind", None)
    on_card = vals.pop("on_emergency_card", None)
    for k, v in vals.items():
        setattr(p, k, (v or None) if k == "notes" or k in DETAILS else v)
    if {"kind", "dated_on", "expires_on"} & vals.keys():
        _card_dates(p.kind, p.dated_on, p.expires_on)
    _card(p, p.on_emergency_card if on_card is None and p.kind == "insurance" else bool(on_card))
    if remind is None:
        remind = _linked(db, p.id) is not None  # as it was: one that was set follows the date
    _sync_reminder(db, p, remind)
    audit(db, acc, pid, "paperwork.edit", on_emergency_card=p.on_emergency_card)
    db.commit()
    return _out(db, p)


def _drop(db: Session, p: Paper) -> None:
    shas = [f.sha256 for f in p.files]
    for r in db.scalars(select(Reminder).where(Reminder.paper_id == p.id, Reminder.done.is_(False))):
        db.delete(r)  # a reminder to renew a card that isn't kept any more
    db.delete(p)
    db.flush()
    storage.forget(db, shas)


@router.delete("/{paper_id}")
def delete_paper(pid: uuid.UUID, paper_id: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _person(db, acc, pid, edit=True, insurance=_kind_of(db, pid, paper_id))
    p = db.get(Paper, paper_id)
    if p and p.person_id == pid:
        audit(db, acc, pid, "paperwork.delete", kind=p.kind)
        _drop(db, p)
        db.commit()
    return {"ok": True}


@router.post("/{paper_id}/to-records")
def move_to_records(pid: uuid.UUID, paper_id: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """A lab report added here by mistake: it goes to Records to be read and checked like any report, and leaves Paperwork."""
    _person(db, acc, pid, edit=True)
    p = _paper(db, pid, paper_id)
    added, already = [], 0
    for f in p.files:
        doc = add_document(db, pid, storage.read(f.sha256), f.filename, uploaded_by=acc.id, kind="lab")
        if doc:
            added.append(str(doc.id))
        else:
            already += 1
    audit(db, acc, pid, "paperwork.to_records", documents=len(added))
    _drop(db, p)
    db.commit()
    return {"documents": added, "already_in_records": already}


def _file(db: Session, acc: Account, pid: uuid.UUID, paper_id: uuid.UUID, n: int) -> PaperFile:
    _person(db, acc, pid, insurance=_kind_of(db, pid, paper_id))
    p = _paper(db, pid, paper_id)
    f = next((f for f in p.files if f.position == n), None)
    if not f:
        raise HTTPException(404, "No such file")
    return f


@router.get("/{paper_id}/files/{n}")
def get_paper_file(pid: uuid.UUID, paper_id: uuid.UUID, n: int, download: bool = False, db: Session = Depends(get_db),
                   acc: Account = Depends(current_account)) -> Response:
    f = _file(db, acc, pid, paper_id, n)
    name = re.sub(r'[^\w .()\-]', "_", f.filename or "file")[:120]
    inline = f.mime in INLINE_TYPES and not download
    headers = {"Content-Disposition": f'{"inline" if inline else "attachment"}; filename="{name}"', "Cache-Control": "private, max-age=3600"}
    if f.mime != "application/pdf":
        headers["Content-Security-Policy"] = "sandbox; default-src 'none'; img-src 'self'"
    return Response(storage.read(f.sha256), media_type=f.mime if inline else "application/octet-stream", headers=headers)


@router.get("/{paper_id}/files/{n}/preview.png")
def preview(pid: uuid.UUID, paper_id: uuid.UUID, n: int, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> Response:
    """A picture of it: the photo (an iPhone's HEIC too), or a PDF's first page."""
    return picture(_file(db, acc, pid, paper_id, n))


def picture(f: PaperFile) -> Response:
    data = storage.read(f.sha256)
    if f.mime == "application/pdf":
        png = pdf.render_page(data, 0, scale=1.2)
    else:
        from ..ingest.pipeline import _to_png

        png = _to_png(data)
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})


def on_emergency_card(db: Session, pid: uuid.UUID) -> list[Paper]:
    """The person's insurance cards in force today and ticked to show on their emergency card, however many that is,
    whether or not Paperwork is on. A card that has ended comes off by itself."""
    rows = db.scalars(select(Paper).where(Paper.person_id == pid, Paper.kind == "insurance", Paper.on_emergency_card.is_(True))
                      .order_by(Paper.created_at))
    return [p for p in rows if standing(p) == "active"]


def current_cards(db: Session, pid: uuid.UUID) -> list[Paper]:
    """A person's insurance cards in force today, medical first: several can be at once (medical, dental, a second plan)."""
    rows = [p for p in db.scalars(select(Paper).where(Paper.person_id == pid, Paper.kind == "insurance").order_by(Paper.dated_on.desc().nullslast()))
            if standing(p) == "active"]
    order = ["medical", "pharmacy", "dental", "vision"]
    return sorted(rows, key=lambda p: order.index(p.coverage) if p.coverage in order else 0)


def card_insurance(p: Paper) -> dict:
    return {"id": str(p.id), "title": p.title, "coverage": p.coverage, **{k: getattr(p, k) for k in DETAILS},
            "dated_on": p.dated_on.isoformat() if p.dated_on else None, "expires_on": p.expires_on.isoformat() if p.expires_on else None,
            "pictures": [f.position for f in p.files]}
