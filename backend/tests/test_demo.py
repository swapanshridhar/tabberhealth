"""The demo family and the extraction bench."""

from __future__ import annotations

import json
from datetime import date
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from tabberhealth import cli
from tabberhealth.auth import hash_password
from tabberhealth.demo import bench
from tabberhealth.demo.seed import STATIN_START, seed_demo
from tabberhealth.ingest import storage
from tabberhealth.insights import compare_periods, series, what_changed
from tabberhealth.models import (
    Account,
    Document,
    Grant,
    Job,
    LabResult,
    Medication,
    Person,
    Question,
    Reminder,
    Role,
    Visit,
    Vital,
    Workout,
)


@pytest.fixture
def admin(db):
    acc = Account(email="alex@example.com", display_name="Alex", password_hash=hash_password("x" * 12), is_admin=True)
    db.add(acc)
    db.commit()
    return acc


def test_seed_demo(db, admin):
    msg = seed_demo(db)
    assert "Alex" in msg and "made up" in msg
    people = {p.full_name: p for p in db.scalars(select(Person))}
    assert set(people) == {"Alex Example", "Jamie Example", "Pat Example"}
    assert all(p.is_demo for p in people.values())
    alex, jamie, mom = people["Alex Example"], people["Jamie Example"], people["Pat Example"]
    roles = {g.person_id: g.role for g in db.scalars(select(Grant).where(Grant.account_id == admin.id))}
    assert roles == {alex.id: Role.self_, jamie.id: Role.viewer, mom.id: Role.caregiver}

    # eight reviewed reports, every value confirmed and traceable to a stored page
    docs = list(db.scalars(select(Document).where(Document.person_id == alex.id).order_by(Document.collected_on)))
    assert len(docs) == 9
    done = [d for d in docs if d.status == "done"]
    assert len(done) == 8
    for d in done:
        assert storage.read(d.sha256).startswith(b"%PDF")
        rs = db.scalars(select(LabResult).where(LabResult.document_id == d.id)).all()
        assert rs and {r.status for r in rs} == {"confirmed"}
        if d.method == "text":
            assert all(r.line for r in rs), d.filename
    ldl = [p["value"] for p in series(db, alex, "ldl")["points"]]
    assert ldl == pytest.approx([158, 162, 171, 166, 118, 104, 96, 101], abs=0.1)
    vitd = [p["value"] for p in series(db, alex, "vitd")["points"]]
    assert vitd == pytest.approx([16, 14, 18, 27], abs=0.1)

    # the latest report waits for review
    pending = docs[-1]
    assert pending.collected_on == date(2026, 10, 28) and pending.status == "review"
    assert pending.method == "rules" and pending.person_check == "match"
    rs = {r.analyte: r for r in db.scalars(select(LabResult).where(LabResult.document_id == pending.id))}
    assert {r.status for r in rs.values()} == {"pending"}
    codes = {k: {i["code"] for i in r.issues} for k, r in rs.items()}
    assert "new_name" in codes["ferritin"] and rs["ferritin"].printed_name == "S. Ferritin"
    assert "converted" in codes["glucose_fasting"] and rs["glucose_fasting"].unit == "mmol/L"
    assert "implausible" in codes["hba1c"] and rs["hba1c"].value == 59  # the unclear digit
    assert db.scalars(select(Job)).all() == []  # read synchronously, nothing queued

    # before/after the statin, then confirm the pending report like the review screen would
    before = {r["analyte"]: r for r in compare_periods(db, alex, STATIN_START)}["ldl"]
    assert before["change_pct"] == pytest.approx(-36, abs=1.5)
    for r in rs.values():
        if r.analyte == "hba1c":
            r.value, r.value_std = 5.9, 5.9
        r.status = "confirmed"
    db.commit()
    after = {r["analyte"]: r for r in compare_periods(db, alex, STATIN_START)}["ldl"]
    assert after["change_pct"] == pytest.approx(-38, abs=1)
    assert after["after"] == pytest.approx(101.4, abs=0.5)
    wc = {i["analyte"]: i for i in what_changed(db, alex)["items"]}
    assert wc["ldl"]["status"] == "ok" and "inside the range" in wc["ldl"]["sentence"]

    # the rest of the story
    meds = {m.name: m for m in db.scalars(select(Medication).where(Medication.person_id == alex.id))}
    assert meds["Atorvastatin"].times == ["21:00"] and meds["Atorvastatin"].started_on == STATIN_START
    assert meds["Vitamin D3"].times == ["08:00"] and meds["Vitamin D3"].started_on == date(2026, 3, 1)
    assert meds["Omega-3 fish oil"].started_on == date(2025, 1, 10)
    visits = list(db.scalars(select(Visit).where(Visit.person_id == alex.id).order_by(Visit.at)))
    assert [v.provider for v in visits] == ["Dr Morgan Demo", "Dr Morgan Demo"]
    upcoming = visits[-1].at.astimezone()  # stored in UTC, set at 10:30 local time
    assert upcoming.date() > date.today() and (upcoming.hour, upcoming.minute) == (10, 30)
    assert visits[0].at.astimezone().date() == date(2026, 4, 8)
    assert len(db.scalars(select(Question).where(Question.person_id == alex.id, Question.done.is_(False))).all()) == 3
    assert db.scalar(select(Reminder).where(Reminder.person_id == alex.id)).analyte == "hba1c"
    heights = db.scalars(select(Vital).where(Vital.person_id == alex.id, Vital.metric == "height")).all()
    assert [v.value for v in heights] == [175]
    assert len(db.scalars(select(Vital).where(Vital.person_id == alex.id, Vital.metric == "weight")).all()) > 40

    # three months from a Whoop and a Wyze scale; the cramp nights show as short sleep and low recovery
    def readings(metric, source):
        return {v.at.date(): v for v in db.scalars(select(Vital).where(
            Vital.person_id == alex.id, Vital.metric == metric, Vital.source == source))}
    recovery, sleep = readings("whoop_recovery", "whoop"), readings("sleep", "whoop")
    assert len(recovery) == 90 and len(sleep) == 90
    assert {readings(m, "whoop") and m for m in ("hrv_rmssd", "sleep_deep", "sleep_rem", "sleep_light", "sleep_awake",
                                                 "whoop_strain", "steps")} == {"hrv_rmssd", "sleep_deep", "sleep_rem",
                                                                               "sleep_light", "sleep_awake", "whoop_strain", "steps"}
    cramp_mornings = [d for d in (date(2026, 9, 13), date(2026, 9, 27), date(2026, 10, 10), date(2026, 10, 21)) if d in recovery]
    others = [v.value for d, v in recovery.items() if d not in cramp_mornings]
    for d in cramp_mornings:
        assert recovery[d].value < min(others) and sleep[d].value < 6
    workouts = db.scalars(select(Workout).where(Workout.person_id == alex.id, Workout.source == "whoop")).all()
    assert len(workouts) > 50 and {w.kind for w in workouts} == {"walk", "cycle"}
    assert not {w.day for w in workouts} & set(cramp_mornings)  # none the day after a broken night
    assert all(w.day.weekday() == 6 for w in workouts if w.kind == "cycle")
    assert all(w.strain and w.avg_hr and w.energy and len(w.zone_minutes) == 5 for w in workouts)
    wyze = readings("weight", "wyze")
    assert len(wyze) >= 20 and all(v.origin == "Wyze scale" for v in wyze.values())
    fat, muscle = readings("body_fat", "wyze"), readings("muscle_mass", "wyze")
    assert set(fat) == set(wyze) == set(muscle)
    assert all(15 < v.value < 30 for v in fat.values())
    tsh = [p["value"] for p in series(db, mom, "tsh")["points"]]
    assert tsh == pytest.approx([3.8, 2.6, 2.2])
    assert len(db.scalars(select(Document).where(Document.person_id == jamie.id)).all()) == 2

    # idempotent
    assert "already" in seed_demo(db)
    assert len(db.scalars(select(Person)).all()) == 3


def test_seed_demo_unknown_account(db):
    with pytest.raises(ValueError):
        seed_demo(db, "nobody@example.com")


def test_seed_demo_without_accounts(db):
    msg = seed_demo(db)
    assert "no account" in msg
    assert db.scalars(select(Grant)).all() == []


def test_bench_rules_mode(db, tmp_path, capsys):
    res = bench.run(db, n=4, seed=3, mode="rules", verbose=False)
    assert res["mode"] == "rules" and res["reports"] == 4
    for layout in ("us", "india", "two_page"):
        r = res["layouts"][layout]
        assert r["recall"] == 1.0 and r["precision"] == 1.0, (layout, r)
        assert r["fields"]["value"] == 1.0 and r["fields"]["collected_on"] == 1.0
    assert res["layouts"]["scanned"]["reports"] == 1
    # the bench cleans up after itself
    assert db.scalars(select(Person)).all() == []
    assert db.scalars(select(Document)).all() == []
    text = bench.render(res)
    assert "two_page" in text and "overall" in text
    json.dumps(res)


def test_bench_ai_mode_needs_an_ai(db):
    with pytest.raises(RuntimeError):
        bench.run(db, n=1, mode="ai")


def test_a_command_run_as_root_becomes_the_apps_own_user(monkeypatch):
    calls = []
    who = SimpleNamespace(pw_name="tabberhealth", pw_uid=1000, pw_gid=1000, pw_dir="/data")
    monkeypatch.setattr(cli.os, "geteuid", lambda: 0)
    monkeypatch.setattr(cli.pwd, "getpwnam", lambda name: who)
    monkeypatch.setattr(cli.os, "initgroups", lambda name, gid: calls.append("groups"))
    monkeypatch.setattr(cli.os, "setgid", lambda gid: calls.append(("gid", gid)))
    monkeypatch.setattr(cli.os, "setuid", lambda uid: calls.append(("uid", uid)))
    monkeypatch.setattr(cli.os, "umask", lambda m: calls.append(("umask", m)))
    monkeypatch.setenv("HOME", "/root")
    cli._drop_root()
    assert calls == ["groups", ("gid", 1000), ("uid", 1000), ("umask", 0o077)]  # groups last would fail: no longer root
    assert cli.os.environ["HOME"] == "/data"


def test_a_command_not_run_as_root_changes_nothing(monkeypatch):
    monkeypatch.setattr(cli.os, "geteuid", lambda: 1000)
    monkeypatch.setattr(cli.os, "setuid", lambda uid: pytest.fail("shouldn't change user"))
    cli._drop_root()


def test_serve_keeps_idle_connections_longer_than_browsers_do(monkeypatch):
    """With uvicorn's own 5 s, a browser could reuse a connection just as the server closed it, and Safari reported
    "The network connection was lost" for a request that never arrived (seen in the iPhone browser tests)."""
    import uvicorn

    seen = {}
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: seen.update(kw))
    cli.main(["serve"])
    assert seen["timeout_keep_alive"] == cli.KEEP_ALIVE_S >= 60
