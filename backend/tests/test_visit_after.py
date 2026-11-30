"""What came of a visit: a diagnosis and medicines, each kept in Profile and Medicines, and gathered on the visit."""

from __future__ import annotations

from datetime import date, timedelta

from test_api import setup_alex

ON = date.today() - timedelta(days=3)


def _visit(client, pid, provider="Dr Morgan Demo") -> str:
    r = client.post(f"/api/people/{pid}/visits", json={"at": f"{ON.isoformat()}T10:00:00+00:00", "provider": provider, "specialty": "Cardiology"})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_a_visit_gathers_what_came_of_it(client):
    pid = setup_alex(client)
    vid = _visit(client, pid)
    P = f"/api/people/{pid}"
    dx = client.post(f"{P}/profile", json={"kind": "condition", "name": "High cholesterol", "date_from": ON.isoformat(),
                                          "diagnosed_by": "Dr Morgan Demo", "visit_id": vid})
    assert dx.status_code == 200 and dx.json()["visit_id"] == vid
    old = client.post(f"{P}/medications", json={"name": "Metformin", "dose": "500 mg", "times": ["08:00"], "started_on": "2025-01-01"}).json()
    started = client.post(f"{P}/medications", json={"name": "Atorvastatin", "dose": "10 mg", "times": ["21:00"], "started_on": ON.isoformat(),
                                                    "prescriber": "Dr Morgan Demo", "reason": "High cholesterol", "visit_id": vid}).json()
    assert started["name"] == "Atorvastatin"
    course = client.post(f"{P}/medications", json={"name": "Amoxicillin", "dose": "500 mg", "times": ["08:00", "20:00"], "started_on": ON.isoformat(),
                                                   "stops_on": (ON + timedelta(days=7)).isoformat(), "visit_id": vid}).json()
    assert course["stopped_on"] == (ON + timedelta(days=7)).isoformat() and course["stop_reason"] == "Course finished"
    changed = client.post(f"{P}/medications/{old['id']}/change", json={"dose": "1000 mg", "on": ON.isoformat(), "visit_id": vid}).json()
    another = client.post(f"{P}/medications", json={"name": "Aspirin", "dose": "75 mg", "times": ["08:00"], "started_on": "2024-06-01"}).json()
    client.post(f"{P}/medications/{another['id']}/stop", json={"on": ON.isoformat(), "reason": "Side effects", "visit_id": vid})

    after = client.get(f"{P}/visits/{vid}/after").json()
    assert [d["name"] for d in after["diagnoses"]] == ["High cholesterol"]
    assert [m["name"] for m in after["started"]] == ["Atorvastatin", "Amoxicillin"]
    assert [(m["name"], m["dose"]) for m in after["changed"]] == [("Metformin", "1000 mg")] and changed["replaces_id"] == old["id"]
    assert [m["name"] for m in after["stopped"]] == ["Aspirin"]

    # each is where it belongs too: the course is current until its last day, then past
    meds = client.get(f"{P}/medications").json()
    assert {m["name"] for m in meds["current"]} >= {"Atorvastatin", "Amoxicillin", "Metformin"}
    assert "Aspirin" in {m["name"] for m in meds["past"]}
    assert any(i["name"] == "High cholesterol" and i["diagnosed_by"] == "Dr Morgan Demo" for i in client.get(f"{P}/profile").json()["items"])

    # deleting the visit keeps the medicines and the diagnosis
    assert client.delete(f"{P}/visits/{vid}").status_code == 200
    assert any(m["name"] == "Atorvastatin" for m in client.get(f"{P}/medications").json()["current"])
    assert any(i["name"] == "High cholesterol" for i in client.get(f"{P}/profile").json()["items"])


def test_a_course_ends_after_it_starts_and_its_end_can_be_taken_off(client):
    pid = setup_alex(client)
    P = f"/api/people/{pid}/medications"
    body = {"name": "Amoxicillin", "times": ["08:00"], "started_on": ON.isoformat()}
    assert client.post(P, json={**body, "stops_on": ON.isoformat()}).status_code == 422
    later = (date.today() + timedelta(days=5)).isoformat()
    m = client.post(P, json={**body, "stops_on": later}).json()
    assert m["stopped_on"] == later
    edited = client.patch(f"{P}/{m['id']}", json={**body, "stops_on": None}).json()
    assert edited["stopped_on"] is None and edited["stop_reason"] is None
    kept = client.patch(f"{P}/{m['id']}", json={**body, "dose": "250 mg"}).json()  # an edit that doesn't mention it changes nothing
    assert kept["stopped_on"] is None and kept["dose"] == "250 mg"


def test_only_this_persons_visit(client):
    pid = setup_alex(client)
    other = client.post("/api/people", json={"name": "Sam"}).json()
    vid = _visit(client, other["id"])
    r = client.post(f"/api/people/{pid}/medications", json={"name": "Atorvastatin", "times": [], "visit_id": vid})
    assert r.status_code == 404
