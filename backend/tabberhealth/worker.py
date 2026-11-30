"""The background worker: processes uploads, imports the watched folder,
sends medicine reminders, checks connections for new records and runs the
nightly backup.

Jobs (reading reports, backups) run on the main thread and can take
minutes; the periodic tasks run on their own thread so a long job never
holds up a medicine reminder."""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timedelta

from sqlalchemy import select

from . import heartbeat, logs, notify, problems, visit_audio
from .backup import run_backup
from .config import get_settings
from .connect import mail as connect_mail
from .connect import smart as connect_smart
from .connect import sync as connect_sync
from .db import session_factory
from .ingest.health_connect import sweep_leftovers
from .ingest.pipeline import name_vital_origins, process_document, vocabulary_check
from .jobs import as_uuid, handler, recover_stuck, run_one
from .meds import doses_on, food_note
from .models import DoseLog, Medication, Person, Setting

log = logging.getLogger("tabberhealth.worker")


@handler("process_document")
def _process(db, payload: dict) -> None:
    process_document(db, as_uuid(payload["document_id"]))


@handler("read_paper")
def _read_paper(db, payload: dict) -> None:
    from .ingest.paperwork import read_text

    read_text(db, as_uuid(payload["paper_file_id"]))


@handler("import_scans")
def _import_scans(db, payload: dict) -> None:
    from .ingest import dicom

    dicom.run_import(db, as_uuid(payload["import_id"]))


def backup_reported(db) -> dict:
    """Run a backup and keep Settings -> Health up to date about it."""
    try:
        out = run_backup(db)
    except Exception:
        log.exception("backup failed")
        db.rollback()
        out = {"ok": False, "message": f"The backup on {problems.when()} stopped with an error."}
    if out.get("ok"):
        problems.resolve("backup_failed")
    else:
        problems.record("backup_failed", out.get("message") or "The backup didn’t finish.")
    log.info("backup: %s", {k: v for k, v in out.items() if k in ("ok", "name", "size")})
    return out


@handler("connection_document")
def _process_connected(db, payload: dict) -> None:
    """A record a connection brought in: read like an upload, then what only a connection brings is filed."""
    doc_id = as_uuid(payload["document_id"])
    process_document(db, doc_id)
    from .models import Document

    doc = db.get(Document, doc_id)
    if connect_smart.file_scan(db, doc) | bool(connect_smart.file_profile(db, doc)) | connect_smart.file_note(db, doc):
        db.commit()


@handler(connect_sync.KIND)
def _pull(db, payload: dict) -> None:
    connect_sync.run(db, as_uuid(payload["connection_id"]))


@handler(connect_mail.KIND)
def _mail(db, payload: dict) -> None:
    connect_mail.run(db)


@handler("backup")
def _backup(db, payload: dict) -> None:
    backup_reported(db)


def _setting(db, key: str) -> dict:
    s = db.get(Setting, key)
    return s.value if s and isinstance(s.value, dict) else {}


def scan_watch_folder(db) -> None:
    """Files dropped in <watch>/<person name>/ are imported for that person."""
    from .ingest import dicom
    from .ingest.uploads import add_document

    root = get_settings().watch_dir
    if not root or not root.exists():
        return
    people = {p.name.lower(): p for p in db.scalars(select(Person))}
    for folder in root.iterdir():
        p = people.get(folder.name.lower())
        if not folder.is_dir() or not p:
            continue
        for f in sorted(folder.iterdir()):
            if f.is_file() and not f.name.startswith(".") and (time.time() - f.stat().st_mtime) > 10:
                data = f.read_bytes()
                if dicom.looks_like_scans(data):
                    dicom.import_bytes(db, p.id, data)
                    log.info("imported scan files from the watch folder")
                elif add_document(db, p.id, data, f.name, source="folder"):
                    log.info("imported a file from the watch folder")  # no names in the log
                done = folder / "imported"
                done.mkdir(exist_ok=True)
                f.rename(done / f.name)
    db.commit()


CATCH_UP = timedelta(hours=2)  # a reminder missed by longer than this is no use any more


def send_reminders(db, now: datetime) -> None:
    """One notification per person for every dose time reached since the last
    run (so nothing is skipped if the worker was busy or restarted), unless
    the dose is already logged. The household's address gets each one named;
    a person's own login gets "Time for your ...", and anyone else who gets
    their reminders on their own topic gets the named one (notify.logins_for)."""
    if not notify.targets(db):
        return
    now = now.replace(second=0, microsecond=0)
    try:
        last = datetime.fromisoformat(_setting(db, "reminders_sent").get("upto", ""))
    except ValueError:
        last = now - timedelta(minutes=1)
    last = max(last, now - CATCH_UP)
    if last >= now:
        return
    due: dict = {}  # person id -> what's due for them
    for m in db.scalars(select(Medication).where(Medication.reminders.is_(True))):
        for slot in m.times or []:
            try:
                h, mi = (int(x) for x in slot.split(":"))
            except ValueError:
                continue
            for day in {last.date(), now.date()}:
                at = datetime.combine(day, datetime.min.time()).replace(hour=h, minute=mi)
                if not (last < at <= now) or slot not in doses_on(m, day):
                    continue
                taken = db.scalar(select(DoseLog).where(DoseLog.medication_id == m.id, DoseLog.day == day, DoseLog.slot == slot))
                if not taken:
                    late = f" (due {slot})" if now - at > timedelta(minutes=5) else ""
                    food = f", {food_note(m).lower()}" if m.food else ""
                    due.setdefault(m.person_id, []).append(f"{m.name} {m.dose or ''}".strip() + food + late)
    names = {p.id: p.name for p in db.scalars(select(Person).where(Person.id.in_(list(due))))} if due else {}
    for pid, meds in due.items():
        if notify.send(db, "Medicines", f"{names[pid]}: time for {', '.join(meds)}", names[pid]):
            problems.resolve("notify_failed")
        else:
            problems.record("notify_failed", f"A medicine reminder at {now:%H:%M} couldn’t be delivered.", alert=False)
    sends = [(url, f"Time for your {', '.join(due[pid])}" if own else f"{names[pid]}: time for {', '.join(due[pid])}")
             for url, people in notify.logins_for(db, list(due)) for pid, own in people]
    notify.deliver(sends, "Medicines", "pill", f"A medicine reminder at {now:%H:%M}")
    db.merge(Setting(key="reminders_sent", value={"upto": now.isoformat()}))
    db.commit()


def _who(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def checkin_reminder(db, now: datetime) -> None:
    """Once a day at the chosen time: a nudge to check in, for the people who
    have checked in during the last month but not yet today. The household's
    address hears about all of them; each login with its own topic gets one
    message listing only the people it gets reminders for, itself as "you"."""
    from .models import CheckIn

    at = (_setting(db, "general").get("checkin_reminder") or "").strip()
    if not at or now.strftime("%H:%M") < at or not notify.targets(db):
        return
    today = now.date()
    if _setting(db, "checkin_reminder_sent").get("day") == today.isoformat():
        return
    db.merge(Setting(key="checkin_reminder_sent", value={"day": today.isoformat()}))
    db.commit()
    recent = set(db.scalars(select(CheckIn.person_id).where(CheckIn.day >= today - timedelta(days=30))))
    done = set(db.scalars(select(CheckIn.person_id).where(CheckIn.day == today)))
    people = list(db.scalars(select(Person).where(Person.id.in_(recent - done)).order_by(Person.created_at))) if recent - done else []
    if not people:
        return
    notify.send(db, "How was today?", f"A 10-second check-in for {_who([p.name for p in people])} in TabberHealth.", tag="wave")
    names = {p.id: p.name for p in people}
    sends = []
    for url, them in notify.logins_for(db, list(names)):
        who = ["you"] * any(own for _, own in them) + [names[pid] for pid, own in them if not own]
        sends.append((url, f"A 10-second check-in for {_who(who)} in TabberHealth."))
    notify.deliver(sends, "How was today?", "wave", "The evening check-in reminder")


def nightly(db, now: datetime) -> None:
    conf = _setting(db, "backup")
    if not (conf.get("passphrase") or conf.get("recipient")):
        return
    if now.hour != int(conf.get("hour", 3)):
        return
    today = now.date().isoformat()
    if _setting(db, "backup_tried").get("day") == today:
        return  # one try a night, even if it failed: no retry every 30 seconds
    db.merge(Setting(key="backup_tried", value={"day": today}))
    db.commit()
    backup_reported(db)


DISK_LOW_GB = 2.0


def check_disk(db) -> None:
    import shutil

    d = get_settings().data_dir
    if not d.exists():
        return
    free = shutil.disk_usage(d).free / 1e9
    if free < DISK_LOW_GB:
        problems.record("disk_low", f"{free:.1f} GB left on the disk that holds TabberHealth’s data.")
    else:
        problems.resolve("disk_low")


def _clean_scan_imports(db) -> None:
    from .ingest import dicom

    dicom.clean_stale(db)


def periodic(Session) -> None:
    """Every 30 seconds: the watch folder, medicine reminders, the nightly backup."""
    while True:
        now = datetime.now()
        for fn in (scan_watch_folder, _clean_scan_imports, visit_audio.sweep, lambda d, now=now: send_reminders(d, now), lambda d, now=now: nightly(d, now), check_disk,
                   heartbeat.beat, lambda d, now=now: checkin_reminder(d, now), connect_sync.due, connect_mail.due, vocabulary_check,
                   name_vital_origins):
            with Session() as db:
                try:
                    fn(db)
                except Exception:
                    log.exception("periodic task failed")
                    db.rollback()
        time.sleep(30)


def work_once(Session) -> bool:
    """Run one job, if there is one. Something going wrong around a job, such as the database
    restarting, isn't a reason to stop: every other report and reminder still has to happen."""
    try:
        with Session() as db:
            return run_one(db)
    except Exception:
        log.exception("couldn't run a job; trying again")
        return False


def main() -> None:
    logs.setup()
    Session = session_factory()
    with Session() as db:
        recover_stuck(db)
    sweep_leftovers()
    threading.Thread(target=periodic, args=(Session,), name="periodic", daemon=True).start()
    log.info("worker started")
    while True:
        if not work_once(Session):
            time.sleep(1.0)


if __name__ == "__main__":
    main()
