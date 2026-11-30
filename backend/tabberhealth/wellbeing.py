"""How someone has been feeling, next to everything else on their record.

Check-ins are a few taps: overall feeling, energy, sleep and mood (1 bad to
5 good), pain (0 none to 4 severe), symptoms, a note. This module turns them
into a daily series for the graph, a summary for visit prep, and pattern
notes.

Pattern notes are observations worked out in code, never diagnoses: "you
logged leg cramps on 6 days since starting Atorvastatin, none in the 3 months
before". Each comes with a question to take to the doctor, and every note
says patterns can be coincidence. They only appear with enough data.

Mood is mental-health data: it is only included for those who may see the
person's sensitive entries, and when check-ins suggest someone is struggling,
TabberHealth shows support instead of looking for patterns (see support()).
"""

from __future__ import annotations

import re
import statistics
from collections import Counter, defaultdict
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .insights import overview
from .models import CheckIn, LabResult, Medication, Person, Vital

SCORES = ("feeling", "energy", "sleep", "mood")
COMMON_SYMPTOMS = ["tiredness", "headache", "dizziness", "muscle cramps", "breathlessness", "low appetite", "nausea",
                   "joint pain", "poor sleep", "anxiety"]

# Words that mean someone may be in danger. English only for now.
CRISIS = re.compile(r"\b(suicid\w*|kill (?:my|him|her)self|end (?:it all|my life)|self[- ]?harm\w*|hurt(?:ing)? myself|"
                    r"(?:don'?t|do not) want to (?:live|be here|wake up)|no reason to live|better off dead)\b", re.I)


def serialize(c: CheckIn, sensitive: bool) -> dict:
    return {"id": str(c.id), "day": c.day.isoformat(), "at": c.at.isoformat(), "feeling": c.feeling, "energy": c.energy,
            "sleep": c.sleep, "pain": c.pain, "mood": c.mood if sensitive else None, "symptoms": c.symptoms or [],
            "note": c.note if sensitive or not c.note_private else None, "note_private": c.note_private}


def entries(db: Session, person_id, since: date) -> list[CheckIn]:
    return list(db.scalars(select(CheckIn).where(CheckIn.person_id == person_id, CheckIn.day >= since).order_by(CheckIn.at)))


def support(db: Session, person_id, latest: CheckIn | None = None) -> bool:
    """Whether to offer support rather than analysis: a note that suggests
    danger, or mood (or feeling, when mood isn't logged) at its lowest on the
    last three check-ins within a week."""
    if latest and latest.note and CRISIS.search(latest.note):
        return True
    recent = list(db.scalars(select(CheckIn).where(CheckIn.person_id == person_id, CheckIn.day >= date.today() - timedelta(days=7))
                             .order_by(CheckIn.at.desc()).limit(3)))
    return len(recent) == 3 and all((c.mood if c.mood is not None else c.feeling) <= 1 for c in recent)


def daily(cs: list[CheckIn], sensitive: bool) -> list[dict]:
    """One point per day: averages of the scores, the worst pain, the symptoms."""
    by: dict[date, list[CheckIn]] = defaultdict(list)
    for c in cs:
        by[c.day].append(c)
    out = []
    for d in sorted(by):
        rows = by[d]
        p = {"day": d.isoformat()}
        for k in SCORES:
            if k == "mood" and not sensitive:
                continue
            vals = [getattr(c, k) for c in rows if getattr(c, k) is not None]
            p[k] = round(statistics.mean(vals), 1) if vals else None
        pains = [c.pain for c in rows if c.pain is not None]
        p["pain"] = max(pains) if pains else None
        p["symptoms"] = sorted({s["name"] for c in rows for s in (c.symptoms or [])})
        out.append(p)
    return out


def _symptom_days(cs: list[CheckIn]) -> dict[str, set[date]]:
    days: dict[str, set[date]] = defaultdict(set)
    for c in cs:
        for s in c.symptoms or []:
            days[s["name"].lower()].add(c.day)
    return days


def patterns(db: Session, person: Person, self_view: bool, today: date | None = None) -> list[dict]:
    """Observations with enough data behind them, each with a question for the doctor."""
    today = today or date.today()
    cs = entries(db, person.id, today - timedelta(days=365))
    if len(cs) < 5 or support(db, person.id):
        return []
    who = "you" if self_view else person.name
    whose = "your" if self_view else f"{person.name}'s"
    checked = {c.day for c in cs}
    sym_days = _symptom_days(cs)
    out: list[dict] = []

    # A symptom that started, or became much more frequent, after a medicine started.
    for m in db.scalars(select(Medication).where(Medication.person_id == person.id, Medication.started_on.is_not(None))):
        start = m.started_on
        window = min(90, (today - start).days)
        if window < 14:
            continue
        before = {d for d in checked if start - timedelta(days=window) <= d < start}
        after = {d for d in checked if start <= d <= start + timedelta(days=window)}
        if len(before) < 5 or len(after) < 5:
            continue  # not enough check-ins on both sides to compare
        for name, days in sym_days.items():
            n_after = len(days & after)
            n_before = len(days & before)
            rate_after, rate_before = n_after / len(after), n_before / len(before)
            if n_after >= 3 and (n_before == 0 or rate_after >= 2 * rate_before):
                was = "none" if n_before == 0 else f"{n_before} in the same time before"
                out.append({
                    "kind": "symptom_after_medicine",
                    "text": f"{who.capitalize()} logged {name} on {n_after} days since starting {m.name} "
                            f"({start:%-d %b %Y}); {was}.",
                    "question": f"Could the {name} since {start:%B %Y} be related to {m.name}?",
                })

    # Low or tired on most recent days, next to results outside the range.
    recent = [c for c in cs if c.day >= today - timedelta(days=14)]
    if len({c.day for c in recent}) >= 7:
        low = {c.day for c in recent if c.feeling <= 2 or (c.energy is not None and c.energy <= 2)}
        if len(low) >= len({c.day for c in recent}) / 2:
            out_of_range = [mk["name"] + f" ({mk['status']})" for g in overview(db, person)["groups"] for mk in g["markers"]
                            if mk["status"] in ("low", "high")][:3]
            labs = f" Recent results outside the usual range: {', '.join(out_of_range)}." if out_of_range else ""
            out.append({
                "kind": "low_days",
                "text": f"{who.capitalize()} felt low or tired on {len(low)} of the last {len({c.day for c in recent})} days "
                        f"with a check-in.{labs}",
                "question": "I've felt low or tired on most days lately. Could anything in my recent results explain it?"
                if self_view else f"{person.name} has felt low or tired on most days lately. Could anything in the recent "
                                  "results explain it?",
            })

    # Sleep (as rated) against blood pressure readings, week by week.
    bp = list(db.scalars(select(Vital).where(Vital.person_id == person.id, Vital.metric == "bp")))
    if bp:
        sleep_w: dict[tuple, list[int]] = defaultdict(list)
        sys_w: dict[tuple, list[float]] = defaultdict(list)
        for c in cs:
            if c.sleep is not None:
                sleep_w[c.day.isocalendar()[:2]].append(c.sleep)
        for v in bp:
            sys_w[v.at.date().isocalendar()[:2]].append(v.value)
        weeks = sorted(set(sleep_w) & set(sys_w))
        if len(weeks) >= 6:
            xs = [statistics.mean(sleep_w[w]) for w in weeks]
            ys = [statistics.mean(sys_w[w]) for w in weeks]
            if statistics.pstdev(xs) and statistics.pstdev(ys) and statistics.correlation(xs, ys) <= -0.5:
                out.append({
                    "kind": "sleep_and_bp",
                    "text": f"In weeks when {who} rated sleep worse, {whose} blood pressure readings were higher "
                            f"({len(weeks)} weeks compared).",
                    "question": "Could poor sleep be affecting my blood pressure?" if self_view
                    else f"Could poor sleep be affecting {person.name}'s blood pressure?",
                })
    return out


def summary(db: Session, person: Person, since: date, sensitive: bool) -> dict:
    """Since a date (the last visit): how they've felt, the common symptoms, the trend."""
    cs = entries(db, person.id, since)
    if not cs:
        return {"checkins": 0}
    half = len(cs) // 2
    first, second = cs[:half] or cs, cs[half:]
    avg = lambda rows: round(statistics.mean(c.feeling for c in rows), 1)  # noqa: E731
    trend = avg(second) - avg(first)
    symptoms = Counter(s["name"] for c in cs for s in (c.symptoms or []))
    out = {"checkins": len(cs), "since": since.isoformat(), "feeling": avg(cs),
           "trend": "better" if trend >= 0.5 else "worse" if trend <= -0.5 else "steady",
           "symptoms": [{"name": n, "days": k} for n, k in symptoms.most_common(5)]}
    if sensitive:
        moods = [c.mood for c in cs if c.mood is not None]
        out["mood"] = round(statistics.mean(moods), 1) if moods else None
    return out


def wearables(db: Session, person_id, since: date) -> dict:
    """Sleep hours and steps a phone or watch recorded, per day."""
    out: dict[str, dict] = {"sleep": {}, "steps": {}}
    for v in db.scalars(select(Vital).where(Vital.person_id == person_id, Vital.metric.in_(["sleep", "steps"]),
                                            Vital.at >= since)):
        d = v.at.date().isoformat()
        cur = out[v.metric].get(d, 0)
        out[v.metric][d] = cur + v.value if v.metric == "steps" else max(cur, v.value)
    return {k: [{"day": d, "value": round(x, 1)} for d, x in sorted(m.items())] for k, m in out.items()}


def lab_days(db: Session, person_id, since: date) -> list[str]:
    return sorted({d.isoformat() for d in db.scalars(select(LabResult.collected_on).where(
        LabResult.person_id == person_id, LabResult.collected_on >= since,
        LabResult.status.in_(["confirmed", "auto"]))) if d})
