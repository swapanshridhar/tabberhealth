"""How someone is feeling: check-ins, who sees mood, questions for the doctor,
support instead of analysis when someone is struggling, pattern notes, visit
prep, the evening reminder, and the AI tool that never leaves the house."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from conftest import PASSWORD
from test_api import setup_alex

from tabberhealth import notify, worker
from tabberhealth.ai.privacy import WITHHELD_TOOLS
from tabberhealth.models import CheckIn, Medication, Person, Question, Setting, Vital
from tabberhealth.wellbeing import patterns

TODAY = date.today()


def _ci(db, pid, day, feeling=4, **kw):
    db.add(CheckIn(person_id=pid, at=datetime.combine(day, datetime.min.time(), UTC), day=day, feeling=feeling, **kw))


def test_check_in_and_ask_the_doctor(client, db):
    pid = setup_alex(client)
    r = client.post(f"/api/people/{pid}/checkins", json={
        "feeling": 2, "energy": 2, "sleep": 3, "pain": 1, "mood": 3,
        "symptoms": [{"name": "Muscle cramps", "severity": 2}, {"name": " "}],
        "note": "Calves cramp at night", "ask_doctor": True})
    assert r.status_code == 200 and r.json()["support"] is False
    c = r.json()["checkin"]
    assert c["mood"] == 3 and c["symptoms"] == [{"name": "muscle cramps", "severity": 2}]
    assert [q.text for q in db.query(Question).all()] == ["Calves cramp at night"]
    assert len(client.get(f"/api/people/{pid}/checkins").json()["checkins"]) == 1


def test_mood_and_private_notes_are_sensitive(client, new_client, db):
    pid = setup_alex(client)
    client.post(f"/api/people/{pid}/checkins", json={"feeling": 3, "mood": 2, "note": "private thought", "note_private": True})
    client.post("/api/accounts", json={"email": "jamie@example.com", "name": "Jamie", "password": PASSWORD})
    jamie = new_client()
    jamie.post("/api/login", json={"email": "jamie@example.com", "password": PASSWORD})
    jid = jamie.get("/api/me").json()["id"]
    client.put(f"/api/people/{pid}/access", json={"account_id": jid, "role": "caregiver"})
    seen = jamie.get(f"/api/people/{pid}/checkins").json()
    assert seen["can_mood"] is False and seen["checkins"][0]["mood"] is None and seen["checkins"][0]["note"] is None
    # a caregiver without access to private entries can't record someone's mood either
    out = jamie.post(f"/api/people/{pid}/checkins", json={"feeling": 4, "mood": 5}).json()["checkin"]
    assert out["mood"] is None and db.query(CheckIn).filter(CheckIn.mood == 5).count() == 0


def test_support_instead_of_analysis(client, db):
    pid = setup_alex(client)
    r = client.post(f"/api/people/{pid}/checkins", json={"feeling": 2, "note": "I don't want to wake up tomorrow"})
    assert r.json()["support"] is True
    client.delete(f"/api/people/{pid}/checkins/{r.json()['checkin']['id']}")
    for d in (2, 1):
        _ci(db, pid, TODAY - timedelta(days=d), feeling=1, mood=1)
    db.commit()
    r = client.post(f"/api/people/{pid}/checkins", json={"feeling": 1, "mood": 1})
    w = client.get(f"/api/people/{pid}/wellbeing").json()
    assert r.json()["support"] is True and w["support"] is True and w["patterns"] == []


def test_a_symptom_after_a_medicine_starts(db):
    p = Person(name="Alex", full_name="Alex Example")
    db.add(p)
    db.flush()
    start = TODAY - timedelta(days=60)
    db.add(Medication(person_id=p.id, name="Atorvastatin", kind="rx", times=[], started_on=start))
    for d in range(1, 41, 4):  # ten check-ins in the 60 days before, no cramps
        _ci(db, p.id, start - timedelta(days=d))
    for i, d in enumerate(range(2, 60, 6)):  # ten after, four with cramps
        _ci(db, p.id, start + timedelta(days=d), symptoms=[{"name": "muscle cramps", "severity": 1}] if i % 3 == 0 else [])
    db.commit()
    [n] = [x for x in patterns(db, p, self_view=True) if x["kind"] == "symptom_after_medicine"]
    assert n["text"].startswith("You logged muscle cramps on 4 days since starting Atorvastatin") and "none" in n["text"]
    assert n["question"].startswith("Could the muscle cramps since") and "Atorvastatin" in n["question"]


def test_low_days_and_sleep_with_blood_pressure(db):
    p = Person(name="Pat", full_name="Pat Example")
    db.add(p)
    db.flush()
    for d in range(10):
        _ci(db, p.id, TODAY - timedelta(days=d), feeling=2 if d % 3 else 4, energy=2)
    for w in range(8):  # eight weeks: worse sleep, higher readings
        day = TODAY - timedelta(weeks=w + 3)
        sleep = 1 + (w % 5)
        _ci(db, p.id, day, sleep=sleep)
        db.add(Vital(person_id=p.id, metric="bp", value=150 - 8 * sleep, value2=85, unit="mmHg",
                     at=datetime.combine(day, datetime.min.time(), UTC), source="manual"))
    db.commit()
    kinds = {n["kind"]: n for n in patterns(db, p, self_view=False)}
    assert "Pat felt low or tired on 10 of the last 10 days" in kinds["low_days"]["text"]
    assert "Pat's blood pressure readings were higher" in kinds["sleep_and_bp"]["text"]


def test_nothing_is_concluded_from_too_little(db):
    p = Person(name="Sam", full_name="Sam Example")
    db.add(p)
    db.flush()
    for d in range(3):
        _ci(db, p.id, TODAY - timedelta(days=d), feeling=1, symptoms=[{"name": "headache", "severity": 2}])
    db.commit()
    assert patterns(db, p, self_view=True) == []


def test_wellbeing_page_and_visit_prep(client, db):
    pid = setup_alex(client)
    for d in range(5):
        _ci(db, pid, TODAY - timedelta(days=d), feeling=3 + d % 2, energy=3, sleep=4, symptoms=[{"name": "headache", "severity": 1}])
    db.commit()
    w = client.get(f"/api/people/{pid}/wellbeing?days=30").json()
    assert len(w["series"]) == 5 and w["series"][0]["symptoms"] == ["headache"] and "tiredness" in w["symptom_choices"]
    assert w["summary"]["checkins"] == 5 and w["summary"]["symptoms"] == [{"name": "headache", "days": 5}]
    v = client.post(f"/api/people/{pid}/visits", json={"at": (datetime.now(UTC) + timedelta(days=3)).isoformat(),
                                                       "provider": "Dr Morgan Demo"}).json()
    prep = client.get(f"/api/people/{pid}/visits/{v['id']}/prep").json()
    assert prep["wellbeing"]["checkins"] == 5 and "patterns" in prep["wellbeing"]


def test_evening_reminder_once_for_those_who_check_in(db, monkeypatch):
    sent = []
    monkeypatch.setattr(notify, "_post", lambda url, **kw: sent.append(kw) or httpx.Response(200))
    a = Person(name="Alex", full_name="Alex Example")
    m = Person(name="Mom", full_name="Pat Example")
    db.add_all([a, m])
    db.flush()
    _ci(db, a.id, TODAY - timedelta(days=2))
    _ci(db, m.id, TODAY - timedelta(days=1))
    _ci(db, m.id, TODAY)  # Mom already checked in today
    db.merge(Setting(key="general", value={"ntfy_url": "https://push.home.lan/k", "checkin_reminder": "20:00"}))
    db.commit()
    worker.checkin_reminder(db, datetime.combine(TODAY, datetime.min.time()).replace(hour=19, minute=59))
    assert not sent
    for minute in (0, 30):
        worker.checkin_reminder(db, datetime.combine(TODAY, datetime.min.time()).replace(hour=20, minute=minute))
    assert len(sent) == 1 and sent[0]["content"] == b"A 10-second check-in for Alex in TabberHealth."


def test_how_someone_feels_never_goes_to_an_outside_ai():
    assert "wellbeing" in WITHHELD_TOOLS


@pytest.mark.parametrize("bad", [{"feeling": 0}, {"feeling": 3, "pain": 5}, {"feeling": 3, "energy": 9}])
def test_scores_are_checked(client, bad):
    pid = setup_alex(client)
    assert client.post(f"/api/people/{pid}/checkins", json=bad).status_code == 422


def test_the_day_is_where_the_person_is(client):
    pid = setup_alex(client)
    yesterday = (TODAY - timedelta(days=1)).isoformat()
    assert client.post(f"/api/people/{pid}/checkins", json={"feeling": 3, "day": yesterday}).json()["checkin"]["day"] == yesterday
    far = (TODAY - timedelta(days=9)).isoformat()  # not a way to backdate: that falls back to the server's day
    assert client.post(f"/api/people/{pid}/checkins", json={"feeling": 3, "day": far}).json()["checkin"]["day"] == TODAY.isoformat()
