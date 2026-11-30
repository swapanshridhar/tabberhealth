"""Exercise: what someone did, on which day, for how long. A section a household switches on (sections.py).

Typed in, or brought in by an import from a wearable's export: an importer calls `add_imported` with its own
id for each workout, and the same workout imported again is skipped. No targets or health claims are made
here; the week's total is only a sum.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Workout

KINDS = {
    "walk": "Walk",
    "run": "Run",
    "cycle": "Cycle",
    "swim": "Swim",
    "strength": "Strength",
    "yoga": "Yoga",
    "sport": "Sport",
    "other": "Other",
}
EFFORTS = ("easy", "moderate", "hard")
UNITS = ("km", "mi")
MAX_MINUTES = 24 * 60


def week_of(d: date) -> date:
    """The Monday a week starts on, as the medicine schedules count weeks."""
    return d - timedelta(days=d.weekday())


def week(rows: list[Workout], start: date) -> dict:
    days = [start + timedelta(days=i) for i in range(7)]
    minutes = {d: 0 for d in days}
    count = 0
    for w in rows:
        if w.day in minutes:
            minutes[w.day] += w.minutes
            count += 1
    return {"start": start.isoformat(), "end": days[-1].isoformat(), "total_minutes": sum(minutes.values()), "count": count,
            "days": [{"day": d.isoformat(), "minutes": minutes[d]} for d in days]}


NEAR = timedelta(minutes=2)  # one source's two workouts starting this close together are one, seen twice
DETAIL = ("activity", "strain", "avg_hr", "max_hr", "energy", "zone_minutes")


def _num(v) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool) and v == v


def measured(fields: dict) -> dict:
    """What a device measured, each kept only when it's believable: its name for the activity, its strain (0 to 21),
    heart rate, energy in kcal, and minutes in heart-rate zones 1 to 5."""
    a, strain, energy, zones = fields.get("activity"), fields.get("strain"), fields.get("energy"), fields.get("zone_minutes")
    out = {"activity": " ".join(a.split())[:60] or None if isinstance(a, str) else None,
           "strain": round(float(strain), 1) if _num(strain) and 0 <= strain <= 21 else None,
           "energy": round(energy) if _num(energy) and 0 < energy <= 20_000 else None,
           "zone_minutes": [round(z) for z in zones] if isinstance(zones, list) and len(zones) == 5
           and all(_num(z) and 0 <= z <= MAX_MINUTES for z in zones) else None}
    for k in ("avg_hr", "max_hr"):
        v = fields.get(k)
        out[k] = round(v) if _num(v) and 20 <= v <= 250 else None
    return out


def _same(db: Session, person_id: uuid.UUID, source: str, external_id: str, started_at: datetime | None) -> Workout | None:
    w = db.scalar(select(Workout).where(Workout.person_id == person_id, Workout.source == source,
                                        Workout.external_id == external_id[:200]).limit(1))
    if w is None and started_at is not None:  # the export and the live connection name a workout a little differently
        w = db.scalar(select(Workout).where(Workout.person_id == person_id, Workout.source == source,
                                            Workout.started_at.between(started_at - NEAR, started_at + NEAR)).limit(1))
    return w


def add_imported(db: Session, person_id: uuid.UUID, *, source: str, external_id: str, kind: str, day: date, minutes: int,
                 distance: float | None = None, distance_unit: str | None = None, effort: str | None = None,
                 started_at: datetime | None = None, refresh: bool = False, **detail) -> Workout | None:
    """For importers. Adds one workout, or nothing if this source already brought in the one with this id, or one
    starting within two minutes of it. `detail` is what the device measured (DETAIL). With `refresh`, for a live
    connection that sees a workout again once the device has scored it, a workout already here takes what's been
    measured since; what a person can change (kind, day, length, notes) is left as it is.
    A kind this app doesn't name becomes "other"; nothing is refused for being off, so switching Exercise
    on later shows what was imported meanwhile. The caller commits."""
    if not external_id or not source or source == "manual":
        raise ValueError("an import needs its source and its own id for the workout")
    if set(detail) - set(DETAIL):
        raise TypeError(f"not something a workout keeps: {sorted(set(detail) - set(DETAIL))}")
    got = measured(detail)
    found = _same(db, person_id, source, external_id, started_at)
    if found:
        if refresh:
            for k, v in got.items():
                if v is not None:
                    setattr(found, k, v)
            if found.distance is None and distance and distance > 0 and distance_unit in UNITS:
                found.distance, found.distance_unit = distance, distance_unit
        return None
    minutes = int(round(minutes))
    if not 0 < minutes <= MAX_MINUTES:
        return None  # a broken row in the export: nothing worth showing
    w = Workout(person_id=person_id, source=source[:30], external_id=external_id[:200], kind=kind if kind in KINDS else "other",
                day=day, minutes=minutes, distance=distance if distance and distance > 0 else None,
                distance_unit=distance_unit if distance and distance_unit in UNITS else None,
                effort=effort if effort in EFFORTS else None, started_at=started_at, **got)
    db.add(w)
    db.flush()
    return w


def serialize(w: Workout) -> dict:
    return {"id": str(w.id), "kind": w.kind, "kind_name": KINDS.get(w.kind, "Other"), "day": w.day.isoformat(), "minutes": w.minutes,
            "distance": w.distance, "distance_unit": w.distance_unit, "effort": w.effort, "notes": w.notes, "source": w.source,
            **{k: getattr(w, k) for k in DETAIL}}
