"""Documents, the review queue, and confirming values."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..analytes import AS_PRINTED, UnitError, catalog, classify, norm_name, to_standard, worded
from ..auth import accessible_people, audit, current_account, require_person
from ..calc import under_18
from ..connect.smart import file_profile
from ..db import get_db
from ..ingest import combine, dicom, pdf, storage
from ..ingest.pipeline import ISSUE_TEXT, file_as_test, file_what_was_held, learn_name
from ..ingest.uploads import MAX_UPLOAD, add_document, add_reports
from ..jobs import enqueue
from ..models import (
    Account,
    AnalyteAlias,
    DicomStudy,
    Document,
    ImagingStudy,
    LabResult,
    Person,
    Question,
    Reminder,
)
from ..serialize import document, imaging_study, result

router = APIRouter(prefix="/api")


def _counts(db: Session, doc_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict]:
    out: dict[uuid.UUID, dict] = {i: {} for i in doc_ids}
    if not doc_ids:
        return out
    rows = db.execute(select(LabResult.document_id, LabResult.status, func.count())
                      .where(LabResult.document_id.in_(doc_ids)).group_by(LabResult.document_id, LabResult.status))
    for did, st, n in rows:
        out[did][st] = n
    return out


@router.post("/people/{pid}/documents")
async def upload(
    pid: uuid.UUID,
    files: list[UploadFile] = File(...),
    auto_accept: bool = Form(False),
    kind: str = Form("lab"),
    together: bool = Form(False),
    db: Session = Depends(get_db),
    acc: Account = Depends(current_account),
) -> dict:
    """`together`: the files are one test (two printouts from one visit, say), read as one report."""
    require_person(db, acc, pid, edit=True)
    if together and len(files) > 1:
        return await _upload_together(db, acc, pid, files, auto_accept, kind)
    added, skipped = [], []
    for f in files:
        data = await f.read()
        if len(data) > MAX_UPLOAD:
            skipped.append({"filename": f.filename, "reason": "Larger than 200 MB. If it’s a scan CD, use Import a CD on the Scans page."})
            continue
        if dicom.looks_like_scans(data):  # never a document, so never anywhere near the report reader or an AI
            dicom.import_bytes(db, pid, data, uploaded_by=acc.id)
            skipped.append({"filename": f.filename, "reason": "This is a scan file, so it’s being added on the Scans page."})
            continue
        doc = add_document(db, pid, data, f.filename or "file", uploaded_by=acc.id, auto_accept=auto_accept, kind=kind)
        if doc:
            added.append(doc)
        else:
            skipped.append({"filename": f.filename, "reason": "Already in this record"})
    audit(db, acc, pid, "documents.upload", count=len(added))
    db.commit()
    return {"added": [document(d) for d in added], "skipped": skipped}


async def _upload_together(db: Session, acc: Account, pid: uuid.UUID, files: list[UploadFile], auto_accept: bool, kind: str) -> dict:
    items = []
    for f in files:
        data = await f.read()
        name = f.filename or "file"
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, f"{name} is larger than 200 MB.")
        if not combine.combinable(data, name):
            raise HTTPException(400, f"{combine.NOT_COMBINABLE} Take {name} out, and add it on its own.")
        items.append((name, data))
    try:
        data = combine.combine(items)
    except combine.CannotCombine as e:
        raise HTTPException(400, str(e)) from e
    doc = add_document(db, pid, data, combine.joined_name([n for n, _ in items]), uploaded_by=acc.id, auto_accept=auto_accept, kind=kind)
    audit(db, acc, pid, "documents.upload", count=1 if doc else 0, together=len(items))
    db.commit()
    skipped = [] if doc else [{"filename": combine.joined_name([n for n, _ in items]), "reason": "Already in this record"}]
    return {"added": [document(doc)] if doc else [], "skipped": skipped}


@router.post("/reports")
async def add_without_choosing(
    files: list[UploadFile] = File(...),
    source: Literal["share", "camera"] = Form("share"),
    person_id: uuid.UUID | None = Form(None),
    sec_fetch_site: str | None = Header(None),
    db: Session = Depends(get_db),
    acc: Account = Depends(current_account),
) -> dict:
    """The ways in with no form: the report's own name and birth date say whose it is.

    It needs no person id, so nothing here is hard for another site to guess. The session
    cookie (SameSite=lax) doesn't come along from another site, but it does from a sibling
    address on the same domain, which a browser says in this header."""
    if sec_fetch_site not in (None, "same-origin"):
        raise HTTPException(403, "That has to come from TabberHealth itself.")
    items = [(f.filename or "file", await f.read()) for f in files]
    person, added, skipped = add_reports(db, acc, items, source=source, person_id=person_id)
    if not person:
        raise HTTPException(403, "You can view these records but not add to them. Ask the person or their caregiver to upload.")
    audit(db, acc, person.id, "documents.upload", count=len(added), source=source)
    db.commit()
    return {"person_id": str(person.id), "added": [document(d) for d in added], "skipped": skipped}


@router.get("/people/{pid}/documents")
def list_documents(pid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    require_person(db, acc, pid)
    docs = list(db.scalars(select(Document).where(Document.person_id == pid).order_by(Document.created_at.desc())))
    counts = _counts(db, [d.id for d in docs])
    return {"documents": [document(d, counts[d.id]) for d in docs]}


def _doc(db: Session, acc: Account, did: uuid.UUID, edit: bool = False) -> Document:
    d = db.get(Document, did)
    if not d or not d.person_id:
        raise HTTPException(404, "No such document")
    require_person(db, acc, d.person_id, edit=edit)
    return d


@router.get("/documents/{did}")
def get_document(did: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    d = _doc(db, acc, did)
    rs = list(db.scalars(select(LabResult).where(LabResult.document_id == did)))
    order = {"pending": 0, "auto": 1, "confirmed": 2, "rejected": 3}
    rs.sort(key=lambda r: (order.get(r.status, 9), -len(r.issues or []), r.page or 0, r.line or 0))
    lines = [ln for ln in (d.text or "").split("\n\f\n")]
    out = [result(r) for r in rs]
    if d.mime == "application/pdf" and d.method in ("text", "rules"):
        boxes = pdf.locate_rows(storage.read(d.sha256), [(r.page, r.printed_name, _printed(r.value)) for r in rs])
        for o, b in zip(out, boxes, strict=True):
            o["box"] = b
    study = db.scalar(select(ImagingStudy).where(ImagingStudy.document_id == did).limit(1))
    return {"document": {**document(d, _counts(db, [did])[did]), "my_understanding": d.my_understanding, "doctor_said": d.doctor_said}, "results": out, "page_texts": lines, "study": imaging_study(study) if study else None}


def _printed(v: float | None) -> str | None:
    if v is None:
        return None
    return str(int(v)) if float(v).is_integer() else f"{v:g}"


# Shown in the browser; anything else (XML, SVG, JSON, CSV...) is downloaded, never rendered as a page
# from TabberHealth's own address, where a script in it could act as whoever opened it.
INLINE_TYPES = {"application/pdf", "image/png", "image/jpeg", "image/gif", "image/webp"}


@router.get("/documents/{did}/file")
def get_file(did: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> Response:
    d = _doc(db, acc, did)
    name = re.sub(r'[^\w .()\-]', "_", d.filename or "file")[:120]
    inline = d.mime in INLINE_TYPES
    headers = {"Content-Disposition": f'{"inline" if inline else "attachment"}; filename="{name}"',
               "Cache-Control": "private, max-age=3600"}
    if d.mime != "application/pdf":  # a sandbox would also block the browser's PDF viewer
        headers["Content-Security-Policy"] = "sandbox; default-src 'none'; img-src 'self'"
    return Response(storage.read(d.sha256), media_type=d.mime if inline else "application/octet-stream", headers=headers)


@router.get("/documents/{did}/pages/{n}.png")
def get_page(did: uuid.UUID, n: int, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> Response:
    d = _doc(db, acc, did)
    data = storage.read(d.sha256)
    if d.mime == "application/pdf":
        if not (1 <= n <= (d.pages or pdf.page_count(data))):
            raise HTTPException(404, "No such page")
        png = pdf.render_page(data, n - 1, scale=1.6)
    elif d.mime.startswith("image/"):
        from ..ingest.pipeline import _to_png
        png = _to_png(data)
    else:
        raise HTTPException(404, "This document has no pages to show")
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})


class DocPatch(BaseModel):
    person_id: uuid.UUID | None = None
    collected_on: date | None = None
    lab_name: str | None = Field(default=None, max_length=200)
    ordering_doctor: str | None = Field(default=None, max_length=200)
    clinic_address: str | None = Field(default=None, max_length=500)
    performed_by: str | None = Field(default=None, max_length=200)
    ordered_on: date | None = None
    kind: str | None = None
    title: str | None = None
    fasting: bool | None = None


class DocNotes(BaseModel):
    my_understanding: str | None = Field(default=None, max_length=20000)
    doctor_said: str | None = Field(default=None, max_length=20000)


DETAILS = ("lab_name", "ordering_doctor", "clinic_address", "performed_by", "ordered_on")


@router.patch("/documents/{did}")
def patch_document(did: uuid.UUID, body: DocPatch, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    d = _doc(db, acc, did, edit=True)
    vals = body.model_dump(exclude_unset=True)
    if "person_id" in vals:
        new_pid = vals.pop("person_id")
        if new_pid and new_pid != d.person_id:
            require_person(db, acc, new_pid, edit=True)
            d.person_id = new_pid
            d.visit_id = None  # a hospital's note was put with the visit of the person it was first thought to be for
            for r in db.scalars(select(LabResult).where(LabResult.document_id == did)):
                r.person_id = d.person_id
            for s in db.scalars(select(ImagingStudy).where(ImagingStudy.document_id == did)):
                s.person_id = d.person_id
                for pictures in db.scalars(select(DicomStudy).where(DicomStudy.imaging_study_id == s.id)):
                    pictures.person_id = d.person_id
                for rem in db.scalars(select(Reminder).where(Reminder.imaging_study_id == s.id)):
                    rem.person_id = d.person_id
        d.person_check, d.person_hint = "match", None  # a person chose (or confirmed) whose report this is
        learn_name(db.get(Person, d.person_id), d.printed_name)
        file_what_was_held(db, d)
        file_profile(db, d)  # a connection's allergies and the like waited for this
        _maybe_finish(db, d.id)
    if "collected_on" in vals:
        for r in db.scalars(select(LabResult).where(LabResult.document_id == did)):
            r.collected_on = vals["collected_on"]
            r.issues = [i for i in (r.issues or []) if i.get("code") != "no_date"]
        for s in db.scalars(select(ImagingStudy).where(ImagingStudy.document_id == did)):
            s.studied_on = vals["collected_on"]
        d.date_other = None
    for k, v in vals.items():
        setattr(d, k, v)
    if any(k in vals for k in DETAILS):
        d.details_checked_at = datetime.now(UTC)  # someone has just been through them
    audit(db, acc, d.person_id, "document.update", document=did)
    db.commit()
    return document(d)


@router.post("/documents/{did}/details-checked")
def details_checked(did: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    d = _doc(db, acc, did, edit=True)
    d.details_checked_at = datetime.now(UTC)
    audit(db, acc, d.person_id, "document.details_checked", document=did)
    db.commit()
    return document(d)


@router.put("/documents/{did}/notes")
def document_notes(did: uuid.UUID, body: DocNotes, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """The person's own words about it. Nothing here changes what was read from the report, or needs checking."""
    d = _doc(db, acc, did, edit=True)
    d.my_understanding, d.doctor_said = (body.my_understanding or "").strip() or None, (body.doctor_said or "").strip() or None
    audit(db, acc, d.person_id, "document.notes", document=did)
    db.commit()
    return {**document(d), "my_understanding": d.my_understanding, "doctor_said": d.doctor_said}


@router.post("/documents/{did}/reprocess")
def reprocess(did: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    d = _doc(db, acc, did, edit=True)
    for r in db.scalars(select(LabResult).where(LabResult.document_id == did, LabResult.status == "pending")):
        db.delete(r)
    pending = list(db.scalars(select(ImagingStudy).where(ImagingStudy.document_id == did, ImagingStudy.status == "pending")))
    dicom.keep_pictures(db, [s.id for s in pending])
    for s in pending:
        d.my_understanding, d.doctor_said = s.my_understanding or d.my_understanding, s.doctor_said or d.doctor_said  # a person's own words outlast a re-read
        db.delete(s)
    d.status = "queued"
    enqueue(db, "connection_document" if d.source == "smart" else "process_document", {"document_id": str(did)})  # what only a connection brings is filed too
    db.commit()
    return {"ok": True}


@router.delete("/documents/{did}")
def delete_document(did: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    d = _doc(db, acc, did, edit=True)
    audit(db, acc, d.person_id, "document.delete", filename=d.filename)
    _remove(db, [d])
    db.commit()
    return {"ok": True}


def _remove(db: Session, docs: list[Document]) -> None:
    shas = [d.sha256 for d in docs]
    ids = [d.id for d in docs]
    dicom.keep_pictures(db, list(db.scalars(select(ImagingStudy.id).where(ImagingStudy.document_id.in_(ids)))))
    for copy in db.scalars(select(Document).where(Document.duplicate_of.in_(ids))):
        copy.duplicate_of = None  # what it looked like a copy of has gone
    for d in docs:
        db.delete(d)
    db.flush()
    storage.forget(db, shas)  # the file goes too, so it isn't in later backups


class JoinBody(BaseModel):
    others: list[uuid.UUID] = Field(min_length=1, max_length=20)


@router.post("/documents/{did}/join")
def join_documents(did: uuid.UUID, body: JoinBody, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """Reports already added that are one test: read again as one, this one's pages first. What a person has
    confirmed is never undone this way, so a report with confirmed values can't be joined."""
    d = _doc(db, acc, did, edit=True)
    others = [_doc(db, acc, o, edit=True) for o in dict.fromkeys(body.others) if o != did]
    if not others:
        raise HTTPException(400, "Choose another report to join this one with.")
    docs = [d, *sorted(others, key=lambda x: x.created_at)]
    for x in docs:
        name = x.title or x.filename
        if x.person_id != d.person_id:
            raise HTTPException(409, f"“{name}” is in someone else’s record.")
        if x.status in ("queued", "processing"):
            raise HTTPException(409, f"“{name}” is still being read. Join them once it’s done.")
        if x.mime != "application/pdf" and not x.mime.startswith("image/"):
            raise HTTPException(409, f"“{name}” isn’t a PDF or a photo. {combine.NOT_COMBINABLE}")
        confirmed = db.scalar(select(LabResult.id).where(LabResult.document_id == x.id, LabResult.status == "confirmed").limit(1)) or db.scalar(
            select(ImagingStudy.id).where(ImagingStudy.document_id == x.id, ImagingStudy.status != "pending").limit(1))
        if confirmed:
            raise HTTPException(409, f"Values from “{name}” are already confirmed, so it can’t be joined. Remove it, then add its file again with the others, ticking “Read them together”.")
    try:
        data = combine.combine([(x.filename, storage.read(x.sha256)) for x in docs])
    except combine.CannotCombine as e:
        raise HTTPException(400, str(e)) from e
    # the person's own words outlast it, from the report or from what was read off it
    studies = {s.document_id: s for s in db.scalars(select(ImagingStudy).where(ImagingStudy.document_id.in_([x.id for x in docs])))}

    def own_words(k: str) -> str | None:
        said = [getattr(x, k) or getattr(studies.get(x.id), k, None) for x in docs]
        return "\n\n".join(dict.fromkeys(w for w in said if w)) or None

    kind = "imaging" if any(x.kind == "imaging" for x in docs) else d.kind
    # stored before the old ones go, so nothing is lost if this fails
    new = add_document(db, d.person_id, data, combine.joined_name([x.filename for x in docs]), uploaded_by=acc.id, auto_accept=d.auto_accept, kind=kind)
    if not new:
        raise HTTPException(409, "These files together are already a report in this record.")
    new.my_understanding, new.doctor_said = own_words("my_understanding"), own_words("doctor_said")
    audit(db, acc, d.person_id, "document.join", filenames=[x.filename for x in docs])
    _remove(db, docs)
    db.commit()
    return {"document": document(new)}


@router.post("/documents/{did}/as-test")
def read_as_test(did: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """A report read as lab values that is really a test, such as a foot scan's widths and angles: its figures, as they
    were read, become one test to check. Read again instead, a scan's figures could be lost: a test keeps only what's in
    the page's text, and a photo's text often isn't."""
    d = _doc(db, acc, did, edit=True)
    if d.status in ("queued", "processing"):
        raise HTTPException(409, "It's still being read. Try again in a moment.")
    if d.kind == "imaging":
        raise HTTPException(409, "This is already a test or scan.")
    rs = sorted(db.scalars(select(LabResult).where(LabResult.document_id == did)), key=lambda r: (r.page or 0, r.line or 0))
    if any(r.status in ("confirmed", "auto") for r in rs):
        raise HTTPException(409, "Some of its values are already confirmed. Remove the report, then add it again as a test or scan.")
    figures = []
    for r in rs:
        if r.status == "rejected":
            continue
        figure = {"label": r.printed_name[:120], "value": f"{r.value:.10g}" if r.value is not None else (r.value_text or "")[:60], "unit": r.unit, "page": r.page}
        if any(i.get("code") in ("not_in_text", "rules_disagree") for i in r.issues or []):
            figure["unchecked"] = True
        figures.append(figure)
    for r in rs:
        db.delete(r)
    file_as_test(db, d, db.get(Person, d.person_id), figures, d.text)
    d.status = "review"
    audit(db, acc, d.person_id, "document.as_test", document=did, figures=len(figures))
    db.commit()
    return {"document": document(d)}


@router.post("/documents/{did}/not-a-copy")
def not_a_copy(did: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """The person looked: it isn't the same report, so keep both and don't ask again."""
    d = _doc(db, acc, did, edit=True)
    d.duplicate_of, d.copy_kept = None, True
    audit(db, acc, d.person_id, "document.not_a_copy", document=did)
    _maybe_finish(db, d.id)
    db.commit()
    return document(d)


@router.post("/documents/{did}/confirm")
def confirm_document(did: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """Confirm every pending value on the report (the 'looks right' button)."""
    d = _doc(db, acc, did, edit=True)
    if d.person_check in ("mismatch", "unknown") and d.status == "review":
        raise HTTPException(409, "It isn't clear whose report this is. Choose the person first.")
    n = left = 0
    for r in db.scalars(select(LabResult).where(LabResult.document_id == did, LabResult.status.in_(["pending", "auto"]))):
        blocking = [i for i in (r.issues or []) if i.get("code") != "converted"]
        if (blocking and r.status == "pending") or _undated(r):
            left += 1  # these need a person, one by one
            continue
        _confirm(r, acc)
        n += 1
    left += db.scalar(select(func.count()).select_from(ImagingStudy).where(ImagingStudy.document_id == did, ImagingStudy.status == "pending")) or 0
    d.details_checked_at = d.details_checked_at or datetime.now(UTC)  # they sit beside the values on this page
    if not left:
        d.status = "done"
    audit(db, acc, d.person_id, "document.confirm", document=did, values=n)
    db.commit()
    return {"confirmed": n, "still_to_check": left}


def _confirm(r: LabResult, acc: Account) -> None:
    r.status = "confirmed"
    r.confirmed_by = acc.id
    r.confirmed_at = datetime.now(UTC)


def _undated(r: LabResult) -> bool:
    """A value the charts would silently leave out, because nothing says when it was taken."""
    return r.analyte is not None and r.value_std is not None and r.collected_on is None


def _result(db: Session, acc: Account, rid: uuid.UUID) -> LabResult:
    r = db.get(LabResult, rid)
    if not r:
        raise HTTPException(404, "No such value")
    require_person(db, acc, r.person_id, edit=True)
    return r


class ResultPatch(BaseModel):
    analyte: str | None = None
    value: float | None = None
    unit: str | None = None
    collected_on: date | None = None
    remember_name: bool = True


@router.patch("/results/{rid}")
def edit_result(rid: uuid.UUID, body: ResultPatch, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    r = _result(db, acc, rid)
    vals = body.model_dump(exclude_unset=True)
    fixed = [k for k in ("value", "unit", "analyte", "collected_on") if k in vals and vals[k] != getattr(r, k)
             and not (k == "analyte" and r.analyte is None)]  # naming a test TabberHealth didn't know isn't a misreading
    if fixed:
        r.corrected = sorted({*(r.corrected or []), *fixed})
    if "analyte" in vals:
        if body.analyte and not catalog().get(body.analyte):
            raise HTTPException(422, "Unknown marker")
        r.analyte = body.analyte
        if body.analyte and body.remember_name:
            db.merge(AnalyteAlias(alias=norm_name(r.printed_name), analyte=body.analyte))
        r.issues = [i for i in (r.issues or []) if i.get("code") not in ("new_name", "unmapped")]
    if "value" in vals:
        r.value = body.value
        r.issues = [i for i in (r.issues or []) if i.get("code") not in ("not_in_text", "rules_disagree", "implausible", "low_confidence")]
    if "unit" in vals:
        r.unit = body.unit
    if "collected_on" in vals:
        r.collected_on = body.collected_on
        r.issues = [i for i in (r.issues or []) if i.get("code") != "no_date"]
    a = catalog().get(r.analyte)
    if a and r.value is not None:
        try:
            r.value_std, r.unit_std = round(to_standard(a, r.value, r.unit), 4), a.unit
            r.issues = [i for i in (r.issues or []) if i.get("code") != "unit_unknown"]
        except UnitError:
            r.issues = [*(r.issues or []), {"code": "unit_unknown", "unit": r.unit, "text": ISSUE_TEXT["unit_unknown"].format(unit=r.unit)}]
    person = db.get(Person, r.person_id)
    r.flag = classify(a, r.value_std, r.ref_low, r.ref_high, person.sex if person else None,
                      child=under_18(person.birth_date if person else None, r.collected_on))
    if not a and r.value is None:
        r.flag = worded.judge(r.printed_name, r.value_text, r.ref_text)
    audit(db, acc, r.person_id, "result.edit", result=rid)
    db.commit()
    return result(r)


class FollowUpIn(BaseModel):
    kind: Literal["seen", "retested", "treated", "expected", "not_done", "unsure"] | None = None  # None takes the answer back
    note: str | None = Field(default=None, max_length=500)


@router.put("/results/{rid}/followup")
def set_followup(rid: uuid.UUID, body: FollowUpIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """What became of an urgent result that is no longer new. If it wasn't followed up, or nobody knows, it goes on the
    list of questions for the next visit; a later answer that settles it takes the question off again."""
    r = _result(db, acc, rid)
    if r.flag != "critical":
        raise HTTPException(409, "Only urgent results are followed up here.")
    r.followup, r.followup_note = body.kind, ((body.note or "").strip() or None) if body.kind else None
    r.followup_at = datetime.now(UTC) if body.kind else None
    q = db.get(Question, r.followup_question_id) if r.followup_question_id else None
    if body.kind in ("not_done", "unsure"):
        if not q:
            a = catalog().get(r.analyte)
            on = r.collected_on
            what = f"{r.value_std if r.value_std is not None else r.value:g} {r.unit_std or r.unit or ''}".strip() if r.value is not None else ""
            q = Question(person_id=r.person_id, source="an older urgent result",
                         text=f"Was the urgent {a.name if a else r.printed_name} result"
                              f"{f' of {what}' if what else ''}{f' from {on:%b} {on.day}, {on.year}' if on else ''} followed up?")
            db.add(q)
            db.flush()
            r.followup_question_id = q.id
    elif q:
        r.followup_question_id = None
        if not q.done:
            db.delete(q)
    audit(db, acc, r.person_id, "result.followup", result=rid, kind=body.kind)
    db.commit()
    return result(r)


@router.post("/results/{rid}/confirm")
def confirm_result(rid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    r = _result(db, acc, rid)
    d = db.get(Document, r.document_id) if r.document_id else None
    if d and d.person_check in ("mismatch", "unknown") and d.status == "review":
        raise HTTPException(409, "It isn't clear whose report this is. Choose the person first.")
    if r.analyte is None and r.value is not None:
        raise HTTPException(409, "Choose which test this is first.")
    if _undated(r):
        raise HTTPException(409, "Add the date this test was taken first.")
    if r.analyte and r.printed_name:
        db.merge(AnalyteAlias(alias=norm_name(r.printed_name), analyte=r.analyte))
    _confirm(r, acc)
    _maybe_finish(db, r.document_id)
    db.commit()
    return result(r)


def _keep_as_printed(db: Session, acc: Account, r: LabResult) -> None:
    """A test TabberHealth doesn't know, kept under the name the report gives it. It joins Other results on Labs, not
    a chart, and the name is remembered for the household, so the next report with it doesn't ask again."""
    r.issues = [i for i in (r.issues or []) if i.get("code") not in ("unmapped", "new_name")]
    if r.printed_name:
        db.merge(AnalyteAlias(alias=norm_name(r.printed_name)[:200], analyte=AS_PRINTED))
    _confirm(r, acc)


@router.post("/results/{rid}/keep-as-printed")
def keep_as_printed(rid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    r = _result(db, acc, rid)
    d = db.get(Document, r.document_id) if r.document_id else None
    if d and d.person_check in ("mismatch", "unknown") and d.status == "review":
        raise HTTPException(409, "It isn't clear whose report this is. Choose the person first.")
    if r.analyte:
        raise HTTPException(409, "This is a test TabberHealth knows. Confirm it instead.")
    if _undated(r):
        raise HTTPException(409, "Add the date this test was taken first.")
    _keep_as_printed(db, acc, r)
    _maybe_finish(db, r.document_id)
    audit(db, acc, r.person_id, "result.keep_as_printed", result=rid)
    db.commit()
    return result(r)


@router.post("/documents/{did}/keep-as-printed")
def keep_all_as_printed(did: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """Every value on the report whose only question is which test it is: kept under the names the report gives them.
    A value with anything else to check, such as one read from a photo, is still looked at one by one."""
    d = _doc(db, acc, did, edit=True)
    if d.person_check in ("mismatch", "unknown") and d.status == "review":
        raise HTTPException(409, "It isn't clear whose report this is. Choose the person first.")
    n = 0
    for r in db.scalars(select(LabResult).where(LabResult.document_id == did, LabResult.status == "pending", LabResult.analyte.is_(None))):
        other = [i for i in (r.issues or []) if i.get("code") not in ("unmapped", "new_name", "converted")]
        if other or _undated(r) or not any(i.get("code") == "unmapped" for i in r.issues or []):
            continue
        _keep_as_printed(db, acc, r)
        n += 1
    _maybe_finish(db, did)
    audit(db, acc, d.person_id, "document.keep_as_printed", document=did, values=n)
    db.commit()
    return {"kept": n}


@router.post("/results/{rid}/reject")
def reject_result(rid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    r = _result(db, acc, rid)
    r.status = "rejected"
    _maybe_finish(db, r.document_id)
    db.commit()
    return result(r)


def _maybe_finish(db: Session, did: uuid.UUID | None) -> None:
    if not did:
        return
    db.flush()
    if db.scalar(select(ImagingStudy.id).where(ImagingStudy.document_id == did, ImagingStudy.status == "pending").limit(1)):
        return  # a person hasn't looked at what was read yet
    left = db.scalar(select(func.count()).select_from(LabResult).where(LabResult.document_id == did, LabResult.status == "pending"))
    d = db.get(Document, did)
    if d and not left and d.person_check not in ("mismatch", "unknown"):
        d.status = "done"


@router.get("/review")
def review_queue(db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """Everything waiting for a person, across the people this account may edit."""
    people = [p for p, role in accessible_people(db, acc) if role.value in ("self", "caregiver")]
    ids = [p.id for p in people]
    if not ids:
        return {"documents": [], "scans": []}
    docs = list(db.scalars(select(Document).where(Document.person_id.in_(ids),
                                                   Document.status.in_(["queued", "processing", "review", "failed"]))
                           .order_by(Document.created_at.desc())))
    counts = _counts(db, [d.id for d in docs])
    names = {p.id: p.name for p in people}
    held = db.scalars(select(DicomStudy).where(DicomStudy.person_id.in_(ids), DicomStudy.imaging_study_id.is_(None)).order_by(DicomStudy.created_at.desc()))
    return {"documents": [{**document(d, counts[d.id]), "person_name": names.get(d.person_id)} for d in docs],
            "scans": [dicom.held_view(db, s) for s in held]}
