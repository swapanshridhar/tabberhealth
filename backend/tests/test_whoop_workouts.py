"""Whoop's workouts go into Exercise: each once, by its start time, with Whoop's activity names mapped to Exercise's
kinds. Kept while Exercise is off, and the import's note says where they went."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from conftest import make_person
from importfiles import cycle_row, whoop_cycles, whoop_zip
from sqlalchemy import select
from test_api import setup_alex
from test_file_imports import _process

from tabberhealth import sections
from tabberhealth.ingest import whoop
from tabberhealth.models import Person, Workout

HEADER = "Cycle start time,Cycle end time,Cycle timezone,Workout start time,Workout end time,Duration (min),Activity name,Activity Strain,Distance (meters)\n"


def workouts(*rows: str) -> bytes:
    return (HEADER + "".join(r + "\n" for r in rows)).encode()


ROWS = [
    "2026-10-01 22:50:00,,UTC+05:30,2026-10-02 07:00:00,2026-10-02 07:40:00,40,Running,9.1,6200",
    "2026-10-02 22:50:00,,UTC+05:30,2026-10-03 18:00:00,2026-10-03 18:45:00,,Weightlifting,7.0,",
    "2026-10-03 22:50:00,,UTC+05:30,2026-10-04 06:30:00,2026-10-04 07:00:00,30,Paddleboarding,4.2,",
]


def _workouts(db, person) -> list[Workout]:
    return list(db.scalars(select(Workout).where(Workout.person_id == person.id).order_by(Workout.day)))


@pytest.mark.parametrize(("name", "kind"), [
    ("Running", "run"), ("Track & Field", "run"), ("Walking", "walk"), ("Hiking/Rucking", "walk"), ("Cycling", "cycle"),
    ("Spin", "cycle"), ("Swimming", "swim"), ("Natación", "swim"), ("Yoga", "yoga"), ("Hot Yoga", "yoga"),
    ("Weightlifting", "strength"), ("Functional Fitness", "strength"), ("Tennis", "sport"), ("Pickleball", "sport"),
    ("Fútbol", "sport"), ("Paddleboarding", "other"), ("", "other"), (None, "other"),
])
def test_activity_names_become_exercise_kinds(name, kind):
    assert whoop.activity_kind(name) == kind


def test_each_workout_is_read_with_its_day_length_and_distance():
    s = whoop.parse_csv(workouts(*ROWS))
    got = [(w.kind, w.day, w.minutes, w.distance, w.distance_unit, w.external_id) for w in s.workouts]
    assert got == [("run", date(2026, 10, 2), 40, 6.2, "km", "2026-10-02 07:00:00"),
                   ("strength", date(2026, 10, 3), 45, None, None, "2026-10-03 18:00:00"),  # no duration: from start to end
                   ("other", date(2026, 10, 4), 30, None, None, "2026-10-04 06:30:00")]
    assert s.workouts[0].started_at == datetime(2026, 10, 2, 7, 0, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    assert not s.notes


def test_a_workout_with_no_start_or_length_is_left_out_and_said():
    s = whoop.parse_csv(workouts(ROWS[0], "2026-10-01 22:50:00,,UTC+05:30,,,40,Running,9.1,",
                                 "2026-10-01 22:50:00,,UTC+05:30,2026-10-05 07:00:00,,,Running,9.1,"))
    assert len(s.workouts) == 1
    assert s.notes == ["Left out 2 workouts with no start time or length that could be read."]


def test_a_duration_in_a_unit_it_doesnt_know_isnt_guessed():
    s = whoop.parse_csv(workouts().replace(b"Duration (min)", b"Duration (fortnights)")
                        + b"x,,UTC+05:30,2026-10-02 07:00:00,2026-10-02 07:20:00,3,Running,9.1,\n")
    assert [w.minutes for w in s.workouts] == [20]


def test_imported_into_exercise_once_and_said_so(client, db):
    pid = setup_alex(client)
    assert client.put("/api/settings/sections", json={"exercise": True}).status_code == 200
    alex = db.get(Person, uuid.UUID(pid))
    doc = _process(db, alex, workouts(*ROWS), "workouts.csv")
    assert doc.status == "done" and doc.title == "Whoop export · 0 new readings, 3 workouts"
    assert "3 workouts added to Exercise." in doc.import_report["lines"]
    got = _workouts(db, alex)
    assert [(w.kind, w.minutes, w.source) for w in got] == [("run", 40, "whoop"), ("strength", 45, "whoop"), ("other", 30, "whoop")]
    shown = client.get(f"/api/people/{pid}/exercise?week=2026-10-02").json()
    assert shown["week"]["total_minutes"] == 115 and {w["source"] for w in shown["history"]} == {"whoop"}

    # The same file again, and one with a new workout as well: nothing twice.
    again = _process(db, alex, workouts(*ROWS, "2026-10-05 22:50:00,,UTC+05:30,2026-10-06 07:00:00,,25,Walking,3.0,"), "workouts-later.csv")
    assert "1 workout added to Exercise." in again.import_report["lines"]
    assert "Already in Exercise, so not added again: 3 workouts." in again.import_report["lines"]
    assert len(_workouts(db, alex)) == 4


def test_kept_while_exercise_is_off_and_shown_once_its_on(client, db):
    pid = setup_alex(client)
    alex = db.get(Person, uuid.UUID(pid))
    assert not sections.is_on(db, "exercise")
    doc = _process(db, alex, workouts(ROWS[0]), "workouts.csv")
    assert "1 workout kept; switch on Exercise in Settings to see them." in doc.import_report["lines"]
    assert client.get(f"/api/people/{pid}/exercise").status_code == 403
    client.put("/api/settings/sections", json={"exercise": True})
    assert [w["kind"] for w in client.get(f"/api/people/{pid}/exercise").json()["history"]] == ["run"]


def test_a_whole_export_brings_its_workouts_too(db):
    alex = make_person(db)
    doc = _process(db, alex, whoop_zip(whoop_cycles([cycle_row("2026-10-01 22:50:00", "UTC+05:30", "2026-10-02 06:40:00")])), "my_whoop_data.zip")
    assert any(ln.startswith("1 workout kept;") for ln in doc.import_report["lines"])
    assert [(w.kind, w.minutes, w.day) for w in _workouts(db, alex)] == [("run", 40, date(2026, 10, 2))]
    _process(db, alex, whoop_zip(whoop_cycles([cycle_row("2026-10-01 22:50:00", "UTC+05:30", "2026-10-03 06:40:00")])), "a-later-export.zip")
    assert len(_workouts(db, alex)) == 1


DETAILED = ("Cycle start time,Cycle end time,Cycle timezone,Workout start time,Workout end time,Duration (min),Activity name,"
            "Activity Strain,Energy burned (cal),Max HR (bpm),Average HR (bpm),HR Zone 1 %,HR Zone 2 %,HR Zone 3 %,HR Zone 4 %,"
            "HR Zone 5 %,GPS enabled\n")


def test_what_whoop_measured_comes_with_each_workout():
    s = whoop.parse_csv((DETAILED + "2026-10-01 22:50:00,,UTC+05:30,2026-10-02 07:00:00,2026-10-02 07:40:00,40,Functional Fitness,"
                         "9.14,410,171,142,10,25,45,15,5,false\n").encode())
    (w,) = s.workouts
    assert (w.kind, w.activity, w.strain, w.avg_hr, w.max_hr, w.energy, w.zone_minutes) == (
        "strength", "Functional Fitness", 9.14, 142, 171, 410, [4, 10, 18, 6, 2])
    # a measured value that can't be a person's isn't kept
    from tabberhealth import exercise

    assert exercise.measured({"avg_hr": 900, "strain": 40, "zone_minutes": [1, 2]}) == {
        "activity": None, "strain": None, "energy": None, "zone_minutes": None, "avg_hr": None, "max_hr": None}


def test_a_workout_from_the_export_and_from_the_live_connection_is_there_once(db):
    from tabberhealth import exercise
    from tabberhealth.connect import whoop as live

    alex = make_person(db, "Alex")
    s = whoop.parse_csv(workouts(ROWS[0]))
    w = s.workouts[0]
    assert exercise.add_imported(db, alex.id, source="whoop", external_id=w.external_id, kind=w.kind, day=w.day, minutes=w.minutes,
                                 started_at=w.started_at)
    # the same run as the live connection sees it: UTC to the millisecond, with Whoop's measurements
    (seen,) = live.workouts([{"start": "2026-10-02T01:30:00.400Z", "end": "2026-10-02T02:10:00.000Z", "timezone_offset": "+05:30",
                              "sport_name": "running", "score_state": "SCORED", "score": {"strain": 9.1, "average_heart_rate": 150}}])
    assert seen["external_id"] == "2026-10-02 07:00:00"
    assert exercise.add_imported(db, alex.id, source="whoop", refresh=True, **seen) is None
    (only,) = _workouts(db, alex)
    assert (only.minutes, only.avg_hr, only.strain) == (40, 150, 9.1)
    # one starting a minute off, the way the two can name it, is the same one too
    assert exercise.add_imported(db, alex.id, source="whoop", **{**seen, "external_id": "x",
                                                                 "started_at": seen["started_at"] + timedelta(seconds=70)}) is None
    assert len(_workouts(db, alex)) == 1
