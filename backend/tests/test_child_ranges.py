"""The catalog's typical ranges are for adults. A child's result is judged only
against a range the lab printed; with none it has no verdict, neither a wrong
"Low" nor a false "In range". Urgent limits still apply at any age."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
from conftest import add_results, make_person
from test_api import setup_alex

from tabberhealth import calc
from tabberhealth.ai.tools import Tools
from tabberhealth.analytes import catalog, classify
from tabberhealth.ingest.pipeline import Candidate, build_result
from tabberhealth.insights import NO_CHILD_RANGE, overview, series, what_changed
from tabberhealth.models import Account, Grant, LabResult, Role, Visit

TODAY = date.today()


def _years_ago(years: int) -> date:
    return TODAY.replace(year=TODAY.year - years, day=min(TODAY.day, 28))


def _child(db):
    return make_person(db, name="Sam", full_name="Sam Example", birth=_years_ago(9), sex="female")


def _markers(ov: dict) -> dict:
    return {m["analyte"]: m for g in ov["groups"] for m in g["markers"]}


@pytest.mark.parametrize(
    ("birth", "on", "expected"),
    [
        (date(2010, 3, 1), date(2028, 2, 29), True),  # the day before turning 18
        (date(2010, 3, 1), date(2028, 3, 1), False),  # the birthday itself
        (date(2010, 3, 1), date(2040, 1, 1), False),
        (date(2010, 3, 1), date(2015, 1, 1), True),
        (None, date(2015, 1, 1), False),  # no birth date: can't tell, and screens say the range is an adult one
    ],
)
def test_under_18(birth, on, expected):
    assert calc.under_18(birth, on) is expected


def test_a_child_has_no_verdict_without_a_printed_range():
    cr = catalog().get("creatinine")
    assert classify(cr, 0.5, None, None, "male") == "low"  # the adult answer
    assert classify(cr, 0.5, None, None, "male", child=True) is None
    assert classify(cr, None, None, None, "male", child=True) is None


def test_a_childs_printed_range_is_the_labs_verdict():
    cr = catalog().get("creatinine")
    assert classify(cr, 0.5, 0.3, 0.7, "male", child=True) == "ok"
    assert classify(cr, 0.8, 0.3, 0.7, "male", child=True) == "high"
    assert classify(cr, 0.2, 0.3, 0.7, "male", child=True) == "low"


def test_adult_borderline_bands_dont_soften_a_labs_high_for_a_child():
    ldl = catalog().get("ldl")
    assert classify(ldl, 130, None, 110) == "border"  # adult: 100-159 is borderline
    assert classify(ldl, 130, None, 110, child=True) == "high"  # the lab said over 110 is high


def test_urgent_limits_apply_at_any_age():
    k = catalog().get("potassium")
    assert classify(k, 6.5, None, None, child=True) == "critical"
    assert classify(k, 6.5, 3.5, 5.5, child=True) == "critical"
    assert classify(k, 2.0, None, None, child=True) == "critical"


def _read(db, person, value, *, on, lo=None, hi=None, slug="creatinine"):
    a = catalog().get(slug)
    c = Candidate(a.name, value, None, a.unit, lo, hi, None, None, None, "structured", analyte_hint=slug, on=on, lab="Test lab")
    return build_result(db, person, None, c, learned={}, pages=None, rule_hits={})


def test_reading_a_report(db):
    child = _child(db)
    on = TODAY - timedelta(days=9)
    assert _read(db, child, 0.5, on=on).flag is None
    assert _read(db, child, 0.5, on=on, lo=0.3, hi=0.7).flag == "ok"
    urgent = _read(db, child, 6.5, on=on, slug="potassium")
    assert urgent.flag == "critical" and "critical" in {i["code"] for i in urgent.issues}


def test_what_counts_is_the_age_at_the_test(db):
    p = make_person(db, birth=_years_ago(30))
    assert _read(db, p, 0.5, on=_years_ago(20)).flag is None  # 10 then
    assert _read(db, p, 0.5, on=TODAY - timedelta(days=9)).flag == "low"


def test_labs_page_for_a_child(db):
    child = _child(db)
    # add_results stores the adult flag, as an import before this change did
    add_results(db, child, "creatinine", [(TODAY - timedelta(days=100), 0.45), (TODAY - timedelta(days=9), 0.5)])
    assert db.query(LabResult).first().flag == "low"
    m = _markers(overview(db, child))["creatinine"]
    assert m["status"] is None  # not "low", and not "ok" either
    assert m["latest"]["flag"] is None and m["previous"]["flag"] is None
    assert [p["flag"] for p in m["points"]] == [None, None]
    assert m["band"] == {"low": None, "high": None, "source": "none"}
    s = series(db, child, "creatinine")
    assert s["band"]["source"] == "none" and [p["flag"] for p in s["points"]] == [None, None]


def test_a_childs_printed_range_still_shows(db):
    child = _child(db)
    db.add(LabResult(person_id=child.id, analyte="creatinine", printed_name="Creatinine", value=0.5, unit="mg/dL", value_std=0.5,
                     unit_std="mg/dL", ref_low=0.3, ref_high=0.7, flag="ok", collected_on=TODAY, status="confirmed", issues=[]))
    db.flush()
    m = _markers(overview(db, child))["creatinine"]
    assert m["status"] == "ok" and m["band"] == {"low": 0.3, "high": 0.7, "source": "lab"}


def test_someone_who_grew_up_is_judged_by_each_tests_date(db):
    p = make_person(db, birth=_years_ago(30))
    add_results(db, p, "creatinine", [(_years_ago(20), 0.5), (TODAY - timedelta(days=9), 0.5)])
    m = _markers(overview(db, p))["creatinine"]
    assert [x["flag"] for x in m["points"]] == [None, "low"]
    assert m["status"] == "low" and m["band"]["source"] == "typical"


def test_adults_and_unknown_ages_keep_the_typical_range(db):
    adult = make_person(db)
    add_results(db, adult, "creatinine", [(TODAY - timedelta(days=9), 0.5)])
    m = _markers(overview(db, adult))["creatinine"]
    assert m["status"] == "low" and m["band"]["source"] == "typical" and m["band"]["low"] == 0.74
    unknown = make_person(db, name="Pat", birth=None)
    add_results(db, unknown, "creatinine", [(TODAY - timedelta(days=9), 0.5)])
    assert _markers(overview(db, unknown))["creatinine"]["status"] == "low"


def test_what_changed_says_nothing_about_a_range_it_doesnt_have(db):
    child = _child(db)
    add_results(db, child, "creatinine", [(TODAY - timedelta(days=100), 0.45), (TODAY - timedelta(days=9), 0.5)])
    item = what_changed(db, child)["items"][0]
    assert item["status"] is None and item["previous_status"] is None
    assert "range" not in item["sentence"] and item["sentence"].startswith("Up 11%")
    assert item["score"] == pytest.approx(11.1, abs=0.1)  # only the size of the move counts


def test_ask_is_told_why_a_childs_result_has_no_status(db):
    child = _child(db)
    add_results(db, child, "creatinine", [(TODAY - timedelta(days=9), 0.5)])
    t = Tools(db, child, sensitive=True)
    s = t.run("lab_series", {"analyte": "creatinine"})
    assert s["typical_range"] == {"low": None, "high": None}
    assert s["results"][0]["status"] is None and s["no_range_note"] == NO_CHILD_RANGE
    on = t.run("labs_on", {"date": TODAY.isoformat()})
    assert on["results"][0]["status"] is None and on["no_range_note"] == NO_CHILD_RANGE
    ov = t.run("labs_overview", {})
    assert ov["markers"][0]["status"] is None and ov["no_range_note"] == NO_CHILD_RANGE


def test_ask_is_unchanged_for_adults(db):
    adult = make_person(db)
    add_results(db, adult, "creatinine", [(TODAY - timedelta(days=9), 0.5)])
    t = Tools(db, adult, sensitive=True)
    s = t.run("lab_series", {"analyte": "creatinine"})
    assert s["typical_range"]["low"] == 0.74 and s["results"][0]["status"] == "low" and "no_range_note" not in s
    assert "no_range_note" not in t.run("labs_overview", {})
    assert "no_range_note" not in t.run("labs_on", {"date": TODAY.isoformat()})


def _child_with_access(client, db):
    setup_alex(client)
    child = _child(db)
    db.add(Grant(account_id=db.query(Account).first().id, person_id=child.id, role=Role.caregiver))
    add_results(db, child, "creatinine", [(TODAY - timedelta(days=9), 0.5)])
    db.commit()
    return child


def test_visit_prep_for_a_child(client, db):
    child = _child_with_access(client, db)
    v = Visit(person_id=child.id, at=datetime.now(UTC), provider="Dr Demo")
    db.add(v)
    db.commit()
    results = client.get(f"/api/people/{child.id}/visits/{v.id}/prep").json()["results"]
    assert [(r["analyte"], r["flag"]) for r in results] == [("creatinine", None)]


def test_correcting_a_value_keeps_the_rule(client, db):
    child = _child_with_access(client, db)
    r = db.query(LabResult).filter_by(person_id=child.id).one()
    res = client.patch(f"/api/results/{r.id}", json={"value": 0.55})
    assert res.status_code == 200 and res.json()["flag"] is None
