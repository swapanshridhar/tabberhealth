"""Where a person's health stands, on one page: what needs a look, what to raise with the doctor, what's ongoing,
what's moving the right way, and what's newest.

Everything here is gathered from what the record's own pages already show and judge: Labs, Medicines, Profile,
Visits, check-ins. Nothing is worked out that they don't, and nothing says a medicine caused a change: dates are
put side by side, and the doctor says what they mean.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import wellbeing
from .analytes import catalog
from .insights import overview, trusted_results, what_changed
from .meds import active_on, related_analytes
from .models import Document, Medication, Person, ProfileItem, Question, Reminder, Visit
from .serialize import iso, medication, profile_item, question

OUT = ("low", "high", "critical")
WORDED_OUT = ("abnormal", "low", "high", "critical", "border")


def _distance(v: float | None, band: dict) -> float | None:
    """How far a value is outside its band; 0 inside it."""
    if v is None or (band.get("low") is None and band.get("high") is None):
        return None
    lo, hi = band.get("low"), band.get("high")
    return max((lo - v) if lo is not None else 0, (v - hi) if hi is not None else 0, 0)


def _visit(v: Visit | None) -> dict | None:
    return {"id": str(v.id), "at": iso(v.at), "provider": v.provider, "specialty": v.specialty} if v else None


def build(db: Session, person: Person, *, sensitive: bool, self_view: bool, today: date, reminders) -> dict:
    """`reminders`: the person's reminders as the Reminders page shows them, a query to narrow."""
    ov = overview(db, person)
    markers = [m for g in ov["groups"] for m in g["markers"]]
    now = datetime.now(UTC)
    visits = list(db.scalars(select(Visit).where(Visit.person_id == person.id).order_by(Visit.at)))
    past = [v for v in visits if v.at < now - timedelta(hours=6)]
    coming = [v for v in visits if v.at >= now - timedelta(hours=6)]
    last_visit, next_visit = (past[-1] if past else None), (coming[0] if coming else None)
    last_visit_day = last_visit.at.date() if last_visit else None
    meds = list(db.scalars(select(Medication).where(Medication.person_id == person.id)))
    current = sorted((m for m in meds if active_on(m, today)), key=lambda m: m.name.lower())

    # ---- needs a look
    out_markers = [m for m in markers if m["status"] in OUT]
    border = [m for m in markers if m["status"] == "border"]
    results = [{"analyte": m["analyte"], "name": m["name"], "value": m["latest"]["value"], "unit": m["unit"], "status": m["status"],
                "on": m["latest"]["date"], "band": m["band"]} for m in out_markers + border]
    worded = [{"name": o["name"], "value": o["value"], "value_text": o["value_text"], "unit": o["unit"], "status": o["flag"], "on": o["on"]}
              for o in ov["others"] if o["flag"] in WORDED_OUT]
    overdue = [{"id": str(r.id), "text": r.text, "due_on": iso(r.due_on)}
               for r in db.scalars(reminders.where(Reminder.done.is_(False), Reminder.due_on < today).order_by(Reminder.due_on))]
    to_check = len(db.scalars(select(Document.id).where(Document.person_id == person.id, Document.status == "review")).all())

    # ---- to raise with the doctor: the person's own questions, then what the record suggests
    questions = [question(q) for q in db.scalars(select(Question).where(Question.person_id == person.id, Question.done.is_(False))
                                                  .order_by(Question.created_at))]
    asked = {q["text"].strip().lower() for q in questions}
    you, your = ("I", "my") if self_view else (person.name, f"{person.name}'s")
    suggest: list[dict] = []
    for m in out_markers:
        on = date.fromisoformat(m["latest"]["date"])
        if last_visit_day is None or on > last_visit_day:
            word = {"low": "low", "high": "high", "critical": "far outside the range"}[m["status"]]
            suggest.append({"why": f"{m['name']} was {word} on {on:%-d %b %Y}" + ("" if last_visit_day is None else ", after the last visit"),
                            "question": f"What should be done about {your} {m['name']}?"})
    tested = {r.analyte: r.collected_on for r in trusted_results(db, person.id)}  # the newest of each
    cat = catalog()
    for m in current:
        if not m.started_on or m.started_on < today - timedelta(days=365):
            continue
        unchecked = [s for s in related_analytes(m) if (tested.get(s) or date.min) < m.started_on and cat.get(s)]
        if unchecked:
            names = ", ".join(cat.get(s).name for s in unchecked[:3])
            suggest.append({"why": f"{m.name} started on {m.started_on:%-d %b %Y}, and {names} hasn't been tested since",
                            "question": f"When should {names} be checked, now that {you} {'am' if self_view else 'is'} on {m.name}?"})
    for m in meds:
        if m.stopped_on and m.stop_reason and "side effect" in m.stop_reason.lower() and (last_visit_day is None or m.stopped_on > last_visit_day):
            suggest.append({"why": f"{m.name} was stopped for side effects on {m.stopped_on:%-d %b %Y}",
                            "question": f"{m.name} was stopped for side effects. What should {'I' if self_view else person.name} take instead?"})
    for p in wellbeing.patterns(db, person, self_view, today):
        suggest.append({"why": p["text"], "question": p["question"]})
    suggest = [s for s in suggest if s["question"].strip().lower() not in asked]

    # ---- ongoing
    items = [i for i in db.scalars(select(ProfileItem).where(ProfileItem.person_id == person.id).order_by(ProfileItem.date_from.desc().nullslast()))
             if sensitive or not i.sensitive]
    conditions = [profile_item(i) for i in items if i.kind == "condition" and not (i.date_to and i.date_to <= today)]
    allergies = [profile_item(i) for i in items if i.kind == "allergy"]

    # ---- moving the right way, and steady
    better: list[dict] = []
    for m in markers:
        prev = m["previous"]
        if not prev or m["status"] is None:
            continue
        d_now, d_prev = _distance(m["latest"]["value"], m["band"]), _distance(prev["value"], m["band"])
        back = m["status"] == "ok" and prev["flag"] in OUT + ("border",)
        closer = m["status"] in OUT and d_now is not None and d_prev and d_now < d_prev * 0.9
        if back or closer:
            better.append({"analyte": m["analyte"], "name": m["name"], "unit": m["unit"], "value": m["latest"]["value"], "on": m["latest"]["date"],
                           "previous": prev["value"], "previous_on": prev["date"], "back_in_range": back})
    in_range = sorted(m["name"] for m in markers if m["status"] == "ok")

    # ---- newest
    reports = [{"id": str(d.id), "name": d.title or d.lab_name or d.filename, "on": iso(d.collected_on or d.created_at), "kind": d.kind,
                "status": d.status}
               for d in db.scalars(select(Document).where(Document.person_id == person.id, Document.status.in_(["review", "done"]))
                                   .order_by(Document.created_at.desc()).limit(4))]
    changed = what_changed(db, person, limit=4)

    return {
        "today": today.isoformat(),
        "glance": {"last_test": ov["dates"][-1] if ov["dates"] else None, "last_visit": _visit(last_visit), "next_visit": _visit(next_visit),
                   "current_medicines": len(current), **_care(db, person), "to_look_at": len(results) + len(worded) + len(overdue) + (1 if to_check else 0)},
        "attention": {"results": results, "worded": worded, "overdue": overdue, "reports_to_check": to_check},
        "discuss": {"questions": questions, "suggested": suggest[:8], "next_visit": _visit(next_visit)},
        "ongoing": {"conditions": conditions, "medicines": [medication(m) for m in current], "allergies": allergies},
        "better": {"moving": better, "in_range": in_range},
        "latest": {"changed": changed, "reports": reports, "feeling": wellbeing.summary(db, person, today - timedelta(days=30), sensitive)},
    }


def _care(db: Session, person: Person) -> dict:
    """The primary care doctor and the insurers of the cards in force, for the glance."""
    from .api.care import primary
    from .api.paperwork import current_cards

    pcp = primary(db, person.id)
    return {"primary_care": {"name": pcp.name, "practice": pcp.practice, "phone": pcp.phone} if pcp else None,
            "insurance": [{"id": str(c.id), "title": c.title, "insurer": c.insurer, "coverage": c.coverage, "member_id": c.member_id}
                          for c in current_cards(db, person.id)]}
