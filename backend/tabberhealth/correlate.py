"""Two readings against each other: a lab marker or a body reading on each axis, paired by when they were taken.

A pair is two values from the same day; when either side is a lab test, which is taken now and then, the other side's
nearest value within a few days is used. How closely they move together is a rank correlation (Spearman's), told in
words only with enough pairs. It never says one causes the other, and always says what it can't show."""

from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import calc
from .analytes import catalog
from .insights import trusted_results
from .models import Person, Vital

NEAR_DAYS = 3  # a lab test and a reading this far apart still make a pair
FEWEST = 6  # fewer pairs than this and nothing is said about a pattern
SHOWN = ("weight", "bp", "bp_low", "heart_rate", "hrv", "hrv_rmssd", "sleep", "steps", "waist", "body_fat", "glucose_home",
         "temperature", "spo2", "respiratory_rate", "skin_temp", "sleep_efficiency", "sleep_performance", "whoop_recovery",
         "whoop_strain", "sleep_deep", "sleep_rem", "sleep_light", "sleep_awake", "sleep_need", "sleep_disturbances", "sleep_consistency",
         "energy", "muscle_mass", "body_water", "bone_mass", "protein", "visceral_fat", "bmr")
NAMES = {"weight": "Weight", "bp": "Blood pressure, top number", "bp_low": "Blood pressure, bottom number",
         "heart_rate": "Resting heart rate", "hrv": "Heart rate variability", "hrv_rmssd": "Heart rate variability (RMSSD)",
         "sleep": "Sleep", "steps": "Steps", "waist": "Waist", "body_fat": "Body fat", "glucose_home": "Home glucose",
         "temperature": "Temperature", "spo2": "Oxygen (SpO₂)", "respiratory_rate": "Breathing rate", "skin_temp": "Skin temperature",
         "sleep_efficiency": "Sleep efficiency", "sleep_performance": "Whoop sleep performance", "whoop_recovery": "Whoop recovery",
         "whoop_strain": "Whoop strain", "sleep_deep": "Deep sleep", "sleep_rem": "REM sleep", "sleep_light": "Light sleep",
         "sleep_awake": "Awake in bed", "sleep_need": "Whoop sleep need", "sleep_disturbances": "Wake-ups in the night",
         "sleep_consistency": "Whoop sleep consistency", "energy": "Energy burned", "muscle_mass": "Muscle mass",
         "body_water": "Body water", "bone_mass": "Bone mass", "protein": "Protein", "visceral_fat": "Visceral fat", "bmr": "BMR"}
UNITS = {"weight": "kg", "bp": "mmHg", "bp_low": "mmHg", "heart_rate": "bpm", "hrv": "ms", "hrv_rmssd": "ms", "sleep": "h",
         "steps": "steps", "waist": "cm", "body_fat": "%", "glucose_home": "mg/dL", "temperature": "°C", "spo2": "%",
         "respiratory_rate": "breaths/min", "skin_temp": "°C", "sleep_efficiency": "%", "sleep_performance": "%",
         "whoop_recovery": "%", "whoop_strain": "", "sleep_deep": "h", "sleep_rem": "h", "sleep_light": "h", "sleep_awake": "h",
         "sleep_need": "h", "sleep_disturbances": "", "sleep_consistency": "%", "energy": "kcal", "muscle_mass": "kg", "body_water": "%",
         "bone_mass": "kg", "protein": "%", "visceral_fat": "", "bmr": "kcal"}
CAUTION = ("Two readings that move together don’t show that one causes the other. Something else can move both, such "
           "as a new medicine, an illness or the time of year, and a few unusual days can make a pattern appear or hide "
           "one. Talk to a doctor before changing anything because of it.")


def options(db: Session, person: Person) -> list[dict]:
    """What there is to plot: each lab marker and body reading with at least three values."""
    out = []
    cat = catalog()
    counts: dict[str, int] = defaultdict(int)
    for r in trusted_results(db, person.id):
        counts[r.analyte] += 1
    for slug, n in counts.items():
        a = cat.get(slug)
        if n >= 3:
            out.append({"key": f"lab:{slug}", "name": a.name if a else slug, "unit": a.unit if a else None, "kind": "lab", "count": n})
    rows = db.execute(select(Vital.metric, func.count()).where(Vital.person_id == person.id).group_by(Vital.metric)).all()
    for metric, n in rows:
        for m in (("bp", "bp_low") if metric == "bp" else (metric,)):
            if m in SHOWN and n >= 3:
                out.append({"key": f"vital:{m}", "name": NAMES[m], "unit": UNITS[m], "kind": "vital", "count": n})
    return sorted(out, key=lambda o: (o["kind"] != "lab", o["name"].lower()))


def _days(db: Session, person: Person, key: str) -> tuple[dict[date, float], str, str | None, bool] | None:
    """Each day's value (a day's average), the name, the unit, and whether it's a lab test."""
    kind, _, name = key.partition(":")
    by: dict[date, list[float]] = defaultdict(list)
    if kind == "lab":
        rs = trusted_results(db, person.id, name)
        if not rs:
            return None
        for r in rs:
            by[r.collected_on].append(r.value_std)
        a = catalog().get(name)
        return {d: statistics.fmean(v) for d, v in by.items()}, a.name if a else name, a.unit if a else rs[-1].unit_std, True
    if kind != "vital" or name not in SHOWN:
        return None
    metric = "bp" if name == "bp_low" else name
    for v in db.scalars(select(Vital).where(Vital.person_id == person.id, Vital.metric == metric)):
        value = v.value2 if name == "bp_low" else v.value
        if value is None:
            continue
        value = calc.in_unit(metric, value, v.unit, UNITS[name]) if metric in ("weight", "height", "waist") else value
        if value is not None:
            by[v.at.astimezone().date()].append(value)
    if not by:
        return None
    return {d: statistics.fmean(v) for d, v in by.items()}, NAMES[name], UNITS[name], False


def _ranks(xs: list[float]) -> list[float]:
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    ranks = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return ranks


def spearman(xs: list[float], ys: list[float]) -> float | None:
    rx, ry = _ranks(xs), _ranks(ys)
    if statistics.pstdev(rx) == 0 or statistics.pstdev(ry) == 0:
        return None
    return statistics.correlation(rx, ry)


def pattern(rho: float | None, n: int) -> str:
    """few | flat | none | up | up_strong | down | down_strong"""
    if n < FEWEST:
        return "few"
    if rho is None:
        return "flat"
    if abs(rho) < 0.3:
        return "none"
    return ("up" if rho > 0 else "down") + ("_strong" if abs(rho) >= 0.6 else "")


WORDS = {
    "few": "Only {n} pairs: too few to say whether these move together.",
    "flat": "One of them didn’t change, so there’s nothing to compare.",
    "none": "No clear pattern: they don’t seem to move together.",
    "up": "When one was higher, the other tended to be higher too.",
    "up_strong": "When one was higher, the other was mostly higher too.",
    "down": "When one was higher, the other tended to be lower.",
    "down_strong": "When one was higher, the other was mostly lower.",
}


def pairs(db: Session, person: Person, x: str, y: str) -> dict | None:
    a, b = _days(db, person, x), _days(db, person, y)
    if not a or not b:
        return None
    (xa, xname, xunit, xlab), (yb, yname, yunit, ylab) = a, b
    near = timedelta(days=NEAR_DAYS if (xlab or ylab) and not (xlab and ylab) else 0)
    out, used = [], set()
    # the sparser side leads, so each lab test is used once
    lead, follow, flipped = (xa, yb, False) if len(xa) <= len(yb) else (yb, xa, True)
    for d in sorted(lead):
        best = min((o for o in follow if abs((o - d).days) <= near.days and o not in used), key=lambda o: abs((o - d).days), default=None)
        if best is None:
            continue
        used.add(best)
        vx, vy = (lead[d], follow[best]) if not flipped else (follow[best], lead[d])
        out.append({"date": d.isoformat(), "other_date": best.isoformat(), "x": round(vx, 3), "y": round(vy, 3)})
    rho = spearman([p["x"] for p in out], [p["y"] for p in out]) if len(out) >= FEWEST else None
    return {"x": {"key": x, "name": xname, "unit": xunit}, "y": {"key": y, "name": yname, "unit": yunit},
            "pairs": out, "n": len(out), "rho": round(rho, 2) if rho is not None else None, "near_days": near.days,
            "pattern": pattern(rho, len(out)), "words": WORDS[pattern(rho, len(out))].format(n=len(out)), "caution": CAUTION, "made_at": datetime.now().isoformat()}
