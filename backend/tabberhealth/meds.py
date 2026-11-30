"""Medicine helpers: which markers a medicine is known to move, and which doses are due when."""

from __future__ import annotations

from calendar import monthrange
from datetime import date, datetime, timedelta

from .models import DoseLog, Medication

LINKS = [
    (("atorvastatin", "rosuvastatin", "simvastatin", "pravastatin", "pitavastatin", "lovastatin", "ezetimibe", "statin"),
     ["ldl", "chol_total", "non_hdl", "apob", "alt"]),
    (("metformin", "glipizide", "gliclazide", "glimepiride", "sitagliptin", "empagliflozin", "dapagliflozin",
      "semaglutide", "tirzepatide", "insulin", "pioglitazone"), ["hba1c", "glucose_fasting"]),
    (("levothyroxine", "thyroxine", "eltroxin", "synthroid", "thyronorm", "carbimazole", "methimazole"), ["tsh", "free_t4"]),
    (("vitamin d", "cholecalciferol", "d3", "ergocalciferol", "calcitriol"), ["vitd", "calcium"]),
    (("iron", "ferrous", "ferric"), ["ferritin", "hemoglobin", "iron"]),
    (("b12", "methylcobalamin", "cyanocobalamin"), ["b12"]),
    (("folic", "folate"), ["folate"]),
    (("lisinopril", "enalapril", "ramipril", "losartan", "telmisartan", "valsartan", "olmesartan",
      "spironolactone", "eplerenone"), ["potassium", "creatinine", "egfr"]),
    (("hydrochlorothiazide", "chlorthalidone", "furosemide", "indapamide"), ["sodium", "potassium", "uric_acid"]),
    (("allopurinol", "febuxostat"), ["uric_acid"]),
    (("omega-3", "omega 3", "fish oil", "icosapent", "fenofibrate"), ["triglycerides"]),
]


def related_analytes(m: Medication) -> list[str]:
    if m.related_analytes:
        return list(m.related_analytes)
    name = f"{m.name} {m.brand or ''}".lower()
    out: list[str] = []
    for words, slugs in LINKS:
        if any(w in name for w in words):
            out += [s for s in slugs if s not in out]
    if "metformin" in name:
        out.append("b12")
    return out


def active_on(m: Medication, d: date) -> bool:
    return (m.started_on is None or m.started_on <= d) and (m.stopped_on is None or m.stopped_on > d)


def clean_schedule(s: dict | None) -> dict | None:
    """What's kept for a medicine's schedule. None is every day, or as needed if it has no times."""
    kind = (s or {}).get("kind")
    if kind in (None, "daily"):
        return None
    if kind == "weekly":
        days = s.get("days")
        if not isinstance(days, list) or not days or not all(type(x) is int and 0 <= x <= 6 for x in days):
            raise ValueError("Choose at least one day of the week")
        return {"kind": kind, "days": sorted(set(days))}
    if kind == "every":
        n = s.get("every")
        if type(n) is not int or not 2 <= n <= 90:
            raise ValueError("Every 2 to 90 days")
        return {"kind": kind, "every": n}
    if kind == "monthly":
        day = s.get("day")
        if type(day) is not int or not 1 <= day <= 31:
            raise ValueError("Choose a day of the month from 1 to 31")
        return {"kind": kind, "day": day}
    raise ValueError("Unknown schedule")


def scheduled_on(m: Medication, d: date) -> bool:
    """Whether a medicine's schedule lands on this day, whether or not it's being taken yet."""
    s = m.schedule or {}
    if s.get("kind") == "weekly":
        return d.weekday() in s["days"]
    if s.get("kind") == "every":
        start = m.started_on or m.created_at.date()  # the count runs from its first day
        return d >= start and (d - start).days % s["every"] == 0
    if s.get("kind") == "monthly":
        return d.day == min(s["day"], monthrange(d.year, d.month)[1])  # the 31st falls on the last day of a short month
    return True


def doses_on(m: Medication, d: date) -> list[str]:
    """The times a dose is due on this day. An as-needed medicine is never due."""
    return list(m.times or []) if active_on(m, d) and scheduled_on(m, d) else []


def next_due(m: Medication, today: date) -> date | None:
    """The next day a dose is due, for a medicine not taken every day."""
    if not m.schedule or not m.times:
        return None
    for ahead in range(0, 400):
        d = today + timedelta(days=ahead)
        if m.stopped_on and d >= m.stopped_on:
            return None
        if doses_on(m, d):
            return d
    return None


WEEKDAYS = ("Mondays", "Tuesdays", "Wednesdays", "Thursdays", "Fridays", "Saturdays", "Sundays")
FOOD = {"before": "Before food", "with": "With food", "after": "After food", "empty": "On an empty stomach"}


def how_often(m: Medication) -> str:
    s = m.schedule or {}
    if s.get("kind") == "weekly":
        days = [WEEKDAYS[d] for d in s["days"]]
        return "Every day" if len(days) == 7 else (", ".join(days[:-1]) + " and " + days[-1] if len(days) > 1 else days[0])
    if s.get("kind") == "every":
        return f"Every {s['every']} days"
    if s.get("kind") == "monthly":
        n = s["day"]
        suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
        return f"Every month on the {n}{suffix}"
    return "Every day" if m.times else "As needed"


def food_note(m: Medication) -> str | None:
    return FOOD.get(m.food or "")


def schedule_today(meds: list[Medication], logs: list[DoseLog], today: date) -> list[dict]:
    taken = {(log.medication_id, log.slot): log for log in logs if log.day == today}
    out = []
    for m in meds:
        if not active_on(m, today):
            continue
        for slot in (doses_on(m, today) if m.times else ["any"]):
            log = taken.get((m.id, slot))
            out.append({
                "medication_id": str(m.id), "name": m.name, "dose": m.dose, "kind": m.kind, "slot": slot,
                "instructions": m.instructions, "food": food_note(m), "as_needed": not m.times,
                "status": log.status if log else None, "at": log.at.isoformat() if log else None,
            })
    out.sort(key=lambda x: x["slot"])
    return out


def refill_days_left(m: Medication, today: date) -> int | None:
    """How many days the pack lasts, going by the schedule. Nothing to go by for an as-needed medicine."""
    if not m.pack_size or not m.pack_started_on or not m.times:
        return None
    per_dose_day = len(m.times)
    d, left = m.pack_started_on, m.pack_size
    while d < today and left > 0:
        left -= per_dose_day if scheduled_on(m, d) else 0
        d += timedelta(days=1)
    days = 0
    while left >= per_dose_day and days < 3650:
        left -= per_dose_day if scheduled_on(m, today + timedelta(days=days)) else 0
        days += 1
    return days


def iso(d: date | datetime | None) -> str | None:
    return d.isoformat() if d else None
