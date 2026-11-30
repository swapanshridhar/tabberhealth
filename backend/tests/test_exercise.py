"""Exercise: a section the household switches on. A log per person, the week's minutes and the history; imports
add rows once, by their own id. Ask and the MCP tools see it only while it's on, and never its notes."""

from __future__ import annotations

import asyncio
import uuid
from datetime import date, timedelta

import pytest
from conftest import make_person
from sqlalchemy import select, text
from test_api import setup_alex
from test_cycle import _someone_with_access

from tabberhealth import exercise, mcp_server, sections
from tabberhealth.ai.tools import Tools
from tabberhealth.models import Role, Workout
from tabberhealth.sealed import PREFIX


def on(client, value: bool = True) -> None:
    assert client.put("/api/settings/sections", json={"exercise": value}).status_code == 200


def day(n: int) -> str:
    return (date.today() + timedelta(days=n)).isoformat()


def log(client, pid: str, **body):
    return client.post(f"/api/people/{pid}/exercise", json={"kind": "walk", "day": day(0), "minutes": 30, **body})


def test_refused_until_switched_on_and_kept_when_switched_off(client, db):
    pid = setup_alex(client)
    assert client.get(f"/api/people/{pid}/exercise").status_code == 403
    assert log(client, pid).status_code == 403
    on(client)
    made = log(client, pid).json()
    on(client, False)
    for r in (client.get(f"/api/people/{pid}/exercise"), log(client, pid),
              client.put(f"/api/people/{pid}/exercise/{made['id']}", json={"kind": "run", "day": day(0), "minutes": 5}),
              client.delete(f"/api/people/{pid}/exercise/{made['id']}")):
        assert r.status_code == 403 and "Nothing in it was deleted" in r.json()["detail"]
    assert client.get("/api/me").json()["sections"] == []
    on(client)
    assert [w["id"] for w in client.get(f"/api/people/{pid}/exercise").json()["history"]] == [made["id"]]


def test_the_week_adds_up_and_the_history_is_newest_first(client):
    pid = setup_alex(client)
    on(client)
    today = date.today()
    logged = [(0, "walk", 30), (0, "yoga", 20), (-1, "run", 25), (-8, "cycle", 60), (-9, "swim", 45)]
    for n, kind, minutes in logged:
        assert log(client, pid, kind=kind, day=day(n), minutes=minutes).status_code == 200

    def expected(monday: date) -> int:
        return sum(m for n, _, m in logged if exercise.week_of(today + timedelta(days=n)) == monday)

    monday = exercise.week_of(today)
    got = client.get(f"/api/people/{pid}/exercise").json()
    wk = got["week"]
    assert wk["start"] == monday.isoformat() and wk["end"] == (monday + timedelta(days=6)).isoformat()
    assert [d["day"] for d in wk["days"]] == [(monday + timedelta(days=i)).isoformat() for i in range(7)]
    assert wk["total_minutes"] == expected(monday) == sum(d["minutes"] for d in wk["days"])
    assert next(d for d in wk["days"] if d["day"] == day(0))["minutes"] == 50
    assert [w["day"] for w in got["history"]] == [day(0), day(0), day(-1), day(-8), day(-9)]
    before = exercise.week_of(today - timedelta(days=8))
    last = client.get(f"/api/people/{pid}/exercise?week={(today - timedelta(days=8)).isoformat()}").json()["week"]
    assert last["start"] == before.isoformat() and last["total_minutes"] == expected(before) > 0
    assert got["first_day"] == day(-9) and got["kinds"]["strength"] == "Strength"


def test_what_a_workout_holds(client):
    pid = setup_alex(client)
    on(client)
    w = log(client, pid, kind="run", minutes=42, distance=5.2, distance_unit="km", effort="hard", notes="  Hilly route  ").json()
    assert {k: w[k] for k in ("kind", "kind_name", "minutes", "distance", "distance_unit", "effort", "notes", "source")} == \
        {"kind": "run", "kind_name": "Run", "minutes": 42, "distance": 5.2, "distance_unit": "km", "effort": "hard", "notes": "Hilly route", "source": "manual"}
    url = f"/api/people/{pid}/exercise/{w['id']}"
    w = client.put(url, json={"kind": "walk", "day": day(-1), "minutes": 60, "notes": ""}).json()
    assert (w["kind"], w["day"], w["minutes"], w["distance"], w["distance_unit"], w["effort"], w["notes"]) == ("walk", day(-1), 60, None, None, None, None)
    assert client.delete(url).json() == {"ok": True} and client.delete(url).json() == {"ok": True}
    assert client.get(f"/api/people/{pid}/exercise").json()["history"] == []
    assert client.put(url, json={"kind": "walk", "day": day(0), "minutes": 5}).status_code == 404


@pytest.mark.parametrize("body", [
    {"minutes": 0}, {"minutes": 1441}, {"minutes": "half an hour"}, {"kind": "dancing"}, {"effort": "extreme"},
    {"distance": 3}, {"distance": -1, "distance_unit": "km"}, {"distance": 3, "distance_unit": "furlongs"},
    {"day": day(5)}, {"day": "yesterday"}, {"notes": "x" * 2001},
])
def test_bad_workouts_are_refused(client, body):
    pid = setup_alex(client)
    on(client)
    assert log(client, pid, **body).status_code == 422
    assert client.get(f"/api/people/{pid}/exercise").json()["history"] == []


def test_its_notes_are_encrypted(client, db):
    pid = setup_alex(client)
    on(client)
    log(client, pid, notes="SECRET knee felt fine")
    raw = db.execute(text("SELECT notes FROM workout")).scalar()
    assert raw.startswith(PREFIX) and "SECRET" not in raw


def test_a_viewer_reads_and_cant_change_and_others_see_nothing(client, new_client, db):
    pid = setup_alex(client)
    on(client)
    made = log(client, pid).json()
    url = f"/api/people/{pid}/exercise"
    v = _someone_with_access(new_client, db, pid, Role.viewer, False)
    assert [w["id"] for w in v.get(url).json()["history"]] == [made["id"]]
    assert log(v, pid).status_code == 404
    assert v.put(f"{url}/{made['id']}", json={"kind": "run", "day": day(0), "minutes": 1}).status_code == 404
    assert v.delete(f"{url}/{made['id']}").status_code == 404
    e = _someone_with_access(new_client, db, pid, Role.emergency, False)
    assert e.get(url).status_code == 404
    c = _someone_with_access(new_client, db, pid, Role.caregiver, False)
    assert log(c, pid, minutes=10).status_code == 200
    db.expire_all()
    assert sorted(w.minutes for w in db.scalars(select(Workout))) == [10, 30]


def test_one_persons_workout_cant_be_reached_through_another(client):
    pid = setup_alex(client)
    on(client)
    made = log(client, pid).json()
    sam = client.post("/api/people", json={"name": "Sam"}).json()["id"]
    assert client.put(f"/api/people/{sam}/exercise/{made['id']}", json={"kind": "run", "day": day(0), "minutes": 1}).status_code == 404
    client.delete(f"/api/people/{sam}/exercise/{made['id']}")
    assert client.get(f"/api/people/{pid}/exercise").json()["history"][0]["minutes"] == 30
    assert client.get(f"/api/people/{sam}/exercise").json()["history"] == []


# ---------------------------------------------------------------- for importers


def test_an_import_adds_each_workout_once(db):
    p = make_person(db)
    rows = [dict(external_id="whoop-1", kind="run", day=date(2026, 10, 1), minutes=31.6, distance=5.0, distance_unit="km"),
            dict(external_id="whoop-2", kind="paddleboarding", day=date(2026, 10, 2), minutes=50, effort="extreme")]
    first = [exercise.add_imported(db, p.id, source="whoop", **r) for r in rows]
    again = [exercise.add_imported(db, p.id, source="whoop", **r) for r in rows]
    db.commit()
    assert all(first) and again == [None, None]
    got = {w.external_id: w for w in db.scalars(select(Workout))}
    assert len(got) == 2 and got["whoop-1"].minutes == 32 and got["whoop-2"].kind == "other" and got["whoop-2"].effort is None
    # Another source's workout with the same id is its own; one typed in is never a duplicate of anything.
    assert exercise.add_imported(db, p.id, source="fitbit", external_id="whoop-1", kind="walk", day=date(2026, 10, 1), minutes=10)
    db.add(Workout(person_id=p.id, kind="run", day=date(2026, 10, 1), minutes=31))
    db.commit()
    assert len(db.scalars(select(Workout)).all()) == 4
    with pytest.raises(ValueError):
        exercise.add_imported(db, p.id, source="whoop", external_id="", kind="run", day=date(2026, 10, 1), minutes=5)
    assert exercise.add_imported(db, p.id, source="whoop", external_id="whoop-3", kind="run", day=date(2026, 10, 1), minutes=0) is None


def test_imported_while_off_shows_once_switched_on(client, db):
    pid = setup_alex(client)
    exercise.add_imported(db, uuid.UUID(pid), source="whoop", external_id="w-9", kind="cycle", day=date.today(), minutes=40)
    db.commit()
    on(client)
    got = client.get(f"/api/people/{pid}/exercise").json()
    assert [(w["kind"], w["source"]) for w in got["history"]] == [("cycle", "whoop")] and got["week"]["total_minutes"] == 40


# ---------------------------------------------------------------- Ask and the MCP tools


def test_ask_and_mcp_see_it_only_while_on_and_never_its_notes(client, db):
    pid = setup_alex(client)
    on(client)
    log(client, pid, kind="swim", minutes=35, notes="PRIVATE note", distance=1, distance_unit="km")
    from tabberhealth.models import Person

    person = db.get(Person, uuid.UUID(pid))
    tools = Tools(db, person, sensitive=True)
    assert "exercise" in {t["function"]["name"] for t in tools.specs()}
    out = tools.run("exercise", {"days": 30})
    assert out["workouts"][0] == {"date": day(0), "kind": "Swim", "minutes": 35, "distance": "1 km", "effort": None}
    assert out["minutes_per_week"][0]["minutes"] == 35 and "PRIVATE" not in str(out)
    assert "exercise" in {t.name for t in asyncio.run(mcp_server.server.list_tools())}

    on(client, False)
    db.expire_all()
    tools = Tools(db, person, sensitive=True)
    assert "exercise" not in {t["function"]["name"] for t in tools.specs()}
    assert "error" in tools.run("exercise", {})
    assert "exercise" not in {t.name for t in asyncio.run(mcp_server.server.list_tools())}
    assert sections.state(db) == {"paperwork": False, "exercise": False}
