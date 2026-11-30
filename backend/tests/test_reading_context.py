"""A reading added by hand says when it was taken and how, and only what fits that kind of reading. What came from a
device or a hospital is left as it arrived. Made-up people only."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from conftest import make_person
from test_api import setup_alex

from tabberhealth import calc
from tabberhealth.ai.tools import Tools
from tabberhealth.models import Vital

NOW = datetime.now(UTC)


def _post(client, pid, **body):
    return client.post(f"/api/people/{pid}/vitals", json={"unit": "kg", "metric": "weight", "value": 70, **body})


def test_the_time_given_is_the_time_kept(client):
    pid = setup_alex(client)
    taken = NOW - timedelta(days=3, hours=2)
    saved = _post(client, pid, at=taken.isoformat()).json()
    assert datetime.fromisoformat(saved["at"]) == taken
    assert saved["source"] == "manual"


def test_no_time_means_now(client):
    pid = setup_alex(client)
    saved = _post(client, pid).json()
    assert abs(datetime.fromisoformat(saved["at"]) - datetime.now(UTC)) < timedelta(minutes=1)


def test_a_reading_cannot_be_from_the_future(client):
    pid = setup_alex(client)
    assert _post(client, pid, at=(NOW + timedelta(hours=1)).isoformat()).status_code == 422
    assert _post(client, pid, at=(NOW + timedelta(minutes=2)).isoformat()).status_code == 200  # a phone's clock running ahead


@pytest.mark.parametrize(
    ("body", "kept"),
    [
        ({"metric": "weight", "context": {"morning": True, "clothing": "light"}}, {"morning": True, "clothing": "light"}),
        ({"metric": "body_fat", "unit": "%", "value": 20, "context": {"morning": True}}, {"morning": True}),
        ({"metric": "heart_rate", "unit": "bpm", "value": 60, "context": {"morning": True}}, {"morning": True}),
        ({"metric": "bp", "unit": "mmHg", "value": 120, "value2": 80, "context": {"pulse": 72, "position": "sitting", "arm": "left", "medicine": "before", "rested": True}},
         {"pulse": 72, "position": "sitting", "arm": "left", "medicine": "before", "rested": True}),
        ({"metric": "glucose_home", "unit": "mg/dL", "value": 140, "context": {"timing": "after_meal", "after_meal": "2h"}}, {"timing": "after_meal", "after_meal": "2h"}),
        ({"metric": "temperature", "unit": "°C", "value": 37.5, "context": {"site": "ear", "fever_medicine": True}}, {"site": "ear", "fever_medicine": True}),
        ({"metric": "spo2", "unit": "%", "value": 97, "context": {"activity": "after_activity", "on_oxygen": True}}, {"activity": "after_activity", "on_oxygen": True}),
    ],
)
def test_each_kind_of_reading_keeps_its_own_context(client, body, kept):
    pid = setup_alex(client)
    res = _post(client, pid, **body)
    assert res.status_code == 200, res.text
    assert res.json()["context"] == kept
    listed = client.get(f"/api/people/{pid}/vitals?metric={body['metric']}").json()["vitals"]
    assert listed[-1]["context"] == kept


@pytest.mark.parametrize(
    "body",
    [
        {"metric": "weight", "context": {"position": "sitting"}},  # another metric's field
        {"metric": "waist", "unit": "cm", "context": {"morning": True}},  # this one has none
        {"metric": "bp", "unit": "mmHg", "value": 120, "value2": 80, "context": {"arm": "both"}},
        {"metric": "bp", "unit": "mmHg", "value": 120, "value2": 80, "context": {"pulse": 900}},
        {"metric": "bp", "unit": "mmHg", "value": 120, "value2": 80, "context": {"pulse": True}},
        {"metric": "weight", "context": {"morning": "yes"}},
        {"metric": "glucose_home", "unit": "mg/dL", "value": 90, "context": {"timing": "fasting", "after_meal": "2h"}},
    ],
)
def test_what_does_not_fit_is_refused(client, body):
    pid = setup_alex(client)
    assert _post(client, pid, **body).status_code == 422


def test_nothing_filled_in_is_nothing_kept(client):
    pid = setup_alex(client)
    assert _post(client, pid).json()["context"] is None
    assert _post(client, pid, context={}).json()["context"] is None
    assert _post(client, pid, context={"morning": False, "clothing": ""}).json()["context"] is None  # unticked says nothing


def test_clean_context_rounds_a_pulse():
    assert calc.clean_context("bp", {"pulse": 71.6}) == {"pulse": 72}


def test_context_has_a_compare_field_that_exists():
    for metric, key in calc.VITAL_COMPARE.items():
        assert key in calc.VITAL_CONTEXT[metric]


def _vital(db, pid, metric, value, unit, days, context=None, value2=None, source="manual"):
    db.add(Vital(person_id=pid, metric=metric, value=value, value2=value2, unit=unit, at=NOW - timedelta(days=days), source=source, context=context))
    db.flush()


def test_ask_gets_kinds_kept_apart(db):
    p = make_person(db)
    _vital(db, p.id, "glucose_home", 95, "mg/dL", 3, {"timing": "fasting"})
    _vital(db, p.id, "glucose_home", 105, "mg/dL", 2, {"timing": "fasting"})
    _vital(db, p.id, "glucose_home", 170, "mg/dL", 1, {"timing": "after_meal", "after_meal": "1h"})
    _vital(db, p.id, "glucose_home", 130, "mg/dL", 0)
    s = Tools(db, p, sensitive=True).run("vitals_summary", {"metric": "glucose_home"})
    assert s["by_context"]["fasting"] == {"count": 2, "average": 100}
    assert s["by_context"]["after_meal"] == {"count": 1, "average": 170}
    assert s["by_context"]["not_noted"]["count"] == 1
    assert "about_context" in s


def test_ask_gets_morning_weights_and_blood_pressure_by_position(db):
    p = make_person(db)
    _vital(db, p.id, "weight", 70, "kg", 2, {"morning": True})
    _vital(db, p.id, "weight", 72, "kg", 1)
    s = Tools(db, p, sensitive=True).run("vitals_summary", {"metric": "weight"})
    assert s["by_context"]["morning"] == {"count": 1, "average": 70}
    _vital(db, p.id, "bp", 120, "mmHg", 2, {"position": "sitting"}, value2=80)
    _vital(db, p.id, "bp", 110, "mmHg", 1, {"position": "standing", "pulse": 80}, value2=70)
    s = Tools(db, p, sensitive=True).run("vitals_summary", {"metric": "bp"})
    assert s["by_context"]["sitting"] == {"count": 1, "average": 120, "average_diastolic": 80}
    assert s["latest_context"]["pulse"] == 80


def test_ask_summary_is_unchanged_when_nobody_said(db):
    p = make_person(db)
    _vital(db, p.id, "weight", 70, "kg", 1, source="apple")
    s = Tools(db, p, sensitive=True).run("vitals_summary", {"metric": "weight"})
    assert "by_context" not in s and "latest_context" not in s
