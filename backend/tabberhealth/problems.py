"""Problems with the install, kept for the household admin: shown in
Settings -> Health with what to do, counted on Today, and sent to the
household's phones for the ones that need action soon.

A problem says what went wrong and what to do, never whose record or which
values: no names, file names or model output. Each is recorded in its own
transaction, so a failing task's rollback can't lose it. Repeats of an open
problem are counted rather than listed again, and a later success resolves
it ("The AI is back").
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

log = logging.getLogger("tabberhealth.problems")

# kind: (title, what to do, send to phones)
KINDS: dict[str, tuple[str, str, bool]] = {
    "backup_failed": ("The backup didn’t finish",
                      "Check that the backup folder is mounted and has space, then press Back up now in Settings → Backups.", True),
    "ai_unreachable": ("The AI couldn’t be used",
                       "Reports were read with the built-in rules meanwhile, and Ask didn’t answer. Check that the AI server is "
                       "running, then press Test in Settings → AI.", True),
    "report_failed": ("A report couldn’t be read",
                      "Open it from Records and press Read again, or delete it and upload a clearer copy.", False),
    "notify_failed": ("Reminders couldn’t be sent",
                      "Check the ntfy or Home Assistant address in Settings → Notifications.", False),
    "notify_login_failed": ("Reminders couldn’t reach someone’s own phone",
                            "Their own topic is on your household’s ntfy server: check that the server is running and "
                            "accepts new topics. Each person can send themselves a test in Settings → You and display.", False),
    "job_failed": ("A background task failed",
                   "TabberHealth tried three times. If it keeps happening, download the diagnostics below and report it.", False),
    "connection_failed": ("A connection couldn’t bring in new records",
                          "Open Settings → Connections to see which one and why. Press Check now to try again, or connect it "
                          "again if it asks you to sign in.", False),
    "disk_low": ("The disk is nearly full",
                 "Free some space on the server, or move TabberHealth’s data folder to a larger disk: uploads and backups need room.", True),
}


def _session() -> Session:
    from .db import session_factory

    return session_factory()()


def record(kind: str, message: str, document_id: uuid.UUID | None = None, alert: bool = True) -> None:
    """Note a problem (or one more of an open one)."""
    from .models import Problem

    try:
        with _session() as db:
            p = db.scalar(select(Problem).where(Problem.kind == kind, Problem.resolved_at.is_(None),
                                                Problem.document_id == document_id if document_id else Problem.document_id.is_(None)))
            now = datetime.now(UTC)
            if p:
                p.count += 1
                p.last_at, p.message = now, message
                db.commit()
                return
            db.add(Problem(kind=kind, message=message, document_id=document_id, first_at=now, last_at=now))
            db.commit()
            if alert and KINDS.get(kind, ("", "", False))[2]:
                from . import notify

                notify.send(db, "TabberHealth needs attention", f"{KINDS[kind][0]}. {message} Open Settings → Health.", tag="warning")
    except Exception:  # noqa: BLE001 - reporting a problem must never cause another
        log.exception("couldn't record a %s problem", kind)


def resolve(kind: str, document_id: uuid.UUID | None = None) -> None:
    """It works again: close the open problems of this kind (for this document)."""
    from .models import Problem

    try:
        with _session() as db:
            q = select(Problem).where(Problem.kind == kind, Problem.resolved_at.is_(None))
            if document_id:
                q = q.where(Problem.document_id == document_id)
            for p in db.scalars(q):
                p.resolved_at = datetime.now(UTC)
            db.commit()
    except Exception:  # noqa: BLE001
        log.exception("couldn't resolve %s problems", kind)


def listing(db: Session, days: int = 30) -> list[dict]:
    """Open problems first, then those resolved in the last `days`."""
    from .models import Document, Problem

    since = datetime.now(UTC) - timedelta(days=days)
    rows = db.scalars(select(Problem).where((Problem.resolved_at.is_(None)) | (Problem.last_at >= since))
                      .order_by(Problem.resolved_at.is_not(None), Problem.last_at.desc()).limit(100))
    return [{"id": str(p.id), "kind": p.kind, "title": KINDS.get(p.kind, (p.kind, "", False))[0], "message": p.message,
             "fix": KINDS.get(p.kind, ("", "", False))[1], "count": p.count, "first_at": p.first_at.isoformat(),
             "last_at": p.last_at.isoformat(), "resolved_at": p.resolved_at.isoformat() if p.resolved_at else None,
             "document_id": str(p.document_id) if p.document_id else None,
             "person_id": str(d.person_id) if p.document_id and (d := db.get(Document, p.document_id)) else None} for p in rows]


def open_count(db: Session) -> int:
    from sqlalchemy import func

    from .models import Problem

    return db.scalar(select(func.count()).select_from(Problem).where(Problem.resolved_at.is_(None))) or 0


def llm_reason(e: Exception) -> str:
    """Why an AI call failed, in words that carry no model output."""
    t = str(e)
    if "Could not reach" in t:
        return "It couldn’t be reached."
    if "returned" in t:
        code = next((w.rstrip(":") for w in t.split() if w.rstrip(":").isdigit()), "")
        return f"It answered with an error{f' ({code})' if code else ''}."
    if "not valid JSON" in t:
        return "Its answer wasn’t in a form TabberHealth could use."
    return "It didn’t answer."


def when(d: datetime | None = None) -> str:
    return (d or datetime.now(UTC)).astimezone().strftime("%-d %b, %H:%M")
