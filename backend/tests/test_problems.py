"""Problems with the install, Activity, and the diagnostics file: what goes
wrong reaches the admin, with what to do, and never carries health data."""

from __future__ import annotations

import json
from datetime import date

import httpx
import pytest
from conftest import PASSWORD
from test_api import run_jobs, setup_alex, upload

from tabberhealth import notify, problems, worker
from tabberhealth.ai import llm as llm_mod
from tabberhealth.ai.llm import save_config
from tabberhealth.demo import reports as R
from tabberhealth.models import AuditEvent, Problem, Setting

REPORT = R.us_report(R.Patient("Alex", "Example", date(1981, 2, 14), "male"), date(2026, 3, 9), {"ldl": 120})[0]


@pytest.fixture
def sent(monkeypatch):
    out = []
    monkeypatch.setattr(notify, "_post", lambda url, **kw: out.append(kw) or httpx.Response(200))
    return out


def test_a_failed_backup_is_reported_once_and_resolved(db, monkeypatch, sent):
    db.merge(Setting(key="general", value={"ntfy_url": "https://push.home.lan/tabberhealth"}))
    db.commit()
    monkeypatch.setattr(worker, "run_backup", lambda d: {"ok": False, "message": "The backup folder isn’t writable."})
    worker.backup_reported(db)
    worker.backup_reported(db)
    [p] = problems.listing(db)
    assert p["kind"] == "backup_failed" and p["count"] == 2 and p["resolved_at"] is None and "Back up now" in p["fix"]
    assert len(sent) == 1 and b"Open Settings" in sent[0]["content"]  # one alert, not one per try
    monkeypatch.setattr(worker, "run_backup", lambda d: {"ok": True, "name": "x", "size": 1})
    worker.backup_reported(db)
    assert problems.listing(db)[0]["resolved_at"] is not None and problems.open_count(db) == 0


def test_an_unreachable_ai_is_reported_without_its_output(client, db, monkeypatch):
    pid = setup_alex(client)
    secret = "Alex has LDL 120 and the model said so"
    real = httpx.Client
    monkeypatch.setattr(llm_mod.httpx, "Client", lambda *a, **kw: real(*a, **{**kw, "transport": httpx.MockTransport(
        lambda r: httpx.Response(200, json={"choices": [{"message": {"content": secret}}]}))}))
    save_config(db, {"provider": "server", "base_url": "http://ai.home.local/v1", "model": "m"})
    did = upload(client, pid, REPORT).json()["added"][0]["id"]
    run_jobs()
    doc = client.get(f"/api/documents/{did}").json()["document"]
    assert doc["status"] in ("review", "done") and "built-in rules" in doc["error"]
    [p] = client.get("/api/problems").json()["problems"]
    assert p["kind"] == "ai_unreachable" and secret not in json.dumps(p) and "form TabberHealth could use" in p["message"]
    assert client.get("/api/me").json()["problems"] == 1


def test_a_report_that_cant_be_read_points_to_it(client, db, monkeypatch):
    pid = setup_alex(client)
    from tabberhealth.ingest import pipeline

    monkeypatch.setattr(pipeline, "_process", lambda db, doc: (_ for _ in ()).throw(ValueError("broken PDF")))
    did = upload(client, pid, REPORT, name="Alex_private_name.pdf").json()["added"][0]["id"]
    run_jobs()
    [p] = client.get("/api/problems").json()["problems"]
    assert p["kind"] == "report_failed" and p["document_id"] == did and "Alex" not in p["message"]
    client.post(f"/api/problems/{p['kind']}/resolve")
    assert client.get("/api/me").json()["problems"] == 0


def test_activity_shows_who_looked(client, new_client, db):
    pid = setup_alex(client)
    for _ in range(3):
        client.get(f"/api/people/{pid}/today")
    client.get(f"/api/people/{pid}/emergency")
    actions = [e.action for e in db.query(AuditEvent).filter(AuditEvent.person_id == pid)]
    assert actions.count("record.view") == 1 and actions.count("emergency.view") == 1  # once a day, not every page


def test_a_device_keeping_the_card_says_so_in_activity(client, db):
    # The app refreshes the copy a device keeps for no connection without anyone opening the card: Activity
    # says a copy was kept, not that the card was opened, and still once a day.
    pid = setup_alex(client)
    for _ in range(2):
        r = client.get(f"/api/people/{pid}/emergency?kept=1")
        assert r.status_code == 200 and r.json()["name"]
        assert r.headers["cache-control"] == "no-store"  # never in a shared cache, nor the browser's own
    actions = [e.action for e in db.query(AuditEvent).filter(AuditEvent.person_id == pid)]
    assert actions.count("emergency.kept") == 1 and actions.count("emergency.view") == 0
    client.get(f"/api/people/{pid}/emergency")
    actions = [e.action for e in db.query(AuditEvent).filter(AuditEvent.person_id == pid)]
    assert actions.count("emergency.view") == 1


def test_diagnostics_carry_nothing_personal(client, db):
    pid = setup_alex(client)
    db.merge(Setting(key="general", value={"ntfy_url": "https://push.example.org/family-topic"}))
    db.commit()
    save_config(db, {"provider": "server", "base_url": "https://llm.private-domain.example/v1", "api_key": "sk-secret", "model": "m"})
    problems.record("disk_low", "1.2 GB left on the disk that holds TabberHealth’s data.", alert=False)
    upload(client, pid, REPORT)
    r = client.get("/api/diagnostics")
    assert r.headers["content-disposition"].startswith("attachment")
    text = r.text
    for private in ("Alex", "alex@example.com", "private-domain", "sk-secret", "family-topic", PASSWORD):
        assert private not in text, private
    d = r.json()
    assert d["counts"]["people"] == 1 and d["settings"]["notifications"]["ntfy"] is True and d["problems"][0]["kind"] == "disk_low"


def test_problems_are_for_admins_only(client, new_client, db):
    setup_alex(client)
    client.post("/api/accounts", json={"email": "jamie@example.com", "name": "Jamie", "password": PASSWORD})
    other = new_client()
    other.post("/api/login", json={"email": "jamie@example.com", "password": PASSWORD})
    assert other.get("/api/problems").status_code == 403 and other.get("/api/diagnostics").status_code == 403
    assert other.get("/api/me").json()["problems"] == 0
    assert db.query(Problem).count() == 0


# ---------------------------------------------------------------- usage and /metrics


def test_usage_numbers(client, db):
    pid = setup_alex(client)
    upload(client, pid, REPORT)
    run_jobs()
    u = client.get("/api/usage").json()
    assert u["reports"]["total"] == 1 and u["reports"]["by_rules"] == 1 and u["reports"]["seconds_rules"] is not None
    assert u["values"]["waiting"] + u["values"]["confirmed"] + u["values"]["auto"] >= 1
    assert u["people"] == 1 and u["storage"]["documents_bytes"] > 0


def test_metrics_are_off_unless_turned_on_and_need_the_token(client, db, monkeypatch):
    from tabberhealth.config import get_settings

    pid = setup_alex(client)
    upload(client, pid, REPORT)
    run_jobs()
    assert client.get("/metrics").status_code == 404
    monkeypatch.setattr(get_settings(), "metrics", True)
    monkeypatch.setattr(get_settings(), "metrics_token", "metrics-test-token")
    assert client.get("/metrics").status_code == 401
    r = client.get("/metrics", headers={"Authorization": "Bearer metrics-test-token"})
    assert r.status_code == 200
    body = r.text
    assert 'tabberhealth_documents_read_total{how="rules"} 1' in body and "tabberhealth_problems_open_total 0" in body
    assert "Alex" not in body and "alex@example.com" not in body  # counts only


def test_reading_accuracy_comes_from_the_reviews(client, db):
    pid = setup_alex(client)
    data = R.us_report(R.Patient("Alex", "Example", date(1981, 2, 14), "male"), date(2026, 3, 9),
                       {"ldl": 120, "hdl": 50, "tsh": 2.1, "hba1c": 5.6})[0]
    did = upload(client, pid, data).json()["added"][0]["id"]
    run_jobs()
    results = client.get(f"/api/documents/{did}").json()["results"]
    assert len(results) == 4
    a, b, c, d = results
    client.patch(f"/api/results/{a['id']}", json={"value": a["value"] + 1})  # misread value
    client.post(f"/api/results/{a['id']}/confirm")
    client.post(f"/api/results/{b['id']}/reject")  # not a value
    client.post(f"/api/results/{c['id']}/confirm")
    client.post(f"/api/results/{d['id']}/confirm")
    acc = client.get("/api/usage").json()["accuracy"]
    [rules] = acc["by_how"]
    assert rules["how"] == "Built-in rules" and rules["reviewed"] == 4
    assert (rules["right"], rules["corrected"], rules["not_a_value"]) == (2, 1, 1)
    assert rules["right_pct"] is None  # too few to give a percentage
