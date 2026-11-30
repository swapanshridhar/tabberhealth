"""A small Postgres-backed job queue (FOR UPDATE SKIP LOCKED)."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from datetime import timedelta

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from .models import Document, Job

log = logging.getLogger("tabberhealth.jobs")
HANDLERS: dict[str, Callable[[Session, dict], None]] = {}
GIVE_UP: dict[str, Callable[[Session, dict], None]] = {}  # what to tidy up once a kind of job is given up on
MAX_ATTEMPTS = 3
BUSY_DELAY_S = 10


class Busy(Exception):  # noqa: N818 - it says what happened; nothing went wrong
    """A handler can't run yet because another job holds what it needs, such as a shared speech-to-text server:
    the job goes back in the queue for a little later, and the try doesn't count."""


def handler(kind: str, give_up: Callable[[Session, dict], None] | None = None):
    def deco(fn):
        HANDLERS[kind] = fn
        if give_up:
            GIVE_UP[kind] = give_up
        return fn
    return deco


def _given_up(db: Session, job: Job) -> None:
    fn = GIVE_UP.get(job.kind)
    if not fn:
        return
    try:
        fn(db, job.payload)
    except Exception:
        log.exception("tidying up after job %s (%s) failed", job.id, job.kind)


def enqueue(db: Session, kind: str, payload: dict, delay_s: int = 0) -> Job:
    # The database's clock, as claim() compares with: the app's clock can be a little behind it (another host, or a
    # container), and a job queued "now" would then wait.
    job = Job(kind=kind, payload=payload, run_after=func.now() + timedelta(seconds=delay_s))
    db.add(job)
    return job


def claim(db: Session) -> Job | None:
    row = db.execute(text(
        "UPDATE job SET status='running', attempts=attempts+1, updated_at=now() "
        "WHERE id = (SELECT id FROM job WHERE status='queued' AND run_after <= clock_timestamp() "
        "ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1) RETURNING id"
    )).first()
    db.commit()
    # As the UPDATE left it: a session that ran this job before still holds the row as it was then.
    return db.get(Job, row[0], populate_existing=True) if row else None


def run_one(db: Session) -> bool:
    job = claim(db)
    if not job:
        return False
    job_id, kind = job.id, job.kind  # after a failed write the session can't load these until it's rolled back
    fn = HANDLERS.get(kind)
    try:
        if not fn:
            raise RuntimeError(f"no handler for {kind}")
        fn(db, job.payload)
        job = db.get(Job, job_id)
        if job:
            job.status = "done"
            job.error = None
    except Busy:
        db.rollback()
        job = db.get(Job, job_id)
        if job:
            job.status, job.attempts = "queued", max(0, job.attempts - 1)
            job.run_after = func.now() + timedelta(seconds=BUSY_DELAY_S)
        db.commit()
        return True
    except Exception as e:
        log.exception("job %s (%s) failed", job_id, kind)
        db.rollback()
        job = db.get(Job, job_id)
        if not job:  # removed while it ran, along with what it was for
            db.commit()
            return True
        job.error = str(e)[:1000]
        if job.attempts >= MAX_ATTEMPTS:
            job.status = "failed"
            from . import problems

            problems.record("job_failed", f"A background task ({kind.replace('_', ' ')}) failed {job.attempts} times, "
                                          f"last on {problems.when()}.", alert=False)
            _given_up(db, job)
        else:
            job.status = "queued"
            job.run_after = func.now() + timedelta(seconds=30 * job.attempts)
    db.commit()
    return True


def pending_count(db: Session) -> int:
    return len(db.scalars(select(Job.id).where(Job.status.in_(["queued", "running"]))).all())


def recover_stuck(db: Session) -> None:
    """Jobs left running by a crash go back to the queue at start-up. One that's now been running
    MAX_ATTEMPTS times may be what's taking the worker down, so it's given up on, and its report says so."""
    for job in db.scalars(select(Job).where(Job.status == "running")):
        if job.attempts < MAX_ATTEMPTS:
            job.status = "queued"
            continue
        job.status, job.error = "failed", "It stopped the worker each time it ran."
        doc = db.get(Document, as_uuid(job.payload["document_id"])) if job.kind == "process_document" else None
        if doc:
            doc.status, doc.error = "failed", "Reading this report stopped TabberHealth's background worker each time, so it was left unread."
        if job.kind == "import_scans":
            from .ingest import dicom

            dicom.give_up(db, as_uuid(job.payload["import_id"]))
        _given_up(db, job)
    db.commit()


def as_uuid(v) -> uuid.UUID:
    return v if isinstance(v, uuid.UUID) else uuid.UUID(str(v))
