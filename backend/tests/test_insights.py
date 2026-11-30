"""Reading the record: what changed, before/after, overview, series."""

from __future__ import annotations

from datetime import date

import pytest
from conftest import add_results, make_person

from tabberhealth.insights import compare_periods, overview, series, trusted_results, what_changed
from tabberhealth.models import Medication

DATES = [date(2021, 3, 10), date(2021, 11, 20), date(2022, 8, 14), date(2023, 4, 2), date(2024, 1, 18),
         date(2024, 7, 22), date(2025, 3, 30), date(2026, 4, 8), date(2026, 10, 28)]
LDL = [158, 162, 171, 166, 118, 104, 96, 101, 88]
STATIN = date(2023, 10, 15)


def test_ldl_inside_the_range_for_the_first_time(db):
    alex = make_person(db)
    # every earlier LDL was borderline or high
    pts = [(d, v) for d, v in zip(DATES, LDL, strict=True) if v != 96 and v != 101]
    add_results(db, alex, "ldl", pts)
    add_results(db, alex, "hdl", [(DATES[0], 42), (DATES[-1], 46)])
    wc = what_changed(db, alex)
    assert wc["on"] == "2026-10-28"
    ldl = next(i for i in wc["items"] if i["analyte"] == "ldl")
    assert ldl["status"] == "ok" and ldl["previous_status"] == "border"
    assert ldl["change_pct"] == pytest.approx(-15.4, abs=0.1)
    assert ldl["sentence"] == "Down 15% since July 2024, and inside the range for the first time since 2021."
    assert wc["items"][0]["analyte"] == "ldl"  # crossing into range ranks first
    assert len(ldl["points"]) == len(pts)


def test_what_changed_full_story(db):
    """With 96 in 2025, 88 is back inside the range, not inside for the first time."""
    alex = make_person(db)
    add_results(db, alex, "ldl", list(zip(DATES, LDL, strict=True)))
    add_results(db, alex, "hba1c", list(zip(DATES, [5.4, 5.4, 5.5, 5.5, 5.6, 5.6, 5.7, 5.8, 5.9], strict=True)))
    wc = what_changed(db, alex)
    by = {i["analyte"]: i for i in wc["items"]}
    assert by["ldl"]["sentence"] == "Down 13% since April 2026, and inside the range."
    assert by["hba1c"]["rises_in_a_row"] == 3  # 5.6 -> 5.7 -> 5.8 -> 5.9
    assert by["hba1c"]["sentence"] == "Up 2% since April 2026. Rise number 3 in a row."
    assert by["hba1c"]["status"] == "border"
    assert wc["since"] == "2026-04-08"


def test_what_changed_now_outside(db):
    alex = make_person(db)
    add_results(db, alex, "glucose_fasting", [(date(2025, 1, 1), 95), (date(2026, 1, 1), 104)])
    item = what_changed(db, alex)["items"][0]
    assert item["sentence"] == "Up 9% since January 2025, now outside the range."


def test_what_changed_ignores_pending_and_single_values(db):
    alex = make_person(db)
    add_results(db, alex, "ldl", [(date(2025, 1, 1), 120)])
    add_results(db, alex, "ldl", [(date(2026, 1, 1), 60)], status="pending")
    add_results(db, alex, "tsh", [(date(2026, 1, 1), 2.0)], status="rejected")
    assert len(trusted_results(db, alex.id)) == 1
    assert what_changed(db, alex)["items"] == []
    assert what_changed(db, make_person(db, "Empty", "Empty Person")) == {"since": None, "on": None, "items": []}


def test_compare_periods_statin(db):
    alex = make_person(db)
    add_results(db, alex, "ldl", list(zip(DATES, LDL, strict=True)))
    add_results(db, alex, "tsh", list(zip(DATES, [2.1, 1.8, 2.3, 2.0, 1.9, 2.2, 2.0, 2.1, 1.9], strict=True)))
    add_results(db, alex, "vitd", [(DATES[1], 16)])  # only before: left out
    rows = {r["analyte"]: r for r in compare_periods(db, alex, STATIN)}
    assert set(rows) == {"ldl", "tsh"}
    ldl = rows["ldl"]
    assert ldl["before"] == pytest.approx(164.25) and ldl["n_before"] == 4  # 158 162 171 166
    assert ldl["after"] == pytest.approx(101.4) and ldl["n_after"] == 5  # 118 104 96 101 88
    assert ldl["change_pct"] == -38.3
    assert compare_periods(db, alex, STATIN)[0]["analyte"] == "ldl"  # biggest move first
    assert [r["analyte"] for r in compare_periods(db, alex, STATIN, ["tsh"])] == ["tsh"]


def test_overview_and_series(db):
    alex = make_person(db)
    add_results(db, alex, "ldl", list(zip(DATES, LDL, strict=True)))
    add_results(db, alex, "vitd", [(DATES[6], 18), (DATES[7], 27), (DATES[8], 34)])
    db.add(Medication(person_id=alex.id, name="Atorvastatin", dose="10 mg", started_on=STATIN))
    db.flush()
    ov = overview(db, alex)
    assert [g["system"] for g in ov["groups"]] == ["heart", "vitamins"]
    ldl = ov["groups"][0]["markers"][0]
    assert ldl["latest"]["value"] == 88 and ldl["previous"]["value"] == 101
    assert ldl["status"] == "ok" and ldl["count"] == 9 and ldl["change_pct"] == pytest.approx(-12.9)
    assert ldl["band"] == {"low": None, "high": 100, "source": "typical"}
    assert len(ov["dates"]) == 9
    s = series(db, alex, "ldl")
    assert [p["value"] for p in s["points"]] == LDL
    assert s["medications"][0]["name"] == "Atorvastatin"
    assert "hdl" in s["related"]
    vd = series(db, alex, "vitd")
    assert vd["medications"] == []
    assert vd["points"][0]["flag"] == "low" and vd["points"][-1]["flag"] == "ok"
