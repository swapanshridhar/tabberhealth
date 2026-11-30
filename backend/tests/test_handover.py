"""Handing a record to the person it's about: only with their say, and with nothing left behind by accident."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

from conftest import PASSWORD
from sqlalchemy import select
from test_api import setup_alex

from tabberhealth.auth import hash_password
from tabberhealth.models import Account, AuditEvent, Grant, JournalEntry, Person, Role


def _account(db, name: str) -> Account:
    a = Account(email=f"{name}@example.com", display_name=name, password_hash=hash_password(PASSWORD))
    db.add(a)
    db.commit()
    return a


def _child(client, born=date(2008, 1, 1)) -> str:
    made = client.post("/api/people", json={"name": "Robin", "full_name": "Robin Example", "birth_date": born.isoformat()})
    assert made.status_code == 200, made.text
    return made.json()["id"]


def _in(new_client, a: Account):
    c = new_client()
    assert c.post("/api/login", json={"email": a.email, "password": PASSWORD}).status_code == 200
    return c


def _offer(client, pid: str, to: Account):
    return client.post(f"/api/people/{pid}/handover", json={"account_id": str(to.id)})


def test_nothing_changes_until_they_accept(client, new_client, db):
    setup_alex(client)
    pid = _child(client)
    robin = _account(db, "robin")
    assert client.get(f"/api/people/{pid}/access").json()["adult"] is True
    assert _offer(client, pid, robin).status_code == 200
    assert client.get(f"/api/people/{pid}/access").json()["handover"]["name"] == "robin"
    c = _in(new_client, robin)
    me = c.get("/api/me").json()
    assert me["handovers"][0]["person_id"] == pid and me["handovers"][0]["from"] == "Alex"
    assert not [p for p in me["people"] if p["id"] == pid]  # an offer shows nothing from the record
    assert c.get(f"/api/people/{pid}/journal").status_code in (403, 404)
    assert db.get(Grant, (robin.id, uuid.UUID(pid))) is None


def test_accepting_makes_it_theirs_and_ends_other_access(client, new_client, db):
    setup_alex(client)
    pid = _child(client)
    db.add(JournalEntry(person_id=uuid.UUID(pid), at=datetime.now(UTC), text="private", sensitive=True))
    robin = _account(db, "robin")
    _offer(client, pid, robin)
    c = _in(new_client, robin)
    assert [p["name"] for p in c.get(f"/api/handovers/{pid}").json()["people"]] == ["Alex"]
    assert c.post(f"/api/handovers/{pid}/accept", json={}).status_code == 200
    me = c.get("/api/me").json()
    assert [p for p in me["people"] if p["id"] == pid][0]["role"] == "self" and me["handovers"] == []
    assert c.get(f"/api/people/{pid}/journal").json()["entries"][0]["text"] == "private"  # everything comes with it
    assert client.get(f"/api/people/{pid}/journal").status_code in (403, 404)  # the parent's access ended
    db.expire_all()
    assert db.scalars(select(AuditEvent).where(AuditEvent.action == "handover.accept")).first()


def test_they_can_keep_someone_without_private_entries(client, new_client, db):
    setup_alex(client)
    pid = _child(client)
    parent = db.scalars(select(Grant).where(Grant.person_id == uuid.UUID(pid))).first().account_id
    robin = _account(db, "robin")
    _offer(client, pid, robin)
    c = _in(new_client, robin)
    assert c.post(f"/api/handovers/{pid}/accept", json={"keep": [{"account_id": str(parent), "role": "viewer"}]}).status_code == 200
    db.expire_all()
    g = db.get(Grant, (parent, uuid.UUID(pid)))
    assert g.role == Role.viewer and g.share_sensitive is False
    assert _offer(client, pid, robin).status_code in (403, 404)  # no longer theirs to give


def test_only_the_person_offered_can_answer_and_declining_changes_nothing(client, new_client, db):
    setup_alex(client)
    pid = _child(client)
    robin, other = _account(db, "robin"), _account(db, "other")
    _offer(client, pid, robin)
    o = _in(new_client, other)
    assert o.get(f"/api/handovers/{pid}").status_code == 404
    assert o.post(f"/api/handovers/{pid}/accept", json={}).status_code == 404
    c = _in(new_client, robin)
    assert c.post(f"/api/handovers/{pid}/accept", json={"keep": [{"account_id": str(other.id), "role": "self"}]}).status_code == 422
    assert c.post(f"/api/handovers/{pid}/decline").status_code == 200
    db.expire_all()
    assert db.get(Person, uuid.UUID(pid)).handover_to is None and db.get(Grant, (robin.id, uuid.UUID(pid))) is None
    assert c.post(f"/api/handovers/{pid}/accept", json={}).status_code == 404  # the offer has gone


def test_an_owned_record_cannot_be_offered(client, db):
    pid = setup_alex(client)
    assert _offer(client, pid, _account(db, "robin")).status_code == 409
    child = _child(client)
    me = client.get("/api/me").json()["id"]
    assert client.post(f"/api/people/{child}/handover", json={"account_id": me}).status_code == 422  # not to yourself
    assert client.delete(f"/api/people/{child}/handover").status_code == 200
