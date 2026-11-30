"""Scan files: importing them, deciding whose they are, and fetching pictures one at a time to look at.

Everything is by person, as documents are: a viewer can look; only those who may edit can import or delete."""

from __future__ import annotations

import shutil
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from starlette.requests import ClientDisconnect

from ..auth import EDIT_ROLES, audit, current_account, require_person, role_for
from ..config import get_settings
from ..db import get_db
from ..ingest import dicom, scan_render, storage
from ..ingest.imaging import study_name
from ..jobs import enqueue
from ..models import Account, DicomImage, DicomSeries, DicomStudy, ImagingStudy, Person, ScanImport

router = APIRouter(prefix="/api/people/{pid}")


def import_view(i: ScanImport, db: Session | None = None) -> dict:
    return {"id": str(i.id), "status": i.status, "bytes_in": i.bytes_in, "bytes_read": i.bytes_read, "images_added": i.images_added,
            "images_known": i.images_known, "studies": _as_now(db, i) if db else i.studies or [], "notes": i.notes or [], "error": i.error,
            "created_at": i.created_at.isoformat() if i.created_at else None}


def _as_now(db: Session, i: ScanImport) -> list[dict]:
    """What an import found, as things stand now: someone may since have said whose a scan is, or deleted it."""
    out = []
    for st in i.studies or []:
        s = db.get(DicomStudy, uuid.UUID(st["study_id"]))
        if not s:
            continue
        elsewhere = db.get(Person, s.person_id).name if s.person_id != i.person_id else None
        out.append({**st, "held": s.imaging_study_id is None, "elsewhere": elsewhere,
                    "imaging_id": str(s.imaging_study_id) if s.imaging_study_id else None})
    return out


@router.get("/scans")
def overview(pid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """What's on its way in and what's waiting for someone to say whose it is. For those who may edit: nobody else can act
    on these, and a held scan may be someone else's altogether."""
    require_person(db, acc, pid)
    limit = get_settings().scan_import_max_bytes
    if role_for(db, acc, pid) not in EDIT_ROLES:
        return {"imports": [], "held": [], "max_bytes": limit}
    imports = db.scalars(select(ScanImport).where(ScanImport.person_id == pid, ScanImport.status != "receiving").order_by(ScanImport.created_at.desc()).limit(5))
    held = db.scalars(select(DicomStudy).where(DicomStudy.person_id == pid, DicomStudy.imaging_study_id.is_(None)).order_by(DicomStudy.created_at.desc()))
    return {"imports": [import_view(i, db) for i in imports], "held": [dicom.held_view(db, s) for s in held], "max_bytes": limit}


# ---------------------------------------------------------------- receiving files


@router.post("/scan-imports")
def start_import(pid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    require_person(db, acc, pid, edit=True)
    imp = ScanImport(person_id=pid, uploaded_by=acc.id, status="receiving", bytes_in=0, bytes_read=0, images_added=0, images_known=0, studies=[], notes=[])
    db.add(imp)
    db.commit()
    return {"id": str(imp.id), "max_bytes": get_settings().scan_import_max_bytes, "chunk_bytes": 16_000_000}


def _import(db: Session, acc: Account, pid: uuid.UUID, iid: uuid.UUID) -> ScanImport:
    require_person(db, acc, pid, edit=True)
    imp = db.get(ScanImport, iid)
    if not imp or imp.person_id != pid:
        raise HTTPException(404, "No such import")
    return imp


def _prepare(db: Session, acc: Account, pid: uuid.UUID, iid: uuid.UUID, n: int, offset: int) -> int:
    """The checks before a piece of a file comes in. Returns what's in so far. The body isn't touched until
    they've passed, so someone with no access can't make the server take gigabytes."""
    imp = _import(db, acc, pid, iid)
    if imp.status != "receiving":
        raise HTTPException(409, "This import has already started.")
    if n < 0 or n >= dicom.MAX_FILES or offset < 0:
        raise HTTPException(422, "That’s more files than one import can hold.")
    return imp.bytes_in


@router.put("/scan-imports/{iid}/files/{n}")
async def receive(pid: uuid.UUID, iid: uuid.UUID, n: int, request: Request, offset: int = Query(0), db: Session = Depends(get_db), acc: Account = Depends(current_account)):
    """A piece of file number n, as the raw request body, written to disk as it arrives. Nothing is held
    in memory beyond a read buffer. A phone that dropped off asks to carry on from what's here."""
    so_far = await run_in_threadpool(_prepare, db, acc, pid, iid, n, offset)
    await run_in_threadpool(db.rollback)  # no database connection held open while a slow phone sends
    limit = get_settings().scan_import_max_bytes
    announced = int(request.headers.get("content-length") or 0)
    if announced > dicom.CHUNK_MAX:
        raise HTTPException(413, "That piece is too large.")
    if so_far + announced > limit:
        raise HTTPException(413, _too_much(limit))
    folder = dicom.folder_of(iid)
    await run_in_threadpool(folder.mkdir, parents=True, exist_ok=True)
    if shutil.disk_usage(folder).free < announced + dicom.MIN_FREE_BYTES:
        raise HTTPException(507, "The server’s disk is nearly full. Free some space and try again.")
    path = folder / f"{n:06d}"
    have = path.stat().st_size if path.exists() else 0
    if have != offset:
        return JSONResponse({"detail": "Carry on from what’s here.", "offset": have}, status_code=409)
    written = 0
    refused: str | None = None
    code = 413
    try:
        with open(path, "ab") as f:
            async for chunk in request.stream():
                written += len(chunk)
                if written > dicom.CHUNK_MAX:
                    refused = "That piece is too large."
                    break
                if so_far + written > limit:
                    refused = _too_much(limit)
                    break
                await run_in_threadpool(f.write, chunk)
    except ClientDisconnect:
        pass  # the phone can carry on from what arrived
    except OSError as e:
        if e.errno != 28:
            raise
        refused, code = "The server’s disk is nearly full. Free some space and try again.", 507
    size = path.stat().st_size if path.exists() else 0
    await run_in_threadpool(_count, db, iid, size - have)
    if refused:
        raise HTTPException(code, refused)
    return {"offset": size}


def _too_much(limit: int) -> str:
    return f"One import can be up to {limit / 1_000_000_000:g} GB. Import the discs or folders one at a time."


def _count(db: Session, iid: uuid.UUID, n: int) -> None:
    db.execute(update(ScanImport).where(ScanImport.id == iid).values(bytes_in=ScanImport.bytes_in + n))
    db.commit()


@router.post("/scan-imports/{iid}/finish")
def finish_import(pid: uuid.UUID, iid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    imp = _import(db, acc, pid, iid)
    if imp.status != "receiving":
        return import_view(imp)  # pressed twice, or a retry
    if not imp.bytes_in:
        raise HTTPException(422, "Choose the scan files first.")
    imp.status = "queued"
    enqueue(db, "import_scans", {"import_id": str(iid)})
    audit(db, acc, pid, "scans.import")
    db.commit()
    return import_view(imp)


@router.delete("/scan-imports/{iid}")
def drop_import(pid: uuid.UUID, iid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """Stop before reading starts, or put away a finished one's summary. Never removes scans already filed."""
    imp = _import(db, acc, pid, iid)
    if imp.status == "reading":
        raise HTTPException(409, "It’s being read. Wait for it to finish.")
    db.delete(imp)
    db.commit()
    shutil.rmtree(dicom.folder_of(iid), ignore_errors=True)
    return {"ok": True}


# ---------------------------------------------------------------- whose it is, and removing it


def _study(db: Session, acc: Account, pid: uuid.UUID, did: uuid.UUID, edit: bool = False) -> DicomStudy:
    require_person(db, acc, pid, edit=edit)
    s = db.get(DicomStudy, did)
    if not s or s.person_id != pid:
        raise HTTPException(404, "No such scan")
    return s


class Place(BaseModel):
    person_id: uuid.UUID


@router.post("/scans/{did}/place")
def place(pid: uuid.UUID, did: uuid.UUID, body: Place, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    s = _study(db, acc, pid, did, edit=True)
    person = require_person(db, acc, body.person_id, edit=True)
    before = set(dicom.image_shas(db, study_id=s.id))
    s = dicom.place(db, s, person)
    audit(db, acc, person.id, "scans.place", study=s.id)
    db.flush()
    storage.forget(db, before)  # if this person already had it, the copies not needed any more
    db.commit()
    return {"id": str(s.id), "person_id": str(s.person_id)}


@router.delete("/scans/{did}")
def delete_pictures(pid: uuid.UUID, did: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """Take the pictures off. A record they made is left if it has words of its own, or a report behind it."""
    s = _study(db, acc, pid, did, edit=True)
    record = db.get(ImagingStudy, s.imaging_study_id) if s.imaging_study_id else None
    audit(db, acc, pid, "scans.delete", study=did)
    dicom.remove_study(db, s)
    if record and not record.document_id and record.status != "confirmed" and not (record.findings or record.impression or record.follow_up or record.my_understanding or record.doctor_said):
        db.delete(record)
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- looking


def _open(db: Session, acc: Account, pid: uuid.UUID, did: uuid.UUID) -> DicomStudy:
    s = _study(db, acc, pid, did)
    if not s.imaging_study_id:
        raise HTTPException(409, "It isn’t clear whose scan this is. Choose the person first.")
    return s


@router.get("/scans/{did}")
def study_view(pid: uuid.UUID, did: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    s = _open(db, acc, pid, did)
    counts = db.execute(select(DicomImage.series_id, func.count(), func.sum(DicomImage.frames)).join(DicomSeries, DicomSeries.id == DicomImage.series_id)
                        .where(DicomSeries.study_id == did).group_by(DicomImage.series_id))
    by = {i: (n, int(f)) for i, n, f in counts}
    rows = db.scalars(select(DicomSeries).where(DicomSeries.study_id == did).order_by(DicomSeries.number.asc().nullslast(), DicomSeries.created_at))
    series = [{"id": str(x.id), "number": x.number, "modality": x.modality, "description": x.description, "images": by.get(x.id, (0, 0))[0], "frames": by.get(x.id, (0, 0))[1]} for x in rows]
    record = db.get(ImagingStudy, s.imaging_study_id)
    return {"id": str(s.id), "modality": record.modality, "modality_name": study_name(record), "ct": s.modality in ("ct", "pet"), "body_part": record.body_part,
            "studied_on": record.studied_on.isoformat() if record.studied_on else None, "series": [x for x in series if x["images"]]}


@router.get("/scans/{did}/series/{sid}")
def series_view(pid: uuid.UUID, did: uuid.UUID, sid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """The images of a series in order, as ids and frame counts. Pixels only come one at a time, from frame() below."""
    _open(db, acc, pid, did)
    series = db.get(DicomSeries, sid)
    if not series or series.study_id != did:
        raise HTTPException(404, "No such series")
    rows = db.execute(select(DicomImage.id, DicomImage.frames).where(DicomImage.series_id == sid).order_by(DicomImage.instance.asc().nullslast(), DicomImage.sop_uid))
    return {"images": [{"id": str(i), "frames": f} for i, f in rows]}


@router.get("/scan-images/{iid}/frames/{n}")
def frame(pid: uuid.UUID, iid: uuid.UUID, n: int, max_edge: int = Query(2048, alias="max", ge=64, le=16384), db: Session = Depends(get_db),
          acc: Account = Depends(current_account)) -> Response:
    """One picture, gzipped, the way web/src/pages/imaging/frames.ts reads it. Each is authorised by the person it belongs to."""
    require_person(db, acc, pid)
    row = db.execute(select(DicomImage.sha256, DicomImage.frames, DicomStudy.imaging_study_id).join(DicomSeries, DicomSeries.id == DicomImage.series_id)
                     .join(DicomStudy, DicomStudy.id == DicomSeries.study_id).where(DicomImage.id == iid, DicomStudy.person_id == pid)).first()
    if not row:
        raise HTTPException(404, "No such image")
    sha, frames, placed = row
    if not placed:
        raise HTTPException(409, "It isn’t clear whose scan this is. Choose the person first.")
    if not 0 <= n < frames:
        raise HTTPException(404, "No such image")
    db.rollback()  # no database connection held while it decodes
    try:
        body = scan_render.frame(storage.path_for(sha), n, max_edge)
    except scan_render.CantOpen as e:
        return JSONResponse({"detail": str(e)}, status_code=422, headers={"Cache-Control": "no-store"})
    except scan_render.Busy:
        return JSONResponse({"detail": "Busy. Trying again."}, status_code=503, headers={"Retry-After": "1"})
    return Response(body, media_type="application/octet-stream", headers={"Content-Encoding": "gzip", "Cache-Control": "private, max-age=3600"})
