"""Reminders on each login's own phone: a topic on the household's ntfy server,
sent only when both sides said yes, unnamed to the person's own login, and never
to emergency-only access. The household's address keeps getting everything, named."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from conftest import PASSWORD
from sqlalchemy import text

from tabberhealth import notify, worker
from tabberhealth.auth import hash_password
from tabberhealth.models import (
    Account,
    CheckIn,
    Document,
    Grant,
    LabResult,
    Medication,
    Person,
    Problem,
    Role,
    Setting,
)

HOUSEHOLD = "https://push.home.lan/family"
AT = datetime(2026, 11, 4, 8, 0)


class Posted(list):
    """Every message as it would leave: (address, title, text). Addresses in `fail` refuse to connect."""

    def __init__(self):
        super().__init__()
        self.fail: set[str] = set()


@pytest.fixture
def posted(monkeypatch):
    out = Posted()

    def post(url, **kw):
        if url in out.fail:
            raise httpx.ConnectError("refused")
        body = kw["content"].decode() if "content" in kw else kw["json"]["message"]
        out.append((url, (kw.get("headers") or {}).get("Title") or kw["json"]["title"], body))
        return httpx.Response(200)

    monkeypatch.setattr(notify, "_post", post)
    return out


def _account(db, name: str, admin: bool = False) -> Account:
    a = Account(email=f"{name.lower()}@example.com", display_name=name, password_hash=hash_password(PASSWORD), is_admin=admin)
    db.add(a)
    db.flush()
    return a


def _family(db, ntfy: str | None = HOUSEHOLD) -> dict:
    """Sam has their own login. Robin, a child, has none: Casey and Jordan look after them.
    Casey also looks after Sam, Jordan only views Sam's record, and Em has emergency-only access."""
    sam_p, robin = Person(name="Sam", full_name="Sam Placeholder"), Person(name="Robin", full_name="Robin Placeholder")
    db.add_all([sam_p, robin])
    db.flush()
    sam, casey, jordan, em = _account(db, "Sam", admin=True), _account(db, "Casey"), _account(db, "Jordan"), _account(db, "Em")
    db.add_all([Grant(account_id=sam.id, person_id=sam_p.id, role=Role.self_),
                Grant(account_id=casey.id, person_id=sam_p.id, role=Role.caregiver),
                Grant(account_id=jordan.id, person_id=sam_p.id, role=Role.viewer),
                Grant(account_id=em.id, person_id=sam_p.id, role=Role.emergency),
                Grant(account_id=casey.id, person_id=robin.id, role=Role.caregiver),
                Grant(account_id=jordan.id, person_id=robin.id, role=Role.caregiver)])
    for a in (sam, casey, jordan, em):
        a.ntfy_topic = f"{a.display_name.lower()}-reminders"
    if ntfy:
        db.merge(Setting(key="general", value={"ntfy_url": ntfy}))
    db.merge(Setting(key="reminders_sent", value={"upto": (AT - timedelta(minutes=1)).isoformat()}))
    db.commit()
    return {"sam": sam, "casey": casey, "jordan": jordan, "em": em, "sam_p": sam_p, "robin": robin}


def topic(name: str) -> str:
    return f"https://push.home.lan/{name}-reminders"


def _med(db, person, name="Metformin", dose="500 mg"):
    db.add(Medication(person_id=person.id, name=name, kind="rx", dose=dose, times=["08:00"], reminders=True,
                      started_on=date(2026, 1, 1)))
    db.commit()


def _grant(db, acc, person) -> Grant:
    return db.get(Grant, (acc.id, person.id))


def _signed_in(new_client, acc: Account):
    c = new_client()
    assert c.post("/api/login", json={"email": acc.email, "password": PASSWORD}).status_code == 200
    return c


def to(posted, url: str) -> list[str]:
    return [body for u, _, body in posted if u == url]


# ---------------------------------------------------------------- who gets them


def test_a_person_gets_their_own_by_default_and_nobody_else_does(db, posted):
    f = _family(db)
    _med(db, f["sam_p"])
    worker.send_reminders(db, AT)
    assert to(posted, HOUSEHOLD) == ["Sam: time for Metformin 500 mg"]  # the household's address, as before
    assert to(posted, topic("sam")) == ["Time for your Metformin 500 mg"]  # their own, with no name
    assert {u for u, _, _ in posted} == {HOUSEHOLD, topic("sam")}  # Casey, Jordan and Em asked for nothing


def test_it_takes_both_sides(db, posted):
    f = _family(db)
    _med(db, f["sam_p"])
    g = _grant(db, f["casey"], f["sam_p"])
    for wanted, allowed in ((True, False), (False, True), (None, True)):
        g.reminders_wanted, g.reminders_allowed = wanted, allowed
        db.merge(Setting(key="reminders_sent", value={"upto": (AT - timedelta(minutes=1)).isoformat()}))
        db.commit()
        posted.clear()
        worker.send_reminders(db, AT)
        assert not to(posted, topic("casey")), (wanted, allowed)
    g.reminders_wanted = True
    db.merge(Setting(key="reminders_sent", value={"upto": (AT - timedelta(minutes=1)).isoformat()}))
    db.commit()
    posted.clear()
    worker.send_reminders(db, AT)
    assert to(posted, topic("casey")) == ["Sam: time for Metformin 500 mg"]  # someone else's: named, as the household's


def test_own_record_switched_off_stops_them(db, posted):
    f = _family(db)
    _med(db, f["sam_p"])
    _grant(db, f["sam"], f["sam_p"]).reminders_wanted = False
    db.commit()
    worker.send_reminders(db, AT)
    assert not to(posted, topic("sam")) and to(posted, HOUSEHOLD)


def test_emergency_only_never_gets_them(db, posted):
    f = _family(db)
    _med(db, f["sam_p"])
    g = _grant(db, f["em"], f["sam_p"])
    g.reminders_wanted, g.reminders_allowed = True, True  # even if both were somehow set
    db.commit()
    worker.send_reminders(db, AT)
    assert not to(posted, topic("em"))


def test_no_household_ntfy_means_no_own_topics(db, posted):
    f = _family(db, ntfy=None)
    db.merge(Setting(key="general", value={"ha_webhook": "http://ha.lan/api/webhook/x"}))
    db.commit()
    _med(db, f["sam_p"])
    worker.send_reminders(db, AT)
    assert [u for u, _, _ in posted] == ["http://ha.lan/api/webhook/x"]


def test_a_topic_the_same_as_the_households_isnt_sent_twice(db, posted):
    f = _family(db)
    f["sam"].ntfy_topic = "family"
    db.commit()
    _med(db, f["sam_p"])
    worker.send_reminders(db, AT)
    assert posted == [(HOUSEHOLD, "Medicines", "Sam: time for Metformin 500 mg")]


def test_the_checkin_nudge_lists_only_their_people(db, posted):
    f = _family(db)
    for p in (f["sam_p"], f["robin"]):
        db.add(CheckIn(person_id=p.id, at=AT.replace(tzinfo=UTC) - timedelta(days=1), day=AT.date() - timedelta(days=1), feeling=4))
    g = _grant(db, f["casey"], f["robin"])
    g.reminders_wanted, g.reminders_allowed = True, True
    g = _grant(db, f["jordan"], f["sam_p"])
    g.reminders_wanted, g.reminders_allowed = True, True
    db.merge(Setting(key="general", value={"ntfy_url": HOUSEHOLD, "checkin_reminder": "20:00"}))
    db.commit()
    worker.checkin_reminder(db, AT.replace(hour=20))
    assert to(posted, HOUSEHOLD) == ["A 10-second check-in for Sam and Robin in TabberHealth."]
    assert to(posted, topic("sam")) == ["A 10-second check-in for you in TabberHealth."]
    assert to(posted, topic("casey")) == ["A 10-second check-in for Robin in TabberHealth."]
    assert to(posted, topic("jordan")) == ["A 10-second check-in for Sam in TabberHealth."]
    assert not to(posted, topic("em"))
    # their own and someone else's in one message
    db.add(Grant(account_id=f["sam"].id, person_id=f["robin"].id, role=Role.caregiver, reminders_wanted=True, reminders_allowed=True))
    db.merge(Setting(key="checkin_reminder_sent", value={}))
    db.commit()
    posted.clear()
    worker.checkin_reminder(db, AT.replace(hour=20))
    assert to(posted, topic("sam")) == ["A 10-second check-in for you and Robin in TabberHealth."]


def test_reports_ready_reach_the_allowed_logins_with_no_name(db, posted):
    f = _family(db)
    g = _grant(db, f["casey"], f["sam_p"])
    g.reminders_wanted, g.reminders_allowed = True, True
    d = Document(person_id=f["sam_p"].id, sha256="0" * 64, filename="sam-labs.pdf", mime="application/pdf", size=1, status="review")
    db.add(d)
    db.flush()
    db.add(LabResult(person_id=f["sam_p"].id, document_id=d.id, printed_name="LDL", value=158, status="pending"))
    db.commit()
    notify.reports_ready(db, f["sam_p"].id)
    assert sorted(u for u, _, _ in posted) == sorted([HOUSEHOLD, topic("sam"), topic("casey")])
    assert {body for _, _, body in posted} == {"1 value ready to review"}
    assert "Sam" not in repr(posted) and "158" not in repr(posted)


def test_one_login_failing_doesnt_stop_the_others(db, posted, caplog):
    f = _family(db)
    _med(db, f["sam_p"])
    for acc in (f["casey"], f["jordan"]):
        g = _grant(db, acc, f["sam_p"])
        g.reminders_wanted, g.reminders_allowed = True, True
    db.commit()
    posted.fail.add(topic("casey"))
    with caplog.at_level(logging.WARNING, logger="tabberhealth.notify"):
        worker.send_reminders(db, AT)
    assert to(posted, topic("sam")) and to(posted, topic("jordan")) and to(posted, HOUSEHOLD)
    p = db.query(Problem).filter_by(kind="notify_login_failed").one()
    assert p.resolved_at is None and "1 of 3" in p.message
    said = p.message + caplog.text
    for private in ("Sam", "Casey", "casey", "Metformin", "push.home.lan"):
        assert private not in said
    # next time it works: resolved
    posted.fail.clear()
    db.merge(Setting(key="reminders_sent", value={"upto": (AT - timedelta(minutes=1)).isoformat()}))
    db.commit()
    worker.send_reminders(db, AT)
    db.refresh(p)
    assert p.resolved_at is not None


# ---------------------------------------------------------------- the address


@pytest.mark.parametrize("household,expected", [
    ("https://push.home.lan/family", "https://push.home.lan/mine"),
    ("http://192.168.1.20:8080/family", "http://192.168.1.20:8080/mine"),
    ("https://home.example/ntfy/family", "https://home.example/ntfy/mine"),  # behind a proxy at /ntfy/
    ("https://push.home.lan", "https://push.home.lan/mine"),
])
def test_a_topic_goes_to_the_households_server(db, household, expected):
    db.merge(Setting(key="general", value={"ntfy_url": household}))
    db.commit()
    assert notify.login_url(db, "mine") == expected


def test_the_server_shown_carries_no_password(db):
    db.merge(Setting(key="general", value={"ntfy_url": "https://tabber:made-up@example.com:8443/family?auth=tok"}))
    db.commit()
    assert notify.server_shown(db) == "https://example.com:8443/"
    assert notify.login_url(db, "mine") == "https://tabber:made-up@example.com:8443/mine?auth=tok"  # but uses them


def test_a_login_sets_only_a_topic_name(db, new_client, posted):
    f = _family(db)
    c = _signed_in(new_client, f["casey"])
    for bad in ("https://elsewhere.example/steal", "elsewhere.example/steal", "../steal", "with space", "x" * 65, "ä", "a?b=c"):
        r = c.put("/api/me/reminders/topic", json={"topic": bad})
        assert r.status_code == 422, bad
        assert "letters, digits" in r.json()["detail"]
        assert c.post("/api/me/reminders/test", json={"topic": bad}).status_code == 422
    assert not posted  # nothing went anywhere
    r = c.put("/api/me/reminders/topic", json={"topic": "  casey-phone_2 "})
    assert r.status_code == 200 and r.json()["topic"] == "casey-phone_2" and r.json()["server"] == "https://push.home.lan/"
    db.refresh(f["casey"])
    assert f["casey"].ntfy_topic == "casey-phone_2"
    raw = db.execute(text("SELECT ntfy_topic FROM account WHERE id = :id"), {"id": f["casey"].id}).scalar()
    assert raw.startswith("sealed:") and "casey" not in raw  # stored encrypted
    assert c.post("/api/me/reminders/test", json={}).json() == {"ok": True}
    assert posted == [("https://push.home.lan/casey-phone_2", "TabberHealth", "A test from TabberHealth. Your reminders will arrive here.")]
    assert c.put("/api/me/reminders/topic", json={"topic": ""}).json()["topic"] == ""


def test_without_a_household_ntfy_a_topic_cant_be_set(db, new_client):
    f = _family(db, ntfy=None)
    c = _signed_in(new_client, f["casey"])
    assert c.get("/api/me/reminders").json()["server"] is None
    r = c.put("/api/me/reminders/topic", json={"topic": "casey"})
    assert r.status_code == 409 and "Settings → Notifications" in r.json()["detail"]


def test_what_a_login_sees_and_switches(db, new_client):
    f = _family(db)
    sam = _signed_in(new_client, f["sam"]).get("/api/me/reminders").json()
    assert [(p["name"], p["own"], p["on"], p["allowed"]) for p in sam["people"]] == [("Sam", True, True, True)]
    em = _signed_in(new_client, f["em"])
    assert em.get("/api/me/reminders").json()["people"] == []  # emergency-only: no switch at all
    assert em.put(f"/api/me/reminders/people/{f['sam_p'].id}", json={"on": True}).status_code == 404
    c = _signed_in(new_client, f["casey"])
    out = c.get("/api/me/reminders").json()
    # Both were added at the same moment, so they come by name.
    assert [(p["name"], p["own"], p["on"], p["allowed"]) for p in out["people"]] == [("Robin", False, False, False), ("Sam", False, False, False)]
    out = c.put(f"/api/me/reminders/people/{f['robin'].id}", json={"on": True}).json()
    assert {p["name"]: p["on"] for p in out["people"]} == {"Robin": True, "Sam": False}
    assert c.put(f"/api/me/reminders/people/{uuid.uuid4()}", json={"on": True}).status_code == 404


# ---------------------------------------------------------------- the owner's side


def _allow(c, person, acc, allowed=True):
    return c.put(f"/api/people/{person.id}/access/{acc.id}/reminders", json={"allowed": allowed})


def test_the_owner_allows_and_a_caregiver_of_theirs_cant(db, new_client):
    f = _family(db)
    sam, casey = _signed_in(new_client, f["sam"]), _signed_in(new_client, f["casey"])
    assert _allow(casey, f["sam_p"], f["casey"]).status_code == 403  # a caregiver can't allow themselves Sam's
    assert _allow(sam, f["sam_p"], f["casey"]).status_code == 200
    assert _grant(db, f["casey"], f["sam_p"]).reminders_allowed is True
    rows = {r["name"]: r["reminders_allowed"] for r in sam.get(f"/api/people/{f['sam_p'].id}/access").json()["access"]}
    assert rows["Casey"] is True and rows["Jordan"] is False
    assert _allow(sam, f["sam_p"], f["em"]).status_code == 409  # emergency-only: never
    assert _allow(sam, f["sam_p"], f["sam"]).status_code == 409  # their own is theirs to switch
    assert _allow(_signed_in(new_client, f["jordan"]), f["sam_p"], f["jordan"]).status_code == 404  # a viewer can't edit


def test_a_record_without_its_own_login_is_decided_by_a_caregiver(db, new_client, posted):
    f = _family(db)
    casey, jordan = _signed_in(new_client, f["casey"]), _signed_in(new_client, f["jordan"])
    assert _allow(jordan, f["robin"], f["casey"]).status_code == 200
    assert casey.put(f"/api/me/reminders/people/{f['robin'].id}", json={"on": True}).status_code == 200
    assert [p["allowed"] for p in casey.get("/api/me/reminders").json()["people"] if p["name"] == "Robin"] == [True]
    _med(db, f["robin"], name="Amoxicillin", dose="5 ml")
    worker.send_reminders(db, AT)
    assert to(posted, topic("casey")) == ["Robin: time for Amoxicillin 5 ml"]
    assert not to(posted, topic("jordan"))  # Jordan didn't ask


def test_becoming_emergency_only_or_a_new_owner_starts_again(db, new_client):
    f = _family(db)
    sam = _signed_in(new_client, f["sam"])
    _allow(sam, f["sam_p"], f["casey"])
    _grant(db, f["casey"], f["sam_p"]).reminders_wanted = True
    db.commit()
    assert sam.put(f"/api/people/{f['sam_p'].id}/access", json={"account_id": str(f["casey"].id), "role": "emergency"}).status_code == 200
    db.expire_all()
    g = _grant(db, f["casey"], f["sam_p"])
    assert (g.reminders_wanted, g.reminders_allowed) == (None, False)

    # Robin's record handed over to Robin's own new login: what caregivers allowed is the new owner's to say again
    robin_acc = _account(db, "RobinLogin")
    db.commit()
    jordan = _signed_in(new_client, f["jordan"])
    _allow(jordan, f["robin"], f["casey"])
    assert jordan.post(f"/api/people/{f['robin'].id}/handover", json={"account_id": str(robin_acc.id)}).status_code == 200
    robin = _signed_in(new_client, robin_acc)
    keep = [{"account_id": str(f["casey"].id), "role": "caregiver"}]
    assert robin.post(f"/api/handovers/{f['robin'].id}/accept", json={"keep": keep}).status_code == 200
    db.expire_all()
    assert _grant(db, f["casey"], f["robin"]).reminders_allowed is False
    assert [(p["own"], p["on"]) for p in robin.get("/api/me/reminders").json()["people"]] == [(True, True)]
