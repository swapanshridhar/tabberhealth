"""A key for an iPhone Shortcut: it adds reports for its account and does
nothing else. The phone it's on can be lost, so these check what it can't do
as much as what it can."""

from __future__ import annotations

import uuid
from datetime import date

import pytest
from conftest import PASSWORD
from test_api import run_jobs, setup_alex
from test_phone import JAMIE, R, add_family, report

from tabberhealth.api import phone as phone_api
from tabberhealth.auth import hash_password
from tabberhealth.models import (
    Account,
    Document,
    Grant,
    LabResult,
    Person,
    PhoneKey,
    Role,
)


@pytest.fixture(autouse=True)
def fresh_limits():
    phone_api.wrong_keys.fails.clear()
    phone_api.key_uses.fails.clear()


def phone(client, token: str | None, data: bytes = b"", name: str = "lab.pdf"):
    return client.post("/api/phone/reports", headers={"Authorization": f"Bearer {token}"} if token else {},
                       files=[("files", (name, data or report(), "application/pdf"))])


def test_key_adds_a_report_and_the_answer_is_a_sentence(client, new_client, db):
    pid = setup_alex(client)
    made = client.post("/api/phone-keys", json={"name": "Alex's iPhone"}).json()
    # the Shortcut has no session: only the key
    r = phone(new_client(), made["token"])
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/plain")
    assert r.text == "TabberHealth has it. Today will show anything to check."
    doc = db.query(Document).one()
    assert str(doc.person_id) == pid and doc.source == "phone" and doc.uploaded_by == db.query(Account).one().id
    run_jobs()
    db.expire_all()
    assert db.query(LabResult).filter_by(document_id=doc.id, status="pending").count() == 2
    assert client.get("/api/phone-keys").json()["keys"][0]["last_used"]


def test_key_is_kept_only_as_a_hash(client, db):
    setup_alex(client)
    token = client.post("/api/phone-keys", json={}).json()["token"]
    k = db.query(PhoneKey).one()
    assert token not in k.token_hash and k.name == "My phone"
    assert "token" not in client.get("/api/phone-keys").json()["keys"][0]


@pytest.mark.parametrize("token", [None, "thp_wrong", ""])
def test_no_key_no_entry(client, new_client, db, token):
    setup_alex(client)
    client.post("/api/phone-keys", json={})
    r = phone(new_client(), token)
    assert r.status_code == 401 and "Make a new key" in r.text
    assert db.query(Document).count() == 0


def test_key_cant_read_or_do_anything_else(client, new_client, db):
    pid = setup_alex(client)
    token = client.post("/api/phone-keys", json={}).json()["token"]
    other = new_client()
    other.headers["Authorization"] = f"Bearer {token}"
    for path in ("/api/me", f"/api/people/{pid}/documents", "/api/review", "/api/phone-keys", f"/api/people/{pid}/today"):
        assert other.get(path).status_code == 401, path
    assert other.post("/api/phone-keys", json={}).status_code == 401
    assert other.post("/api/reports", files=[("files", ("a.pdf", b"%PDF", "application/pdf"))]).status_code == 401
    # and the session's own upload isn't reachable with it either
    assert other.post(f"/api/people/{pid}/documents", files=[("files", ("a.pdf", b"%PDF", "application/pdf"))]).status_code == 401


def test_key_answer_names_nobody(client, new_client, db):
    setup_alex(client)
    add_family(client, db, ("Jamie", "Jamie Example", JAMIE.birth_date))
    token = client.post("/api/phone-keys", json={}).json()["token"]
    data = report(JAMIE)
    c = new_client()
    assert "Jamie" not in phone(c, token, data).text
    run_jobs()
    again = phone(c, token, data)  # now on Jamie's record
    assert again.status_code == 200 and "Jamie" not in again.text
    # nor can a lost key ask whether a file is on record: new and already there read the same
    assert again.text == phone(c, token, report(R.Patient("Robin", "Demo", date(1990, 5, 30), "female"))).text
    assert db.query(Document).count() == 2


def test_key_files_by_the_name_too(client, new_client, db):
    setup_alex(client)
    jamie = add_family(client, db, ("Jamie", "Jamie Example", JAMIE.birth_date))[0]
    token = client.post("/api/phone-keys", json={}).json()["token"]
    phone(new_client(), token, report(JAMIE))
    run_jobs()
    db.expire_all()
    assert str(db.query(Document).one().person_id) == jamie


def test_removing_a_key_stops_it(client, new_client, db):
    setup_alex(client)
    token = client.post("/api/phone-keys", json={}).json()["token"]
    kid = client.get("/api/phone-keys").json()["keys"][0]["id"]
    client.delete(f"/api/phone-keys/{kid}")
    assert phone(new_client(), token).status_code == 401


def test_someone_elses_key_cant_be_removed(client, new_client, db):
    setup_alex(client)
    kid = (client.post("/api/phone-keys", json={}), client.get("/api/phone-keys").json()["keys"][0]["id"])[1]
    db.add(Account(email="x@example.com", display_name="X", password_hash=hash_password("long enough pw")))
    db.commit()
    other = new_client()
    assert other.post("/api/login", json={"email": "x@example.com", "password": "long enough pw"}).status_code == 200
    assert other.get("/api/phone-keys").json()["keys"] == []
    other.delete(f"/api/phone-keys/{kid}")
    assert client.get("/api/phone-keys").json()["keys"]


def test_key_with_no_editable_record(client, new_client, db):
    setup_alex(client)
    token = client.post("/api/phone-keys", json={}).json()["token"]
    db.query(Grant).delete()
    db.commit()
    assert phone(new_client(), token).status_code == 403


def test_key_with_nothing_attached(client, new_client, db):
    setup_alex(client)
    token = client.post("/api/phone-keys", json={}).json()["token"]
    r = new_client().post("/api/phone/reports", headers={"Authorization": f"Bearer {token}"}, data={"x": "y"})
    assert r.status_code == 422 and "Nothing came through" in r.text


def test_a_lost_key_cant_choose_whose_record(client, new_client, db):
    # form fields are ignored: it starts on the account's own, like any other, and only the name on the report moves it
    pid = setup_alex(client)
    jamie = add_family(client, db, ("Jamie", "Jamie Example", JAMIE.birth_date))[0]
    token = client.post("/api/phone-keys", json={}).json()["token"]
    r = new_client().post("/api/phone/reports", headers={"Authorization": f"Bearer {token}"},
                          files=[("files", ("a.pdf", report(R.Patient("Robin", "Demo", date(1990, 5, 30), "female")), "application/pdf"))],
                          data={"person_id": jamie, "auto_accept": "true", "kind": "imaging"})
    assert r.status_code == 200
    doc = db.query(Document).one()
    assert str(doc.person_id) == pid and doc.auto_accept is False and doc.kind == "lab"


def test_a_key_never_reaches_a_record_the_account_cant_edit(client, new_client, db):
    setup_alex(client)
    pid = uuid.UUID(client.get("/api/me").json()["people"][0]["id"])
    db.add(Person(name="Jamie", full_name="Jamie Example", birth_date=JAMIE.birth_date))  # in the house, no grant
    db.commit()
    token = client.post("/api/phone-keys", json={}).json()["token"]
    phone(new_client(), token, report(JAMIE))
    run_jobs()
    db.expire_all()
    doc = db.query(Document).one()
    assert doc.person_id == pid and doc.person_check == "mismatch"


def test_what_a_key_sends_waits_for_a_person(client, new_client, db):
    # even with the right name on it: a forged report never joins the charts by itself
    setup_alex(client)
    token = client.post("/api/phone-keys", json={}).json()["token"]
    phone(new_client(), token)
    run_jobs()
    db.expire_all()
    assert db.query(Document).one().status == "review"
    assert {r.status for r in db.query(LabResult)} == {"pending"}


def test_a_key_is_refused_before_its_file_is_read(client, new_client, db, monkeypatch):
    def not_this(*a, **k):
        raise AssertionError("read the body with no key")

    setup_alex(client)
    monkeypatch.setattr("starlette.requests.Request.form", not_this)
    assert phone(new_client(), "thp_wrong").status_code == 401


def test_a_session_alone_doesnt_open_the_keys_door(client, db):
    setup_alex(client)
    r = client.post("/api/phone/reports", files=[("files", ("a.pdf", report(), "application/pdf"))])
    assert r.status_code == 401 and db.query(Document).count() == 0


def test_a_phone_key_doesnt_open_the_mcp_server(client, new_client, db):
    setup_alex(client)
    token = client.post("/api/phone-keys", json={}).json()["token"]
    assert new_client().post("/mcp/", headers={"Authorization": f"Bearer {token}"}, json={}).status_code == 401


def test_too_big_by_what_it_says_and_by_what_it_sends(client, new_client, db, monkeypatch):
    setup_alex(client)
    token = client.post("/api/phone-keys", json={}).json()["token"]
    monkeypatch.setattr(phone_api, "MAX_BODY", 2000)
    r = phone(new_client(), token, report())  # Content-Length says so
    assert r.status_code == 413 and "50 MB" in r.text

    def chunks():
        for _ in range(4):
            yield b"x" * 1000

    r = new_client().post("/api/phone/reports", content=chunks(), headers={"Authorization": f"Bearer {token}", "Content-Type": "multipart/form-data; boundary=x"})
    assert r.status_code == 413  # no Content-Length to go by
    assert db.query(Document).count() == 0


def test_only_so_many_files_at_once(client, new_client, db):
    setup_alex(client)
    token = client.post("/api/phone-keys", json={}).json()["token"]
    files = [("files", (f"{i}.pdf", report(on=date(2026, 1, i + 1)), "application/pdf")) for i in range(phone_api.MAX_FILES + 1)]
    r = new_client().post("/api/phone/reports", headers={"Authorization": f"Bearer {token}"}, files=files)
    assert r.status_code == 422 and "one report at a time" in r.text and db.query(Document).count() == 0


def test_only_so_many_an_hour(client, new_client, db, monkeypatch):
    setup_alex(client)
    token = client.post("/api/phone-keys", json={}).json()["token"]
    monkeypatch.setattr(phone_api.key_uses, "limit", 2)
    c = new_client()
    assert phone(c, token, report(on=date(2026, 1, 1))).status_code == 200
    assert phone(c, token, report(on=date(2026, 1, 2))).status_code == 200
    r = phone(c, token, report(on=date(2026, 1, 3)))
    assert r.status_code == 429 and db.query(Document).count() == 2


def test_wrong_keys_are_told_to_stop_but_a_good_key_at_that_address_still_works(client, new_client, db):
    setup_alex(client)
    token = client.post("/api/phone-keys", json={}).json()["token"]
    c = new_client()
    for _ in range(phone_api.wrong_keys.limit):
        assert phone(c, "thp_wrong").status_code == 401
    assert phone(c, "thp_wrong").status_code == 429
    assert phone(c, token).status_code == 200


def test_a_key_takes_pdfs_and_photos_only(client, new_client, db):
    # a ZIP or a portal export can change a record without a review
    setup_alex(client)
    token = client.post("/api/phone-keys", json={}).json()["token"]
    for name, data in (("many.zip", b"PK\x03\x04 not really"), ("x.json", b'{"resourceType": "Bundle"}'), ("a.csv", b"a,b\n1,2\n"), ("what", b"nothing much")):
        r = new_client().post("/api/phone/reports", headers={"Authorization": f"Bearer {token}"}, files=[("files", (name, data, "application/octet-stream"))])
        assert r.status_code == 415 and "PDFs and photos" in r.text, name
    assert db.query(Document).count() == 0


def test_key_loses_what_the_account_loses(client, new_client, db):
    # it's the account's edit rights, as they are now, not as they were when the key was made
    pid = setup_alex(client)
    token = client.post("/api/phone-keys", json={}).json()["token"]
    acc = db.query(Account).one()
    db.get(Grant, (acc.id, uuid.UUID(pid))).role = Role.viewer
    db.commit()
    assert phone(new_client(), token).status_code == 403
    assert db.query(Document).count() == 0


def test_view_only_accounts_cant_make_a_key(client, db):
    pid = setup_alex(client)
    acc = db.query(Account).one()
    db.get(Grant, (acc.id, uuid.UUID(pid))).role = Role.viewer
    db.commit()
    assert client.post("/api/phone-keys", json={}).status_code == 403
    assert client.get("/api/phone-keys").json()["keys"] == []


def test_keys_need_a_session(new_client, client, db):
    setup_alex(client)
    kid = (client.post("/api/phone-keys", json={}), client.get("/api/phone-keys").json()["keys"][0]["id"])[1]
    c = new_client()
    assert c.get("/api/phone-keys").status_code == 401
    assert c.post("/api/phone-keys", json={}).status_code == 401
    assert c.delete(f"/api/phone-keys/{kid}").status_code == 401
    assert client.get("/api/phone-keys").json()["keys"]


def test_a_key_goes_with_its_account(client, new_client, db):
    setup_alex(client)
    token = client.post("/api/phone-keys", json={}).json()["token"]
    db.delete(db.query(Account).one())
    db.commit()
    assert phone(new_client(), token).status_code == 401


def test_a_long_name_is_refused_and_a_blank_one_gets_a_default(client, db):
    setup_alex(client)
    assert client.post("/api/phone-keys", json={"name": "x" * 61}).status_code == 422
    assert client.post("/api/phone-keys", json={"name": "   "}).status_code == 200
    assert db.query(PhoneKey).one().name == "My phone"


def test_changing_the_password_keeps_the_shortcut_working(client, new_client, db):
    # the key can't read anything, so a new password has nothing to protect it from;
    # a Shortcut that silently stopped would just lose reports
    setup_alex(client)
    token = client.post("/api/phone-keys", json={}).json()["token"]
    assert client.patch("/api/me", json={"password": "another long password", "current_password": PASSWORD}).status_code == 200
    assert phone(new_client(), token).status_code == 200
