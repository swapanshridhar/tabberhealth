"""Whose report is this? The name and birth date printed on a report are
compared with everyone in the family; anything short of a clear match is
held until a person says whose it is."""

from __future__ import annotations

import uuid
from datetime import date

import pytest
from sqlalchemy import select
from test_api import run_jobs, setup_alex

from tabberhealth.demo import reports as R
from tabberhealth.ingest.pipeline import find_header, identify, person_verdict, recheck_documents
from tabberhealth.models import Document, Person

ALEX_BORN = date(1981, 2, 14)
ON = date(2026, 3, 9)


def _alex():
    return Person(name="Alex", full_name="Alex Jordan Example", other_names=["Alex J Example"], birth_date=ALEX_BORN)


@pytest.mark.parametrize("name,born,expect", [
    ("EXAMPLE, ALEX J", ALEX_BORN, ("match", None, True)),
    ("Alex Example", None, ("match", None, False)),  # no birth date printed: the name decides
    ("Jamie Example", ALEX_BORN, ("mismatch", "name_differs", False)),
    ("Alex Example", date(1974, 3, 12), ("mismatch", "birth_differs", False)),  # right name, wrong birth date
    ("EXAMPLE", ALEX_BORN, ("match", None, False)),  # one word, but the birth date agrees
    ("EXAMPLE", None, ("unknown", "one_word", False)),
    ("EXAMPLE", date(1974, 3, 12), ("mismatch", "birth_differs", False)),
    (None, None, ("unknown", "no_name", False)),
    (None, ALEX_BORN, ("match", None, False)),
])
def test_verdicts(name, born, expect):
    assert person_verdict(_alex(), name, born) == expect


@pytest.fixture
def family(db):
    alex = _alex()
    jamie = Person(name="Jamie", full_name="Jamie Example", birth_date=date(1983, 6, 2))
    senior = Person(name="Grandpa", full_name="Alex Example", birth_date=date(1950, 1, 5))
    db.add_all([alex, jamie, senior])
    db.flush()
    return alex, jamie, senior


def _doc(db, person, name, born):
    d = Document(person_id=person.id, sha256="0" * 64, filename="r.pdf", mime="application/pdf", size=1, source="upload",
                 status="processing", printed_name=name, printed_birth_date=born)
    db.add(d)
    db.flush()
    return d


def test_suggests_who_it_looks_like(db, family):
    alex, jamie, senior = family
    d = _doc(db, alex, "EXAMPLE, JAMIE", None)
    identify(db, d, alex)
    assert d.person_check == "mismatch" and d.person_hint == {"reason": "name_differs", "suggest": [str(jamie.id)]}

    # right name for Alex, but the birth date is Grandpa's: it is his
    d = _doc(db, alex, "Alex Example", date(1950, 1, 5))
    identify(db, d, alex)
    assert d.person_check == "mismatch" and d.person_hint == {"reason": "birth_differs", "suggest": [str(senior.id)]}

    # name only, and two people are called Alex Example: ask
    d = _doc(db, alex, "ALEX EXAMPLE", None)
    identify(db, d, alex)
    assert d.person_check == "unknown" and d.person_hint == {"reason": "several", "suggest": [str(senior.id)]}

    # name and birth date both Alex's: a match, even though Grandpa shares the name
    d = _doc(db, alex, "ALEX EXAMPLE", ALEX_BORN)
    identify(db, d, alex)
    assert d.person_check == "match" and d.person_hint is None

    # uploaded to Grandpa, but name and birth date are Alex's
    d = _doc(db, senior, "ALEX J EXAMPLE", ALEX_BORN)
    identify(db, d, senior)
    assert d.person_check == "mismatch" and d.person_hint["suggest"] == [str(alex.id)]


def test_unclear_reports_are_held_even_with_auto_accept(client, db):
    pid = setup_alex(client)
    # someone else's report, uploaded with auto-accept on
    data, _ = R.us_report(R.Patient("Robin", "Demo", date(1990, 5, 30), "female"), ON, {"ldl": 120, "hdl": 50})
    r = client.post(f"/api/people/{pid}/documents", files=[("files", ("r.pdf", data, "application/pdf"))],
                    data={"auto_accept": "true"})
    did = r.json()["added"][0]["id"]
    run_jobs()
    out = client.get(f"/api/documents/{did}").json()
    assert out["document"]["status"] == "review" and out["document"]["person_check"] == "mismatch"
    assert {v["status"] for v in out["results"]} == {"pending"}  # nothing filed on its own
    # saying whose it is lets it through
    client.patch(f"/api/documents/{did}", json={"person_id": pid})
    assert client.post(f"/api/documents/{did}/confirm").json()["confirmed"] == 2


def test_clear_reports_still_auto_accept(client, db):
    pid = setup_alex(client)
    data, _ = R.us_report(R.Patient("Alex", "Example", ALEX_BORN, "male"), ON, {"ldl": 120, "hdl": 50})
    r = client.post(f"/api/people/{pid}/documents", files=[("files", ("r.pdf", data, "application/pdf"))],
                    data={"auto_accept": "true"})
    did = r.json()["added"][0]["id"]
    run_jobs()
    out = client.get(f"/api/documents/{did}").json()
    assert out["document"]["person_check"] == "match"
    assert {v["status"] for v in out["results"]} == {"auto"}


def test_dates_that_read_either_way():
    jamie = Person(name="Jamie", full_name="Jamie Example", birth_date=date(1983, 6, 2))
    # 06/02/1983 read day-first is 6 February: still Jamie, but only a weaker match
    assert person_verdict(jamie, "EXAMPLE, JAMIE", date(1983, 2, 6)) == ("match", None, False)
    assert person_verdict(jamie, "EXAMPLE, JAMIE", date(1983, 2, 7))[1] == "birth_differs"
    # a day over 12 can't be a month, so there is only one reading
    alex = _alex()
    assert person_verdict(alex, "Alex Example", date(1981, 2, 15))[1] == "birth_differs"


def test_setting_the_date_clears_the_other_reading(client, db):
    pid = setup_alex(client)
    data, _ = R.us_report(R.Patient("Alex", "Example", ALEX_BORN, "male"), ON, {"ldl": 120})
    did = client.post(f"/api/people/{pid}/documents", files=[("files", ("r.pdf", data, "application/pdf"))]).json()["added"][0]["id"]
    run_jobs()
    db.get(Document, uuid.UUID(did)).date_other = date(2020, 1, 2)
    db.commit()
    assert client.get(f"/api/documents/{did}").json()["document"]["date_other"] == "2020-01-02"
    out = client.patch(f"/api/documents/{did}", json={"collected_on": "2020-02-01"}).json()
    assert out["collected_on"] == "2020-02-01" and out["date_other"] is None


def test_an_age_that_does_not_fit_rules_someone_out():
    alex = _alex()  # 45 on this date
    assert person_verdict(alex, "Alex Example", None, 45, ON) == ("match", None, False)
    assert person_verdict(alex, "Alex Example", None, 46, ON) == ("match", None, False)  # labs count ages differently
    assert person_verdict(alex, "Alex Example", None, 76, ON) == ("mismatch", "age_differs", False)
    assert person_verdict(alex, "EXAMPLE", None, 76, ON) == ("mismatch", "age_differs", False)
    assert person_verdict(alex, "EXAMPLE", None, 45, ON) == ("unknown", "one_word", False)  # it can't confirm anyone
    assert person_verdict(alex, "Alex Example", ALEX_BORN, 76, ON)[0] == "match"  # a birth date says more than an age
    assert person_verdict(alex, "Alex Example", None, 76, None)[0] == "match"  # no date to compare on
    assert person_verdict(Person(name="A", full_name="Alex Example"), "Alex Example", None, 76, ON)[0] == "match"  # no birth date on file


@pytest.mark.parametrize("printed,age", [
    ("Age/Sex : 45 Y / M", 45), ("Age: 45", 45), ("AGE - 45 Yrs", 45), ("Age / Gender: 45/Male", 45),
    ("Age: 8 Months", None), ("Age: 3 days", None), ("Page: 12", None), ("Average: 45", None), ("Age: 45-60 years", None), ("Age: 0", None),
])
def test_reading_the_age(printed, age):
    assert find_header(printed).get("age") == age


def test_the_same_name_with_another_age_is_held(client, db):
    """A report that prints an age, for someone with the same name, used to go straight in."""
    data, _ = R.indian_report(R.ALEX, ON, {"ldl": 88})
    pid = setup_alex(client)
    db.get(Person, uuid.UUID(pid)).birth_date = date(1950, 1, 15)
    db.commit()
    assert client.post(f"/api/people/{pid}/documents", files=[("files", ("a.pdf", data, "application/pdf"))]).status_code == 200
    run_jobs()
    db.expire_all()
    doc = db.scalar(select(Document))
    assert doc.printed_age == 45 and doc.person_check == "mismatch" and doc.person_hint["reason"] == "age_differs"
    assert doc.status == "review"
    # and the same report, with the person's real birth date, goes through
    db.get(Person, uuid.UUID(pid)).birth_date = R.ALEX.birth_date
    db.commit()
    recheck_documents(db)
    assert doc.person_check == "match"
