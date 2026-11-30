"""Reading the record: series, overview, what changed, before/after.

Only confirmed and auto-checked values count; pending and rejected never do.
"""

from __future__ import annotations

import statistics
import uuid
from collections import defaultdict
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import calc
from .analytes import METHOD_NOTES, catalog, classify, norm_name, worded
from .meds import iso, related_analytes
from .models import LabResult, Medication, Person, Target, Vital

TRUSTED = ("confirmed", "auto")
ADULTS_ONLY = "These calculations are made for adults, so TabberHealth doesn't use readings or results from before age 18."
NO_CHILD_RANGE = ("No range was printed for some of these results. TabberHealth's typical ranges are for adults, so it doesn't "
                  "mark results from before age 18 as high or low. A doctor can say what is usual at that age.")


def trusted_results(db: Session, person_id: uuid.UUID, analyte: str | None = None) -> list[LabResult]:
    q = select(LabResult).where(LabResult.person_id == person_id, LabResult.status.in_(TRUSTED),
                                LabResult.analyte.is_not(None), LabResult.value_std.is_not(None),
                                LabResult.collected_on.is_not(None))
    if analyte:
        q = q.where(LabResult.analyte == analyte)
    return list(db.scalars(q.order_by(LabResult.collected_on)))


def judge(r: LabResult, person: Person) -> str | None:
    """A result against its range, by the person's age at the test."""
    return classify(catalog().get(r.analyte), r.value_std, r.ref_low, r.ref_high, person.sex,
                    child=calc.under_18(person.birth_date, r.collected_on))


def flag_of(r: LabResult, person: Person) -> str | None:
    """The flag to show for a result. A child's is worked out afresh, so one stored
    before their birth date was known, or by an older version, isn't shown."""
    return judge(r, person) if calc.under_18(person.birth_date, r.collected_on) else r.flag


def calculators(db: Session, p: Person) -> dict:
    """The calculators that apply, from the latest values. Labs and Ask both
    read this. A calculation is left out if the person was under 18 when its
    values were measured, or if a reading's unit can't be converted."""
    latest = {r.analyte: r for r in trusted_results(db, p.id)}
    out: list[dict] = []
    too_young = False

    def child_on(on: date) -> bool:
        nonlocal too_young
        child = calc.under_18(p.birth_date, on)
        too_young = too_young or child
        return child

    def newest(metric: str) -> Vital | None:
        return db.scalar(select(Vital).where(Vital.person_id == p.id, Vital.metric == metric).order_by(Vital.at.desc()).limit(1))

    cr = latest.get("creatinine")
    if cr and p.birth_date and p.sex and not child_on(cr.collected_on):
        v = calc.egfr_ckd_epi_2021(cr.value_std, calc.age_on(p.birth_date, cr.collected_on), p.sex)
        out.append({"key": "egfr", "name": "eGFR (calculated)", "value": v, "unit": "mL/min/1.73m²", "band": calc.egfr_band(v),
                    "about": calc.ABOUT["egfr"], "on": cr.collected_on.isoformat()})
    ast, alt, plt = latest.get("ast"), latest.get("alt"), latest.get("platelets")
    if ast and alt and plt and p.birth_date:
        on = max(ast.collected_on, alt.collected_on, plt.collected_on)
        if not child_on(on):
            age = calc.age_on(p.birth_date, on)
            v = calc.fib4(age, ast.value_std, alt.value_std, plt.value_std)
            out.append({"key": "fib4", "name": "FIB-4", "value": v, "unit": "", "band": calc.fib4_band(v, age),
                        "about": calc.ABOUT["fib4"], "on": on.isoformat()})
    g, ins = latest.get("glucose_fasting"), latest.get("insulin_fasting")
    if g and ins and g.collected_on == ins.collected_on and not child_on(g.collected_on):
        v = calc.homa_ir(g.value_std, ins.value_std)
        out.append({"key": "homa_ir", "name": "HOMA-IR", "value": v, "unit": "", "band": "Higher means more insulin resistance",
                    "about": calc.ABOUT["homa_ir"], "on": g.collected_on.isoformat()})
    h = newest("height")
    height_cm = calc.in_unit("height", h.value, h.unit, "cm") if h else None
    w = newest("weight")
    weight_kg = calc.in_unit("weight", w.value, w.unit, "kg") if w else None
    if weight_kg and height_cm and not child_on(w.at.astimezone().date()):
        v = calc.bmi(weight_kg, height_cm)
        band = calc.bmi_band(v) if p.birth_date else "The usual ranges are for adults. Add a birth date to see them"
        out.append({"key": "bmi", "name": "BMI", "value": v, "unit": "", "band": band, "about": calc.ABOUT["bmi"],
                    "on": w.at.astimezone().date().isoformat()})
    wa = newest("waist")
    waist_cm = calc.in_unit("waist", wa.value, wa.unit, "cm") if wa else None
    if waist_cm and height_cm and not child_on(wa.at.astimezone().date()):
        v = calc.waist_to_height(waist_cm, height_cm)
        out.append({"key": "whtr", "name": "Waist-to-height", "value": v, "unit": "", "band": "Under 0.5 is the usual guide",
                    "about": calc.ABOUT["whtr"], "on": wa.at.astimezone().date().isoformat()})
    return {"calculators": out, "note": ADULTS_ONLY if too_young else None}


def _point(r: LabResult, person: Person) -> dict:
    return {"id": str(r.id), "date": iso(r.collected_on), "value": r.value_std, "flag": flag_of(r, person),
            "status": r.status, "lab": r.lab_name, "document_id": str(r.document_id) if r.document_id else None,
            "page": r.page, "line": r.line, "ref_low": r.ref_low, "ref_high": r.ref_high,
            "printed": {"value": r.value, "unit": r.unit},
            "followup": {"kind": r.followup, "note": r.followup_note} if r.followup else None}


def band_for(person: Person, slug: str, results: list[LabResult]) -> dict:
    a = catalog().get(slug)
    latest = results[-1] if results else None
    if latest and (latest.ref_low is not None or latest.ref_high is not None):
        return {"low": latest.ref_low, "high": latest.ref_high, "source": "lab"}
    if calc.under_18(person.birth_date, latest.collected_on if latest else None):
        return {"low": None, "high": None, "source": "none"}
    r = a.default_range(person.sex) if a else None
    return {"low": r.low if r else None, "high": r.high if r else None, "source": "typical"}


def series(db: Session, person: Person, slug: str) -> dict:
    a = catalog().get(slug)
    rs = trusted_results(db, person.id, slug)
    target = db.get(Target, (person.id, slug))
    meds = [m for m in db.scalars(select(Medication).where(Medication.person_id == person.id))
            if slug in related_analytes(m)]
    return {
        "analyte": slug, "name": a.name if a else slug, "common": a.common if a else None,
        "unit": a.unit if a else (rs[-1].unit_std if rs else None), "system": a.system if a else "other",
        "about": a.about if a else "", "related": [s for s in (a.related if a else ()) if catalog().get(s)],
        "points": [_point(r, person) for r in rs], "band": band_for(person, slug, rs),
        "target": {"low": target.low, "high": target.high, "note": target.note} if target else None,
        "medications": [{"id": str(m.id), "name": m.name, "dose": m.dose, "started_on": iso(m.started_on),
                         "stopped_on": iso(m.stopped_on), "kind": m.kind} for m in meds],
        "labs": sorted({r.lab_name for r in rs if r.lab_name}),
    }


def overview(db: Session, person: Person) -> dict:
    cat = catalog()
    by: dict[str, list[LabResult]] = defaultdict(list)
    for r in trusted_results(db, person.id):
        by[r.analyte].append(r)
    dates = sorted({r.collected_on for rs in by.values() for r in rs})
    groups: dict[str, list] = defaultdict(list)
    for slug, rs in by.items():
        a = cat.get(slug)
        last, prev = rs[-1], (rs[-2] if len(rs) > 1 else None)
        status = judge(last, person)
        change = None
        if prev and prev.value_std:
            change = round((last.value_std - prev.value_std) / abs(prev.value_std) * 100, 1)
        groups[a.system if a else "other"].append({
            "analyte": slug, "name": a.name if a else slug, "common": a.common if a else None,
            "unit": a.unit if a else last.unit_std, "latest": _point(last, person), "previous": _point(prev, person) if prev else None,
            "status": status, "change_pct": change, "count": len(rs), "band": band_for(person, slug, rs),
            "points": [{"date": iso(r.collected_on), "value": r.value_std, "flag": flag_of(r, person)} for r in rs],
        })
    order = list(cat.systems)
    out = []
    for key in sorted(groups, key=lambda k: order.index(k) if k in order else 99):
        out.append({"system": key, "name": cat.systems.get(key, "Other"),
                    "markers": sorted(groups[key], key=lambda m: m["name"])})
    return {"groups": out, "dates": [iso(d) for d in dates], "labs": sorted({r.lab_name for rs in by.values() for r in rs if r.lab_name}),
            "others": other_results(db, person)}


def other_results(db: Session, person: Person) -> list[dict]:
    """The latest of each result TabberHealth has no chart for, as the record named it: "Urine color", say."""
    rows = db.scalars(select(LabResult).where(LabResult.person_id == person.id, LabResult.analyte.is_(None), LabResult.status.in_(TRUSTED))
                      .order_by(LabResult.collected_on.desc().nulls_last()))
    latest: dict[str, LabResult] = {}
    before: dict[str, LabResult] = {}  # the one before it, from an earlier day, so a repeat test can be compared
    for r in rows:
        if norm_name(r.printed_name) in METHOD_NOTES:
            continue
        key = worded.same_test_key(r.printed_name) if r.value is None else norm_name(r.printed_name)
        first = latest.setdefault(key, r)
        if first is not r and key not in before and r.collected_on and r.collected_on != first.collected_on:
            before[key] = r
    return [{"name": r.printed_name, "value": r.value, "value_text": r.value_text, "unit": r.unit, "ref_low": r.ref_low, "ref_high": r.ref_high,
             "ref_text": r.ref_text, "flag": r.flag, "on": iso(r.collected_on), "document_id": str(r.document_id) if r.document_id else None,
             "before": ({"value": b.value, "value_text": b.value_text, "unit": b.unit, "flag": b.flag, "on": iso(b.collected_on)}
                        if (b := before.get(k)) else None)}
            for k, r in sorted(latest.items(), key=lambda kv: norm_name(kv[1].printed_name))]


def what_changed(db: Session, person: Person, limit: int = 5) -> dict:
    """The biggest real moves at the latest test date, against each marker's previous value."""
    cat = catalog()
    by: dict[str, list[LabResult]] = defaultdict(list)
    for r in trusted_results(db, person.id):
        by[r.analyte].append(r)
    if not by:
        return {"since": None, "on": None, "items": []}
    latest_date = max(rs[-1].collected_on for rs in by.values())
    items = []
    since: date | None = None
    for slug, rs in by.items():
        last = rs[-1]
        if last.collected_on != latest_date or len(rs) < 2:
            continue
        prev = rs[-2]
        since = max(since, prev.collected_on) if since else prev.collected_on
        a = cat.get(slug)
        s_now, s_prev = judge(last, person), judge(prev, person)  # None: a child's result with no printed range
        pct = (last.value_std - prev.value_std) / abs(prev.value_std) * 100 if prev.value_std else 0
        score = abs(pct) + (40 if None not in (s_now, s_prev) and s_now != s_prev else 0) + (25 if s_now not in ("ok", None) else 0)
        streak = 1
        for i in range(len(rs) - 1, 0, -1):
            if (rs[i].value_std - rs[i - 1].value_std) * pct > 0:
                streak += 1
            else:
                break
        items.append({
            "analyte": slug, "name": a.name if a else slug, "unit": a.unit if a else last.unit_std,
            "value": last.value_std, "previous": prev.value_std, "previous_date": iso(prev.collected_on),
            "change_pct": round(pct, 1), "status": s_now, "previous_status": s_prev, "rises_in_a_row": streak - 1,
            "points": [{"date": iso(r.collected_on), "value": r.value_std} for r in rs],
            "band": band_for(person, slug, rs), "sentence": _sentence(a.name if a else slug, last, prev, pct, s_now, s_prev, streak - 1, rs, person),
            "score": score,
        })
    items.sort(key=lambda x: -x["score"])
    return {"on": iso(latest_date), "since": iso(since), "items": items[:limit]}


def _sentence(name, last, prev, pct, s_now, s_prev, streak, rs, person) -> str:
    direction = "Up" if pct > 0 else "Down"
    base = f"{direction} {abs(round(pct))}% since {prev.collected_on.strftime('%B %Y')}" if abs(pct) >= 1 else "Steady"
    if s_now == "ok" and s_prev not in ("ok", None):
        earlier_out = [r for r in rs[:-1] if flag_of(r, person) not in ("ok", None)]
        when = f" for the first time since {rs[0].collected_on.year}" if len(earlier_out) == len(rs) - 1 else ""
        return f"{base}, and inside the range{when}."
    if s_now not in ("ok", None) and s_prev == "ok":
        return f"{base}, now outside the range."
    if streak >= 2 and abs(pct) >= 1:
        return f"{base}. {'Rise' if pct > 0 else 'Fall'} number {streak} in a row."
    return base + "."


def compare_periods(db: Session, person: Person, pivot: date, analytes: list[str] | None = None) -> list[dict]:
    cat = catalog()
    by: dict[str, list[LabResult]] = defaultdict(list)
    for r in trusted_results(db, person.id):
        if analytes is None or r.analyte in analytes:
            by[r.analyte].append(r)
    out = []
    for slug, rs in by.items():
        earlier = sorted((r for r in rs if r.collected_on < pivot), key=lambda r: r.collected_on)
        since = sorted((r for r in rs if r.collected_on >= pivot), key=lambda r: r.collected_on)
        before, after = [r.value_std for r in earlier], [r.value_std for r in since]
        if not before or not after:
            continue
        b, a_ = statistics.fmean(before), statistics.fmean(after)
        a = cat.get(slug)
        out.append({"analyte": slug, "name": a.name if a else slug, "unit": a.unit if a else None,
                    "before": round(b, 2), "after": round(a_, 2), "n_before": len(before), "n_after": len(after),
                    "change_pct": round((a_ - b) / abs(b) * 100, 1) if b else None,
                    "last_before": {"date": iso(earlier[-1].collected_on), "value": earlier[-1].value_std},
                    "results_since": [{"date": iso(r.collected_on), "value": r.value_std} for r in since]})
    out.sort(key=lambda x: -abs(x["change_pct"] or 0))
    return out
