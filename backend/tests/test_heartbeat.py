"""The heartbeat: TabberHealth checks in with the household's monitor, and turns
it red when Settings -> Health lists problems. A check-in carries no data."""

from __future__ import annotations

import httpx
import pytest
from test_api import setup_alex

from tabberhealth import heartbeat, problems
from tabberhealth.config import get_settings
from tabberhealth.models import Setting

KUMA = "https://status.example.org/api/push/abc123?status=up&msg=OK&ping="


def test_status_in_each_monitors_terms():
    assert heartbeat.with_status(KUMA, 0) == "https://status.example.org/api/push/abc123?status=up&msg=OK&ping="
    assert "status=down" in heartbeat.with_status(KUMA, 2) and "msg=2+problems+in+TabberHealth" in heartbeat.with_status(KUMA, 2)
    assert heartbeat.with_status("https://hc-ping.com/1234-abcd", 1) == "https://hc-ping.com/1234-abcd/fail"
    assert heartbeat.with_status("https://hc-ping.com/1234-abcd", 0) == "https://hc-ping.com/1234-abcd"
    assert heartbeat.with_status("https://watch.example.org/tabberhealth", 3) == "https://watch.example.org/tabberhealth"


@pytest.fixture
def calls(monkeypatch):
    out = []
    monkeypatch.setattr(heartbeat.httpx, "get", lambda url, **kw: out.append(url) or httpx.Response(200))
    return out


def test_checks_in_every_few_minutes_and_reports_problems(db, calls):
    assert heartbeat.beat(db, force=True) is None  # nothing set up: nothing sent
    db.merge(Setting(key="general", value={"heartbeat_url": KUMA}))
    db.commit()
    assert heartbeat.beat(db, force=True) is True and "status=up" in calls[-1]
    assert heartbeat.beat(db) is None  # not due again yet
    problems.record("disk_low", "1.0 GB left.", alert=False)
    heartbeat.beat(db, force=True)
    assert "status=down" in calls[-1] and "Alex" not in calls[-1]
    db.merge(Setting(key="general", value={"heartbeat_url": KUMA, "heartbeat_problems": False}))
    db.commit()
    heartbeat.beat(db, force=True)
    assert "status=up" in calls[-1]  # only "TabberHealth is alive"


def test_the_environment_wins(db, calls, monkeypatch):
    monkeypatch.setattr(get_settings(), "heartbeat_url", "https://hc-ping.com/env-uuid")
    db.merge(Setting(key="general", value={"heartbeat_url": KUMA}))
    db.commit()
    heartbeat.beat(db, force=True)
    assert calls[-1] == "https://hc-ping.com/env-uuid"


def test_settings_and_test_button(client, db, calls):
    setup_alex(client)
    assert client.post("/api/settings/heartbeat/test").status_code == 400
    assert client.put("/api/settings/general", json={"heartbeat_url": "status.example.org"}).status_code == 400
    client.put("/api/settings/general", json={"heartbeat_url": KUMA})
    assert client.post("/api/settings/heartbeat/test").json() == {"ok": True}
    assert "check-in" in client.get("/api/health").json()["outbound"]
