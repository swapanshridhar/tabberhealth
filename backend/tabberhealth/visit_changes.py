"""What changed between a person's previous visit and this one (or today, for one still to come).

Plain facts, with no judgement beyond the flags the app already shows: a lab
result's status from its range, and blood pressure at or above 130/80, the usual
target the Body page draws. Weight is shown as it was and as it is, unflagged:
nothing in the app says how much of a change matters.

"Previous visit" is the last one before this, with any doctor. With none, it's
the 12 months before, and the answer says so. Private conditions and allergies
are left out for anyone the person doesn't share them with.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import calc
from .analytes import catalog
from .ingest.imaging import study_name
from .insights import flag_of, trusted_results
from .meds import iso
from .models import ImagingStudy, Medication, Person, ProfileItem, Visit, Vital

UPCOMING_FOR = timedelta(hours=6)  # as the visits list has it: a visit stays "coming up" until six hours after it starts
BP_HIGH = (130, 80)  # the Body page's "usual target, under 130/80"
OUT_OF_RANGE = ("low", "high", "critical")


def _day(at: datetime) -> date:
    return at.astimezone().date()


def previous_visit(db: Session, v: Visit) -> Visit | None:
    """The last visit before this one that has already happened, with any doctor."""
    now = datetime.now(UTC)
    return db.scalar(select(Visit).where(Visit.person_id == v.person_id, Visit.id != v.id, Visit.at < v.at, Visit.at <= now)
                     .order_by(Visit.at.desc()).limit(1))


def between(db: Session, person: Person, v: Visit, sensitive: bool, today: date | None = None) -> dict:
    today = today or datetime.now().date()
    upcoming = v.at >= datetime.now(UTC) - UPCOMING_FOR
    until = today if upcoming else _day(v.at)
    prev = previous_visit(db, v)
    since = _day(prev.at) if prev else until - timedelta(days=365)

    def within(d: date | None) -> bool:
        return d is not None and since <= d <= until

    return {
        "since": since.isoformat(), "until": until.isoformat(), "upcoming": upcoming,
        "basis": "previous_visit" if prev else "twelve_months",
        "previous_visit": {"id": str(prev.id), "at": iso(prev.at), "provider": prev.provider, "specialty": prev.specialty} if prev else None,
        "labs": _labs(db, person, within),
        "medicines": _medicines(db, person.id, within),
        "body": _body(db, person.id, since, until),
        **_profile(db, person.id, within, sensitive),
        "scans": _scans(db, person.id, within),
    }


def _labs(db: Session, person: Person, within) -> list[dict]:
    """Each test's newest result in the window, out of range first."""
    cat = catalog()
    newest: dict[str, tuple] = {}
    for r in trusted_results(db, person.id):
        if within(r.collected_on):
            n = newest.get(r.analyte, (None, 0))[1]
            newest[r.analyte] = (r, n + 1)
    out = []
    for slug, (r, n) in newest.items():
        a = cat.get(slug)
        flag = flag_of(r, person)
        out.append({"analyte": slug, "name": a.name if a else r.printed_name, "value": r.value_std, "unit": a.unit if a else r.unit_std,
                    "on": iso(r.collected_on), "flag": flag, "out_of_range": flag in OUT_OF_RANGE, "results": n,
                    "ref_low": r.ref_low, "ref_high": r.ref_high})
    out.sort(key=lambda x: (not x["out_of_range"], x["name"].lower()))
    return out


def _medicines(db: Session, pid: uuid.UUID, within) -> dict:
    meds = list(db.scalars(select(Medication).where(Medication.person_id == pid)))
    by_id = {m.id: m for m in meds}
    started, changed, stopped = [], [], []
    for m in meds:
        old = by_id.get(m.replaces_id) if m.replaces_id else None
        # Added without a start date (most are): when it was added, as allergies and conditions go.
        began = m.started_on or (_day(m.created_at) if m.created_at else None)
        if within(began):
            if old:
                changed.append({"name": m.name, "from": old.dose, "to": m.dose, "on": iso(m.started_on)})
            else:
                started.append({"name": m.name, "dose": m.dose, "on": iso(m.started_on)})
        if within(m.stopped_on) and m.stop_reason != "Dose changed":
            stopped.append({"name": m.name, "dose": m.dose, "on": iso(m.stopped_on), "reason": m.stop_reason})
    key = lambda x: (x["on"] or "", x["name"].lower())  # noqa: E731
    return {"started": sorted(started, key=key), "changed": sorted(changed, key=key), "stopped": sorted(stopped, key=key)}


def _body(db: Session, pid: uuid.UUID, since: date, until: date) -> dict:
    out: dict = {}
    start = datetime.combine(since, datetime.min.time()).astimezone()
    end = datetime.combine(until + timedelta(days=1), datetime.min.time()).astimezone()
    bps = [b for b in db.scalars(select(Vital).where(Vital.person_id == pid, Vital.metric == "bp", Vital.at >= start, Vital.at < end)
                                 .order_by(Vital.at)) if b.value2 is not None]
    if bps:
        high = [b for b in bps if b.value >= BP_HIGH[0] or b.value2 >= BP_HIGH[1]]
        out["bp"] = {"readings": len(bps), "high_count": len(high), "limit": f"{BP_HIGH[0]}/{BP_HIGH[1]}",
                     "high": [{"at": iso(b.at), "sys": round(b.value), "dia": round(b.value2)} for b in high[-10:]]}
    weights = list(db.scalars(select(Vital).where(Vital.person_id == pid, Vital.metric == "weight", Vital.at < end).order_by(Vital.at)))
    inside = [w for w in weights if w.at >= start]
    if inside:
        before = next((w for w in reversed(weights) if w.at < start), None) or (inside[0] if len(inside) > 1 else None)
        now = inside[-1]
        if before and before.id != now.id:
            was = calc.in_unit("weight", before.value, before.unit, now.unit)
            if was is not None:
                out["weight"] = {"before": round(was, 1), "before_on": iso(_day(before.at)), "now": round(now.value, 1),
                                 "now_on": iso(_day(now.at)), "unit": now.unit}
    return out


def _profile(db: Session, pid: uuid.UUID, within, sensitive: bool) -> dict:
    out = {"conditions": {"new": [], "resolved": []}, "allergies": {"new": [], "resolved": []}}
    rows = db.scalars(select(ProfileItem).where(ProfileItem.person_id == pid, ProfileItem.kind.in_(["condition", "allergy"]))
                      .order_by(ProfileItem.name))
    for i in rows:
        if i.sensitive and not sensitive:
            continue
        group = out["conditions" if i.kind == "condition" else "allergies"]
        began = i.date_from or (_day(i.created_at) if i.created_at else None)
        item = {"id": str(i.id), "name": i.name, "detail": i.detail}
        if within(began):
            group["new"].append({**item, "on": iso(i.date_from)})
        if within(i.date_to):
            group["resolved"].append({**item, "on": iso(i.date_to)})
    return out


def _scans(db: Session, pid: uuid.UUID, within) -> list[dict]:
    rows = db.scalars(select(ImagingStudy).where(ImagingStudy.person_id == pid, ImagingStudy.status == "confirmed",
                                                 ImagingStudy.studied_on.is_not(None)).order_by(ImagingStudy.studied_on))
    return [{"id": str(s.id), "name": study_name(s), "body_part": s.body_part, "on": iso(s.studied_on),
             "facility": s.facility} for s in rows if within(s.studied_on)]
