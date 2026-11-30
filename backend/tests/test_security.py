"""The fixes from the pre-release security review, one test each."""

from __future__ import annotations

import uuid
from datetime import date

import pytest
from conftest import PASSWORD
from fastapi import HTTPException
from sqlalchemy import select
from test_api import run_jobs, setup_alex, upload

from tabberhealth import setupcode
from tabberhealth.ai.llm import load_config, save_config
from tabberhealth.api.session import follow_admin_group, link_sso_account
from tabberhealth.auth import login_limiter
from tabberhealth.backup import save_backup_settings
from tabberhealth.config import get_settings
from tabberhealth.demo import reports as R
from tabberhealth.ingest import storage
from tabberhealth.models import Account, AuditEvent, Document, Setting


@pytest.fixture(autouse=True)
def _fresh_limits():
    login_limiter.fails.clear()
    yield
    login_limiter.fails.clear()


def _account(client, new_client, email, name):
    """An account added by the admin, signed in on its own browser."""
    client.post("/api/accounts", json={"email": email, "name": name, "password": PASSWORD})
    other = new_client()
    assert other.post("/api/login", json={"email": email, "password": PASSWORD}).status_code == 200
    return other, other.get("/api/me").json()["id"]


# ---------------------------------------------------------------- files


def test_uploaded_markup_is_downloaded_not_rendered(client):
    pid = setup_alex(client)
    xml = b'<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml"><script>alert(1)</script></html>'
    did = client.post(f"/api/people/{pid}/documents", files=[("files", ("x.xml", xml, "application/xml"))]).json()["added"][0]["id"]
    r = client.get(f"/api/documents/{did}/file")
    assert r.headers["content-disposition"].startswith("attachment")
    assert r.headers["content-type"] == "application/octet-stream" and "sandbox" in r.headers["content-security-policy"]
    data, _ = R.us_report(R.Patient("Alex", "Example", date(1981, 2, 14), "male"), date(2026, 3, 9), {"ldl": 120})
    did = upload(client, pid, data).json()["added"][0]["id"]
    r = client.get(f"/api/documents/{did}/file")
    assert r.headers["content-disposition"].startswith("inline") and r.headers["content-type"] == "application/pdf"
    assert "content-security-policy" not in r.headers  # it would block the browser's PDF viewer


def test_deleting_a_report_deletes_its_file(client, db):
    pid = setup_alex(client)
    data, _ = R.us_report(R.Patient("Alex", "Example", date(1981, 2, 14), "male"), date(2026, 3, 9), {"ldl": 120})
    did = upload(client, pid, data).json()["added"][0]["id"]
    sha = db.get(Document, uuid.UUID(did)).sha256
    assert storage.path_for(sha).exists()
    client.delete(f"/api/documents/{did}")
    assert not storage.path_for(sha).exists()


# ---------------------------------------------------------------- access


def test_caregiver_cannot_widen_their_own_access(client, new_client):
    pid = setup_alex(client)
    jamie, jid = _account(client, new_client, "jamie@example.com", "Jamie")
    me = client.get("/api/me").json()["id"]
    assert client.put(f"/api/people/{pid}/access", json={"account_id": jid, "role": "caregiver"}).status_code == 200
    # the caregiver can't give themselves the private entries, demote the owner, or remove anyone
    assert jamie.put(f"/api/people/{pid}/access", json={"account_id": jid, "role": "caregiver", "share_sensitive": True}).status_code == 403
    assert jamie.put(f"/api/people/{pid}/access", json={"account_id": me, "role": "viewer"}).status_code == 403
    assert jamie.get(f"/api/people/{pid}/access").json()["can_manage"] is False
    # but may leave
    assert jamie.delete(f"/api/people/{pid}/access/{jid}").status_code == 200
    # nobody, the owner included, rewrites the owner's own grant
    assert client.put(f"/api/people/{pid}/access", json={"account_id": me, "role": "viewer"}).status_code == 409


def test_caregivers_manage_a_record_with_no_owner(client, new_client):
    setup_alex(client)
    mom = client.post("/api/people", json={"name": "Mom", "full_name": "Pat Example", "my_role": "caregiver"}).json()["id"]
    _, jid = _account(client, new_client, "jamie@example.com", "Jamie")
    r = client.put(f"/api/people/{mom}/access", json={"account_id": jid, "role": "viewer", "share_sensitive": True})
    assert r.status_code == 200 and client.get(f"/api/people/{mom}/access").json()["can_manage"] is True


def test_admin_cannot_take_over_a_record(client, new_client, db):
    setup_alex(client)
    jamie, _ = _account(client, new_client, "jamie@example.com", "Jamie")
    hers = jamie.post("/api/people", json={"name": "Jamie", "full_name": "Jamie Example", "my_role": "self"}).json()["id"]
    # the admin can't link a new account as owner of a record they can't see...
    r = client.post("/api/accounts", json={"email": "x@example.com", "name": "X", "password": PASSWORD, "person_id": hers})
    assert r.status_code == 404
    # ...nor of one that already has an owner
    mine = client.get("/api/me").json()["people"][0]["id"]
    r = client.post("/api/accounts", json={"email": "y@example.com", "name": "Y", "password": PASSWORD, "person_id": mine})
    assert r.status_code == 409


# ---------------------------------------------------------------- signing in


def test_sso_links_by_email_only_when_trusted(db, monkeypatch):
    db.add(Account(email="alex@example.com", display_name="Alex"))
    db.flush()
    with pytest.raises(HTTPException) as e:
        link_sso_account(db, "sub-1", "alex@example.com", verified=False)
    assert e.value.status_code == 403
    acc = link_sso_account(db, "sub-1", "alex@example.com", verified=True)
    acc.oidc_sub = "sub-1"
    db.flush()
    # someone else who sets their provider email to Alex's can't take the linked account
    with pytest.raises(HTTPException):
        link_sso_account(db, "sub-2", "alex@example.com", verified=True)
    assert link_sso_account(db, "sub-1", "changed@example.com", verified=False) is acc
    db.add(Account(email="jamie@example.com", display_name="Jamie"))
    db.flush()
    monkeypatch.setattr(get_settings(), "oidc_trust_email", True)
    assert link_sso_account(db, "sub-3", "jamie@example.com", verified=False).email == "jamie@example.com"


def test_admin_follows_the_admin_group_at_each_sign_on(db, monkeypatch):
    """Leaving the provider's admin group stops someone being an admin, not only joining it making them one."""
    owner = Account(email="owner@example.com", display_name="Owner", is_admin=True)  # made admin in Settings
    kim = Account(email="kim@example.com", display_name="Kim", is_admin=True)
    ola = Account(email="ola@example.com", display_name="Ola")
    db.add_all([owner, kim, ola])
    db.flush()
    follow_admin_group(db, ola, ["family", "admins"])
    assert not ola.is_admin  # no admin group set: groups mean nothing
    monkeypatch.setattr(get_settings(), "oidc_admin_group", "admins")
    follow_admin_group(db, ola, ["family", "admins"])
    assert ola.is_admin
    follow_admin_group(db, ola, None)
    assert ola.is_admin  # a provider that sends no groups says nothing about the group
    follow_admin_group(db, ola, ["family"])
    assert not ola.is_admin
    # so does an admin made in Settings, once the group decides
    follow_admin_group(db, owner, [])
    assert not owner.is_admin and kim.is_admin
    db.flush()
    actions = [e.action for e in db.scalars(select(AuditEvent))]
    assert actions.count("account.admin") == 1 and actions.count("account.not_admin") == 2


def test_the_last_admin_stays_one_after_leaving_the_admin_group(db, monkeypatch):
    monkeypatch.setattr(get_settings(), "oidc_admin_group", "admins")
    only = Account(email="only@example.com", display_name="Only", is_admin=True)
    db.add(only)
    db.flush()
    follow_admin_group(db, only, ["family"])
    assert only.is_admin  # otherwise nobody could manage the household
    db.add(Account(email="new@example.com", display_name="New", is_admin=True))
    db.flush()
    follow_admin_group(db, only, ["family"])
    assert not only.is_admin


def test_a_turned_away_sign_on_goes_back_to_the_sign_in_page(client):
    """Not to a page of the server's raw JSON: the sign-in page says why, from the code."""
    r = client.get("/api/oidc/callback?state=made-up&code=x", follow_redirects=False)
    assert r.status_code in (302, 307) and r.headers["location"] == "/?signin=expired"
    client.cookies.set("kc_oidc", "made-up.verifier")
    r = client.get("/api/oidc/callback?state=made-up&error=access_denied", follow_redirects=False)
    assert r.headers["location"] == "/?signin=cancelled"
    assert "kc_oidc=" in r.headers.get("set-cookie", "")  # the half-done sign-in is forgotten


def test_password_change_needs_the_current_one_and_signs_out_elsewhere(client, new_client):
    setup_alex(client)
    other = new_client()
    assert other.post("/api/login", json={"email": "alex@example.com", "password": PASSWORD}).status_code == 200
    assert client.patch("/api/me", json={"password": "a brand new one"}).status_code == 403
    r = client.patch("/api/me", json={"password": "a brand new one", "current_password": PASSWORD})
    assert r.status_code == 200
    assert other.get("/api/me").status_code == 401  # the other session is gone
    assert client.get("/api/me").json()["has_password"] is True  # this one stays


def test_login_is_rate_limited_and_hides_which_emails_exist(client):
    setup_alex(client)
    bad = {"email": "alex@example.com", "password": "wrong password"}
    nobody = client.post("/api/login", json={"email": "nobody@example.com", "password": "x" * 10})
    assert nobody.status_code == 401 and nobody.json() == client.post("/api/login", json=bad).json()
    for _ in range(8):
        client.post("/api/login", json=bad)
    r = client.post("/api/login", json={"email": "alex@example.com", "password": PASSWORD})
    assert r.status_code == 429  # even the right password, until the window passes


def test_setup_needs_the_code(client, monkeypatch):
    body = {"email": "alex@example.com", "name": "Alex", "password": PASSWORD}
    assert client.get("/api/state").json()["setup_code_required"] is True
    assert client.post("/api/setup", json={**body, "setup_code": "WRONG-CODE"}).status_code == 403
    assert client.post("/api/setup", json={**body, "setup_code": "test code"}).status_code == 200  # case and dash don't matter
    assert client.get("/api/state").json()["setup_code_required"] is False


def test_setup_code_is_generated_and_removed(monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "setup_code", "")
    monkeypatch.setattr(get_settings(), "data_dir", tmp_path)
    code = setupcode.current()
    assert len(code) == 9 and code[4] == "-" and setupcode.current() == code  # stable until used
    assert setupcode.check(code.lower().replace("-", " ")) and not setupcode.check("")
    setupcode.done()
    assert not (tmp_path / "setup-code").exists()


# ---------------------------------------------------------------- secrets at rest


def test_secrets_are_sealed_in_the_database(db):
    save_config(db, {"provider": "openai", "base_url": "https://api.openai.com/v1", "api_key": "sk-test-1", "headers": {"X-Org": "o-1"}})
    raw = db.get(Setting, "llm").value
    assert raw["api_key"].startswith("sealed:") and "sk-test-1" not in str(raw) and "o-1" not in str(raw)
    cfg = load_config(db)
    assert cfg.api_key == "sk-test-1" and cfg.headers == {"X-Org": "o-1"}
    save_backup_settings(db, {"passphrase": "correct horse battery staple"})
    assert db.get(Setting, "backup").value["passphrase"].startswith("sealed:")


def test_values_saved_before_sealing_still_read(db):
    db.merge(Setting(key="llm", value={"base_url": "http://ai.local/v1", "api_key": "plain-old", "model": "m"}))
    db.commit()
    assert load_config(db).api_key == "plain-old"


def test_reports_are_still_processed_with_these_changes(client):
    pid = setup_alex(client)
    data, _ = R.us_report(R.Patient("Alex", "Example", date(1981, 2, 14), "male"), date(2026, 3, 9), {"ldl": 120})
    did = upload(client, pid, data).json()["added"][0]["id"]
    run_jobs()
    assert client.get(f"/api/documents/{did}").json()["document"]["collected_on"] == "2026-03-09"  # month-first: American


# ---------------------------------------------------------------- smaller items


def test_emergency_role_sees_only_the_card(client, new_client):
    pid = setup_alex(client)
    for kind, name in (("allergy", "Penicillin"), ("condition", "Asthma"), ("contact", "Jamie"), ("family", "Heart disease"),
                       ("procedure", "Knee surgery")):
        client.post(f"/api/people/{pid}/profile", json={"kind": kind, "name": name})
    nurse, nid = _account(client, new_client, "nurse@example.com", "Nurse")
    client.put(f"/api/people/{pid}/access", json={"account_id": nid, "role": "emergency"})
    names = {i["name"] for i in nurse.get(f"/api/people/{pid}/profile").json()["items"]}
    assert names == {"Penicillin", "Asthma", "Jamie"}
    assert len(client.get(f"/api/people/{pid}/profile").json()["items"]) == 5


def test_a_question_cannot_hang_off_someone_elses_visit(client):
    pid = setup_alex(client)
    mom = client.post("/api/people", json={"name": "Mom", "full_name": "Pat Example", "my_role": "caregiver"}).json()["id"]
    visit = client.post(f"/api/people/{mom}/visits", json={"at": "2026-12-01T10:00:00Z", "provider": "Dr Morgan Demo"}).json()
    r = client.post(f"/api/people/{pid}/questions", json={"text": "Retest?", "visit_id": visit["id"]})
    assert r.status_code == 404
    assert client.post(f"/api/people/{mom}/questions", json={"text": "Retest?", "visit_id": visit["id"]}).status_code == 200


def test_adherence_counts_whole_days_only(client):
    pid = setup_alex(client)
    assert client.get(f"/api/people/{pid}/medications/adherence?days=100000").status_code == 422
    assert client.get(f"/api/people/{pid}/medications/adherence?days=7").json()["days"] == 7
