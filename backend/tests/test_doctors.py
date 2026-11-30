"""Any test, not only scans; a person's own notes kept apart from a report's words; and a doctors history that is
printed, sent or typed, and never worked out. Made-up people only."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, date, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

from conftest import PASSWORD, make_person
from fake_sources import SMART_BASE, FakeSmart
from sqlalchemy import select, text
from test_api import setup_alex
from test_connections import (  # noqa: F401
    _admin_turns_on,
    _connect,
    allowed,  # noqa: F401
    run_jobs,
    world,
)

from tabberhealth.ai.privacy import Shield
from tabberhealth.ai.tools import Tools
from tabberhealth.connect import smart
from tabberhealth.ingest import imaging
from tabberhealth.ingest.structured import parse_fhir
from tabberhealth.models import (
    ConnectionItem,
    Document,
    ImagingStudy,
    Medication,
    ProfileItem,
    Visit,
)
from tabberhealth.sealed import PREFIX

NO = (403, 404)  # refused either way: who may not edit isn't told more than that
FOOT = """Example Gait Lab
Clinic Address: 12 Made-up Road, Exampleville
Patient: EXAMPLE, ALEX    Address: 99 Patient Lane
Date of study: 03 Mar 2026
Referred by: Dr. A. Rao
Order date: 01 Mar 2026
FOOT PRESSURE ANALYSIS

FINDINGS:
Raised pressure under the right heel.

Performed by: Jamie Technologist
"""


def _lab_doc(db, pid, **kw) -> Document:
    d = Document(person_id=uuid.UUID(pid), sha256=uuid.uuid4().hex, filename="report.pdf", mime="application/pdf", size=1, status="done", person_check="match", **kw)
    db.add(d)
    db.commit()
    return d


def _study(db, pid, **kw) -> ImagingStudy:
    s = ImagingStudy(person_id=uuid.UUID(pid), **{"modality": "mri", "status": "confirmed", "studied_on": date(2026, 1, 2), **kw})
    db.add(s)
    db.commit()
    return s


def _viewer(client, new_client, pid, role="viewer", share=False):
    r = client.post("/api/accounts", json={"email": "vera@example.com", "name": "Vera", "password": PASSWORD})
    assert r.status_code == 200, r.text
    assert client.put(f"/api/people/{pid}/access", json={"account_id": r.json()["id"], "role": role, "share_sensitive": share}).status_code == 200
    c = new_client()
    c.post("/api/login", json={"email": "vera@example.com", "password": PASSWORD})
    return c


def _doctors(client, pid) -> dict:
    r = client.get(f"/api/people/{pid}/doctors")
    assert r.status_code == 200, r.text
    return r.json()


def _named(rows, name):
    return next(g for g in rows if g["name"] == name)


# ---------------------------------------------------------------- any test


def test_a_foot_pressure_report_is_its_own_kind_with_its_printed_name():
    assert imaging.looks_like_report(FOOT, 0)
    read = imaging.read_report(None, FOOT)
    assert read["modality"] == "gait" and read["test_name"] == "FOOT PRESSURE ANALYSIS"
    assert read["ordered_by"] == "Dr. A. Rao" and read["performed_by"] == "Jamie Technologist" and read["ordered_on"] == date(2026, 3, 1)


def test_other_tests_are_found_by_their_title():
    for title, kind in (("12 LEAD ECG REPORT", "ecg"), ("POLYSOMNOGRAPHY REPORT", "sleep"), ("PURE TONE AUDIOGRAM", "hearing"), ("SPIROMETRY", "lung")):
        page = f"Example Clinic\n{title}\n\nINTERPRETATION:\nWithin the printed limits.\n"
        assert imaging.looks_like_report(page, 0), title
        assert imaging.read_report(None, page)["modality"] == kind


def test_a_scans_kind_says_it_better_than_its_title():
    read = imaging.read_report(None, "MRI LEFT KNEE\n\nFINDINGS:\nA finding.\n")
    assert read["modality"] == "mri" and read["test_name"] is None


def test_only_a_clinics_own_address_is_taken():
    assert imaging.details_in(FOOT)["clinic_address"] == "12 Made-up Road, Exampleville"
    assert imaging.details_in("Address: 99 Patient Lane\n")["clinic_address"] is None


def test_a_typed_test_name_is_what_it_is_called(client, db):
    pid = setup_alex(client)
    r = client.post(f"/api/people/{pid}/imaging", json={"modality": "gait", "test_name": "Walking study", "studied_on": "2026-02-01"})
    assert r.status_code == 200, r.text
    assert r.json()["study"]["modality_name"] == "Walking study"
    r = client.post(f"/api/people/{pid}/imaging", json={"modality": "other"})
    assert r.json()["study"]["modality_name"] == "Other test"


# ---------------------------------------------------------------- notes and details


def test_notes_are_sealed_kept_apart_and_change_nothing_else(client, db):
    pid = setup_alex(client)
    s = _study(db, pid, impression="As printed.", status="pending")
    r = client.put(f"/api/people/{pid}/imaging/{s.id}/notes", json={"my_understanding": "SECRET mine", "doctor_said": "SECRET doctor"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["my_understanding"] == "SECRET mine" and out["doctor_said"] == "SECRET doctor" and out["impression"] == "As printed." and out["status"] == "pending"
    d = _lab_doc(db, pid)
    r = client.put(f"/api/documents/{d.id}/notes", json={"my_understanding": "SECRET on a report"})
    assert r.status_code == 200 and client.get(f"/api/documents/{d.id}").json()["document"]["my_understanding"] == "SECRET on a report"
    for table in ("imaging_study", "document"):
        raw = db.execute(text(f"SELECT my_understanding FROM {table}")).scalar()
        assert raw.startswith(PREFIX) and "SECRET" not in raw, table
    assert "my_understanding" not in client.get(f"/api/people/{pid}/documents").json()["documents"][0]


def test_ask_cannot_read_the_notes(client, db):
    pid = setup_alex(client)
    _study(db, pid, impression="As printed.", my_understanding="PRIVATE mine", doctor_said="PRIVATE doctor")
    from tabberhealth.models import Person

    person = db.get(Person, uuid.UUID(pid))
    tools = Tools(db, person, sensitive=True)
    assert "As printed." in str(tools.run("imaging", {}))
    assert "PRIVATE" not in str(tools.run("imaging", {})) and "PRIVATE" not in str(tools.scans_on_file())


def test_details_wait_to_be_checked_until_someone_has(client, db):
    pid = setup_alex(client)
    s = _study(db, pid, status="pending", facility="Example Imaging", performed_by="Dr Reader")
    def view():
        return next(x for x in client.get(f"/api/people/{pid}/imaging").json()["studies"] if x["id"] == str(s.id))
    assert view()["details_to_check"] is True
    assert client.post(f"/api/people/{pid}/imaging/{s.id}/confirm").status_code == 200
    assert view()["details_to_check"] is False
    typed = client.post(f"/api/people/{pid}/imaging", json={"modality": "ecg", "facility": "Example Clinic", "clinic_address": "1 Made-up Road", "performed_by": "Dr Typed", "ordered_on": "2026-01-01"})
    assert typed.json()["study"]["details_to_check"] is False and typed.json()["study"]["clinic_address"] == "1 Made-up Road"


def test_a_reports_details_are_read_edited_and_checked(client, db):
    pid = setup_alex(client)
    d = _lab_doc(db, pid, lab_name="Example Labs", performed_by="Dr Signer")
    assert client.get(f"/api/documents/{d.id}").json()["document"]["details_to_check"] is True
    assert client.post(f"/api/documents/{d.id}/details-checked").json()["details_to_check"] is False
    d2 = _lab_doc(db, pid, lab_name="Other Labs")
    r = client.patch(f"/api/documents/{d2.id}", json={"clinic_address": "2 Made-up Road", "ordered_on": "2026-02-02"})
    assert r.status_code == 200 and r.json()["clinic_address"] == "2 Made-up Road" and r.json()["details_to_check"] is False


def test_a_viewer_can_read_notes_but_not_change_them(client, new_client, db):
    pid = setup_alex(client)
    s = _study(db, pid, my_understanding="Mine")
    d = _lab_doc(db, pid)
    vera = _viewer(client, new_client, pid)
    assert vera.get(f"/api/people/{pid}/imaging").json()["studies"][0]["my_understanding"] == "Mine"
    assert vera.put(f"/api/people/{pid}/imaging/{s.id}/notes", json={"my_understanding": "x"}).status_code in NO
    assert vera.put(f"/api/documents/{d.id}/notes", json={"my_understanding": "x"}).status_code in NO
    assert vera.post(f"/api/documents/{d.id}/details-checked").status_code in NO


def test_the_shield_also_hides_the_new_names(client, db):
    pid = setup_alex(client)
    from tabberhealth.models import Person

    _study(db, pid, facility="Example Imaging Centre", ordered_by="Dr Orderer Demo", performed_by="Dr Reader Demo")
    _lab_doc(db, pid, performed_by="Dr Signer Demo")
    db.add(Visit(person_id=uuid.UUID(pid), at=datetime.now(UTC), provider="Dr Seen", referred_by="Dr Referrer Demo"))
    db.add(ProfileItem(person_id=uuid.UUID(pid), kind="condition", name="Asthma", diagnosed_by="Dr Diagnoser Demo"))
    db.commit()
    shield = Shield(db, db.get(Person, uuid.UUID(pid)))
    out = shield.text("Seen by Dr Orderer Demo, Dr Reader Demo, Dr Signer Demo, Dr Referrer Demo and Dr Diagnoser Demo at Example Imaging Centre")
    assert not any(w in out for w in ("Orderer", "Reader", "Signer", "Referrer", "Diagnoser", "Example Imaging"))


# ---------------------------------------------------------------- doctors


def test_every_connection_comes_from_a_record_and_links_back(client, db):
    pid = setup_alex(client)
    p = uuid.UUID(pid)
    when = datetime.now(UTC) - timedelta(days=30)
    v = Visit(person_id=p, at=when, provider="Dr Morgan Demo", reason="Check-up", referred_by="Dr Family Demo", followups=[{"text": "Come back in June"}])
    m = Medication(person_id=p, name="Examplol", dose="10 mg", prescriber="Dr Morgan Demo", times=[], related_analytes=[])
    c = ProfileItem(person_id=p, kind="condition", name="High cholesterol", diagnosed_by="Dr Morgan Demo")
    db.add_all([v, m, c])
    db.commit()
    s = _study(db, pid, ordered_by="Dr Morgan Demo", performed_by="Dr Reader", facility="Example Imaging", clinic_address="1 Made-up Road", ordered_on=date(2026, 1, 1))
    d = _lab_doc(db, pid, title="Lipid panel", ordering_doctor="Dr Morgan Demo", lab_name="Example Labs", collected_on=date(2026, 2, 2))
    got = _doctors(client, pid)
    morgan = _named(got["doctors"], "Dr Morgan Demo")
    by = {e["role"]: e for e in morgan["entries"] if e["role"] != "ordered"}
    assert by["visit"]["record"] == {"type": "visit", "id": str(v.id)} and by["visit"]["follow_up"] == ["Come back in June"]
    assert by["prescribed"]["what"] == "Examplol 10 mg" and by["diagnosed"]["what"] == "High cholesterol"
    assert {e["record"]["type"]: e["record"]["id"] for e in morgan["entries"] if e["role"] == "ordered"} == {"scan": str(s.id), "report": str(d.id)}
    assert _named(got["doctors"], "Dr Family Demo")["entries"][0]["role"] == "referred"
    assert _named(got["doctors"], "Dr Reader")["entries"][0]["role"] == "performed"
    imaging_place = _named(got["clinics"], "Example Imaging")
    assert imaging_place["address"] == "1 Made-up Road"


def test_a_report_with_a_scan_is_counted_once(client, db):
    pid = setup_alex(client)
    d = _lab_doc(db, pid, ordering_doctor="Dr Once", kind="imaging")
    _study(db, pid, document_id=d.id, ordered_by="Dr Once")
    assert len(_named(_doctors(client, pid)["doctors"], "Dr Once")["entries"]) == 1


def test_only_capitals_spacing_and_punctuation_make_a_name_the_same(client, db):
    pid = setup_alex(client)
    _lab_doc(db, pid, ordering_doctor="Dr. A. Rao", title="One")
    _lab_doc(db, pid, ordering_doctor="DR A  RAO", title="Two")
    _lab_doc(db, pid, ordering_doctor="Anil Rao MD", title="Three")
    got = _doctors(client, pid)["doctors"]
    assert len(got) == 2
    assert doctors_key("रमा") != doctors_key("रामा")
    assert len(_named(got, "Anil Rao MD")["entries"]) == 1


def doctors_key(s):
    from tabberhealth.doctors import name_key

    return name_key(s)


def test_names_are_joined_by_hand_and_can_be_separated(client, new_client, db):
    pid = setup_alex(client)
    _lab_doc(db, pid, ordering_doctor="Dr. A. Rao", title="One")
    _lab_doc(db, pid, ordering_doctor="Anil Rao MD", title="Two")
    got = _doctors(client, pid)["doctors"]
    keep, other = _named(got, "Anil Rao MD"), _named(got, "Dr. A. Rao")
    vera = _viewer(client, new_client, pid)
    assert vera.post(f"/api/people/{pid}/doctors/merge", json={"kind": "doctor", "key": other["key"], "into": keep["key"]}).status_code in NO
    assert client.post(f"/api/people/{pid}/doctors/merge", json={"kind": "doctor", "key": other["key"], "into": keep["key"]}).status_code == 200
    joined = _doctors(client, pid)["doctors"]
    assert len(joined) == 1 and joined[0]["name"] == "Anil Rao MD" and len(joined[0]["entries"]) == 2
    assert [n["name"] for n in joined[0]["names"] if n["merged"]] == ["Dr. A. Rao"]
    assert client.post(f"/api/people/{pid}/doctors/unmerge", json={"kind": "doctor", "key": other["key"]}).status_code == 200
    assert len(_doctors(client, pid)["doctors"]) == 2


def test_joining_is_for_one_person_only(client, db):
    pid = setup_alex(client)
    other = make_person(db, "Sam", "Sam Example")
    db.commit()
    for p in (uuid.UUID(pid), other.id):
        db.add_all([Document(person_id=p, sha256=uuid.uuid4().hex, filename="a.pdf", mime="application/pdf", size=1, status="done", person_check="match", ordering_doctor=n) for n in ("Dr A", "Dr B")])
    db.commit()
    assert client.post(f"/api/people/{pid}/doctors/merge", json={"kind": "doctor", "key": "dr a", "into": "dr b"}).status_code == 200
    from tabberhealth.doctors import history
    from tabberhealth.models import Person

    assert len(history(db, db.get(Person, other.id), True, datetime.now(UTC))["doctors"]) == 2


def test_names_on_a_report_that_may_be_someone_elses_stay_out(client, db):
    pid = setup_alex(client)
    d = Document(person_id=uuid.UUID(pid), sha256="a" * 64, filename="a.pdf", mime="application/pdf", size=1, status="review", person_check="mismatch", ordering_doctor="Dr Elsewhere")
    db.add(d)
    db.commit()
    _study(db, pid, document_id=d.id, ordered_by="Dr Elsewhere Too")
    got = _doctors(client, pid)
    assert got["doctors"] == [] and got["not_connected"] == []


def test_a_sensitive_diagnosis_shows_only_to_those_who_may_see_it(client, new_client, db):
    pid = setup_alex(client)
    i = ProfileItem(person_id=uuid.UUID(pid), kind="condition", name="Private thing", diagnosed_by="Dr Private", sensitive=True)
    bare = ProfileItem(person_id=uuid.UUID(pid), kind="condition", name="Other private thing", sensitive=True)
    db.add_all([i, bare])
    db.commit()
    assert _named(_doctors(client, pid)["doctors"], "Dr Private")
    vera = _viewer(client, new_client, pid, role="caregiver")
    got = vera.get(f"/api/people/{pid}/doctors").json()
    assert "Private" not in str(got)
    assert vera.post(f"/api/people/{pid}/doctors/connect", json={"type": "diagnosis", "id": str(bare.id), "name": "Dr X"}).status_code == 404


def test_connecting_by_hand_fills_gaps_and_never_replaces_what_is_printed(client, new_client, db):
    pid = setup_alex(client)
    p = uuid.UUID(pid)
    c = ProfileItem(person_id=p, kind="condition", name="Asthma")
    db.add(c)
    db.commit()
    printed = _lab_doc(db, pid, ordering_doctor="Dr Printed")
    assert [x["type"] for x in _doctors(client, pid)["not_connected"]] == ["diagnosis"]
    assert client.post(f"/api/people/{pid}/doctors/connect", json={"type": "diagnosis", "id": str(c.id), "name": "Dr Chosen"}).status_code == 200
    assert _named(_doctors(client, pid)["doctors"], "Dr Chosen")["entries"][0]["what"] == "Asthma"
    assert client.post(f"/api/people/{pid}/doctors/connect", json={"type": "report", "id": str(printed.id), "name": "Dr Chosen"}).status_code == 409
    assert client.post(f"/api/people/{pid}/doctors/disconnect", json={"type": "diagnosis", "id": str(c.id)}).status_code == 200
    assert "Dr Chosen" not in str(_doctors(client, pid)["doctors"])
    vera = _viewer(client, new_client, pid)
    assert vera.post(f"/api/people/{pid}/doctors/connect", json={"type": "diagnosis", "id": str(c.id), "name": "Dr X"}).status_code in NO


def test_someone_with_no_access_sees_nothing(client, new_client, db):
    pid = setup_alex(client)
    client.post("/api/accounts", json={"email": "jamie@example.com", "name": "Jamie", "password": PASSWORD})
    jamie = new_client()
    jamie.post("/api/login", json={"email": "jamie@example.com", "password": PASSWORD})
    assert jamie.get(f"/api/people/{pid}/doctors").status_code in NO


# ---------------------------------------------------------------- hospitals


def _people_report(**kw) -> dict:
    return {"resourceType": "DiagnosticReport", "id": "dr-p", "status": "final", "code": {"text": "Lipid panel"}, "effectiveDateTime": "2026-05-05",
            "result": [{"reference": "Observation/lab-1"}], "performer": [{"reference": "Organization/o", "display": "Made-up Hospital Lab"}, {"reference": "Practitioner/p", "display": "Dr Performer"}],
            "resultsInterpreter": [{"reference": "Practitioner/i", "display": "Dr Interpreter"}], **kw}


def test_a_doctor_named_as_performer_is_not_taken_for_the_lab():
    r = smart.report_people(_people_report())
    assert r == {"did": ["Dr Performer", "Dr Interpreter"], "org": "Made-up Hospital Lab"}
    assert smart.report_people({"performer": [{"display": "Unnamed kind"}]}) == {"did": [], "org": "Unnamed kind"}
    bundle = {"resourceType": "Bundle", "entry": [{"resource": {"resourceType": "Observation", "status": "final", "code": {"text": "LDL", "coding": [{"system": "http://loinc.org", "code": "13457-7"}]},
                                                                "valueQuantity": {"value": 100, "unit": "mg/dL"}, "effectiveDateTime": "2026-05-05",
                                                                "performer": [{"reference": "Practitioner/p", "display": "Dr Performer"}]}}]}
    assert parse_fhir(json.dumps(bundle)).results[0].lab is None


def test_names_already_on_a_report_need_no_new_permission(client, db, world):  # noqa: F811
    pid = setup_alex(client)
    fake: FakeSmart = world.fakes["FakeSmart"]
    fake.records["DiagnosticReport"] = [_people_report()]
    fake.records["Condition"][0]["asserter"] = {"reference": "Practitioner/d", "display": "Dr Diagnoser"}
    _admin_turns_on(client)
    cid, _ = _connect(client, pid, fake)
    run_jobs()
    got = _doctors(client, pid)
    assert _named(got["doctors"], "Dr Performer")["entries"][0]["from"]
    assert _named(got["doctors"], "Dr Interpreter")["entries"][0]["role"] == "performed"
    assert _named(got["clinics"], "Made-up Hospital Lab")
    assert _named(got["doctors"], "Dr Diagnoser")["entries"][0]["what"] == "High cholesterol"
    assert not [r for r in fake.requests if any(k in r.url.path for k in smart.WIDER)]


def test_a_wider_fetch_is_off_unless_switched_on(client, db, world):  # noqa: F811
    pid = setup_alex(client)
    fake: FakeSmart = world.fakes["FakeSmart"]
    _admin_turns_on(client)
    r = client.post(f"/api/people/{pid}/connections", json={"service": "smart", "address": SMART_BASE})
    assert not any(w in parse_qs(urlsplit(r.json()["authorize_url"]).query)["scope"][0] for w in smart.WIDER)
    fake.scope = "launch/patient patient/Encounter.read"  # given anyway: still not asked for until switched on
    cid, _ = _connect(client, pid, fake)
    run_jobs()
    assert not [x for x in fake.requests if "Encounter" in x.url.path]


def _wider_world(fake: FakeSmart) -> None:
    fake.records["DiagnosticReport"] = [_people_report(basedOn=[{"reference": "ServiceRequest/o-1"}])]
    fake.by_id["ServiceRequest/o-1"] = {"resourceType": "ServiceRequest", "id": "o-1", "requester": {"reference": "Practitioner/x"}, "authoredOn": "2026-05-01"}
    fake.by_id["Practitioner/x"] = {"resourceType": "Practitioner", "id": "x", "name": [{"given": ["Orla"], "family": "Orderer"}]}
    fake.records["Encounter"] = [{"resourceType": "Encounter", "id": "e-1", "status": "finished", "type": [{"text": "Office visit"}], "period": {"start": "2026-04-04T10:00:00Z"},
                                  "participant": [{"individual": {"reference": "Practitioner/v", "display": "Dr Visit"}}], "serviceProvider": {"display": "Made-up Clinic"}},
                                 {"resourceType": "Encounter", "id": "e-2", "status": "planned", "participant": [{"individual": {"display": "Dr Not Yet"}}]}]
    fake.records["CareTeam"] = [{"resourceType": "CareTeam", "id": "t-1", "status": "active", "name": "Heart team", "participant": [{"member": {"reference": "Practitioner/c", "display": "Dr Team"}}]}]


def test_when_switched_on_only_what_the_hospital_granted_is_read(client, db, world):  # noqa: F811
    pid = setup_alex(client)
    fake: FakeSmart = world.fakes["FakeSmart"]
    _wider_world(fake)
    client.put("/api/settings/connections", json={"smart": {"on": True, "client_id": "c", "wider": True}})
    fake.scope = "launch/patient patient/Encounter.read patient/ServiceRequest.read patient/Practitioner.read"  # no CareTeam
    r = client.post(f"/api/people/{pid}/connections", json={"service": "smart", "address": SMART_BASE})
    assert all(f"patient/{w}.read" in r.json()["authorize_url"].replace("%2F", "/") for w in smart.WIDER)
    cid, _ = _connect(client, pid, fake)
    run_jobs()
    got = _doctors(client, pid)
    ordered = _named(got["doctors"], "Orla Orderer")["entries"][0]
    assert ordered["role"] == "ordered" and ordered["ordered_on"] == "2026-05-01"
    assert _named(got["doctors"], "Dr Visit")["entries"][0]["role"] == "visit"
    assert "Dr Not Yet" not in str(got) and "Dr Team" not in str(got)
    assert not [x for x in fake.requests if "CareTeam" in x.url.path]
    assert db.scalar(select(ConnectionItem).where(ConnectionItem.ref == "Encounter/e-1")) is not None


def test_a_refused_kind_of_record_does_not_stop_the_check(client, db, world):  # noqa: F811
    pid = setup_alex(client)
    fake: FakeSmart = world.fakes["FakeSmart"]
    _wider_world(fake)
    fake.refused = {"Encounter", "ServiceRequest"}
    client.put("/api/settings/connections", json={"smart": {"on": True, "client_id": "c", "wider": True}})
    fake.scope = "launch/patient patient/Encounter.read patient/ServiceRequest.read patient/CareTeam.read"
    cid, _ = _connect(client, pid, fake)
    run_jobs()
    r = client.get("/api/connections").json()
    mine = next(c for p in r["people"] for c in p["connections"] if c["id"] == cid) if "people" in r else None
    assert mine is None or not mine.get("error")
    assert _named(_doctors(client, pid)["doctors"], "Dr Team")


def test_reports_already_here_get_their_names_once(client, db, world):  # noqa: F811
    pid = setup_alex(client)
    fake: FakeSmart = world.fakes["FakeSmart"]
    fake.records["DiagnosticReport"] = [{**_people_report(), "performer": [], "resultsInterpreter": []}]
    _admin_turns_on(client)
    cid, _ = _connect(client, pid, fake)
    run_jobs()
    assert "Dr Performer" not in str(_doctors(client, pid))
    from tabberhealth.models import Connection

    c = db.get(Connection, uuid.UUID(cid))
    c.cursor = {k: v for k, v in c.cursor.items() if k != smart.PEOPLE_DONE}
    db.commit()
    fake.records["DiagnosticReport"] = [_people_report()]
    client.post(f"/api/connections/{cid}/check")
    run_jobs()
    assert _named(_doctors(client, pid)["doctors"], "Dr Performer")
