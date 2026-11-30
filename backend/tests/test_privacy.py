"""Private mode: what an AI outside the house is sent. A fake cloud AI records
every request, and these tests fail if anything that identifies the person
reaches it. Nothing leaves the machine (httpx.MockTransport)."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime

import httpx
import pytest
from conftest import PASSWORD, add_results
from sqlalchemy import update

from tabberhealth.ai import llm as llm_mod
from tabberhealth.ai.llm import save_config
from tabberhealth.config import get_settings
from tabberhealth.demo import reports as R
from tabberhealth.models import LabResult, Medication, Person, ProfileItem, Visit

BORN = date(1981, 2, 14)
# Nothing here may appear in what is sent out.
IDENTIFYING = ["Alex", "Jordan", "EXAMPLE", "Example", "Jamie", "Westbridge", "Morgan", "1981", "14/02", "02/14",
               "555 0100", "alex@example.com", "Sam "]


class CloudAI:
    """Looks things up like a model would, then answers using what it was given."""

    def __init__(self):
        self.bodies: list[str] = []
        self.hosts: set[str] = set()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.hosts.add(request.url.host)
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "cloud-1"}]})
        self.bodies.append(request.content.decode())
        body = json.loads(request.content)
        msgs = body["messages"]
        if body.get("response_format"):  # reading a report
            out = {"report": {"patient_name": "?", "birth_date": None, "collected_on": None, "lab_name": None,
                              "ordering_doctor": None, "fasting": None, "kind": "lab"}, "results": []}
            return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(out)}}]})
        if body.get("tools") and not any(m["role"] == "tool" for m in msgs):
            calls = [{"id": f"c{i}", "type": "function", "function": {"name": n, "arguments": a}} for i, (n, a) in enumerate(
                [("lab_series", '{"analyte": "ldl"}'), ("medications", "{}"), ("visits", "{}"), ("profile", "{}"),
                 ("journal", "{}")])]
            return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "", "tool_calls": calls}}]})
        tool_text = " ".join(m["content"] for m in msgs if m["role"] == "tool")
        lab = "Lab 1" if "Lab 1" in tool_text else "the lab"
        doc = "Doctor 1" if "Doctor 1" in tool_text else "your doctor"
        return httpx.Response(200, json={"choices": [{"message": {"content": f"The person's LDL from {lab} is 88 mg/dL; ask {doc}."}}]})


@pytest.fixture
def cloud(monkeypatch):
    monkeypatch.setattr(get_settings(), "ai_local_only", False)  # a cloud AI is allowed only when this is off
    fake = CloudAI()
    real = httpx.Client
    monkeypatch.setattr(llm_mod.httpx, "Client", lambda *a, **kw: real(*a, **{**kw, "transport": httpx.MockTransport(fake)}))
    return fake


@pytest.fixture
def alex(client, db):
    r = client.post("/api/setup", json={"setup_code": "TEST-CODE", "email": "sam@example.com", "name": "Sam",
                                        "password": PASSWORD, "full_name": "Sam Example", "birth_date": "2001-09-14"})
    assert r.status_code == 200
    pid = client.post("/api/people", json={"name": "Alex", "full_name": "Alex Jordan Example", "birth_date": BORN.isoformat(),
                                           "sex": "male", "other_names": ["EXAMPLE, ALEX J"], "my_role": "caregiver"}).json()["id"]
    client.post("/api/people", json={"name": "Jamie", "full_name": "Jamie Example", "my_role": "caregiver"})
    p = db.get(Person, pid)
    add_results(db, p, "ldl", [(date(2025, 3, 1), 101.0), (date(2026, 4, 8), 88.0)])
    db.execute(update(LabResult).where(LabResult.person_id == p.id).values(lab_name="Westbridge Clinical Laboratories"))
    db.add(Medication(person_id=p.id, name="Atorvastatin", kind="rx", dose="10 mg", times=["21:00"], prescriber="Dr Morgan Demo",
                      started_on=date(2023, 10, 15)))
    db.add(Visit(person_id=p.id, at=datetime(2026, 4, 8, 10, tzinfo=UTC), provider="Dr Morgan Demo", reason="Cholesterol",
                 notes="Spoke with Jamie Example about diet"))
    db.add(ProfileItem(person_id=p.id, kind="contact", name="Jamie Example", detail="+1 555 0100 4321"))
    db.add(ProfileItem(person_id=p.id, kind="condition", name="High cholesterol"))
    db.commit()
    return pid


def _cloud_main(db):
    save_config(db, {"provider": "openai", "base_url": "https://api.openai.com/v1", "api_key": "k", "model": "cloud-1",
                     "supports_tools": True})


QUESTION = "Is Alex's LDL ok? Dr Morgan Demo asked. Reach me on +1 415 555 0100 or alex@example.com"


def _leaks(bodies: list[str]) -> list[str]:
    sent = "\n".join(bodies)
    return [w for w in IDENTIFYING if w in sent]


def test_a_question_goes_out_without_who_it_is_about(client, db, alex, cloud):
    _cloud_main(db)
    assert client.post(f"/api/people/{alex}/chats", json={"question": QUESTION}).status_code == 428  # confirm first
    r = client.post(f"/api/people/{alex}/chats", json={"question": QUESTION, "confirmed": True})
    assert r.status_code == 200, r.text
    assert cloud.hosts == {"api.openai.com"} and cloud.bodies
    assert _leaks(cloud.bodies) == []
    sent = "\n".join(cloud.bodies)
    assert "Lab 1" in sent and "Doctor 1" in sent and "in their 40s" in sent and "[phone]" in sent and "or [email]" in sent
    assert '"journal"' not in json.loads(cloud.bodies[0])["tools"].__repr__()  # not even offered
    msg = r.json()["message"]
    assert msg["content"].startswith("Alex's LDL from Westbridge Clinical Laboratories")  # names put back here
    assert "Dr Morgan Demo" in msg["content"]
    assert msg["meta"]["sent_to"] == {"provider": "OpenAI", "shielded": True}
    assert any(m["role"] == "user" and "the person" in m["content"] for m in msg["meta"]["sent"])
    events = client.get(f"/api/people/{alex}/audit").json()["events"]
    assert any(e["action"] == "ai.sent" and e["detail"] == {"provider": "OpenAI", "identity": "hidden"} for e in events)


def test_preview_shows_what_would_go_out(client, db, alex, cloud):
    _cloud_main(db)
    r = client.post(f"/api/people/{alex}/chats/preview", json={"question": QUESTION}).json()
    assert r["confirm"] and r["ai"]["outside"] and r["about"] == "the person (male, in their 40s)"
    assert "Alex" not in r["question"] and "Doctor 1" in r["question"]
    assert not cloud.bodies  # a preview sends nothing


def test_one_question_to_a_cloud_ai_while_the_household_ai_stays_local(client, db, alex, cloud):
    save_config(db, {"provider": "server", "base_url": "http://ai.home.local/v1", "model": "local-1", "supports_tools": True})
    save_config(db, {"provider": "anthropic", "base_url": "https://api.anthropic.com/v1", "api_key": "k", "model": "cloud-1",
                     "supports_tools": True}, "helper")
    info = client.get(f"/api/people/{alex}/chats/ai").json()
    assert info["main"]["outside"] is False and info["helper"]["provider"] == "Anthropic (Claude)" and info["confirm"] is False
    assert client.post(f"/api/people/{alex}/chats", json={"question": QUESTION, "use": "helper"}).status_code == 428
    r = client.post(f"/api/people/{alex}/chats", json={"question": QUESTION, "use": "helper", "confirmed": True})
    assert r.status_code == 200 and cloud.hosts == {"api.anthropic.com"} and _leaks(cloud.bodies) == []
    # the next question goes to the household's own AI again, unconfirmed and unshielded: it never leaves
    cloud.bodies.clear()
    cloud.hosts.clear()
    r = client.post(f"/api/people/{alex}/chats", json={"question": "And HDL?"})
    assert r.status_code == 200 and cloud.hosts == {"ai.home.local"} and "sent_to" not in r.json()["message"]["meta"]


def test_turning_the_shield_off_is_explicit(client, db, alex, cloud):
    _cloud_main(db)
    client.put("/api/settings/ai-privacy", json={"hide_identity": False, "confirm": False})
    r = client.post(f"/api/people/{alex}/chats", json={"question": QUESTION})  # no confirmation asked for any more
    assert r.status_code == 200 and "Alex" in "\n".join(cloud.bodies)
    assert r.json()["message"]["meta"]["sent_to"]["shielded"] is False


def _upload(client, pid):
    data, _ = R.us_report(R.Patient("Alex", "Example", BORN, "male"), date(2026, 3, 9), {"ldl": 120, "hdl": 50})
    did = client.post(f"/api/people/{pid}/documents", files=[("files", ("r.pdf", data, "application/pdf"))]).json()["added"][0]["id"]
    from test_api import run_jobs

    run_jobs()
    return client.get(f"/api/documents/{did}").json()


def test_reports_stay_home_by_default(client, db, alex, cloud):
    _cloud_main(db)
    doc = _upload(client, alex)
    assert cloud.bodies == []  # the cloud AI never saw the page
    assert doc["document"]["printed_name"] == "EXAMPLE, ALEX" and len(doc["results"]) == 2  # read here, by the rules


def test_a_scan_going_out_redacted_never_sends_the_page_image(client, db, alex, cloud, monkeypatch):
    from tabberhealth.ingest import pdf

    _cloud_main(db)
    save_config(db, {"vision_model": "cloud-vision", "check": {"steps": {"scan": "good"}}})
    client.put("/api/settings/ai-privacy", json={"reports": "redacted"})
    real = pdf.page_texts
    monkeypatch.setattr(pdf, "texts_with_ocr", lambda data: (real(data), "ocr"))
    monkeypatch.setattr(pdf, "page_texts", lambda data: [""])
    _upload(client, alex)
    assert cloud.bodies and "image_url" not in "\n".join(cloud.bodies) and _leaks(cloud.bodies) == []


def test_reports_can_go_out_redacted(client, db, alex, cloud):
    _cloud_main(db)
    client.put("/api/settings/ai-privacy", json={"reports": "redacted"})
    doc = _upload(client, alex)
    assert cloud.bodies and _leaks(cloud.bodies) == [] and "Patient ID" not in "\n".join(cloud.bodies)
    assert "LDL" in "\n".join(cloud.bodies)  # the results themselves go
    assert doc["document"]["printed_name"] == "EXAMPLE, ALEX"  # who it's for was read here


def test_a_hospitals_visit_note_is_read_here_even_when_reports_may_go_out(client, db, alex, cloud):
    from test_api import run_jobs

    from tabberhealth.ingest.uploads import add_document
    from tabberhealth.models import Document

    _cloud_main(db)
    client.put("/api/settings/ai-privacy", json={"reports": "redacted"})
    data, _ = R.us_report(R.Patient("Alex", "Example", BORN, "male"), date(2026, 3, 9), {"ldl": 120, "hdl": 50})
    doc = add_document(db, alex, data, "Visit note.pdf", source="smart", kind="note", job="connection_document")
    db.commit()
    run_jobs()
    assert cloud.bodies == []  # a doctor's own account of a visit stays in the house, whatever reports may do
    db.expire_all()
    note = db.get(Document, doc.id)
    assert note.kind == "note" and note.status in ("done", "review") and note.text
