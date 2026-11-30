"""Today, labs, medicines, body, journal, profile, visits, questions."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import calc, cycle, sections, wellbeing
from ..analytes import catalog
from ..auth import EDIT_ROLES, audit, current_account, note_view, require_person, role_for
from ..calc import VITAL_METRICS, clean_context
from ..db import get_db
from ..ingest import dicom
from ..ingest.imaging import MODALITIES, follow_up_date, study_name
from ..insights import calculators as worked_out
from ..insights import compare_periods, flag_of, overview, series, trusted_results, what_changed
from ..meds import (
    active_on,
    clean_schedule,
    doses_on,
    food_note,
    how_often,
    iso,
    next_due,
    refill_days_left,
    related_analytes,
    schedule_today,
)
from ..models import (
    Account,
    CheckIn,
    DicomStudy,
    Document,
    DoseLog,
    Episode,
    ImagingStudy,
    JournalEntry,
    LabResult,
    Medication,
    Paper,
    Period,
    Person,
    ProfileItem,
    Question,
    Reminder,
    Role,
    Target,
    Visit,
    Vital,
)
from ..serialize import (
    URGENT_NEW_DAYS,
    imaging_study,
    medication,
    profile_item,
    question,
    reminder,
    urgent_is_new,
    visit,
    vital,
)
from ..summary import build as build_summary
from ..visit_changes import between as changes_between
from .care import contact as care_contact
from .care import primary as primary_care
from .care import provider as care_provider
from .connections import alerts as connection_alerts
from .paperwork import card_insurance, current_cards, on_emergency_card, picture

router = APIRouter(prefix="/api/people/{pid}")


def _today() -> date:
    return datetime.now().date()


def _p(db: Session, acc: Account, pid: uuid.UUID, edit: bool = False) -> Person:
    return require_person(db, acc, pid, edit=edit)


def _sensitive_ok(db: Session, acc: Account, pid: uuid.UUID) -> bool:
    from ..models import Grant, Role
    g = db.get(Grant, (acc.id, pid))
    return bool(g and (g.role == Role.self_ or g.share_sensitive))


# ---------------------------------------------------------------- summary


@router.get("/summary")
def person_summary(pid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """Where things stand: what needs a look, what to raise with the doctor, what's ongoing, what's better, what's new."""
    p = _p(db, acc, pid)
    return build_summary(db, p, sensitive=_sensitive_ok(db, acc, pid), self_view=role_for(db, acc, pid) == Role.self_,
                         today=_today(), reminders=_shown_reminders(db, pid))


# ---------------------------------------------------------------- today


@router.get("/today")
def today(pid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    p = _p(db, acc, pid)
    t = _today()
    pending_docs = list(db.scalars(select(Document).where(Document.person_id == pid, Document.status.in_(["review", "queued", "processing"]))))
    pending_values = db.scalars(select(LabResult.id).where(LabResult.person_id == pid, LabResult.status == "pending")).all()
    critical = [r for r in db.scalars(select(LabResult).where(LabResult.person_id == pid, LabResult.flag == "critical",
                                                                LabResult.status.in_(["confirmed", "auto", "pending"])))
                if r.collected_on and urgent_is_new(r.collected_on, t)]
    meds = list(db.scalars(select(Medication).where(Medication.person_id == pid)))
    logs = list(db.scalars(select(DoseLog).where(DoseLog.medication_id.in_([m.id for m in meds] or [uuid.uuid4()]), DoseLog.day == t)))
    visits = list(db.scalars(select(Visit).where(Visit.person_id == pid, Visit.at >= datetime.now(UTC) - timedelta(hours=6))
                             .order_by(Visit.at).limit(3)))
    qs = {v.id: 0 for v in visits}
    for q in db.scalars(select(Question).where(Question.person_id == pid, Question.done.is_(False))):
        if q.visit_id in qs:
            qs[q.visit_id] += 1
    open_q = db.scalars(select(Question.id).where(Question.person_id == pid, Question.done.is_(False), Question.visit_id.is_(None))).all()
    shown = _shown_reminders(db, pid)
    reminders = list(db.scalars(shown.where(Reminder.done.is_(False), Reminder.due_on <= t + timedelta(days=60)).order_by(Reminder.due_on)))
    later = len(db.scalars(shown.where(Reminder.done.is_(False), Reminder.due_on > t + timedelta(days=60))).all())
    refills = []
    for m in meds:
        left = refill_days_left(m, t)
        if active_on(m, t) and left is not None and left <= 10:
            refills.append({"medication_id": str(m.id), "name": f"{m.name} {m.dose or ''}".strip(), "days_left": left})
    return {
        "person_id": str(p.id),
        "needs_review": {"documents": len([d for d in pending_docs if d.status == "review"]),
                         "processing": len([d for d in pending_docs if d.status != "review"]),
                         "values": len(pending_values),
                         "whose": [{"id": str(d.id), "printed_name": d.printed_name, "reason": (d.person_hint or {}).get("reason")}
                                   for d in pending_docs if d.status == "review" and d.person_check in ("mismatch", "unknown")],
                         "scans_whose": [] if role_for(db, acc, pid) not in EDIT_ROLES else
                         [{"id": str(s.id), "printed_name": s.printed_name}
                          for s in db.scalars(select(DicomStudy).where(DicomStudy.person_id == pid, DicomStudy.imaging_study_id.is_(None)))],
                         "latest": [{"id": str(d.id), "lab_name": d.lab_name, "collected_on": d.collected_on.isoformat() if d.collected_on else None,
                                     "filename": d.filename} for d in pending_docs if d.status == "review"][:3]},
        "connections": connection_alerts(db, pid) if role_for(db, acc, pid) in EDIT_ROLES else [],
        "critical": [{"id": str(r.id), "analyte": r.analyte, "name": (catalog().get(r.analyte).name if catalog().get(r.analyte) else r.printed_name),
                      "value": r.value_std if r.value_std is not None else r.value, "unit": r.unit_std or r.unit,
                      "on": r.collected_on.isoformat()} for r in critical],
        "followups": [{"id": str(r.id), "analyte": r.analyte, "name": (catalog().get(r.analyte).name if catalog().get(r.analyte) else r.printed_name),
                       "value": r.value_std if r.value_std is not None else r.value, "unit": r.unit_std or r.unit,
                       "on": r.collected_on.isoformat()}
                      for r in db.scalars(select(LabResult).where(
                          LabResult.person_id == pid, LabResult.flag == "critical", LabResult.status.in_(["confirmed", "auto"]),
                          LabResult.followup.is_(None), LabResult.collected_on < t - timedelta(days=URGENT_NEW_DAYS),
                      ).order_by(LabResult.collected_on.desc()).limit(5))],
        "what_changed": what_changed(db, p),
        "visits": [{**visit(v), "open_questions": qs.get(v.id, 0) + len(open_q)} for v in visits],
        "reminders": [reminder(r) for r in reminders],
        "reminders_later": later,
        "refills": refills,
        "meds_today": schedule_today([m for m in meds if m.reminders], logs, t),
    }


# ---------------------------------------------------------------- labs


@router.get("/labs")
def labs(pid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    return overview(db, _p(db, acc, pid))


@router.get("/labs/{slug}")
def lab_detail(pid: uuid.UUID, slug: str, compare: date | None = None, db: Session = Depends(get_db),
               acc: Account = Depends(current_account)) -> dict:
    p = _p(db, acc, pid)
    s = series(db, p, slug)
    if compare:
        rel = [slug, *s["related"]]
        s["compare"] = {"pivot": compare.isoformat(), "rows": compare_periods(db, p, compare, rel)}
    return s


@router.get("/compare")
def compare(pid: uuid.UUID, pivot: date, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    return {"pivot": pivot.isoformat(), "rows": compare_periods(db, _p(db, acc, pid), pivot)}


class TargetIn(BaseModel):
    low: float | None = None
    high: float | None = None
    note: str | None = None


@router.put("/targets/{slug}")
def set_target(pid: uuid.UUID, slug: str, body: TargetIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _p(db, acc, pid, edit=True)
    if body.low is None and body.high is None:
        t = db.get(Target, (pid, slug))
        if t:
            db.delete(t)
    else:
        db.merge(Target(person_id=pid, analyte=slug, low=body.low, high=body.high, note=body.note))
    db.commit()
    return {"ok": True}


@router.get("/calculators")
def calculators(pid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    return worked_out(db, _p(db, acc, pid))


# ---------------------------------------------------------------- medicines


class MedIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    kind: str = Field(default="rx", pattern="^(rx|otc|supplement)$")
    brand: str | None = None
    dose: str | None = None
    instructions: str | None = None
    times: list[str] = []
    schedule: dict | None = None
    food: Literal["before", "with", "after", "empty"] | None = None
    started_on: date | None = None
    stops_on: date | None = None  # a course, such as seven days of antibiotics: its first day without
    reason: str | None = None
    prescriber: str | None = None
    reminders: bool = True
    pack_size: int | None = None
    pack_started_on: date | None = None
    visit_id: uuid.UUID | None = None  # the visit it was prescribed at

    _schedule = field_validator("schedule")(clean_schedule)

    @model_validator(mode="after")
    def _a_schedule_needs_a_time(self) -> MedIn:
        if self.schedule and not self.times:
            raise ValueError("Choose a time for the dose")
        return self


def _med(db: Session, acc: Account, pid: uuid.UUID, mid: uuid.UUID) -> Medication:
    _p(db, acc, pid, edit=True)
    m = db.get(Medication, mid)
    if not m or m.person_id != pid:
        raise HTTPException(404, "No such medicine")
    return m


@router.get("/medications")
def list_meds(pid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _p(db, acc, pid)
    t = _today()
    meds = list(db.scalars(select(Medication).where(Medication.person_id == pid).order_by(Medication.started_on.desc().nullslast())))
    return {"current": [{**medication(m, related_analytes(m), refill_days_left(m, t)), "next_due": iso(next_due(m, t))}
                        for m in meds if active_on(m, t) or (m.started_on and m.started_on > t)],
            "past": [medication(m, related_analytes(m)) for m in meds if m.stopped_on and m.stopped_on <= t]}


def _visit_of(db: Session, pid: uuid.UUID, vid: uuid.UUID | None) -> uuid.UUID | None:
    """A visit given with something that came of it: only one of this person's own."""
    if vid is None:
        return None
    v = db.get(Visit, vid)
    if not v or v.person_id != pid:
        raise HTTPException(404, "No such visit")
    return v.id


def _course_end(m: Medication, stops_on: date | None) -> None:
    if stops_on:
        if m.started_on and stops_on <= m.started_on:
            raise HTTPException(422, "The day it stops has to be after the day it starts.")
        m.stopped_on, m.stop_reason = stops_on, m.stop_reason or "Course finished"
    elif m.stopped_on and m.stopped_on > _today():
        m.stopped_on = m.stop_reason = None  # the planned end taken off


@router.post("/medications")
def add_med(pid: uuid.UUID, body: MedIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _p(db, acc, pid, edit=True)
    m = Medication(person_id=pid, **body.model_dump(exclude={"stops_on", "visit_id"}), visit_id=_visit_of(db, pid, body.visit_id))
    _course_end(m, body.stops_on)
    db.add(m)
    audit(db, acc, pid, "medication.add", name=m.name)
    db.commit()
    return medication(m, related_analytes(m))


class MedChange(BaseModel):
    dose: str | None = None
    times: list[str] | None = None
    schedule: dict | None = None
    food: Literal["before", "with", "after", "empty"] | None = None
    instructions: str | None = None
    on: date | None = None
    visit_id: uuid.UUID | None = None

    _schedule = field_validator("schedule")(clean_schedule)


@router.post("/medications/{mid}/change")
def change_dose(pid: uuid.UUID, mid: uuid.UUID, body: MedChange, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """A dose change keeps history: the old entry stops, a new one starts."""
    m = _med(db, acc, pid, mid)
    on = body.on or _today()
    m.stopped_on, m.stop_reason = on, "Dose changed"
    sent = body.model_fields_set
    n = Medication(person_id=pid, name=m.name, kind=m.kind, brand=m.brand, dose=body.dose or m.dose,
                   instructions=body.instructions or m.instructions, times=body.times if body.times is not None else m.times,
                   schedule=body.schedule if "schedule" in sent else m.schedule, food=body.food if "food" in sent else m.food,
                   started_on=on, reason=m.reason, prescriber=m.prescriber, replaces_id=m.id, reminders=m.reminders,
                   related_analytes=m.related_analytes, pack_size=m.pack_size, pack_started_on=m.pack_started_on,
                   visit_id=_visit_of(db, pid, body.visit_id))
    db.add(n)
    audit(db, acc, pid, "medication.change", name=m.name, dose=n.dose)
    db.commit()
    return medication(n, related_analytes(n))


class MedStop(BaseModel):
    on: date | None = None
    reason: str = "Stopped"
    visit_id: uuid.UUID | None = None


@router.post("/medications/{mid}/stop")
def stop_med(pid: uuid.UUID, mid: uuid.UUID, body: MedStop, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    m = _med(db, acc, pid, mid)
    m.stopped_on, m.stop_reason = body.on or _today(), body.reason
    m.stop_visit_id = _visit_of(db, pid, body.visit_id)
    db.commit()
    return medication(m)


@router.patch("/medications/{mid}")
def edit_med(pid: uuid.UUID, mid: uuid.UUID, body: MedIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    m = _med(db, acc, pid, mid)
    for k, v in body.model_dump(exclude={"stops_on", "visit_id"}).items():
        setattr(m, k, v)
    if "stops_on" in body.model_fields_set:
        _course_end(m, body.stops_on)
    db.commit()
    return medication(m, related_analytes(m))


@router.delete("/medications/{mid}")
def delete_med(pid: uuid.UUID, mid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    db.delete(_med(db, acc, pid, mid))
    db.commit()
    return {"ok": True}


class DoseIn(BaseModel):
    slot: str
    status: str = Field(default="taken", pattern="^(taken|skipped|undo)$")
    day: date | None = None


@router.post("/medications/{mid}/dose")
def log_dose(pid: uuid.UUID, mid: uuid.UUID, body: DoseIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    m = _med(db, acc, pid, mid)
    day = body.day or _today()
    row = db.scalar(select(DoseLog).where(DoseLog.medication_id == m.id, DoseLog.day == day, DoseLog.slot == body.slot))
    if body.status == "undo":
        if row:
            db.delete(row)
    elif row:
        row.status, row.at = body.status, datetime.now(UTC)
    else:
        db.add(DoseLog(medication_id=m.id, day=day, slot=body.slot, status=body.status))
    db.commit()
    return {"ok": True}


@router.get("/medications/adherence")
def adherence(pid: uuid.UUID, days: int = Query(30, ge=1, le=365), db: Session = Depends(get_db),
              acc: Account = Depends(current_account)) -> dict:
    """The last `days` full days, not today: today's later doses aren't missed yet."""
    _p(db, acc, pid)
    today = _today()
    since = today - timedelta(days=days)
    meds = list(db.scalars(select(Medication).where(Medication.person_id == pid)))
    logs = list(db.scalars(select(DoseLog).where(DoseLog.medication_id.in_([m.id for m in meds] or [uuid.uuid4()]),
                                                 DoseLog.day >= since, DoseLog.day < today)))
    out = []
    for m in meds:
        expected = sum(len(doses_on(m, since + timedelta(days=d))) for d in range(days))
        taken = min(expected, len([lg for lg in logs if lg.medication_id == m.id and lg.status == "taken"]))
        if expected:
            out.append({"medication_id": str(m.id), "name": m.name, "expected": expected, "taken": taken,
                        "missed": max(0, expected - taken)})
    return {"days": days, "medications": out}


# ---------------------------------------------------------------- body


class VitalIn(BaseModel):
    metric: str = Field(pattern=f"^({'|'.join(VITAL_METRICS)})$")
    value: float
    value2: float | None = None
    unit: str
    at: datetime | None = None
    context: dict | None = None

    @model_validator(mode="after")
    def _when_and_how(self) -> VitalIn:
        self.context = clean_context(self.metric, self.context)
        # Taken, not typed in: a few minutes' slack, for a phone whose clock is ahead.
        if self.at and (self.at if self.at.tzinfo else self.at.replace(tzinfo=UTC)) > datetime.now(UTC) + timedelta(minutes=5):
            raise ValueError("A reading can't be from the future. Choose when it was taken.")
        return self


@router.get("/vitals")
def list_vitals(pid: uuid.UUID, metric: str | None = None, days: int = 3650, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _p(db, acc, pid)
    q = select(Vital).where(Vital.person_id == pid, Vital.at >= datetime.now(UTC) - timedelta(days=days))
    if metric:
        q = q.where(Vital.metric == metric)
    return {"vitals": [vital(v) for v in db.scalars(q.order_by(Vital.at))]}


@router.post("/vitals")
def add_vital(pid: uuid.UUID, body: VitalIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _p(db, acc, pid, edit=True)
    v = Vital(person_id=pid, metric=body.metric, value=body.value, value2=body.value2, unit=body.unit,
              at=body.at or datetime.now(UTC), source="manual", context=body.context, origin=(acc.display_name or None) and acc.display_name[:200])
    db.add(v)
    db.commit()
    return vital(v)


@router.delete("/vitals/{vid}")
def delete_vital(pid: uuid.UUID, vid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _p(db, acc, pid, edit=True)
    v = db.get(Vital, vid)
    if v and v.person_id == pid:
        db.delete(v)
        db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- how you feel


# ---------------------------------------------------------------- scans and X-rays


class MeasurementIn(BaseModel):
    label: str = Field(min_length=1, max_length=120)
    value: str = Field(min_length=1, max_length=60)
    unit: str | None = Field(default=None, max_length=40)
    page: int | None = Field(default=None, ge=1, le=10000)


class StudyIn(BaseModel):
    modality: str = Field(default="other", pattern=f"^({'|'.join(MODALITIES)})$")
    test_name: str | None = Field(default=None, max_length=200)
    body_part: str | None = Field(default=None, max_length=200)
    studied_on: date | None = None
    facility: str | None = Field(default=None, max_length=200)
    clinic_address: str | None = Field(default=None, max_length=500)
    performed_by: str | None = Field(default=None, max_length=200)
    ordered_by: str | None = Field(default=None, max_length=200)
    ordered_on: date | None = None
    findings: str | None = Field(default=None, max_length=20000)
    impression: str | None = Field(default=None, max_length=20000)
    follow_up: str | None = Field(default=None, max_length=2000)
    report_text: str | None = Field(default=None, max_length=40000)
    measurements: list[MeasurementIn] = Field(default_factory=list, max_length=100)


class NotesIn(BaseModel):
    my_understanding: str | None = Field(default=None, max_length=20000)
    doctor_said: str | None = Field(default=None, max_length=20000)


def _study(db: Session, acc: Account, pid: uuid.UUID, sid: uuid.UUID) -> ImagingStudy:
    _p(db, acc, pid, edit=True)
    s = db.get(ImagingStudy, sid)
    if not s or s.person_id != pid:
        raise HTTPException(404, "No such scan")
    return s


def _worth_a_reminder(due: date) -> bool:
    """Overdue ones too, as a repeat scan that was missed is worth seeing, unless it's so long ago that this is someone filing old papers."""
    return (_today() - due).days <= 365


def _confirm_study(db: Session, acc: Account, s: ImagingStudy) -> dict | None:
    """It counts now. A follow-up the report dates becomes a reminder, once."""
    s.status = "confirmed"
    audit(db, acc, s.person_id, "imaging.confirm", study=s.id)
    s.details_checked_at = s.details_checked_at or datetime.now(UTC)
    due = follow_up_date(s.follow_up, s.studied_on)
    if due and _worth_a_reminder(due) and not db.scalar(select(Reminder.id).where(Reminder.imaging_study_id == s.id).limit(1)):
        r = Reminder(person_id=s.person_id, text=f"{study_name(s)} follow-up: {s.follow_up}"[:300], due_on=due, imaging_study_id=s.id)
        db.add(r)
        db.flush()
        return reminder(r)
    return None


def _follow_up_status(s: ImagingStudy, r: Reminder | None) -> dict | None:
    """When a scan's follow-up falls and whether anything will remind anyone of it, so the page never implies a reminder that doesn't exist."""
    if not s.follow_up and not r:
        return None
    due = follow_up_date(s.follow_up, s.studied_on)
    if r:
        state = "reminder"
    elif not due:
        state = "no_scan_date" if follow_up_date(s.follow_up, _today()) else "no_date"
    elif not _worth_a_reminder(due):
        state = "too_old"
    else:
        state = "to_check" if s.status != "confirmed" else "not_set"
    return {"state": state, "due_on": due.isoformat() if due else None, "reminder": reminder(r) if r else None}


@router.get("/imaging")
def list_imaging(pid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _p(db, acc, pid)
    rows = db.scalars(select(ImagingStudy).where(ImagingStudy.person_id == pid).order_by(ImagingStudy.studied_on.desc().nullsfirst(), ImagingStudy.created_at.desc()))
    pictures = dicom.pictures_by_record(db, pid)
    # if a scan somehow has two, the one still open is what matters
    rems = {r.imaging_study_id: r for r in db.scalars(select(Reminder).where(Reminder.person_id == pid, Reminder.imaging_study_id.is_not(None)).order_by(Reminder.done.desc(), Reminder.created_at))}
    return {"studies": [{**imaging_study(s, pictures.get(s.id, [])), "follow_up_status": _follow_up_status(s, rems.get(s.id))} for s in rows], "modalities": MODALITIES}


@router.post("/imaging")
def add_imaging(pid: uuid.UUID, body: StudyIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _p(db, acc, pid, edit=True)
    s = ImagingStudy(person_id=pid, **body.model_dump())
    db.add(s)
    db.flush()
    made = _confirm_study(db, acc, s)  # someone typed it in: nothing to check it against
    db.commit()
    return {"study": imaging_study(s), "reminder": made}


@router.put("/imaging/{sid}")
def edit_imaging(pid: uuid.UUID, sid: uuid.UUID, body: StudyIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    s = _study(db, acc, pid, sid)
    for k, v in body.model_dump().items():
        setattr(s, k, v)
    s.not_on_page = []
    s.details_checked_at = datetime.now(UTC)  # someone has just been through them
    if s.document_id and (d := db.get(Document, s.document_id)):
        d.lab_name, d.ordering_doctor = s.facility, s.ordered_by
    db.commit()
    return imaging_study(s)


class StudyDetailsIn(BaseModel):
    test_name: str | None = Field(default=None, max_length=200)
    body_part: str | None = Field(default=None, max_length=200)
    studied_on: date | None = None
    facility: str | None = Field(default=None, max_length=200)
    clinic_address: str | None = Field(default=None, max_length=500)
    performed_by: str | None = Field(default=None, max_length=200)
    ordered_by: str | None = Field(default=None, max_length=200)
    ordered_on: date | None = None


@router.patch("/imaging/{sid}/details")
def imaging_details(pid: uuid.UUID, sid: uuid.UUID, body: StudyDetailsIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """Who, where and when, each changed where it's shown. Only what was sent changes: what was read from the report
    (findings, measurements and their marks) stays as it is."""
    s = _study(db, acc, pid, sid)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(s, k, v.strip() or None if isinstance(v, str) else v)
    s.not_on_page = [k for k in (s.not_on_page or []) if k not in body.model_fields_set]
    s.details_checked_at = datetime.now(UTC)  # someone has just looked at them
    if s.document_id and (d := db.get(Document, s.document_id)):
        d.lab_name, d.ordering_doctor = s.facility, s.ordered_by
        if "studied_on" in body.model_fields_set and s.studied_on:
            d.collected_on = s.studied_on
    audit(db, acc, pid, "imaging.details", study=s.id)
    db.commit()
    return imaging_study(s)


@router.put("/imaging/{sid}/notes")
def imaging_notes(pid: uuid.UUID, sid: uuid.UUID, body: NotesIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """The person's own words about it. Nothing here changes what was read from the report, or needs checking."""
    s = _study(db, acc, pid, sid)
    s.my_understanding, s.doctor_said = (body.my_understanding or "").strip() or None, (body.doctor_said or "").strip() or None
    audit(db, acc, pid, "imaging.notes", study=s.id)
    db.commit()
    return imaging_study(s)


@router.post("/imaging/{sid}/confirm")
def confirm_imaging(pid: uuid.UUID, sid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    s = _study(db, acc, pid, sid)
    d = db.get(Document, s.document_id) if s.document_id else None
    if d and d.person_check in ("mismatch", "unknown"):
        raise HTTPException(409, "It isn't clear whose report this is. Choose the person first.")
    made = _confirm_study(db, acc, s) if s.status != "confirmed" else None
    if d:
        d.status = "done"
    db.commit()
    return {"study": imaging_study(s), "reminder": made}


@router.delete("/imaging/{sid}")
def delete_imaging(pid: uuid.UUID, sid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    s = _study(db, acc, pid, sid)
    d = db.get(Document, s.document_id) if s.document_id else None
    if d and d.status == "review":
        d.status = "done"  # nothing left on it to check
    for pictures in db.scalars(select(DicomStudy).where(DicomStudy.imaging_study_id == sid)):
        dicom.remove_study(db, pictures)  # the scan is going: its pictures, and their files, go with it
    db.delete(s)
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- cycle


class PeriodIn(BaseModel):
    started_on: date
    ended_on: date | None = None
    flow: Literal["light", "medium", "heavy"] | None = None
    note: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def _ends_after_it_starts(self) -> PeriodIn:
        if self.ended_on and self.ended_on < self.started_on:
            raise ValueError("It can't end before it starts")
        return self


def _cycle_rows(db: Session, pid: uuid.UUID) -> list[Period]:
    return list(db.scalars(select(Period).where(Period.person_id == pid).order_by(Period.started_on.desc())))


def _period(db: Session, acc: Account, pid: uuid.UUID, body: PeriodIn | None = None, row: uuid.UUID | None = None) -> Period | None:
    """Someone who may add to this record, and may also see its private entries."""
    _p(db, acc, pid, edit=True)
    if not _sensitive_ok(db, acc, pid):
        raise HTTPException(403, "Only the person, or someone they share private entries with, can see this.")
    p = db.get(Period, row) if row else None
    if row and (not p or p.person_id != pid):
        raise HTTPException(404, "No such entry")
    if body and today_or_past(body.started_on) is False:
        raise HTTPException(422, "A period can't start in the future")
    if body:
        same = db.scalar(select(Period).where(Period.person_id == pid, Period.started_on == body.started_on))
        if same and (not p or same.id != p.id):
            raise HTTPException(409, "There's already one starting that day")
    return p


def today_or_past(d: date) -> bool:
    return d <= _today() + timedelta(days=1)  # the person's day can be ahead of the server's


@router.get("/cycle")
def get_cycle(pid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _p(db, acc, pid)
    if not _sensitive_ok(db, acc, pid):
        return {"allowed": False}  # not even whether there's anything here
    rows = _cycle_rows(db, pid)
    return {"allowed": True, "periods": [cycle.serialize(p) for p in rows[:24]], "summary": cycle.summary(rows, _today())}


@router.post("/cycle")
def add_period(pid: uuid.UUID, body: PeriodIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _period(db, acc, pid, body)
    p = Period(person_id=pid, **body.model_dump())
    db.add(p)
    db.commit()
    return cycle.serialize(p)


@router.put("/cycle/{rid}")
def edit_period(pid: uuid.UUID, rid: uuid.UUID, body: PeriodIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    p = _period(db, acc, pid, body, rid)
    for k, v in body.model_dump().items():
        setattr(p, k, v)
    db.commit()
    return cycle.serialize(p)


@router.delete("/cycle/{rid}")
def delete_period(pid: uuid.UUID, rid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    db.delete(_period(db, acc, pid, row=rid))
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- how you've been


class CheckInIn(BaseModel):
    feeling: int = Field(ge=1, le=5)
    energy: int | None = Field(default=None, ge=1, le=5)
    sleep: int | None = Field(default=None, ge=1, le=5)
    pain: int | None = Field(default=None, ge=0, le=4)
    mood: int | None = Field(default=None, ge=1, le=5)
    symptoms: list[dict] = []
    note: str | None = Field(default=None, max_length=2000)
    note_private: bool = False
    ask_doctor: bool = False  # add the note (or `question`) to the questions for the next visit
    question: str | None = Field(default=None, max_length=500)
    day: date | None = None  # the day where the person is; the server's clock may be in another time zone


@router.get("/checkins")
def list_checkins(pid: uuid.UUID, days: int = Query(90, ge=1, le=3650), db: Session = Depends(get_db),
                  acc: Account = Depends(current_account)) -> dict:
    _p(db, acc, pid)
    sens = _sensitive_ok(db, acc, pid)
    rows = wellbeing.entries(db, pid, _today() - timedelta(days=days))
    return {"checkins": [wellbeing.serialize(c, sens) for c in reversed(rows)], "can_mood": sens}


@router.post("/checkins")
def add_checkin(pid: uuid.UUID, body: CheckInIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _p(db, acc, pid, edit=True)
    sens = _sensitive_ok(db, acc, pid)
    symptoms = []
    for sy in body.symptoms[:20]:
        name = str(sy.get("name", "")).strip()[:60]
        if name:
            symptoms.append({"name": name.lower(), "severity": min(3, max(1, int(sy.get("severity") or 1)))})
    now = datetime.now(UTC)
    day = body.day if body.day and abs((body.day - _today()).days) <= 1 else _today()
    c = CheckIn(person_id=pid, account_id=acc.id, at=now, day=day, feeling=body.feeling, energy=body.energy,
                sleep=body.sleep, pain=body.pain, mood=body.mood if sens else None, symptoms=symptoms,
                note=(body.note or "").strip() or None, note_private=body.note_private)
    db.add(c)
    if body.ask_doctor and (body.question or c.note):
        db.add(Question(person_id=pid, text=(body.question or c.note)[:500], source="Check-in"))
    db.commit()
    return {"checkin": wellbeing.serialize(c, sens), "support": wellbeing.support(db, pid, c)}


@router.delete("/checkins/{cid}")
def delete_checkin(pid: uuid.UUID, cid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _p(db, acc, pid, edit=True)
    c = db.get(CheckIn, cid)
    if c and c.person_id == pid:
        db.delete(c)
        db.commit()
    return {"ok": True}


@router.get("/wellbeing")
def get_wellbeing(pid: uuid.UUID, days: int = Query(180, ge=7, le=3650), db: Session = Depends(get_db),
                  acc: Account = Depends(current_account)) -> dict:
    """Everything for "How you've been": the daily series, medicines and lab days on the same
    timeline, what a phone or watch recorded, pattern notes and whether to offer support."""
    p = _p(db, acc, pid)
    sens = _sensitive_ok(db, acc, pid)
    since = _today() - timedelta(days=days)
    cs = wellbeing.entries(db, pid, since)
    meds = list(db.scalars(select(Medication).where(Medication.person_id == pid)))
    struggling = wellbeing.support(db, pid)
    own = sorted({s["name"] for c in wellbeing.entries(db, pid, _today() - timedelta(days=365)) for s in (c.symptoms or [])})
    return {
        "days": days, "can_mood": sens, "support": struggling and sens,
        "series": wellbeing.daily(cs, sens),
        "medications": [medication(m) for m in meds],
        "lab_days": wellbeing.lab_days(db, pid, since),
        "wearables": wellbeing.wearables(db, pid, datetime.combine(since, datetime.min.time(), UTC)),
        "patterns": [] if struggling else wellbeing.patterns(db, p, role_for(db, acc, pid) == Role.self_),
        "symptom_choices": list(dict.fromkeys([*wellbeing.COMMON_SYMPTOMS, *own])),
        "summary": wellbeing.summary(db, p, _today() - timedelta(days=30), sens),
    }


# ---------------------------------------------------------------- journal


class JournalIn(BaseModel):
    text: str = Field(min_length=1)
    at: datetime | None = None
    tags: list[str] = []
    severity: int | None = Field(default=None, ge=1, le=10)
    sensitive: bool = False


@router.get("/journal")
def list_journal(pid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _p(db, acc, pid)
    sens = _sensitive_ok(db, acc, pid)
    rows = db.scalars(select(JournalEntry).where(JournalEntry.person_id == pid).order_by(JournalEntry.at.desc()).limit(500))
    return {"entries": [{"id": str(e.id), "at": e.at.isoformat(), "text": e.text, "tags": e.tags, "severity": e.severity,
                         "sensitive": e.sensitive} for e in rows if sens or not e.sensitive]}


@router.post("/journal")
def add_journal(pid: uuid.UUID, body: JournalIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _p(db, acc, pid, edit=True)
    e = JournalEntry(person_id=pid, at=body.at or datetime.now(UTC), text=body.text, tags=body.tags,
                     severity=body.severity, sensitive=body.sensitive)
    db.add(e)
    db.commit()
    return {"id": str(e.id)}


@router.delete("/journal/{eid}")
def delete_journal(pid: uuid.UUID, eid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _p(db, acc, pid, edit=True)
    e = db.get(JournalEntry, eid)
    if e and e.person_id == pid:
        db.delete(e)
        db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- profile


class ProfileIn(BaseModel):
    kind: str = Field(pattern="^(condition|allergy|vaccination|procedure|family|contact|smoking|care_plan|goal|implant)$")
    name: str = Field(min_length=1)
    detail: str | None = None
    date_from: date | None = None
    date_to: date | None = None
    sensitive: bool = False
    diagnosed_by: str | None = Field(default=None, max_length=200)
    visit_id: uuid.UUID | None = None  # the visit it was diagnosed at


@router.get("/profile")
def get_profile(pid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    p = require_person(db, acc, pid) if role_for(db, acc, pid) and role_for(db, acc, pid).value != "emergency" else None
    if p is None:
        p = db.get(Person, pid)
        if not p or not role_for(db, acc, pid):
            raise HTTPException(404, "No such person")
    sens = _sensitive_ok(db, acc, pid)
    items = [i for i in db.scalars(select(ProfileItem).where(ProfileItem.person_id == pid).order_by(ProfileItem.kind, ProfileItem.name))
             if sens or not i.sensitive]
    if role_for(db, acc, pid) == Role.emergency:
        # The emergency role sees what the emergency card shows, nothing more.
        items = [i for i in items if not i.sensitive and (i.kind in ("allergy", "contact", "implant") or (i.kind == "condition" and not i.date_to))]
    return {"items": [profile_item(i) for i in items]}


@router.post("/profile")
def add_profile(pid: uuid.UUID, body: ProfileIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _p(db, acc, pid, edit=True)
    i = ProfileItem(person_id=pid, **body.model_dump(exclude={"visit_id"}), visit_id=_visit_of(db, pid, body.visit_id))
    db.add(i)
    db.commit()
    return profile_item(i)


@router.delete("/profile/{iid}")
def delete_profile(pid: uuid.UUID, iid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _p(db, acc, pid, edit=True)
    i = db.get(ProfileItem, iid)
    if i and i.person_id == pid:
        db.delete(i)
        db.commit()
    return {"ok": True}


@router.get("/emergency")
def emergency_card(pid: uuid.UUID, kept: bool = False, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """`kept=1` is the app refreshing the copy a device keeps to open with no connection, in the background: the
    person's Activity says so, rather than that someone opened the card. The card goes to the device either way."""
    p = db.get(Person, pid)
    if not p or not role_for(db, acc, pid):
        raise HTTPException(404, "No such person")
    note_view(acc.id, pid, "emergency.kept" if kept else "emergency.view")
    t = _today()
    items = list(db.scalars(select(ProfileItem).where(ProfileItem.person_id == pid, ProfileItem.sensitive.is_(False))))
    meds = [m for m in db.scalars(select(Medication).where(Medication.person_id == pid)) if active_on(m, t)]
    return {
        "name": p.full_name or p.name, "birth_date": p.birth_date.isoformat() if p.birth_date else None, "blood_group": p.blood_group,
        "allergies": [profile_item(i) for i in items if i.kind == "allergy"],
        "conditions": [profile_item(i) for i in items if i.kind == "condition" and not i.date_to],
        "contacts": [profile_item(i) for i in items if i.kind == "contact"],
        "implants": [profile_item(i) for i in items if i.kind == "implant"],
        "medications": [f"{m.name} {m.dose or ''}".strip() + (f" · {how_often(m)}" if m.schedule else "") for m in meds],
        "insurance": [card_insurance(x) for x in on_emergency_card(db, pid)],
        **{k: v for k, v in _coverage(db, p, cards=False).items() if k != "contact"},
    }


def _coverage(db: Session, p: Person, cards: bool = True) -> dict:
    """Who to call and how they're covered: the primary care doctor, the pharmacy and, for a visit, the cards in force."""
    pcp = primary_care(db, p.id)
    c = care_contact(p)
    out = {"primary_care": care_provider(pcp) if pcp else None,
           "pharmacy": {"name": c["pharmacy_name"], "phone": c["pharmacy_phone"], "address": c["pharmacy_address"]} if c["pharmacy_name"] else None,
           "contact": {k: c[k] for k in ("home_address", "phone", "email")}}
    if cards:
        out["insurance"] = [card_insurance(x) for x in current_cards(db, p.id)]
    return out


@router.get("/emergency/insurance/{paper_id}/{n}.png")
def emergency_insurance_picture(pid: uuid.UUID, paper_id: uuid.UUID, n: int, db: Session = Depends(get_db),
                                acc: Account = Depends(current_account)) -> Response:
    """A picture of an insurance card that's on the emergency card, for anyone who can see the card (emergency-only
    access too, which can't open Paperwork). Nothing else in Paperwork is reachable this way."""
    if not role_for(db, acc, pid):
        raise HTTPException(404, "No such person")
    paper = next((x for x in on_emergency_card(db, pid) if x.id == paper_id), None)
    f = next((f for f in paper.files if f.position == n), None) if paper else None
    if not f:
        raise HTTPException(404, "Not on the emergency card")
    return picture(f)


# ---------------------------------------------------------------- visits and questions


class VisitIn(BaseModel):
    at: datetime
    provider: str = Field(min_length=1)
    referred_by: str | None = Field(default=None, max_length=200)
    specialty: str | None = None
    reason: str | None = None
    notes: str | None = None
    followups: list[dict] = []


@router.get("/visits")
def list_visits(pid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _p(db, acc, pid)
    vs = list(db.scalars(select(Visit).where(Visit.person_id == pid).order_by(Visit.at.desc())))
    now = datetime.now(UTC)
    return {"upcoming": [visit(v) for v in reversed(vs) if v.at >= now - timedelta(hours=6)],
            "past": [visit(v) for v in vs if v.at < now - timedelta(hours=6)]}


@router.post("/visits")
def add_visit(pid: uuid.UUID, body: VisitIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _p(db, acc, pid, edit=True)
    v = Visit(person_id=pid, **body.model_dump())
    db.add(v)
    db.commit()
    return visit(v)


@router.patch("/visits/{vid}")
def edit_visit(pid: uuid.UUID, vid: uuid.UUID, body: VisitIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _p(db, acc, pid, edit=True)
    v = db.get(Visit, vid)
    if not v or v.person_id != pid:
        raise HTTPException(404, "No such visit")
    for k, val in body.model_dump().items():
        setattr(v, k, val)
    for f in body.followups:
        if f.get("due_on") and f.get("text") and not f.get("reminder_id"):
            r = Reminder(person_id=pid, text=f["text"], due_on=date.fromisoformat(f["due_on"]), analyte=f.get("analyte"))
            db.add(r)
            db.flush()
            f["reminder_id"] = str(r.id)
    v.followups = [dict(f) for f in body.followups]
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(v, "followups")
    db.commit()
    return visit(v)


@router.delete("/visits/{vid}")
def delete_visit(pid: uuid.UUID, vid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _p(db, acc, pid, edit=True)
    v = db.get(Visit, vid)
    if v and v.person_id == pid:
        from .. import visit_audio
        from ..models import VisitRecording

        waiting = list(db.scalars(select(VisitRecording.id).where(VisitRecording.visit_id == vid)))
        db.delete(v)
        db.commit()
        for rec_id in waiting:  # a recording still waiting to become words goes with the visit
            visit_audio.remove_audio(rec_id)
    return {"ok": True}


@router.get("/visits/{vid}/after")
def visit_after(pid: uuid.UUID, vid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """What came of a visit: the diagnoses made there and the medicines started, changed or stopped. Each is kept
    where it belongs, in Profile and Medicines; this only gathers them."""
    _p(db, acc, pid)
    _visit_of(db, pid, vid)
    sens = _sensitive_ok(db, acc, pid)
    diagnoses = [profile_item(i) for i in db.scalars(select(ProfileItem).where(ProfileItem.person_id == pid, ProfileItem.visit_id == vid)
                                                     .order_by(ProfileItem.created_at)) if sens or not i.sensitive]
    given = list(db.scalars(select(Medication).where(Medication.person_id == pid, Medication.visit_id == vid).order_by(Medication.created_at)))
    stopped = list(db.scalars(select(Medication).where(Medication.person_id == pid, Medication.stop_visit_id == vid).order_by(Medication.stopped_on)))
    notes = [{"id": str(d.id), "title": d.title or d.filename, "on": d.collected_on.isoformat() if d.collected_on else None, "by": d.performed_by}
             for d in db.scalars(select(Document).where(Document.person_id == pid, Document.visit_id == vid, Document.kind == "note")
                                 .order_by(Document.created_at))]
    return {"diagnoses": diagnoses, "notes": notes,
            "started": [medication(m) for m in given if not m.replaces_id],
            "changed": [medication(m) for m in given if m.replaces_id],
            "stopped": [medication(m) for m in stopped]}


@router.get("/visits/{vid}/prep")
def visit_prep(pid: uuid.UUID, vid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    p = _p(db, acc, pid)
    v = db.get(Visit, vid)
    if not v or v.person_id != pid:
        raise HTTPException(404, "No such visit")
    prev = db.scalar(select(Visit).where(Visit.person_id == pid, Visit.at < v.at,
                                         (Visit.provider == v.provider) | (Visit.specialty == v.specialty) if v.specialty else Visit.provider == v.provider)
                     .order_by(Visit.at.desc()).limit(1))
    since = prev.at.astimezone().date() if prev else (v.at.astimezone().date() - timedelta(days=365))
    cat = catalog()
    by: dict[str, list[LabResult]] = {}
    for r in trusted_results(db, pid):
        by.setdefault(r.analyte, []).append(r)
    results = []
    for slug, rs in by.items():
        after = [r for r in rs if r.collected_on >= since]
        if not after:
            continue
        before = [r for r in rs if r.collected_on < since]
        a = cat.get(slug)
        last = after[-1]
        results.append({"analyte": slug, "name": a.name if a else slug, "unit": a.unit if a else last.unit_std,
                        "before": before[-1].value_std if before else None, "before_on": before[-1].collected_on.isoformat() if before else None,
                        "now": last.value_std, "now_on": last.collected_on.isoformat(), "flag": flag_of(last, p),
                        "ref_low": last.ref_low, "ref_high": last.ref_high})
    results.sort(key=lambda x: (x["flag"] in (None, "ok"), x["name"]))
    t = _today()
    meds = list(db.scalars(select(Medication).where(Medication.person_id == pid)))
    sens = _sensitive_ok(db, acc, pid)
    journal = [e for e in db.scalars(select(JournalEntry).where(JournalEntry.person_id == pid, JournalEntry.at >= datetime.combine(since, datetime.min.time(), UTC))
                                     .order_by(JournalEntry.at.desc()).limit(20)) if sens or not e.sensitive]
    items = [i for i in db.scalars(select(ProfileItem).where(ProfileItem.person_id == pid)) if sens or not i.sensitive]
    qs = list(db.scalars(select(Question).where(Question.person_id == pid, (Question.visit_id == vid) | (Question.visit_id.is_(None)),
                                                Question.done.is_(False)).order_by(Question.created_at)))
    weights = list(db.scalars(select(Vital).where(Vital.person_id == pid, Vital.metric == "weight").order_by(Vital.at)))
    bps = [b for b in db.scalars(select(Vital).where(Vital.person_id == pid, Vital.metric == "bp"))
           if b.at.astimezone().date() >= since and b.value2 is not None]  # only readings with both numbers
    body = {}
    if weights:
        now_w = weights[-1]
        w_before = next((w for w in reversed(weights) if w.at.astimezone().date() < since), None)
        body["weight"] = {"before": calc.in_unit("weight", w_before.value, w_before.unit, now_w.unit) if w_before else None,
                          "now": now_w.value, "unit": now_w.unit}
    if bps:
        body["bp"] = {"avg_sys": round(sum(b.value for b in bps) / len(bps)), "avg_dia": round(sum(b.value2 for b in bps) / len(bps)), "count": len(bps)}
    return {
        "person": {"name": p.full_name or p.name, "birth_date": p.birth_date.isoformat() if p.birth_date else None, "blood_group": p.blood_group},
        "visit": visit(v), "since": since.isoformat(), "previous_visit": visit(prev) if prev else None,
        "questions": [question(q) for q in qs], "results": results,
        "medications": [{"name": m.name, "dose": m.dose, "times": m.times, "how_often": how_often(m) if m.schedule else None,
                         "food": food_note(m), "started_on": m.started_on.isoformat() if m.started_on else None,
                         "new": bool(m.started_on and m.started_on >= since), "kind": m.kind} for m in meds if active_on(m, t)],
        "stopped": [{"name": m.name, "dose": m.dose, "stopped_on": m.stopped_on.isoformat(), "reason": m.stop_reason}
                    for m in meds if m.stopped_on and since <= m.stopped_on <= t and m.stop_reason != "Dose changed"],
        "journal": [{"at": e.at.isoformat(), "text": e.text, "tags": e.tags} for e in journal],
        "allergies": [profile_item(i) for i in items if i.kind == "allergy"],
        "conditions": [profile_item(i) for i in items if i.kind == "condition"],
        "family": [profile_item(i) for i in items if i.kind == "family"],
        "body": body,
        "coverage": _coverage(db, p),
        "wellbeing": {**wellbeing.summary(db, p, since, _sensitive_ok(db, acc, pid)),
                      "patterns": wellbeing.patterns(db, p, role_for(db, acc, pid) == Role.self_)},
    }


@router.get("/visits/{vid}/changes")
def visit_changes(pid: uuid.UUID, vid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """What changed since the visit before this one, with any doctor: on a past visit's page and on the prep sheet."""
    p = _p(db, acc, pid)
    v = db.get(Visit, vid)
    if not v or v.person_id != pid:
        raise HTTPException(404, "No such visit")
    return changes_between(db, p, v, _sensitive_ok(db, acc, pid), _today())


class QuestionIn(BaseModel):
    text: str = Field(min_length=1)
    visit_id: uuid.UUID | None = None
    source: str | None = None


@router.get("/questions")
def list_questions(pid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _p(db, acc, pid)
    return {"questions": [question(q) for q in db.scalars(select(Question).where(Question.person_id == pid).order_by(Question.created_at.desc()))]}


@router.post("/questions")
def add_question(pid: uuid.UUID, body: QuestionIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _p(db, acc, pid, edit=True)
    if body.visit_id:
        v = db.get(Visit, body.visit_id)
        if not v or v.person_id != pid:
            raise HTTPException(404, "No such visit")
    q = Question(person_id=pid, text=body.text, visit_id=body.visit_id, source=body.source)
    db.add(q)
    db.commit()
    return question(q)


class QuestionPatch(BaseModel):
    done: bool | None = None
    text: str | None = None


@router.patch("/questions/{qid}")
def patch_question(pid: uuid.UUID, qid: uuid.UUID, body: QuestionPatch, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _p(db, acc, pid, edit=True)
    q = db.get(Question, qid)
    if not q or q.person_id != pid:
        raise HTTPException(404, "No such question")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(q, k, v)
    db.commit()
    return question(q)


@router.delete("/questions/{qid}")
def delete_question(pid: uuid.UUID, qid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _p(db, acc, pid, edit=True)
    q = db.get(Question, qid)
    if q and q.person_id == pid:
        db.delete(q)
        db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- reminders and episodes


ReminderText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class ReminderIn(BaseModel):
    text: ReminderText
    due_on: date
    analyte: str | None = Field(default=None, max_length=60)
    imaging_study_id: uuid.UUID | None = None


class ReminderPatch(BaseModel):
    text: ReminderText | None = None
    due_on: date | None = None
    done: bool | None = None

    @model_validator(mode="after")
    def _nothing_blanked(self) -> ReminderPatch:
        if any(getattr(self, k) is None for k in self.model_fields_set):
            raise ValueError("A reminder needs its words and a date")
        return self


def _shown_reminders(db: Session, pid: uuid.UUID):
    """A person's reminders, without those from a section that's switched off (they come back with it)."""
    q = select(Reminder).where(Reminder.person_id == pid)
    if sections.is_on(db, "paperwork"):
        return q
    cards = select(Paper.id).where(Paper.kind == "insurance")  # a card's renewal stays: cards are on the Profile too
    return q.where(Reminder.paper_id.is_(None) | Reminder.paper_id.in_(cards))


def _reminder_sources(db: Session, pid: uuid.UUID, rows: list[Reminder]) -> dict[uuid.UUID, dict]:
    """Where each reminder came from, when that's known. A visit's follow-ups hold the ids of the reminders they set."""
    scans = {s.id: s for s in db.scalars(select(ImagingStudy).where(ImagingStudy.person_id == pid))}
    papers = {p.id: p for p in db.scalars(select(Paper).where(Paper.person_id == pid))} if any(r.paper_id for r in rows) else {}
    visits = {f["reminder_id"]: v for v in db.scalars(select(Visit).where(Visit.person_id == pid)) for f in v.followups or [] if f.get("reminder_id")}
    out: dict[uuid.UUID, dict] = {}
    for r in rows:
        if s := scans.get(r.imaging_study_id):
            out[r.id] = {"kind": "scan", "id": str(s.id), "label": " · ".join(x for x in (study_name(s), s.body_part) if x),
                         "on": s.studied_on.isoformat() if s.studied_on else None}
        elif p := papers.get(r.paper_id):
            out[r.id] = {"kind": "paper", "id": str(p.id), "label": p.title, "on": None}
        elif v := visits.get(str(r.id)):
            out[r.id] = {"kind": "visit", "id": str(v.id), "label": v.provider, "on": v.at.astimezone().date().isoformat()}
        elif r.analyte and (a := catalog().get(r.analyte)):
            out[r.id] = {"kind": "marker", "id": r.analyte, "label": a.name, "on": None}
    return out


def _change_its_followup(db: Session, pid: uuid.UUID, rid: uuid.UUID, change: Callable[[dict], dict]) -> None:
    """A visit shows the follow-up behind a reminder, so the two have to keep saying the same thing."""
    for v in db.scalars(select(Visit).where(Visit.person_id == pid)):
        if any(f.get("reminder_id") == str(rid) for f in v.followups or []):
            v.followups = [change(dict(f)) if f.get("reminder_id") == str(rid) else f for f in v.followups]


@router.get("/reminders")
def list_reminders(pid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _p(db, acc, pid)
    t = _today()
    rows = list(db.scalars(_shown_reminders(db, pid).order_by(Reminder.due_on, Reminder.created_at)))
    source = _reminder_sources(db, pid, rows)

    def shown(wanted: Callable[[Reminder], bool], newest_first: bool = False) -> list[dict]:
        return [{**reminder(r), "source": source.get(r.id)} for r in (reversed(rows) if newest_first else rows) if wanted(r)]

    return {"overdue": shown(lambda r: not r.done and r.due_on < t),
            "upcoming": shown(lambda r: not r.done and r.due_on >= t),
            "done": shown(lambda r: r.done, newest_first=True)}


@router.post("/reminders")
def add_reminder(pid: uuid.UUID, body: ReminderIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _p(db, acc, pid, edit=True)
    if body.imaging_study_id:
        s = db.get(ImagingStudy, body.imaging_study_id)
        if not s or s.person_id != pid:
            raise HTTPException(404, "No such scan")
        if db.scalar(select(Reminder.id).where(Reminder.imaging_study_id == s.id).limit(1)):
            raise HTTPException(409, "This scan already has a reminder.")
    r = Reminder(person_id=pid, **body.model_dump())
    db.add(r)
    db.commit()
    return reminder(r)


@router.patch("/reminders/{rid}")
def patch_reminder(pid: uuid.UUID, rid: uuid.UUID, body: ReminderPatch, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _p(db, acc, pid, edit=True)
    r = db.get(Reminder, rid)
    if not r or r.person_id != pid:
        raise HTTPException(404, "No such reminder")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(r, k, v)
    _change_its_followup(db, pid, rid, lambda f: {**f, "text": r.text, "due_on": r.due_on.isoformat()})
    db.commit()
    return reminder(r)


@router.post("/reminders/{rid}/done")
def reminder_done(pid: uuid.UUID, rid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _p(db, acc, pid, edit=True)
    r = db.get(Reminder, rid)
    if r and r.person_id == pid:
        r.done = True
        db.commit()
    return {"ok": True}


@router.delete("/reminders/{rid}")
def delete_reminder(pid: uuid.UUID, rid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _p(db, acc, pid, edit=True)
    r = db.get(Reminder, rid)
    if r and r.person_id == pid:
        # The visit keeps what the doctor asked for. Without its date, so saving the visit doesn't set the reminder again.
        _change_its_followup(db, pid, rid, lambda f: {k: v for k, v in f.items() if k not in ("reminder_id", "due_on")})
        db.delete(r)
        db.commit()
    return {"ok": True}


class EpisodeIn(BaseModel):
    name: str
    analytes: list[str] = []
    document_ids: list[str] = []
    visit_ids: list[str] = []
    medication_ids: list[str] = []


@router.get("/episodes")
def list_episodes(pid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _p(db, acc, pid)
    return {"episodes": [{"id": str(e.id), "name": e.name, "analytes": e.analytes, "document_ids": e.document_ids,
                          "visit_ids": e.visit_ids, "medication_ids": e.medication_ids}
                         for e in db.scalars(select(Episode).where(Episode.person_id == pid).order_by(Episode.name))]}


@router.post("/episodes")
def add_episode(pid: uuid.UUID, body: EpisodeIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _p(db, acc, pid, edit=True)
    e = Episode(person_id=pid, **body.model_dump())
    db.add(e)
    db.commit()
    return {"id": str(e.id)}


@router.put("/episodes/{eid}")
def put_episode(pid: uuid.UUID, eid: uuid.UUID, body: EpisodeIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _p(db, acc, pid, edit=True)
    e = db.get(Episode, eid)
    if not e or e.person_id != pid:
        raise HTTPException(404, "No such episode")
    for k, v in body.model_dump().items():
        setattr(e, k, v)
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- timeline


@router.get("/timeline")
def timeline(pid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    _p(db, acc, pid)
    sens = _sensitive_ok(db, acc, pid)
    ev: list[dict] = []
    for s in db.scalars(select(ImagingStudy).where(ImagingStudy.person_id == pid, ImagingStudy.status == "confirmed", ImagingStudy.studied_on.is_not(None))):
        ev.append({"type": "imaging", "date": s.studied_on.isoformat(), "title": " · ".join(x for x in (study_name(s), s.body_part) if x),
                   "subtitle": s.facility, "id": str(s.id)})
    for d in db.scalars(select(Document).where(Document.person_id == pid, Document.kind != "imaging")):
        on = d.collected_on or d.created_at.date()
        ev.append({"type": "document", "date": on.isoformat(), "title": d.title or d.lab_name or d.filename,
                   "subtitle": d.kind, "id": str(d.id), "status": d.status, "undated": d.collected_on is None})
    for m in db.scalars(select(Medication).where(Medication.person_id == pid)):
        if m.started_on:
            ev.append({"type": "medication_start", "date": m.started_on.isoformat(), "title": f"Started {m.name} {m.dose or ''}".strip(), "id": str(m.id)})
        if m.stopped_on and m.stop_reason != "Dose changed":
            ev.append({"type": "medication_stop", "date": m.stopped_on.isoformat(), "title": f"Stopped {m.name}", "subtitle": m.stop_reason, "id": str(m.id)})
    for v in db.scalars(select(Visit).where(Visit.person_id == pid)):
        ev.append({"type": "visit", "date": v.at.astimezone().date().isoformat(), "title": v.provider, "subtitle": v.specialty or v.reason, "id": str(v.id)})
    for e in db.scalars(select(JournalEntry).where(JournalEntry.person_id == pid)):
        if sens or not e.sensitive:
            ev.append({"type": "journal", "date": e.at.astimezone().date().isoformat(), "title": e.text[:120], "subtitle": ", ".join(e.tags or []), "id": str(e.id)})
    for i in db.scalars(select(ProfileItem).where(ProfileItem.person_id == pid, ProfileItem.date_from.is_not(None))):
        if sens or not i.sensitive:
            ev.append({"type": i.kind, "date": i.date_from.isoformat(), "title": i.name, "subtitle": i.detail, "id": str(i.id)})
    ev.sort(key=lambda x: x["date"], reverse=True)
    return {"events": ev}
