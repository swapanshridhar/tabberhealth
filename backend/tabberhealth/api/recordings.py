"""Recording a visit: the upload, the words, and the follow-ups the AI suggests from them. See visit_audio.py.

Anyone who can see the visit can read its words. Only those who may edit the record can record, change the
words, or add what was suggested."""

from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.requests import ClientDisconnect

from .. import visit_audio as va
from ..auth import EDIT_ROLES, audit, current_account, require_person, role_for
from ..db import get_db
from ..jobs import enqueue
from ..models import Account, Visit, VisitRecording

router = APIRouter(prefix="/api/people/{pid}/visits/{vid}")

AUDIO = ("audio/", "video/webm", "video/mp4", "video/quicktime")  # Safari labels some recordings as video
TOO_BIG = f"A recording can be up to {va.MAX_BYTES // (1024 * 1024)} MB. Record up to an hour at a time."


def _visit(db: Session, acc: Account, pid: uuid.UUID, vid: uuid.UUID, edit: bool = False) -> Visit:
    require_person(db, acc, pid, edit=edit)
    v = db.get(Visit, vid)
    if not v or v.person_id != pid:
        raise HTTPException(404, "No such visit")
    return v


def _state(db: Session, acc: Account, v: Visit) -> dict:
    can_edit = role_for(db, acc, v.person_id) in EDIT_ROLES
    recs = list(db.scalars(select(VisitRecording).where(VisitRecording.visit_id == v.id).order_by(VisitRecording.created_at.desc()).limit(5)))
    return {
        "stt": va.stt_state(), "can_record": can_edit,
        "limits": {"minutes": va.MAX_SECONDS // 60, "bytes": va.MAX_BYTES},
        "recordings": [va.recording(r) for r in recs],
        "transcript": v.transcript or None,
        # Only for those who can act on them: they're there to be ticked.
        "suggestions": (va.load_suggestions(v) or None) if can_edit else None,
    }


@router.get("/recording")
def recording_state(pid: uuid.UUID, vid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    return _state(db, acc, _visit(db, acc, pid, vid))


def _start(db: Session, acc: Account, pid: uuid.UUID, vid: uuid.UUID, mime: str, announced: int) -> uuid.UUID:
    _visit(db, acc, pid, vid, edit=True)
    if not va.stt_state()["ready"]:
        raise HTTPException(409, va.stt_state()["note"])
    if not mime.startswith(AUDIO):
        raise HTTPException(415, "That isn't a recording TabberHealth can read. Choose an audio file.")
    if announced > va.MAX_BYTES:
        raise HTTPException(413, TOO_BIG)
    rec_id = uuid.uuid4()
    va.audio_dir().mkdir(parents=True, exist_ok=True)
    db.rollback()  # no database connection held open while a phone sends
    return rec_id


def _queue(db: Session, acc: Account, pid: uuid.UUID, vid: uuid.UUID, rec_id: uuid.UUID, mime: str, size: int) -> dict:
    v = _visit(db, acc, pid, vid, edit=True)
    va.audio_path(f"{rec_id}.part").rename(va.audio_path(rec_id))
    rec = VisitRecording(id=rec_id, visit_id=v.id, person_id=pid, recorded_by=acc.id, status="queued", mime=mime[:80], size=size)
    db.add(rec)
    enqueue(db, va.KIND, {"recording_id": str(rec_id)})
    audit(db, acc, pid, "visit.recorded", visit=v.id, size=size)
    db.commit()
    return _state(db, acc, v)


@router.post("/recordings")
async def upload_recording(pid: uuid.UUID, vid: uuid.UUID, request: Request, db: Session = Depends(get_db),
                           acc: Account = Depends(current_account)) -> dict:
    """The recording as the raw request body, written to disk as it arrives, then queued to become words."""
    mime = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    announced = int(request.headers.get("content-length") or 0)
    rec_id = await run_in_threadpool(_start, db, acc, pid, vid, mime, announced)
    part = va.audio_path(f"{rec_id}.part")
    written, refused = 0, None
    try:
        with open(part, "wb") as f:
            async for chunk in request.stream():
                written += len(chunk)
                if written > va.MAX_BYTES:
                    refused = TOO_BIG
                    break
                await run_in_threadpool(f.write, chunk)
    except ClientDisconnect:
        refused = "The recording didn't arrive whole. Try again."
    except OSError as e:
        part.unlink(missing_ok=True)
        if e.errno != 28:
            raise
        raise HTTPException(507, "The server's disk is nearly full, so the recording couldn't be saved.") from e
    if refused or not written:
        part.unlink(missing_ok=True)
        raise HTTPException(413 if refused == TOO_BIG else 422, refused or "That recording is empty.")
    try:
        return await run_in_threadpool(_queue, db, acc, pid, vid, rec_id, mime, written)
    except Exception:
        va.remove_audio(rec_id)
        raise


class TranscriptIn(BaseModel):
    text: str = Field(max_length=va.TRANSCRIPT_MAX)


@router.put("/transcript")
def save_transcript(pid: uuid.UUID, vid: uuid.UUID, body: TranscriptIn, db: Session = Depends(get_db),
                    acc: Account = Depends(current_account)) -> dict:
    v = _visit(db, acc, pid, vid, edit=True)
    v.transcript = body.text.strip() or None
    audit(db, acc, pid, "visit.transcript_edited", visit=v.id)
    db.commit()
    return _state(db, acc, v)


@router.post("/suggestions")
def suggest_again(pid: uuid.UUID, vid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """Ask the household's AI again, after the words were corrected. Those already added stay listed as added."""
    v = _visit(db, acc, pid, vid, edit=True)
    if not (v.transcript or "").strip():
        raise HTTPException(409, "There are no words to suggest anything from yet.")
    va.refresh_suggestions(db, v)
    return _state(db, acc, v)


class Pick(BaseModel):
    id: str = Field(max_length=40)
    text: str | None = Field(default=None, max_length=300)
    due_on: date | None = None


class PicksIn(BaseModel):
    items: list[Pick] = Field(max_length=va.SUGGESTIONS_MAX * 2)


@router.post("/suggestions/add")
def add_suggestions(pid: uuid.UUID, vid: uuid.UUID, body: PicksIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    v = _visit(db, acc, pid, vid, edit=True)
    picks = [{"id": p.id, **({"text": p.text} if p.text is not None else {}),
              **({"due_on": p.due_on.isoformat() if p.due_on else None} if "due_on" in p.model_fields_set else {})} for p in body.items]
    try:
        made = va.add_ticked(db, acc, v, picks)
    except ValueError as e:
        db.rollback()
        raise HTTPException(422, str(e)) from e
    return {**_state(db, acc, v), "added": made}
