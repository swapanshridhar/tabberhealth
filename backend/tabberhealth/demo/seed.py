"""The made-up demo family: Alex, Jamie and Pat Example.

Everything here is invented. Alex's five years of labs tell one story:
LDL high until atorvastatin 10 mg (2023-10-15), then falling into range;
HbA1c and fasting glucose creeping up; vitamin D low until D3 2000 IU
(2026-03-01); ferritin drifting down. Every confirmed value comes from a
generated PDF that is stored like an upload, so the review screen and
"open the source page" work. The latest report (2026-10-28) waits for
review, with a new marker name, a unit conversion and an unclear value.

``tabberhealth demo`` runs :func:`seed_demo`.
"""

from __future__ import annotations

import contextlib
import random
import re
from collections.abc import Iterator
from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import exercise
from ..ai.llm import LLMConfig
from ..ingest import pdf, pipeline, storage
from ..ingest.pipeline import Candidate, build_result, process_document
from ..ingest.rules import parse_range
from ..ingest.structured import on_day
from ..models import (
    Account,
    CheckIn,
    Document,
    DoseLog,
    Grant,
    JournalEntry,
    LabResult,
    Medication,
    Person,
    ProfileItem,
    Question,
    Reminder,
    Role,
    Target,
    Visit,
    Vital,
)
from .reports import (
    ALEX,
    JAMIE,
    MOM,
    Patient,
    indian_report,
    scanned_report,
    two_page_report,
    us_report,
)

LABS = {
    "us": "Westbridge Clinical Laboratories",
    "india": "Sunrise Diagnostics",
    "two_page": "Northgate Pathology",
    "scanned": "Sunrise Diagnostics",
}

# ---------------------------------------------------------------- Alex's story

ALEX_DATES = [date(2021, 3, 10), date(2021, 11, 20), date(2022, 8, 14), date(2023, 4, 2), date(2024, 1, 18),
              date(2024, 7, 22), date(2025, 3, 30), date(2026, 4, 8), date(2026, 10, 28)]
ALEX_LAYOUTS = ["us", "two_page", "scanned", "us", "india", "two_page", "india", "us", "india"]
ALEX_SERIES: dict[str, list[float | None]] = {
    "ldl": [158, 162, 171, 166, 118, 104, 96, 101, 88],
    "hdl": [42, 41, 44, 43, 45, 46, 47, 44, 46],
    "triglycerides": [172, 190, 181, 176, 158, 149, 139, 152, 141],
    "hba1c": [5.4, 5.4, 5.5, 5.5, 5.6, 5.6, 5.7, 5.8, 5.9],
    "glucose_fasting": [92, 93, 95, 94, 96, 97, 98, 99, 101],
    "tsh": [2.1, 1.8, 2.3, 2.0, 1.9, 2.2, 2.0, 2.1, 1.9],
    "alt": [44, 52, 47, 38, 36, 33, 31, 34, 30],
    "ast": [29, 33, 31, 27, 26, 25, 24, 26, 23],
    "creatinine": [0.92, 0.95, 0.97, 0.94, 0.98, 0.96, 1.0, 0.97, 0.99],
    "platelets": [245, 238, 252, 241, 236, 249, 243, 240, 247],
    "hemoglobin": [14.9, 15.1, 14.8, 15.0, 14.7, 14.9, 14.6, 14.8, 14.5],
    "wbc": [6.8, 7.1, 6.5, 6.9, 7.4, 6.6, 7.0, 6.7, 7.2],
    "ferritin": [88, 81, 76, 70, 64, 58, 52, 47, 42],
    "vitd": [None, 16, None, 14, None, None, 18, 27, 34],
    "b12": [None, None, 312, None, None, 298, None, None, 276],
    "sodium": [140, 139, None, 141, None, 140, None, 139, None],
    "potassium": [4.3, 4.1, None, 4.4, None, 4.2, None, 4.5, None],
}
STATIN_START = date(2023, 10, 15)
D3_START = date(2026, 3, 1)


def alex_values(i: int) -> dict[str, float]:
    vals = {k: float(v[i]) for k, v in ALEX_SERIES.items() if v[i] is not None}
    vals["chol_total"] = round(vals["ldl"] + vals["hdl"] + vals["triglycerides"] / 5)
    return vals


# ---------------------------------------------------------------- helpers


@contextlib.contextmanager
def rules_only() -> Iterator[None]:
    """Run the ingest pipeline with the built-in rules even if an AI is configured."""
    orig = pipeline.load_config
    pipeline.load_config = lambda db: LLMConfig()
    try:
        yield
    finally:
        pipeline.load_config = orig


def _render(layout: str, patient: Patient, on: date, values: dict[str, float], **kw) -> tuple[bytes, list[dict]]:
    if layout == "us":
        return us_report(patient, on, values, **kw)
    if layout == "india":
        return indian_report(patient, on, values, **kw)
    if layout == "two_page":
        return two_page_report(patient, on, values, **kw)
    return scanned_report(patient, on, values, base="india", seed=on.toordinal(), **kw)


def _printed_name(layout: str, p: Patient) -> str:
    if layout == "us":
        return f"{p.last.upper()}, {p.first.upper()}"
    if layout == "two_page":
        return f"{p.first} {p.last.upper()}"
    return f"{'Mr.' if p.sex == 'male' else 'Mrs.'} {p.first.upper()} {p.last.upper()}"


def _find_line(text: str, printed_name: str, printed_value: str) -> int | None:
    pat = re.compile(r"(?<![\d.,])" + re.escape(printed_value) + r"(?![\d])")
    for i, line in enumerate(text.splitlines()):
        if printed_name.lower() in line.lower() and pat.search(line):
            return i + 1
    return None


def _at(d: date, hh: int = 9, mm: int = 0) -> datetime:
    return datetime.combine(d, time(hh, mm)).astimezone()


def add_confirmed_report(db: Session, person: Person, account: Account | None, layout: str, on: date,
                         values: dict[str, float], patient: Patient, **kw) -> Document:
    """Store a generated report as a reviewed document with confirmed values."""
    data, expected = _render(layout, patient, on, values, **kw)
    sha = storage.store(data)
    pages, method = pdf.texts_with_ocr(data)
    doc = Document(
        person_id=person.id, sha256=sha, filename=f"{LABS[layout].split()[0].lower()}-{on.isoformat()}.pdf",
        mime="application/pdf", size=len(data), pages=len(pages), kind="lab", source="demo", status="done",
        collected_on=on, lab_name=LABS[layout], printed_name=_printed_name(layout, patient),
        printed_birth_date=patient.birth_date if layout in ("us", "two_page") else None, fasting=True,
        text="\n\f\n".join(pages), method="ocr" if layout == "scanned" else method, person_check="match",
        uploaded_by=account.id if account else None, created_at=_at(on + timedelta(days=2), 19, 30),
    )
    db.add(doc)
    db.flush()
    confirmed_at = _at(on + timedelta(days=2), 19, 45)
    for e in expected:
        v = float(e["printed_value"].replace(",", ""))
        lo, hi = parse_range(e["ref"])
        page_text = pages[e["page"] - 1] if e["page"] <= len(pages) else ""
        c = Candidate(e["printed_name"], v, None, e["unit"], lo, hi, e["ref"] or None, e["page"],
                      _find_line(page_text, e["printed_name"], e["printed_value"]), "rules")
        r = build_result(db, person, doc, c, learned={}, pages=pages, rule_hits={})
        if r is None:
            continue
        r.status = "confirmed"
        r.confirmed_by = account.id if account else None
        r.confirmed_at = confirmed_at
        db.add(r)
    db.flush()
    return doc


def add_pending_report(db: Session, person: Person, account: Account | None, data: bytes, filename: str) -> Document:
    """Store a report like an upload and read it now with the built-in rules (no job queued)."""
    sha = storage.store(data)
    doc = Document(person_id=person.id, sha256=sha, filename=filename, mime=storage.sniff_mime(data, filename),
                   size=len(data), source="upload", uploaded_by=account.id if account else None, status="queued")
    db.add(doc)
    db.commit()
    with rules_only():
        process_document(db, doc.id)
    db.refresh(doc)
    return doc


# ---------------------------------------------------------------- the family


def _account(db: Session, email: str | None) -> Account | None:
    if email:
        acc = db.scalar(select(Account).where(Account.email == email.lower().strip()))
        if not acc:
            raise ValueError(f"No account with the email {email}")
        return acc
    return db.scalar(select(Account).where(Account.is_admin.is_(True)).order_by(Account.created_at).limit(1))


def seed_demo(db: Session, account_email: str | None = None) -> str:
    """Add the made-up demo family once. Returns a short summary."""
    if db.scalar(select(Person.id).where(Person.is_demo.is_(True)).limit(1)):
        return "The demo family is already here; nothing added."
    acc = _account(db, account_email)
    rng = random.Random(20261103)
    today = date.today()

    alex = Person(name="Alex", full_name="Alex Example", birth_date=ALEX.birth_date, sex="male", color="#4F46E5",
                  blood_group="B+", is_demo=True)
    jamie = Person(name="Jamie", full_name="Jamie Example", birth_date=JAMIE.birth_date, sex="female", color="#BE185D",
                   blood_group="O+", is_demo=True)
    mom = Person(name="Mom", full_name="Pat Example", birth_date=MOM.birth_date, sex="female", color="#B45309",
                  blood_group="B+", is_demo=True)
    db.add_all([alex, jamie, mom])
    db.flush()
    has_self = False
    if acc:
        # An account that already has its own record looks after demo Alex instead
        # (one "self" record per account).
        has_self = db.scalar(select(Grant).where(Grant.account_id == acc.id, Grant.role == Role.self_)) is not None
        db.add_all([Grant(account_id=acc.id, person_id=alex.id, role=Role.caregiver if has_self else Role.self_,
                          share_sensitive=True),
                    Grant(account_id=acc.id, person_id=jamie.id, role=Role.viewer),
                    Grant(account_id=acc.id, person_id=mom.id, role=Role.caregiver, share_sensitive=True)])

    # Alex: eight confirmed reports, then the latest one waiting for review
    n_values = 0
    for i, (on, layout) in enumerate(zip(ALEX_DATES[:-1], ALEX_LAYOUTS[:-1], strict=True)):
        kw = {"overrides": {"ferritin": {"name": "Serum Ferritin"}}} if layout in ("india", "scanned") else {}
        doc = add_confirmed_report(db, alex, acc, layout, on, alex_values(i), ALEX, **kw)
        n_values += len(doc.results)
    db.commit()
    latest, _ = indian_report(ALEX, ALEX_DATES[-1], alex_values(len(ALEX_DATES) - 1),
                              overrides={"hba1c": {"printed_value": "59"}})  # the decimal point didn't print
    pending = add_pending_report(db, alex, acc, latest, "Sunrise_Report_28Oct2026.pdf")

    _alex_life(db, alex, rng, today)
    _jamie(db, jamie, acc)
    _mom(db, mom, acc, today)
    db.commit()

    n_pending = len(db.scalars(select(LabResult.id).where(LabResult.document_id == pending.id)).all())
    who = f"for {acc.email}" if acc else "with no account linked (create one, then grant access)"
    alex_role = "caregiver" if has_self else "self"
    return (f"Added the demo family {who}:\n"
            f"  Alex ({alex_role}): {n_values} confirmed values in {len(ALEX_DATES) - 1} reports, "
            f"and 1 report with {n_pending} values waiting for review\n"
            "  Jamie (viewer) and Pat, 'Mom' (caregiver)\n"
            "Everything is made up. Reload TabberHealth to see them.")


def _alex_life(db: Session, p: Person, rng: random.Random, today: date) -> None:
    pid = p.id
    statin = Medication(person_id=pid, name="Atorvastatin", kind="rx", dose="10 mg", times=["21:00"],
                        food="after", instructions="After dinner", started_on=STATIN_START, reason="High LDL cholesterol",
                        prescriber="Dr Morgan Demo", pack_size=30, pack_started_on=today - timedelta(days=24))
    d3 = Medication(person_id=pid, name="Vitamin D3", kind="supplement", dose="2000 IU", times=["08:00"],
                    food="with", instructions="With breakfast", started_on=D3_START, reason="Low vitamin D", prescriber="Dr Morgan Demo")
    omega = Medication(person_id=pid, name="Omega-3 fish oil", kind="supplement", dose="1000 mg", times=["08:00"],
                       started_on=date(2025, 1, 10), reason="Triglycerides", reminders=False)
    db.add_all([statin, d3, omega])
    db.flush()
    for back in range(1, 31):  # a month of doses, a few missed
        day = today - timedelta(days=back)
        for m, slot in ((statin, "21:00"), (d3, "08:00")):
            skipped = rng.random() < (0.07 if m is statin else 0.12)
            hh, mm = (int(x) for x in slot.split(":"))
            db.add(DoseLog(medication_id=m.id, day=day, slot=slot, status="skipped" if skipped else "taken",
                           at=_at(day, hh, mm) + timedelta(minutes=rng.randint(0, 50))))

    past = Visit(person_id=pid, at=_at(date(2026, 4, 8), 10, 0), provider="Dr Morgan Demo", specialty="Cardiology",
                 reason="Cholesterol follow-up",
                 notes=("LDL 101 on atorvastatin 10 mg, close to target. Vitamin D low at 27 after starting D3 in March; "
                        "continue 2000 IU. HbA1c 5.8, watch it. Repeat lipids, HbA1c and vitamin D in about six months."),
                 followups=[{"text": "Repeat lipid profile, HbA1c and vitamin D", "due_on": "2026-10-15", "analyte": "ldl"},
                            {"text": "Walk 30 minutes most days"}])
    upcoming = Visit(person_id=pid, at=_at(today + timedelta(days=3), 10, 30), provider="Dr Morgan Demo",
                     specialty="Cardiology", reason="Six-month review: cholesterol, sugar, vitamin D")
    db.add_all([past, upcoming])
    db.flush()
    for text, source in (
        ("Could the night-time leg cramps since September be related to atorvastatin?", "Journal"),
        ("HbA1c has gone from 5.4 to 5.9 over five years. Should we do anything now?", "Labs"),
        ("Ferritin has halved since 2021. Is that worth checking further?", "Labs"),
    ):
        db.add(Question(person_id=pid, visit_id=upcoming.id, text=text, source=source))

    for d, hh, text, sev in ((date(2026, 9, 12), 23, "Cramp in my left calf at night, woke me up.", 5),
                             (date(2026, 9, 27), 2, "Leg cramp again around 2 am, both calves this time.", 6),
                             (date(2026, 10, 9), 23, "Night cramp in the right calf, eased after stretching.", 4),
                             (date(2026, 10, 21), 1, "Woke with a calf cramp. Fourth one in six weeks.", 5)):
        db.add(JournalEntry(person_id=pid, at=_at(d, hh, 15), text=text, tags=["leg cramps"], severity=sev))
    db.add(JournalEntry(person_id=pid, at=_at(date(2026, 7, 4), 20, 0), text="Started walking after dinner, 30 minutes.",
                        tags=["exercise"]))

    db.add(Vital(person_id=pid, metric="height", value=175, unit="cm", at=_at(date(2021, 3, 10)), source="manual"))
    start = today - timedelta(days=182)
    for k in range(0, 182, 4):  # weight twice a week, drifting down a little
        d = start + timedelta(days=k)
        w = 81.6 - 2.4 * k / 182 + rng.uniform(-0.4, 0.4)
        scale = k >= 182 - WYZE_DAYS  # the last three months come from the Wyze scale (_alex_wearables)
        db.add(Vital(person_id=pid, metric="weight", value=round(w, 1), unit="kg", at=_at(d, 7, 10),
                     source="wyze" if scale else "manual", origin="Wyze scale" if scale else None))
    for k in range(0, 182, 2):  # home blood pressure every other morning
        d = start + timedelta(days=k)
        db.add(Vital(person_id=pid, metric="bp", value=round(rng.gauss(129 - 4 * k / 182, 4)),
                     value2=round(rng.gauss(83 - 2 * k / 182, 3)), unit="mmHg", at=_at(d, 7, 30), source="manual"))
        if k % 6 == 0:
            db.add(Vital(person_id=pid, metric="heart_rate", value=round(rng.gauss(68, 3)), unit="bpm",
                         at=_at(d, 7, 31), source="manual"))

    db.add_all([
        ProfileItem(person_id=pid, kind="allergy", name="Penicillin", detail="Rash"),
        ProfileItem(person_id=pid, kind="condition", name="High cholesterol", date_from=date(2021, 3, 10)),
        ProfileItem(person_id=pid, kind="family", name="Heart attack", detail="Father, at 58"),
        ProfileItem(person_id=pid, kind="family", name="Type 2 diabetes", detail="Father"),
        ProfileItem(person_id=pid, kind="vaccination", name="Influenza", date_from=date(2025, 10, 20)),
    ])
    db.add(Reminder(person_id=pid, text="Retest HbA1c", due_on=today + timedelta(days=55), analyte="hba1c"))
    db.add(Target(person_id=pid, analyte="ldl", high=100, note="Dr Demo: keep LDL under 100"))
    _alex_checkins(db, pid, today)
    _alex_wearables(db, pid, today)


WYZE_DAYS = 90
WHOOP_DAYS = 90
CRAMP_MORNINGS = {date(2026, 9, 13), date(2026, 9, 27), date(2026, 10, 10), date(2026, 10, 21)}  # woken by the cramps


def _alex_wearables(db: Session, pid, today: date) -> None:
    """Three months from a Whoop and a Wyze scale. Each night's sleep and the next morning's recovery
    come in as Whoop's daily figures; the mornings after the journal's calf cramps are short, broken
    nights with low recovery. The Whoop also brings the evening walks the journal started in July, and
    a Sunday ride. Each weigh-in in that time also brings the scale's body composition."""
    rng = random.Random(23)  # its own, so the rest of the demo stays the same
    for back in range(WHOOP_DAYS, 0, -1):
        day = today - timedelta(days=back)
        poor = day in CRAMP_MORNINGS
        asleep = rng.gauss(5.3, 0.2) if poor else rng.gauss(7.1, 0.35)
        deep, rem = asleep * rng.uniform(0.17, 0.22), asleep * rng.uniform(0.2, 0.25)
        figures = {
            "whoop_recovery": (rng.uniform(24, 34) if poor else min(96, max(42, rng.gauss(66, 10))), "%", 0),
            "hrv_rmssd": (rng.gauss(31, 2) if poor else rng.gauss(46, 5), "ms", 1),
            "sleep": (asleep, "h", 2), "sleep_deep": (deep, "h", 2), "sleep_rem": (rem, "h", 2),
            "sleep_light": (asleep - deep - rem, "h", 2),
            "sleep_awake": (rng.uniform(1.1, 1.5) if poor else rng.uniform(0.3, 0.7), "h", 2),
            "whoop_strain": (rng.uniform(6, 9) if poor else rng.gauss(10.5, 2), "", 1),
            "steps": (rng.gauss(4800, 600) if poor else rng.gauss(8600, 1500), "steps", 0),
        }
        for metric, (value, unit, digits) in figures.items():
            db.add(Vital(person_id=pid, metric=metric, value=round(value, digits), unit=unit, at=on_day(day),
                         source="whoop", origin="Whoop"))
        sunday = day.weekday() == 6
        if not poor and (sunday or rng.random() < 0.7):
            minutes = round(rng.uniform(45, 70)) if sunday else round(rng.uniform(25, 40))
            began = _at(day, 8 if sunday else 19, 30)
            exercise.add_imported(db, pid, source="whoop", external_id=f"demo-{day.isoformat()}", started_at=began,
                                  kind="cycle" if sunday else "walk", day=day, minutes=minutes,
                                  distance=round(minutes * (0.33 if sunday else 0.09), 1), distance_unit="km",
                                  activity="Cycling" if sunday else "Walking",
                                  strain=round(rng.uniform(9, 12.5) if sunday else rng.uniform(4, 7), 1),
                                  avg_hr=round(rng.gauss(132, 5) if sunday else rng.gauss(104, 4)),
                                  max_hr=round(rng.gauss(158, 5) if sunday else rng.gauss(121, 4)),
                                  energy=round(minutes * (9.5 if sunday else 4.6)),
                                  zone_minutes=[round(minutes * z) for z in ((0.1, 0.25, 0.4, 0.2, 0.05) if sunday
                                                                               else (0.45, 0.45, 0.1, 0, 0))])
    start = today - timedelta(days=182)
    for k in range(0, 182, 4):  # the same mornings as the weigh-ins in _alex_life
        if k < 182 - WYZE_DAYS:
            continue
        at, f = _at(start + timedelta(days=k), 7, 10), (k - (182 - WYZE_DAYS)) / WYZE_DAYS
        for metric, value, unit, digits in (("body_fat", 24.8 - 1.2 * f + rng.uniform(-0.3, 0.3), "%", 1),
                                            ("muscle_mass", 57.4 + 0.3 * f + rng.uniform(-0.2, 0.2), "kg", 1),
                                            ("body_water", 54.6 + 0.5 * f + rng.uniform(-0.3, 0.3), "%", 1),
                                            ("bone_mass", 3.1, "kg", 2), ("visceral_fat", 11 if f < 0.5 else 10, "", 0),
                                            ("bmr", 1655 + rng.uniform(-8, 8), "kcal", 0)):
            db.add(Vital(person_id=pid, metric=metric, value=round(value, digits), unit=unit, at=at,
                         source="wyze", origin="Wyze scale"))


def _alex_checkins(db: Session, pid, today: date) -> None:
    """Most evenings for eleven weeks: mostly fine, poor sleep the nights the
    calf cramps woke Alex (the same nights as the journal), a few headaches."""
    rng = random.Random(11)  # its own, so the rest of the demo stays the same
    cramps = {date(2026, 9, 12), date(2026, 9, 27), date(2026, 10, 9), date(2026, 10, 21)}
    for back in range(77, 0, -1):
        day = today - timedelta(days=back)
        if rng.random() < 0.18 and day not in cramps:
            continue  # skipped that evening
        cramp = day in cramps
        headache = not cramp and rng.random() < 0.08
        feeling = 3 if cramp or headache else rng.choice((3, 4, 4, 4, 5))
        db.add(CheckIn(person_id=pid, at=_at(day, 21, rng.randint(0, 50)), day=day, feeling=feeling,
                       energy=max(1, feeling - rng.choice((0, 0, 1))), sleep=2 if cramp else rng.choice((3, 4, 4, 5)),
                       pain=2 if cramp else 1 if headache else 0, mood=rng.choice((3, 4, 4, 5)),
                       symptoms=[{"name": "muscle cramps", "severity": 2}] if cramp
                       else [{"name": "headache", "severity": 1}] if headache else [],
                       note="Calf cramp woke me up again." if cramp else None))


def _jamie(db: Session, p: Person, acc: Account | None) -> None:
    reports = [
        ("india", date(2025, 6, 12), {"hemoglobin": 11.6, "platelets": 282, "wbc": 6.1, "ferritin": 18, "vitd": 22,
                                      "tsh": 1.6, "hba1c": 5.2, "glucose_fasting": 86, "ldl": 112, "hdl": 58,
                                      "triglycerides": 96, "chol_total": 189, "creatinine": 0.71, "alt": 18, "ast": 19}),
        ("us", date(2026, 7, 3), {"hemoglobin": 12.1, "platelets": 265, "wbc": 5.8, "ferritin": 24, "vitd": 29,
                                  "tsh": 1.8, "hba1c": 5.3, "glucose_fasting": 88, "ldl": 108, "hdl": 61,
                                  "triglycerides": 88, "chol_total": 187, "creatinine": 0.74, "alt": 20, "ast": 21}),
    ]
    for layout, on, vals in reports:
        add_confirmed_report(db, p, acc, layout, on, vals, JAMIE)
    db.add(Medication(person_id=p.id, name="Iron (ferrous bisglycinate)", kind="supplement", dose="25 mg",
                      times=["13:00"], started_on=date(2025, 7, 1), reason="Low ferritin", reminders=False))


def _mom(db: Session, p: Person, acc: Account | None, today: date) -> None:
    for on, tsh, hb, cr, glu in ((date(2025, 2, 11), 3.8, 12.2, 0.88, 104),
                                 (date(2025, 8, 19), 2.6, 12.4, 0.91, 101),
                                 (date(2026, 6, 24), 2.2, 12.3, 0.9, 103)):
        add_confirmed_report(db, p, acc, "india", on,
                             {"tsh": tsh, "hemoglobin": hb, "creatinine": cr, "glucose_fasting": glu}, MOM,
                             doctor="Dr. C. Placeholder")
    db.add_all([
        Medication(person_id=p.id, name="Thyroxine", kind="rx", dose="50 mcg", times=["06:30"],
                   food="empty", instructions="30 minutes before tea", started_on=date(2014, 5, 1),
                   reason="Hypothyroidism", prescriber="Dr. C. Placeholder"),
        Medication(person_id=p.id, name="Amlodipine", kind="rx", dose="5 mg", times=["08:00"],
                   started_on=date(2019, 9, 1), reason="Blood pressure", prescriber="Dr. C. Placeholder"),
        Medication(person_id=p.id, name="Calcium + vitamin D3", kind="supplement", dose="500 mg + 250 IU",
                   times=["13:00"], started_on=date(2022, 1, 15)),
        ProfileItem(person_id=p.id, kind="condition", name="Hypothyroidism", date_from=date(2014, 5, 1)),
        ProfileItem(person_id=p.id, kind="condition", name="High blood pressure", date_from=date(2019, 9, 1)),
        ProfileItem(person_id=p.id, kind="allergy", name="Sulfa drugs", detail="Hives"),
    ])
    for k in range(0, 60, 3):
        d = today - timedelta(days=60 - k)
        db.add(Vital(person_id=p.id, metric="bp", value=134 + (k % 7) - 3, value2=80 + (k % 5) - 2, unit="mmHg",
                     at=_at(d, 8, 30), source="manual"))
