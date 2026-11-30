"""Medicine schedules: when a dose is due, and everything that follows from it."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

import pytest
from conftest import make_person
from pydantic import ValidationError
from test_api import setup_alex

from tabberhealth.ai.tools import Tools
from tabberhealth.api.health import MedIn
from tabberhealth.meds import doses_on, how_often, next_due, refill_days_left, schedule_today
from tabberhealth.models import DoseLog, Medication, Person

MON = date(2026, 11, 2)


def med(**kw) -> Medication:
    return Medication(name="X", times=kw.pop("times", ["08:00"]), started_on=kw.pop("started_on", date(2026, 1, 1)), **kw)


def days_due(m, start=MON, n=14) -> list[int]:
    return [i for i in range(n) if doses_on(m, start + timedelta(days=i))]


def test_every_day_is_the_default_and_no_times_is_as_needed():
    assert days_due(med()) == list(range(14)) and how_often(med()) == "Every day"
    assert doses_on(med(times=["08:00", "21:00"]), MON) == ["08:00", "21:00"]
    assert days_due(med(times=[])) == [] and how_often(med(times=[])) == "As needed"


def test_chosen_days_of_the_week():
    m = med(schedule={"kind": "weekly", "days": [0, 3]})
    assert days_due(m) == [0, 3, 7, 10] and how_often(m) == "Mondays and Thursdays"
    assert how_often(med(schedule={"kind": "weekly", "days": [6]})) == "Sundays"


def test_every_few_days_counts_from_the_start():
    m = med(schedule={"kind": "every", "every": 3}, started_on=MON + timedelta(days=1))
    assert days_due(m) == [1, 4, 7, 10, 13] and how_often(m) == "Every 3 days"


def test_monthly_falls_on_the_last_day_of_a_short_month():
    m = med(schedule={"kind": "monthly", "day": 31})
    assert doses_on(m, date(2026, 2, 28)) and not doses_on(m, date(2026, 2, 27)) and doses_on(m, date(2026, 3, 31))
    assert how_often(m) == "Every month on the 31st"
    assert how_often(med(schedule={"kind": "monthly", "day": 2})) == "Every month on the 2nd"
    assert how_often(med(schedule={"kind": "monthly", "day": 11})) == "Every month on the 11th"


def test_nothing_is_due_before_it_starts_or_after_it_stops():
    m = med(schedule={"kind": "weekly", "days": [0]}, started_on=MON + timedelta(days=7), stopped_on=MON + timedelta(days=14))
    assert days_due(m, n=21) == [7]
    assert next_due(m, MON) == MON + timedelta(days=7) and next_due(m, MON + timedelta(days=8)) is None
    assert next_due(med(), MON) is None  # only said for medicines not taken every day


def test_a_schedule_is_checked_and_needs_a_time():
    assert MedIn(name="X", times=["08:00"], schedule={"kind": "daily"}).schedule is None
    assert MedIn(name="X", times=["08:00"], schedule={"kind": "weekly", "days": [3, 0, 3]}).schedule == {"kind": "weekly", "days": [0, 3]}
    for bad in ({"kind": "weekly", "days": []}, {"kind": "weekly", "days": [7]}, {"kind": "every", "every": 1},
                {"kind": "monthly", "day": 32}, {"kind": "hourly"}):
        with pytest.raises(ValidationError):
            MedIn(name="X", times=["08:00"], schedule=bad)
    with pytest.raises(ValidationError):
        MedIn(name="X", schedule={"kind": "every", "every": 2})
    with pytest.raises(ValidationError):
        MedIn(name="X", times=["08:00"], food="sometimes")


def test_todays_list_has_only_what_is_due_and_says_about_food():
    weekly = med(schedule={"kind": "weekly", "days": [0]}, food="after", instructions="Not with milk")
    weekly.id, daily = "w", med()
    daily.id, needed = "d", med(times=[])
    needed.id = "n"
    assert [(s["medication_id"], s["food"], s["instructions"]) for s in schedule_today([weekly], [], MON)] == [("w", "After food", "Not with milk")]
    assert schedule_today([weekly], [], MON + timedelta(days=1)) == []
    slots = schedule_today([needed, daily], [], MON)
    assert [(s["medication_id"], s["slot"], s["as_needed"]) for s in slots] == [("d", "08:00", False), ("n", "any", True)]


def test_refills_follow_the_schedule():
    assert refill_days_left(med(pack_size=30, pack_started_on=MON), MON + timedelta(days=24)) == 6  # as before, for every day
    assert refill_days_left(med(times=["08:00", "21:00"], pack_size=30, pack_started_on=MON), MON + timedelta(days=10)) == 5
    weekly = med(schedule={"kind": "weekly", "days": [0]}, pack_size=4, pack_started_on=MON)
    assert refill_days_left(weekly, MON) == 22  # 4 Mondays, the last one 3 weeks away
    assert refill_days_left(weekly, MON + timedelta(days=7)) == 15
    assert refill_days_left(weekly, MON + timedelta(days=28)) == 0
    assert refill_days_left(med(times=[], pack_size=30, pack_started_on=MON), MON) is None


def _add(db, person, **kw):
    m = med(person_id=person.id, kind="rx", **kw)
    db.add(m)
    db.commit()
    return m


def _signed_in(client, db) -> Person:
    pid = setup_alex(client)
    return db.get(Person, uuid.UUID(pid))


def test_a_weekly_medicine_does_not_show_missed_doses_on_other_days(db, client):
    p = _signed_in(client, db)
    m = _add(db, p, schedule={"kind": "weekly", "days": [0]}, started_on=date.today() - timedelta(days=60))
    mondays = [date.today() - timedelta(days=i) for i in range(1, 15) if (date.today() - timedelta(days=i)).weekday() == 0]
    db.add_all([DoseLog(medication_id=m.id, day=d, slot="08:00", status="taken") for d in mondays])
    db.commit()
    row = client.get(f"/api/people/{p.id}/medications/adherence?days=14").json()["medications"][0]
    assert row == {"medication_id": str(m.id), "name": "X", "expected": 2, "taken": 2, "missed": 0}


def test_changing_a_dose_keeps_the_schedule_unless_told_otherwise(db, client):
    p = _signed_in(client, db)
    m = _add(db, p, schedule={"kind": "weekly", "days": [0]}, food="with", dose="1")
    kept = client.post(f"/api/people/{p.id}/medications/{m.id}/change", json={"dose": "2"}).json()
    assert kept["schedule"] == {"kind": "weekly", "days": [0]} and kept["food"] == "with" and kept["food_note"] == "With food"
    changed = client.post(f"/api/people/{p.id}/medications/{kept['id']}/change", json={"dose": "3", "schedule": None, "food": None}).json()
    assert changed["schedule"] is None and changed["food"] is None and changed["how_often"] == "Every day"


def test_saving_a_schedule_through_the_api(db, client):
    p = _signed_in(client, db)
    c = client
    body = {"name": "Vitamin D3", "kind": "supplement", "times": ["08:00"], "schedule": {"kind": "weekly", "days": [6]}, "food": "after"}
    made = c.post(f"/api/people/{p.id}/medications", json=body).json()
    assert made["how_often"] == "Sundays" and made["food_note"] == "After food"
    listed = c.get(f"/api/people/{p.id}/medications").json()["current"][0]
    assert listed["next_due"] and date.fromisoformat(listed["next_due"]).weekday() == 6
    assert c.post(f"/api/people/{p.id}/medications", json={**body, "times": []}).status_code == 422


def test_ask_can_say_when_a_medicine_is_taken(db):
    p = make_person(db)
    _add(db, p, schedule={"kind": "every", "every": 2}, food="empty", instructions="30 minutes before tea")
    out = Tools(db, p, True).run("medications", {})["medications"][0]
    assert out["how_often"] == "Every 2 days" and out["food"] == "On an empty stomach" and out["times"] == ["08:00"]
    assert out["instructions"] == "30 minutes before tea"


def test_reminders_follow_the_schedule_and_say_about_food(db, monkeypatch):
    from tabberhealth import notify, worker
    from tabberhealth.models import Setting

    sent = []
    monkeypatch.setattr(notify, "send", lambda db, title, text, name: sent.append(text) or True)
    p = make_person(db)
    db.merge(Setting(key="general", value={"ntfy_url": "https://push.home.lan/meds"}))
    _add(db, p, schedule={"kind": "weekly", "days": [0]}, food="after", dose="10 mg")
    for day, expected in ((MON + timedelta(days=1), 0), (MON, 1)):
        db.merge(Setting(key="reminders_sent", value={"upto": datetime.combine(day, datetime.min.time()).replace(hour=7, minute=59).isoformat()}))
        db.commit()
        sent.clear()
        worker.send_reminders(db, datetime.combine(day, datetime.min.time()).replace(hour=8))
        assert len(sent) == expected
    assert "X 10 mg, after food" in sent[0]
