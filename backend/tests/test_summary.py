"""One page for where things stand, gathered from the record's own pages."""

from __future__ import annotations

from datetime import date, timedelta

from test_api import run_jobs, setup_alex, upload

from tabberhealth.demo import reports as R

TODAY = date.today()


def _report(client, pid, on: date, values: dict) -> None:
    doc = upload(client, pid, R.indian_report(R.ALEX, on, values)[0], f"{on}.pdf").json()["added"][0]["id"]
    run_jobs()
    assert client.post(f"/api/documents/{doc}/confirm").status_code == 200


def test_where_things_stand(client):
    pid = setup_alex(client)
    P = f"/api/people/{pid}"
    # an older visit, then two reports: LDL high both times but coming down, HDL back in range
    client.post(f"{P}/visits", json={"at": f"{TODAY - timedelta(days=200)}T10:00:00+00:00", "provider": "Dr Morgan Demo"})
    _report(client, pid, TODAY - timedelta(days=150), {"ldl": 220, "hdl": 35, "ferritin": 42})
    _report(client, pid, TODAY - timedelta(days=20), {"ldl": 180, "hdl": 48, "ferritin": 44})
    statin = client.post(f"{P}/medications", json={"name": "Atorvastatin", "dose": "10 mg", "times": ["21:00"],
                                                   "started_on": (TODAY - timedelta(days=10)).isoformat()}).json()
    client.post(f"{P}/medications", json={"name": "Old pill", "times": [], "started_on": "2024-01-01"})
    client.post(f"{P}/profile", json={"kind": "condition", "name": "High cholesterol", "date_from": "2025-06-01"})
    client.post(f"{P}/profile", json={"kind": "condition", "name": "Sprained ankle", "date_from": "2024-01-01", "date_to": "2024-02-01"})
    client.post(f"{P}/profile", json={"kind": "allergy", "name": "Penicillin"})
    client.post(f"{P}/questions", json={"text": "Should I keep taking vitamin D?"})
    client.post(f"{P}/visits", json={"at": f"{TODAY + timedelta(days=9)}T10:00:00+00:00", "provider": "Dr Morgan Demo"})

    s = client.get(f"{P}/summary").json()
    assert s["glance"]["last_test"] == (TODAY - timedelta(days=20)).isoformat()
    assert s["glance"]["next_visit"]["provider"] == "Dr Morgan Demo" and s["glance"]["last_visit"]["provider"] == "Dr Morgan Demo"

    ldl = next(r for r in s["attention"]["results"] if r["analyte"] == "ldl")
    assert ldl["status"] == "high" and ldl["value"] == 180

    asked = [q["text"] for q in s["discuss"]["questions"]]
    assert asked == ["Should I keep taking vitamin D?"]
    why = " | ".join(x["why"] for x in s["discuss"]["suggested"])
    assert "LDL" in why and "after the last visit" in why
    assert any("Atorvastatin" in x["question"] for x in s["discuss"]["suggested"]) or "ldl" not in statin.get("related_analytes", [])

    assert [c["name"] for c in s["ongoing"]["conditions"]] == ["High cholesterol"]  # the ankle healed
    assert [a["name"] for a in s["ongoing"]["allergies"]] == ["Penicillin"]
    assert {m["name"] for m in s["ongoing"]["medicines"]} == {"Atorvastatin", "Old pill"}

    moving = {m["analyte"]: m for m in s["better"]["moving"]}
    assert moving["ldl"]["back_in_range"] is False and moving["ldl"]["previous"] == 220  # still high, but closer
    assert moving["hdl"]["back_in_range"] is True
    assert s["better"]["in_range"] == ["HDL cholesterol"]
    assert len(s["latest"]["reports"]) == 2


def test_an_empty_record_has_an_empty_summary(client):
    pid = setup_alex(client)
    s = client.get(f"/api/people/{pid}/summary").json()
    assert s["glance"]["last_test"] is None and s["attention"]["results"] == [] and s["ongoing"]["medicines"] == []
    assert s["discuss"]["suggested"] == [] and s["better"]["moving"] == []
