"""A report from years ago added after newer ones goes where its date says. One with no date is asked about, and an
urgent value that isn't new asks what became of it instead of saying to call today."""

from __future__ import annotations

from datetime import date, timedelta

from test_api import run_jobs, setup_alex


def add(client, pid: str, csv: str, name: str = "labs.csv") -> str:
    r = client.post(f"/api/people/{pid}/documents", files=[("files", (name, csv.encode(), "text/csv"))])
    assert r.status_code == 200, r.text
    did = r.json()["added"][0]["id"]
    run_jobs()
    return did


def values(client, did: str) -> list[dict]:
    return client.get(f"/api/documents/{did}").json()["results"]


def confirmed(client, pid: str, on: str, test: str, value: float, unit: str = "mg/dL") -> str:
    did = add(client, pid, f"date,test,value,unit\n{on},{test},{value},{unit}\n")
    for r in values(client, did):
        assert client.post(f"/api/results/{r['id']}/confirm").status_code == 200
    return did


def test_an_old_report_added_last_goes_where_its_date_is(client):
    pid = setup_alex(client)
    confirmed(client, pid, "2026-02-01", "LDL", 110)
    confirmed(client, pid, "2025-02-01", "LDL", 140)
    old = confirmed(client, pid, "2023-02-01", "LDL", 190)

    s = client.get(f"/api/people/{pid}/labs/ldl").json()
    assert [(p["date"], p["value"]) for p in s["points"]] == [("2023-02-01", 190), ("2025-02-01", 140), ("2026-02-01", 110)]
    events = [e for e in client.get(f"/api/people/{pid}/timeline").json()["events"] if e["id"] == old]
    assert [e["date"] for e in events] == ["2023-02-01"] and not events[0]["undated"]
    # What changed compares the two newest by date, not the two added last.
    changed = client.get(f"/api/people/{pid}/today").json()["what_changed"]
    assert changed["on"] == "2026-02-01" and changed["since"] == "2025-02-01"
    assert [(i["value"], i["previous"]) for i in changed["items"]] == [(110, 140)]


def test_no_date_is_asked_about_and_kept_off_nothing_silently(client):
    pid = setup_alex(client)
    did = add(client, pid, "test,value,unit\nLDL,120,mg/dL\n")
    r = values(client, did)[0]
    assert r["status"] == "pending" and [i["code"] for i in r["issues"]] == ["no_date"]

    refused = client.post(f"/api/results/{r['id']}/confirm")
    assert refused.status_code == 409 and "date" in refused.json()["detail"]
    assert client.post(f"/api/documents/{did}/confirm").json() == {"confirmed": 0, "still_to_check": 1}
    assert next(e for e in client.get(f"/api/people/{pid}/timeline").json()["events"] if e["id"] == did)["undated"] is True

    assert client.patch(f"/api/documents/{did}", json={"collected_on": "2024-05-06"}).status_code == 200
    r = values(client, did)[0]
    assert r["collected_on"] == "2024-05-06" and r["issues"] == []
    assert client.post(f"/api/results/{r['id']}/confirm").status_code == 200
    assert [p["date"] for p in client.get(f"/api/people/{pid}/labs/ldl").json()["points"]] == ["2024-05-06"]


def test_an_old_urgent_value_asks_what_became_of_it(client):
    pid = setup_alex(client)
    did = add(client, pid, "date,test,value,unit\n2023-03-03,Fasting glucose,600,mg/dL\n")
    r = values(client, did)[0]
    issue = next(i for i in r["issues"] if i["code"] == "critical_old")
    assert "Mar 3, 2023" in issue["text"] and "today" not in issue["text"].replace("Today will", "").lower()
    assert client.get(f"/api/people/{pid}/today").json()["followups"] == []  # not until a person says the value is right
    assert client.post(f"/api/results/{r['id']}/confirm").status_code == 200

    today = client.get(f"/api/people/{pid}/today").json()
    assert today["critical"] == [] and [f["id"] for f in today["followups"]] == [r["id"]]

    def questions():
        return [q["text"] for q in client.get(f"/api/people/{pid}/questions").json()["questions"]]

    # Nobody knows: it goes on the questions for the next visit, once however many times it's answered.
    for _ in range(2):
        assert client.put(f"/api/results/{r['id']}/followup", json={"kind": "unsure"}).json()["followup"]["kind"] == "unsure"
    assert len(questions()) == 1 and "Mar 3, 2023" in questions()[0] and "600" in questions()[0]
    assert client.get(f"/api/people/{pid}/today").json()["followups"] == []

    # Settled after all: the question goes, the answer and its note are kept.
    out = client.put(f"/api/results/{r['id']}/followup", json={"kind": "retested", "note": "normal a week later"}).json()
    assert out["followup"]["note"] == "normal a week later" and questions() == []
    assert client.get(f"/api/people/{pid}/labs/glucose_fasting").json()["points"][0]["followup"]["kind"] == "retested"

    # Taken back: asked again.
    assert client.put(f"/api/results/{r['id']}/followup", json={"kind": None}).json()["followup"] is None
    assert len(client.get(f"/api/people/{pid}/today").json()["followups"]) == 1


def test_a_new_urgent_value_still_says_to_call(client):
    pid = setup_alex(client)
    on = (date.today() - timedelta(days=3)).isoformat()
    did = add(client, pid, f"date,test,value,unit\n{on},Fasting glucose,600,mg/dL\n")
    r = values(client, did)[0]
    assert "Contact your doctor today" in next(i for i in r["issues"] if i["code"] == "critical")["text"]
    assert client.post(f"/api/results/{r['id']}/confirm").status_code == 200
    today = client.get(f"/api/people/{pid}/today").json()
    assert [c["id"] for c in today["critical"]] == [r["id"]] and today["followups"] == []


def test_correcting_the_date_changes_what_an_urgent_value_says(client):
    pid = setup_alex(client)
    on = (date.today() - timedelta(days=3)).isoformat()
    did = add(client, pid, f"date,test,value,unit\n{on},Fasting glucose,600,mg/dL\n")
    assert client.patch(f"/api/documents/{did}", json={"collected_on": "2022-01-02"}).status_code == 200
    assert "critical_old" in [i["code"] for i in values(client, did)[0]["issues"]]


def test_only_urgent_results_take_a_followup_and_only_from_who_may_edit(client, new_client):
    pid = setup_alex(client)
    did = confirmed(client, pid, "2023-02-01", "LDL", 110)
    r = values(client, did)[0]
    assert client.put(f"/api/results/{r['id']}/followup", json={"kind": "seen"}).status_code == 409
    assert new_client().put(f"/api/results/{r['id']}/followup", json={"kind": "seen"}).status_code == 401
