"""Adding files: store, de-duplicate, queue for processing."""

from __future__ import annotations

import hashlib
import logging
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import EDIT_ROLES, accessible_people
from ..jobs import enqueue
from ..models import Account, Document, Person, Role
from . import pdf, storage

log = logging.getLogger("tabberhealth.uploads")
MAX_UPLOAD = 200_000_000
TOO_LARGE = "Larger than 200 MB"
NOT_A_REPORT = "Not a PDF or a photo"


def add_document(
    db: Session, person_id: uuid.UUID, data: bytes, filename: str, *,
    source: str = "upload", uploaded_by: uuid.UUID | None = None, auto_accept: bool = False,
    kind: str = "lab", job: str = "process_document",
) -> Document | None:
    """`job` reads it: a connection's own reads it and then files what only it brings (connect/smart.py)."""
    sha = storage.store(data)
    existing = db.scalar(select(Document).where(Document.sha256 == sha, Document.person_id == person_id))
    if existing:
        return None  # the same file is already in this person's records
    mime = storage.sniff_mime(data, filename)
    doc = Document(
        person_id=person_id, sha256=sha, filename=filename[:300] or "file",
        mime=mime, size=len(data), source=source, pages=_pages(data, mime),
        uploaded_by=uploaded_by, auto_accept=auto_accept, kind=kind,
    )
    db.add(doc)
    db.flush()
    enqueue(db, job, {"document_id": str(doc.id)})
    return doc


def _pages(data: bytes, mime: str) -> int | None:
    """How many pages, so a phone can say "Reading… 3 pages" before reading starts."""
    if mime.startswith("image/"):
        return 1
    if mime != "application/pdf":
        return None
    try:
        return pdf.page_count(data)
    except Exception:  # noqa: BLE001 - a damaged PDF says so when it is read, not here
        log.info("couldn't count the pages of a PDF")
        return None


def add_reports(
    db: Session, account: Account, files: list[tuple[str, bytes]], *, source: str, person_id: uuid.UUID | None = None,
) -> tuple[Person | None, list[Document], list[dict]]:
    """Add files with no question about whose they are, for the ways in that have
    no form (sharing from another app, the camera, a phone's key). They start on
    the record on screen, or else the account's own, and the name printed on each
    report then files it (see pipeline._file_by_name). Returns (that person, added,
    skipped); the person is None if this account can't add to any record.

    Only PDFs and photos: a ZIP or a portal export can change a record without a
    review, which is for someone who chose to import it, on the upload sheet."""
    people = [(p, r) for p, r in accessible_people(db, account) if r in EDIT_ROLES]
    start = (next((p for p, _ in people if p.id == person_id), None)
             or next((p for p, r in people if r == Role.self_), None)
             or (people[0][0] if people else None))
    if not start:
        return None, [], []
    names = {p.id: p.name for p, _ in people}
    added, skipped = [], []
    for filename, data in files:
        if len(data) > MAX_UPLOAD:
            skipped.append({"filename": filename, "reason": TOO_LARGE})
            continue
        from . import dicom

        if dicom.looks_like_scans(data):  # a scan's own files, as on the upload sheet: never a document, never read by an AI
            dicom.import_bytes(db, start.id, data, uploaded_by=account.id)
            skipped.append({"filename": filename, "reason": f"A scan file: it’s being added to {start.name}’s scans."})
            continue
        mime = storage.sniff_mime(data, filename)
        if mime != "application/pdf" and not mime.startswith("image/"):
            skipped.append({"filename": filename, "reason": NOT_A_REPORT})
            continue
        # filed by its name, a report may be on someone else's record by now: don't read it twice
        sha = hashlib.sha256(data).hexdigest()
        seen = db.scalar(select(Document).where(Document.sha256 == sha, Document.person_id.in_(names)).limit(1))
        if seen:
            skipped.append({"filename": filename, "reason": f"Already in {names[seen.person_id]}’s record"})
            continue
        doc = add_document(db, start.id, data, filename or "file", source=source, uploaded_by=account.id)
        if doc:
            added.append(doc)
    return start, added, skipped
