"""Body readings give the right answer: units are converted, adult calculators
stay away from children, half-entered blood pressures don't skew averages, and
Ask and the Labs page work from the same numbers."""

from __future__ import annotations

import io
from datetime import UTC, date, datetime, timedelta

import pytest
from conftest import add_results, make_person
from test_api import setup_alex

from tabberhealth import calc
from tabberhealth.ai.tools import Tools, openai_tools
from tabberhealth.ingest import structured
from tabberhealth.insights import ADULTS_ONLY, calculators
from tabberhealth.models import Person, Visit, Vital

NOW = datetime.now(UTC)


def _vital(db, person_id, metric, value, unit, at=NOW, value2=None):
    db.add(Vital(person_id=person_id, metric=metric, value=value, value2=value2, unit=unit, at=at))
    db.flush()


def _years_ago(years: int) -> date:
    today = date.today()
    return today.replace(year=today.year - years, day=min(today.day, 28))


@pytest.mark.parametrize(
    ("metric", "value", "unit", "target", "expected"),
    [
        ("weight", 180, "lb", "kg", 81.65),
        ("weight", 180, "[lb_av]", "kg", 81.65),
        ("weight", 180, " LBS ", "kg", 81.65),
        ("weight", 80000, "g", "kg", 80),
        ("weight", 81.65, "kg", "lb", 180.01),
        ("height", 70, "in", "cm", 177.8),
        ("height", 70, "[in_i]", "cm", 177.8),
        ("height", 1.75, "m", "cm", 175),
        ("waist", 35, "in", "cm", 88.9),
        ("weight", 80, "kg", "kg", 80),
        ("weight", 12, "stone", "kg", None),  # not a unit it knows: no answer, not a wrong one
        ("weight", 80, "kg", "stone", None),
        ("weight", 80, None, "kg", None),
        ("steps", 9000, "count", "steps", 9000),  # only weight and lengths have units to convert
    ],
)
def test_in_unit(metric, value, unit, target, expected):
    assert calc.in_unit(metric, value, unit, target) == expected


def test_bmi_uses_the_units_a_reading_was_entered_in(client):
    pid = setup_alex(client)
    for metric, value, unit in (("weight", 180, "lb"), ("height", 175, "cm"), ("waist", 35, "in")):
        assert client.post(f"/api/people/{pid}/vitals", json={"metric": metric, "value": value, "unit": unit}).status_code == 200
    res = client.get(f"/api/people/{pid}/calculators").json()
    calcs = {c["key"]: c for c in res["calculators"]}
    assert calcs["bmi"]["value"] == 26.7  # 81.65 kg at 1.75 m, not 180 / 1.75^2 = 58.8
    assert calcs["bmi"]["band"] == "Above the usual range"
    assert calcs["whtr"]["value"] == 0.51  # 88.9 / 175
    assert res["note"] is None


def test_bmi_from_a_record_file_height_in_inches(db):
    p = make_person(db)
    _vital(db, p.id, "weight", 80, "kg")
    _vital(db, p.id, "height", 70, "[in_i]")
    assert calculators(db, p)["calculators"][0]["value"] == 25.3  # 80 / 1.778^2


def test_a_unit_it_cannot_convert_gives_no_bmi(db):
    p = make_person(db)
    _vital(db, p.id, "weight", 12, "stone")
    _vital(db, p.id, "height", 175, "cm")
    assert calculators(db, p)["calculators"] == []


def _everything(db, p, on: date):
    for slug, v in (("creatinine", 0.6), ("ast", 25), ("alt", 25), ("platelets", 250), ("glucose_fasting", 90), ("insulin_fasting", 9)):
        add_results(db, p, slug, [(on, v)])
    at = datetime.combine(on, datetime.min.time(), UTC) + timedelta(hours=12)
    _vital(db, p.id, "weight", 30, "kg", at)
    _vital(db, p.id, "height", 135, "cm", at)
    _vital(db, p.id, "waist", 60, "cm", at)


def test_adult_calculators_are_not_worked_out_for_children(client, db):
    child = make_person(db, name="Sam", full_name="Sam Example", birth=_years_ago(10), sex="female")
    _everything(db, child, date.today() - timedelta(days=30))
    res = calculators(db, child)
    assert res == {"calculators": [], "note": ADULTS_ONLY}
    t = Tools(db, child, sensitive=True).run("calculators", {})  # Ask says why, rather than working it out itself
    assert t == {"calculators": [], "note": ADULTS_ONLY}


def test_what_counts_is_the_age_when_it_was_measured(db):
    p = make_person(db, birth=_years_ago(30))
    _everything(db, p, _years_ago(15))  # measured at 15; 30 now
    res = calculators(db, p)
    assert res["calculators"] == [] and res["note"] == ADULTS_ONLY
    _everything(db, p, date.today() - timedelta(days=30))
    res = calculators(db, p)
    assert {c["key"] for c in res["calculators"]} == {"egfr", "fib4", "homa_ir", "bmi", "whtr"}
    assert res["note"] is None


def test_turning_18_counts_from_the_birthday(db):
    p = make_person(db, birth=_years_ago(18) - timedelta(days=5))
    _everything(db, p, date.today())
    assert "bmi" in {c["key"] for c in calculators(db, p)["calculators"]}


def test_fib4_uses_the_age_at_the_test(db):
    p = make_person(db, birth=_years_ago(60))
    on = _years_ago(10)
    _everything(db, p, on)
    fib4 = next(c for c in calculators(db, p)["calculators"] if c["key"] == "fib4")
    assert fib4["value"] == calc.fib4(50, 25, 25, 250)


def test_without_a_birth_date_bmi_makes_no_claim_about_the_range(db):
    p = Person(name="Pat", sex="male")
    db.add(p)
    db.flush()
    _vital(db, p.id, "weight", 30, "kg")
    _vital(db, p.id, "height", 135, "cm")
    bmi = calculators(db, p)["calculators"][0]
    assert bmi["value"] == 16.5 and "Add a birth date" in bmi["band"] and "Below" not in bmi["band"]


def test_ask_and_labs_work_out_the_same_calculators(client, db):
    pid = setup_alex(client)
    p = db.get(Person, pid)
    _everything(db, p, date.today() - timedelta(days=3))
    db.commit()
    labs = client.get(f"/api/people/{pid}/calculators").json()["calculators"]
    ask = Tools(db, p, sensitive=True).run("calculators", {})["calculators"]
    assert [(c["key"], c["value"], c["band"], c["on"]) for c in labs] == [(c["key"], c["value"], c["band"], c["on"]) for c in ask]
    assert {c["key"] for c in ask} == {"egfr", "fib4", "homa_ir", "bmi", "whtr"}
    assert all("about" not in c for c in ask)  # kept short for a small model's context


def test_ask_can_look_up_every_metric_the_app_shows(db):
    spec = next(f["function"] for f in openai_tools() if f["function"]["name"] == "vitals_summary")
    assert set(spec["parameters"]["properties"]["metric"]["enum"]) == set(calc.VITAL_METRICS)
    p = make_person(db)
    _vital(db, p.id, "spo2", 97, "%")
    assert Tools(db, p, sensitive=True).run("vitals_summary", {"metric": "spo2"})["latest"]["value"] == 97


def test_ask_summary_puts_mixed_units_on_one_scale(db):
    p = make_person(db)
    _vital(db, p.id, "weight", 180, "lb", NOW - timedelta(days=20))  # 81.65 kg
    _vital(db, p.id, "weight", 12, "stone", NOW - timedelta(days=10))  # can't be converted
    _vital(db, p.id, "weight", 80, "kg", NOW - timedelta(days=1))
    s = Tools(db, p, sensitive=True).run("vitals_summary", {"metric": "weight"})
    assert s["unit"] == "kg" and s["count"] == 2 and s["left_out"] == 1
    assert s["first"]["value"] == 81.65 and s["latest"]["value"] == 80
    assert s["average"] == pytest.approx(80.8, abs=0.05) and s["max"] == 81.65


def test_visit_prep_compares_like_with_like(client, db):
    pid = setup_alex(client)
    v = Visit(person_id=pid, at=NOW, provider="Dr Demo")
    db.add(v)
    _vital(db, pid, "weight", 180, "lb", NOW - timedelta(days=500))
    _vital(db, pid, "weight", 79, "kg", NOW - timedelta(days=2))
    _vital(db, pid, "bp", 120, "mmHg", NOW - timedelta(days=3), value2=80)
    _vital(db, pid, "bp", 140, "mmHg", NOW - timedelta(days=2))  # only the top number came through
    db.commit()
    body = client.get(f"/api/people/{pid}/visits/{v.id}/prep").json()["body"]
    assert body["weight"] == {"before": 81.65, "now": 79, "unit": "kg"}
    assert body["bp"] == {"avg_sys": 120, "avg_dia": 80, "count": 1}  # not 130/40 from 2


def test_visit_prep_has_no_bp_section_without_a_whole_reading(client, db):
    pid = setup_alex(client)
    v = Visit(person_id=pid, at=NOW, provider="Dr Demo")
    db.add(v)
    _vital(db, pid, "bp", 140, "mmHg", NOW - timedelta(days=2))
    db.commit()
    assert "bp" not in client.get(f"/api/people/{pid}/visits/{v.id}/prep").json()["body"]


def _steps(*records: tuple[str, str, int]) -> list[tuple[int, date]]:
    rows = "".join(
        f'<Record type="HKQuantityTypeIdentifierStepCount" sourceName="{src}" unit="count" '
        f'startDate="{start} +0000" endDate="{start} +0000" value="{n}"/>'
        for src, start, n in records
    )
    s = structured.parse_apple_export_xml(io.BytesIO(f"<HealthData>{rows}</HealthData>".encode()))
    return sorted((v.value, v.at.date()) for v in s.vitals if v.metric == "steps")


def test_steps_from_a_phone_and_a_watch_are_not_added_together():
    assert _steps(
        ("iPhone", "2026-10-02 08:00:00", 3000),
        ("iPhone", "2026-10-02 18:00:00", 4500),
        ("Watch", "2026-10-02 08:00:00", 3200),
        ("Watch", "2026-10-02 18:00:00", 4700),
    ) == [(7900, date(2026, 10, 2))]


def test_steps_take_each_days_fullest_source():
    assert _steps(
        ("iPhone", "2026-10-02 08:00:00", 5000),
        ("Watch", "2026-10-02 08:00:00", 1000),
        ("iPhone", "2026-10-03 08:00:00", 200),
        ("Watch", "2026-10-03 08:00:00", 6000),
    ) == [(5000, date(2026, 10, 2)), (6000, date(2026, 10, 3))]
