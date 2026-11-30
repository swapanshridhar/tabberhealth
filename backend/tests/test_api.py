"""API smoke test with FastAPI's TestClient: setup to confirmed labs, and access control."""

from __future__ import annotations

from datetime import date

from conftest import PASSWORD

import tabberhealth.worker  # noqa: F401  (registers the job handlers)
from tabberhealth import jobs
from tabberhealth.db import session_factory
from tabberhealth.demo import reports as R

ON = date(2026, 10, 28)
VALUES = {"ldl": 88, "hdl": 46, "glucose_fasting": 101, "ferritin": 42, "platelets": 247, "creatinine": 0.99,
          "alt": 30, "ast": 23}


def run_jobs() -> int:
    n = 0
    with session_factory()() as s:
        while jobs.run_one(s):
            n += 1
    return n


def setup_alex(client) -> str:
    assert client.get("/api/state").json()["setup_complete"] is False
    r = client.post("/api/setup", json={"setup_code": "TEST-CODE", "email": "alex@example.com", "name": "Alex", "password": PASSWORD,
                                        "full_name": "Alex Example", "birth_date": "1981-02-14", "sex": "male"})
    assert r.status_code == 200, r.text
    return r.json()["person_id"]


def upload(client, pid: str, data: bytes, name: str = "report.pdf"):
    return client.post(f"/api/people/{pid}/documents", files=[("files", (name, data, "application/pdf"))])


def test_full_flow(client, new_client, db):
    # first run
    pid = setup_alex(client)
    assert client.post("/api/setup", json={"setup_code": "TEST-CODE", "email": "x@example.com", "name": "X", "password": PASSWORD}).status_code == 409
    state = client.get("/api/state").json()
    assert state["setup_complete"] and state["signed_in"]
    me = client.get("/api/me").json()
    assert me["is_admin"] and me["email"] == "alex@example.com"
    assert [(p["name"], p["role"]) for p in me["people"]] == [("Alex", "self")]

    # another person in the household
    r = client.post("/api/people", json={"name": "Mom", "full_name": "Pat Example", "birth_date": "1953-09-20",
                                         "sex": "female", "my_role": "caregiver"})
    assert r.status_code == 200 and r.json()["role"] == "caregiver"
    mom = r.json()["id"]
    assert len(client.get("/api/me").json()["people"]) == 2
    assert client.post("/api/people", json={"name": "X", "sex": "other"}).status_code == 422

    # upload a report, run the worker's queue
    data, expected = R.indian_report(R.ALEX, ON, VALUES)
    r = upload(client, pid, data, "Sunrise_Report_28Oct2026.pdf")
    assert r.status_code == 200, r.text
    added = r.json()["added"]
    assert len(added) == 1 and added[0]["status"] == "queued"
    did = added[0]["id"]
    assert upload(client, pid, data).json()["skipped"][0]["reason"] == "Already in this record"
    assert run_jobs() == 1

    # review
    queue = client.get("/api/review").json()["documents"]
    assert [(d["id"], d["status"], d["person_name"]) for d in queue] == [(did, "review", "Alex")]
    assert queue[0]["counts"] == {"pending": len(expected)}
    doc = client.get(f"/api/documents/{did}").json()
    assert doc["document"]["collected_on"] == "2026-10-28" and doc["document"]["person_check"] == "match"
    assert len(doc["page_texts"]) == 1 and "S. Ferritin" in doc["page_texts"][0]
    by = {r["analyte"]: r for r in doc["results"]}
    assert by["ferritin"]["printed_name"] == "S. Ferritin" and by["ferritin"]["name"] == "Ferritin"
    assert {i["code"] for i in by["ferritin"]["issues"]} == {"new_name"}
    assert any(i["code"] == "converted" for i in by["glucose_fasting"]["issues"])
    assert doc["results"][0]["issues"], "rows with issues come first"
    page = client.get(f"/api/documents/{did}/pages/1.png")
    assert page.status_code == 200 and page.headers["content-type"] == "image/png"
    assert client.get(f"/api/documents/{did}/pages/2.png").status_code == 404
    f = client.get(f"/api/documents/{did}/file")
    assert f.status_code == 200 and f.content == data

    # confirm one value (learns the name), then the whole report
    r = client.post(f"/api/results/{by['ferritin']['id']}/confirm")
    assert r.status_code == 200 and r.json()["status"] == "confirmed"
    r = client.post(f"/api/documents/{did}/confirm")
    assert r.status_code == 200 and r.json()["confirmed"] == len(expected) - 1
    assert client.get("/api/review").json()["documents"] == []

    # the record
    labs = client.get(f"/api/people/{pid}/labs").json()
    markers = {m["analyte"]: m for g in labs["groups"] for m in g["markers"]}
    assert set(markers) == set(VALUES)
    assert markers["glucose_fasting"]["latest"]["value"] == 101.0
    assert markers["ldl"]["status"] == "ok"
    detail = client.get(f"/api/people/{pid}/labs/ldl").json()
    assert detail["points"][0]["document_id"] == did and detail["points"][0]["line"]
    calcs = {c["key"]: c for c in client.get(f"/api/people/{pid}/calculators").json()["calculators"]}
    assert calcs["egfr"]["value"] == 96  # creatinine 0.99, male, 45 on 2026-10-28
    assert "fib4" in calcs
    today = client.get(f"/api/people/{pid}/today").json()
    assert today["needs_review"]["documents"] == 0

    # a second report for the same date, edited in review
    data2, _ = R.us_report(R.ALEX, date(2027, 1, 20), {"ldl": 84, "hba1c": 5.8})
    did2 = upload(client, pid, data2).json()["added"][0]["id"]
    run_jobs()
    res = {r["analyte"]: r for r in client.get(f"/api/documents/{did2}").json()["results"]}
    r = client.patch(f"/api/results/{res['ldl']['id']}", json={"value": 85})
    assert r.status_code == 200 and r.json()["value_std"] == 85
    r = client.post(f"/api/results/{res['hba1c']['id']}/reject")
    assert r.json()["status"] == "rejected"
    client.post(f"/api/results/{res['ldl']['id']}/confirm")
    assert client.get(f"/api/documents/{did2}").json()["document"]["status"] == "done"

    # ---------------- access control
    r = client.post("/api/accounts", json={"email": "jamie@example.com", "name": "Jamie", "password": PASSWORD})
    assert r.status_code == 200, r.text
    jamie_acc = r.json()["id"]
    jamie = new_client()
    assert jamie.get("/api/me").status_code == 401
    assert jamie.post("/api/login", json={"email": "jamie@example.com", "password": "wrong password"}).status_code == 401
    assert jamie.post("/api/login", json={"email": "JAMIE@example.com ", "password": PASSWORD}).status_code == 200
    assert jamie.get("/api/me").json()["people"] == []
    # no grant: every way in says "no such person"
    for url in (f"/api/people/{pid}/labs", f"/api/people/{pid}/today", f"/api/documents/{did}",
                f"/api/documents/{did}/file", f"/api/people/{mom}/medications"):
        assert jamie.get(url).status_code == 404, url
    assert upload(jamie, pid, data2).status_code == 404
    assert jamie.get("/api/accounts").status_code == 403
    assert jamie.get("/api/review").json() == {"documents": [], "scans": []}

    # viewer: can read, cannot upload or confirm
    r = client.put(f"/api/people/{pid}/access", json={"account_id": jamie_acc, "role": "viewer"})
    assert r.status_code == 200
    assert jamie.get(f"/api/people/{pid}/labs").status_code == 200
    assert jamie.get(f"/api/documents/{did}").status_code == 200
    data3, _ = R.us_report(R.ALEX, date(2027, 2, 1), {"ldl": 80})
    assert upload(jamie, pid, data3).status_code == 404
    assert jamie.post(f"/api/documents/{did}/confirm").status_code == 404
    assert jamie.get("/api/review").json() == {"documents": [], "scans": []}  # viewers don't review
    # nobody else can claim Alex's own record
    r = client.put(f"/api/people/{pid}/access", json={"account_id": jamie_acc, "role": "self"})
    assert r.status_code == 409

    # caregiver may upload
    client.put(f"/api/people/{pid}/access", json={"account_id": jamie_acc, "role": "caregiver"})
    assert upload(jamie, pid, data3).status_code == 200

    # access can be taken back, and the change is audited
    assert client.delete(f"/api/people/{pid}/access/{jamie_acc}").status_code == 200
    assert jamie.get(f"/api/people/{pid}/labs").status_code == 404
    actions = [e["action"] for e in client.get(f"/api/people/{pid}/audit").json()["events"]]
    assert "access.remove" in actions and "access.set" in actions and "document.confirm" in actions

    # signing out ends the session
    jamie.post("/api/logout")
    assert jamie.get("/api/me").status_code == 401


def test_mismatched_report_blocks_confirmation(client):
    pid = setup_alex(client)
    robin = R.Patient("Robin", "Demo", date(1990, 5, 30), "female")
    data, _ = R.us_report(robin, ON, {"ldl": 120})
    did = upload(client, pid, data).json()["added"][0]["id"]
    run_jobs()
    doc = client.get(f"/api/documents/{did}").json()["document"]
    assert doc["person_check"] == "mismatch" and doc["printed_name"] == "DEMO, ROBIN"
    today = client.get(f"/api/people/{pid}/today").json()
    assert today["needs_review"]["whose"] == [{"id": did, "printed_name": "DEMO, ROBIN", "reason": "name_differs"}]
    assert doc["person_hint"] == {"reason": "name_differs", "suggest": []}
    assert client.post(f"/api/documents/{did}/confirm").status_code == 409
    # adding Robin makes TabberHealth suggest them; moving it there resolves it
    other = client.post("/api/people", json={"name": "Robin", "full_name": "Robin Demo", "my_role": "caregiver"}).json()
    assert client.get(f"/api/documents/{did}").json()["document"]["person_hint"]["suggest"] == [other["id"]]
    r = client.patch(f"/api/documents/{did}", json={"person_id": other["id"]})
    assert r.status_code == 200 and r.json()["person_check"] == "match"
    assert client.post(f"/api/documents/{did}/confirm").json()["confirmed"] == 1
    labs = client.get(f"/api/people/{other['id']}/labs").json()
    assert labs["groups"][0]["markers"][0]["latest"]["value"] == 120


def test_other_names_on_reports(client):
    r = client.post("/api/setup", json={"setup_code": "TEST-CODE", "email": "alex@example.com", "name": "Alex", "password": PASSWORD,
                                        "full_name": "Alex Example", "other_names": ["Alex J", " ", "alex j", "Alex Example"],
                                        "birth_date": "1981-02-14", "sex": "male"})
    pid = r.json()["person_id"]
    me = client.get("/api/me").json()["people"][0]
    assert me["full_name"] == "Alex Example" and me["other_names"] == ["Alex J"]
    # the lab prints a middle name TabberHealth doesn't know yet
    data, _ = R.us_report(R.Patient("Alex Jordan", "Example", date(1981, 2, 14), "male"), ON, {"ldl": 120})
    did = upload(client, pid, data).json()["added"][0]["id"]
    run_jobs()
    doc = client.get(f"/api/documents/{did}").json()["document"]
    assert doc["person_check"] == "mismatch", doc["printed_name"]
    # adding the name on the profile clears it
    r = client.patch(f"/api/people/{pid}", json={"other_names": ["Alex J", "Alex Jordan Example"]})
    assert r.json()["other_names"] == ["Alex J", "Alex Jordan Example"]
    assert client.get(f"/api/documents/{did}").json()["document"]["person_check"] == "match"
    # removing it later doesn't hold back a report that already went through
    client.patch(f"/api/people/{pid}", json={"other_names": ["Alex J"]})
    assert client.get(f"/api/documents/{did}").json()["document"]["person_check"] == "match"
    # saying "yes, this is mine" on the report remembers how it was printed
    r = client.patch(f"/api/documents/{did}", json={"person_id": pid})
    assert r.json()["person_check"] == "match"
    assert client.get("/api/me").json()["people"][0]["other_names"] == ["Alex J", doc["printed_name"]]


def test_ask_without_ai_says_how_to_set_it_up(client):
    pid = setup_alex(client)
    r = client.post(f"/api/people/{pid}/chats", json={"question": "How is my LDL?"})
    assert r.status_code == 409 and "Settings" in r.json()["detail"]


def test_unauthenticated(client):
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/review").status_code == 401
    assert client.get("/api/catalog").status_code == 200  # public
