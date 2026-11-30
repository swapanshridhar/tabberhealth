"""What changed since the last visit: what's in it, the window it covers, and private entries left out."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

from conftest import add_results
from test_api import setup_alex
from test_cycle import _someone_with_access

from tabberhealth.models import ImagingStudy, Medication, Person, ProfileItem, Role, Vital

TODAY = datetime.now().date()


def ago(n: int) -> date:
    return TODAY - timedelta(days=n)


def at(n: int, hour: int = 10) -> datetime:
    return datetime.combine(ago(n), datetime.min.time()).replace(hour=hour).astimezone().astimezone(UTC)


def _visit(client, pid: str, days_ago: int, provider: str = "Dr Morgan Demo") -> str:
    return client.post(f"/api/people/{pid}/visits", json={"at": at(days_ago).isoformat(), "provider": provider}).json()["id"]


def _changes(client, pid: str, vid: str) -> dict:
    r = client.get(f"/api/people/{pid}/visits/{vid}/changes")
    assert r.status_code == 200, r.text
    return r.json()


def _record(db, pid: str) -> None:
    """Between a visit 60 days ago and one 5 days ago, and some things either side of that."""
    p = db.get(Person, uuid.UUID(pid))
    add_results(db, p, "ldl", [(ago(200), 120), (ago(30), 162)])  # the first is before the window
    add_results(db, p, "hba1c", [(ago(20), 5.4)])
    add_results(db, p, "tsh", [(ago(2), 9.0)])  # after this visit
    old = Medication(person_id=p.id, name="Atorvastatin", dose="10 mg", started_on=ago(300), stopped_on=ago(40), stop_reason="Dose changed")
    db.add(old)
    db.flush()
    db.add_all([
        Medication(person_id=p.id, name="Atorvastatin", dose="20 mg", started_on=ago(40), replaces_id=old.id),
        Medication(person_id=p.id, name="Metformin", dose="500 mg", started_on=ago(25)),
        Medication(person_id=p.id, name="Ibuprofen", dose="200 mg", started_on=ago(400), stopped_on=ago(10), stop_reason="Stomach upset"),
        Medication(person_id=p.id, name="Vitamin D", dose="1000 IU", started_on=ago(500)),  # nothing changed
        Vital(person_id=p.id, metric="bp", value=124, value2=78, unit="mmHg", at=at(30)),
        Vital(person_id=p.id, metric="bp", value=142, value2=88, unit="mmHg", at=at(20)),
        Vital(person_id=p.id, metric="bp", value=126, value2=84, unit="mmHg", at=at(15)),
        Vital(person_id=p.id, metric="bp", value=150, value2=95, unit="mmHg", at=at(90)),  # before the window
        Vital(person_id=p.id, metric="weight", value=82.0, unit="kg", at=at(70)),
        Vital(person_id=p.id, metric="weight", value=79.5, unit="kg", at=at(12)),
        ProfileItem(person_id=p.id, kind="condition", name="Type 2 diabetes", date_from=ago(25)),
        ProfileItem(person_id=p.id, kind="condition", name="Sprained ankle", date_from=ago(90), date_to=ago(35)),
        ProfileItem(person_id=p.id, kind="condition", name="Depression", date_from=ago(28), sensitive=True),
        ProfileItem(person_id=p.id, kind="condition", name="Asthma", date_from=ago(3000)),  # long-standing
        ProfileItem(person_id=p.id, kind="allergy", name="Penicillin", detail="rash", date_from=ago(22)),
        ImagingStudy(person_id=p.id, modality="ultrasound", body_part="abdomen", studied_on=ago(18), status="confirmed"),
        ImagingStudy(person_id=p.id, modality="xray", body_part="chest", studied_on=ago(19), status="pending"),  # not checked yet
    ])
    db.commit()


def test_everything_that_changed_between_two_visits(client, db):
    pid = setup_alex(client)
    first = _visit(client, pid, 60, "Dr Casey Demo")
    vid = _visit(client, pid, 5)
    _visit(client, pid, -30)  # one still to come doesn't matter to this one
    _record(db, pid)
    c = _changes(client, pid, vid)
    assert (c["since"], c["until"], c["basis"], c["upcoming"]) == (ago(60).isoformat(), ago(5).isoformat(), "previous_visit", False)
    assert c["previous_visit"]["id"] == first and c["previous_visit"]["provider"] == "Dr Casey Demo"  # any doctor
    assert [(x["name"], x["value"], x["unit"], x["flag"], x["out_of_range"]) for x in c["labs"]] == [
        ("LDL cholesterol", 162, "mg/dL", "high", True), ("HbA1c", 5.4, "%", "ok", False)]
    m = c["medicines"]
    assert [(x["name"], x["dose"]) for x in m["started"]] == [("Metformin", "500 mg")]
    assert [(x["name"], x["from"], x["to"]) for x in m["changed"]] == [("Atorvastatin", "10 mg", "20 mg")]
    assert [(x["name"], x["reason"]) for x in m["stopped"]] == [("Ibuprofen", "Stomach upset")]
    bp = c["body"]["bp"]
    assert (bp["readings"], bp["high_count"], bp["limit"]) == (3, 2, "130/80")
    assert [(x["sys"], x["dia"]) for x in bp["high"]] == [(142, 88), (126, 84)]
    assert {k: c["body"]["weight"][k] for k in ("before", "now", "unit")} == {"before": 82.0, "now": 79.5, "unit": "kg"}
    assert [x["name"] for x in c["conditions"]["new"]] == ["Depression", "Type 2 diabetes"]  # Alex is the person: they see their own
    assert [x["name"] for x in c["conditions"]["resolved"]] == ["Sprained ankle"]
    assert [(x["name"], x["detail"]) for x in c["allergies"]["new"]] == [("Penicillin", "rash")]
    assert [(x["name"], x["body_part"]) for x in c["scans"]] == [("Ultrasound", "abdomen")]


def test_private_entries_are_left_out_for_those_not_shared_with(client, new_client, db):
    pid = setup_alex(client)
    _visit(client, pid, 60)
    vid = _visit(client, pid, 5)
    _record(db, pid)
    for role, share, seen in ((Role.caregiver, False, False), (Role.viewer, False, False), (Role.caregiver, True, True)):
        c = _someone_with_access(new_client, db, pid, role, share)
        names = [x["name"] for x in _changes(c, pid, vid)["conditions"]["new"]]
        assert ("Depression" in names) is seen and "Type 2 diabetes" in names
    emergency = _someone_with_access(new_client, db, pid, Role.emergency, False)
    assert emergency.get(f"/api/people/{pid}/visits/{vid}/changes").status_code == 404


def test_with_no_earlier_visit_it_is_the_last_12_months(client, db):
    pid = setup_alex(client)
    vid = _visit(client, pid, 5)
    _record(db, pid)
    c = _changes(client, pid, vid)
    assert c["basis"] == "twelve_months" and c["previous_visit"] is None
    assert c["since"] == (ago(5) - timedelta(days=365)).isoformat() and c["until"] == ago(5).isoformat()
    assert [x["name"] for x in c["labs"]] == ["LDL cholesterol", "HbA1c"]
    assert (c["labs"][0]["value"], c["labs"][0]["results"]) == (162, 2)  # the newest of the two LDLs in the year
    assert [x["name"] for x in c["conditions"]["new"]] == ["Depression", "Sprained ankle", "Type 2 diabetes"]


def test_for_a_visit_still_to_come_it_runs_to_today(client, db):
    pid = setup_alex(client)
    last = _visit(client, pid, 5)
    _visit(client, pid, -10)  # another one coming up first isn't "the last visit"
    vid = _visit(client, pid, -20)
    _record(db, pid)
    c = _changes(client, pid, vid)
    assert c["upcoming"] is True and c["previous_visit"]["id"] == last
    assert (c["since"], c["until"]) == (ago(5).isoformat(), TODAY.isoformat())
    assert [x["name"] for x in c["labs"]] == ["TSH"]
    assert c["medicines"] == {"started": [], "changed": [], "stopped": []}
    assert c["body"] == {} and c["scans"] == []


def test_a_medicine_added_without_a_start_date_counts_from_when_it_was_added(client, db):
    """Most medicines are added with no start date: one added since the last visit is new (found by hand)."""
    pid = setup_alex(client)
    _visit(client, pid, 5)
    vid = _visit(client, pid, -20)
    db.add(Medication(person_id=uuid.UUID(pid), name="Madeupamine", dose="5 mg"))
    db.commit()
    c = _changes(client, pid, vid)
    assert [(m["name"], m["on"]) for m in c["medicines"]["started"]] == [("Madeupamine", None)]


def test_nothing_changed_is_said_as_nothing(client, db):
    pid = setup_alex(client)
    _visit(client, pid, 60)
    vid = _visit(client, pid, 5)
    c = _changes(client, pid, vid)
    assert c["labs"] == [] and c["scans"] == [] and c["body"] == {}
    assert c["conditions"] == {"new": [], "resolved": []} and c["allergies"] == {"new": [], "resolved": []}
    assert client.get(f"/api/people/{pid}/visits/{uuid.uuid4()}/changes").status_code == 404
