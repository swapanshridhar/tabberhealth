"""JSON shapes the web app and the AI tools share."""

from __future__ import annotations

from datetime import date, timedelta

from .analytes import catalog
from .ingest.imaging import study_name
from .meds import food_note, how_often, iso
from .models import (
    Document,
    ImagingStudy,
    LabResult,
    Medication,
    Person,
    ProfileItem,
    Question,
    Reminder,
    Visit,
    Vital,
)


def person(p: Person, role: str | None = None) -> dict:
    return {"id": str(p.id), "name": p.name, "full_name": p.full_name, "other_names": list(p.other_names or []), "birth_date": iso(p.birth_date),
            "sex": p.sex, "color": p.color, "blood_group": p.blood_group, "is_demo": p.is_demo, "role": role,
            # the file's own name in the address: a new photo is a new address, so no browser shows the old one
            "photo_url": f"/api/people/{p.id}/photo?v={p.photo_sha256[:12]}" if p.photo_sha256 else None}


def document(d: Document, counts: dict | None = None) -> dict:
    return {
        "id": str(d.id), "person_id": str(d.person_id) if d.person_id else None, "filename": d.filename,
        "mime": d.mime, "size": d.size, "pages": d.pages, "kind": d.kind, "source": d.source,
        "status": d.status, "error": d.error, "title": d.title, "collected_on": iso(d.collected_on), "date_other": iso(d.date_other),
        "lab_name": d.lab_name, "ordering_doctor": d.ordering_doctor, "clinic_address": d.clinic_address, "performed_by": d.performed_by, "ordered_on": iso(d.ordered_on),
        "details_to_check": d.details_checked_at is None and any((d.lab_name, d.ordering_doctor, d.clinic_address, d.performed_by, d.ordered_on)),
        "printed_name": d.printed_name,
        "printed_birth_date": iso(d.printed_birth_date), "printed_age": d.printed_age, "fasting": d.fasting, "method": d.method,
        "person_check": d.person_check, "person_hint": d.person_hint, "reading_gaps": d.reading_gaps, "auto_accept": d.auto_accept, "created_at": iso(d.created_at),
        "import_note": (d.import_report or {}).get("lines") or [],
        "copy_of": str(d.duplicate_of) if d.duplicate_of else None,
        "counts": counts or {},
    }


URGENT_NEW_DAYS = 30  # an urgent result older than this is no longer something to act on today


def urgent_is_new(on: date, today: date | None = None) -> bool:
    return on >= (today or date.today()) - timedelta(days=URGENT_NEW_DAYS)


def _issues(r: LabResult) -> list[dict]:
    """What needs checking on a value. Whether an urgent value is new depends on its date, which can be corrected, and on today."""
    out = []
    for i in r.issues or []:
        if i.get("code") == "critical" and r.collected_on and not urgent_is_new(r.collected_on):
            d = r.collected_on
            i = {"code": "critical_old", "text": f"Labs treat this value as urgent, but it’s from {d:%b} {d.day}, {d.year}, so it isn’t new. "
                                                 "Once it’s confirmed, Today will ask whether it was followed up."}
        out.append(i)
    return out


def followup(r: LabResult) -> dict | None:
    return {"kind": r.followup, "note": r.followup_note, "at": iso(r.followup_at)} if r.followup else None


def result(r: LabResult) -> dict:
    a = catalog().get(r.analyte)
    return {
        "id": str(r.id), "person_id": str(r.person_id), "document_id": str(r.document_id) if r.document_id else None,
        "analyte": r.analyte, "name": a.name if a else r.printed_name, "common": a.common if a else None,
        "system": a.system if a else "other", "printed_name": r.printed_name,
        "value": r.value, "value_text": r.value_text, "unit": r.unit,
        "value_std": r.value_std, "unit_std": r.unit_std, "ref_low": r.ref_low, "ref_high": r.ref_high,
        "ref_text": r.ref_text, "flag": r.flag, "collected_on": iso(r.collected_on), "lab_name": r.lab_name,
        "page": r.page, "line": r.line, "status": r.status, "confidence": r.confidence, "issues": _issues(r),
        "confirmed_at": iso(r.confirmed_at), "followup": followup(r),
    }


def medication(m: Medication, related: list[str] | None = None, refill: int | None = None) -> dict:
    return {
        "id": str(m.id), "person_id": str(m.person_id), "name": m.name, "kind": m.kind, "brand": m.brand,
        "dose": m.dose, "instructions": m.instructions, "times": m.times or [], "schedule": m.schedule, "how_often": how_often(m),
        "food": m.food, "food_note": food_note(m), "started_on": iso(m.started_on),
        "stopped_on": iso(m.stopped_on), "stop_reason": m.stop_reason, "reason": m.reason,
        "prescriber": m.prescriber, "reminders": m.reminders, "pack_size": m.pack_size,
        "pack_started_on": iso(m.pack_started_on), "related_analytes": related or [], "refill_days_left": refill,
        "replaces_id": str(m.replaces_id) if m.replaces_id else None,
        "visit_id": str(m.visit_id) if m.visit_id else None, "stop_visit_id": str(m.stop_visit_id) if m.stop_visit_id else None,
    }


def vital(v: Vital) -> dict:
    return {"id": str(v.id), "metric": v.metric, "value": v.value, "value2": v.value2, "unit": v.unit,
            "at": iso(v.at), "source": v.source, "origin": v.origin, "context": v.context}


def visit(v: Visit) -> dict:
    return {"id": str(v.id), "person_id": str(v.person_id), "at": iso(v.at), "provider": v.provider, "referred_by": v.referred_by,
            "specialty": v.specialty, "reason": v.reason, "notes": v.notes, "followups": v.followups or []}


def question(q: Question) -> dict:
    return {"id": str(q.id), "visit_id": str(q.visit_id) if q.visit_id else None, "text": q.text,
            "source": q.source, "done": q.done, "created_at": iso(q.created_at)}


def profile_item(p: ProfileItem) -> dict:
    return {"id": str(p.id), "kind": p.kind, "name": p.name, "detail": p.detail,
            "date_from": iso(p.date_from), "date_to": iso(p.date_to), "sensitive": p.sensitive, "diagnosed_by": p.diagnosed_by,
            "visit_id": str(p.visit_id) if p.visit_id else None}


def imaging_study(s: ImagingStudy, pictures: list[dict] | None = None) -> dict:
    return {"id": str(s.id), "person_id": str(s.person_id), "document_id": str(s.document_id) if s.document_id else None,
            "modality": s.modality, "modality_name": study_name(s), "test_name": s.test_name, "body_part": s.body_part, "studied_on": iso(s.studied_on),
            "facility": s.facility, "clinic_address": s.clinic_address, "performed_by": s.performed_by, "ordered_by": s.ordered_by, "ordered_on": iso(s.ordered_on),
            "details_to_check": s.details_checked_at is None and any((s.facility, s.clinic_address, s.performed_by, s.ordered_by, s.ordered_on)),
            "my_understanding": s.my_understanding, "doctor_said": s.doctor_said, "findings": s.findings, "impression": s.impression, "follow_up": s.follow_up,
            "report_text": s.report_text, "measurements": s.measurements or [],
            "status": s.status, "not_on_page": s.not_on_page or [], "pictures": pictures or []}


def reminder(r: Reminder) -> dict:
    return {"id": str(r.id), "text": r.text, "due_on": iso(r.due_on), "analyte": r.analyte, "done": r.done,
            "imaging_study_id": str(r.imaging_study_id) if r.imaging_study_id else None, "paper_id": str(r.paper_id) if r.paper_id else None}
