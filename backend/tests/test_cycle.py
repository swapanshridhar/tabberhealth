"""Cycle tracking: the arithmetic, and above all who can see it."""

from __future__ import annotations

import uuid
from datetime import date, timedelta

from conftest import PASSWORD, make_person
from test_api import setup_alex

from tabberhealth.ai.privacy import WITHHELD_TOOLS
from tabberhealth.ai.tools import Tools
from tabberhealth.cycle import lengths, summary
from tabberhealth.models import Account, Grant, Period, Person, Role

TODAY = date(2026, 11, 6)


def periods(*days_ago: int, **kw) -> list[Period]:
    return [Period(started_on=TODAY - timedelta(days=d), **kw) for d in days_ago]


def test_lengths_leave_out_long_gaps_and_keep_the_recent_ones():
    assert lengths(periods(0, 28, 58)) == [30, 28]
    assert lengths(periods(0, 200, 228)) == [28]  # 200 days is more likely periods not logged
    assert len(lengths(periods(*[28 * n for n in range(12)]))) == 6


def test_the_summary_says_nothing_until_there_are_enough():
    assert summary([], TODAY)["usual"] is None and summary([], TODAY)["last_started"] is None
    assert summary(periods(10, 38), TODAY)["usual"] is None  # one cycle says too little
    s = summary(periods(10, 38, 68), TODAY)
    assert (s["usual"], s["shortest"], s["longest"], s["cycles"]) == (29, 28, 30, 2)
    assert s["next_from"] == (TODAY + timedelta(days=18)).isoformat() and s["next_to"] == (TODAY + timedelta(days=20)).isoformat()


def test_ongoing_stops_at_the_end_or_after_ten_days():
    assert summary(periods(3), TODAY)["ongoing"] is True
    assert summary(periods(3, ended_on=TODAY), TODAY)["ongoing"] is False
    assert summary(periods(11), TODAY)["ongoing"] is False


def test_the_owner_can_log_edit_and_remove(client, db):
    pid = setup_alex(client)
    base = f"/api/people/{pid}/cycle"
    assert client.get(base).json() == {"allowed": True, "periods": [], "summary": summary([], date.today())}
    made = client.post(base, json={"started_on": date.today().isoformat(), "flow": "heavy", "note": "cramps"}).json()
    assert made["flow"] == "heavy"
    assert client.post(base, json={"started_on": date.today().isoformat()}).status_code == 409  # one a day
    assert client.post(base, json={"started_on": (date.today() + timedelta(days=5)).isoformat()}).status_code == 422
    assert client.post(base, json={"started_on": "2026-01-10", "ended_on": "2026-01-02"}).status_code == 422
    assert client.put(f"{base}/{made['id']}", json={"started_on": date.today().isoformat(), "ended_on": date.today().isoformat()}).json()["ended_on"]
    assert client.delete(f"{base}/{made['id']}").json() == {"ok": True}
    assert client.get(base).json()["periods"] == []
    assert client.delete(f"{base}/{uuid.uuid4()}").status_code == 404


def _someone_with_access(new_client, db, pid: str, role: Role, share: bool):
    from tabberhealth.auth import hash_password

    acc = Account(email=f"{uuid.uuid4().hex}@example.com", display_name="Family", password_hash=hash_password(PASSWORD))
    db.add(acc)
    db.flush()
    db.add(Grant(account_id=acc.id, person_id=uuid.UUID(pid), role=role, share_sensitive=share))
    db.commit()
    c = new_client()
    assert c.post("/api/login", json={"email": acc.email, "password": PASSWORD}).status_code == 200
    return c


def test_family_without_access_to_private_entries_sees_nothing(client, new_client, db):
    pid = setup_alex(client)
    base = f"/api/people/{pid}/cycle"
    made = client.post(base, json={"started_on": "2026-10-01"}).json()
    for role in (Role.caregiver, Role.viewer, Role.emergency):
        c = _someone_with_access(new_client, db, pid, role, False)
        assert c.get(base).json().get("allowed") is not True and "periods" not in c.get(base).json()  # not even whether there's anything
        assert c.post(base, json={"started_on": "2026-10-20"}).status_code in (403, 404)
        assert c.delete(f"{base}/{made['id']}").status_code in (403, 404)


def test_a_caregiver_given_access_can_see_and_log(client, new_client, db):
    pid = setup_alex(client)
    c = _someone_with_access(new_client, db, pid, Role.caregiver, True)
    assert c.post(f"/api/people/{pid}/cycle", json={"started_on": "2026-10-01"}).status_code == 200
    assert len(c.get(f"/api/people/{pid}/cycle").json()["periods"]) == 1


def test_ask_sees_it_only_with_access_and_never_outside_the_house(db):
    p: Person = make_person(db)
    db.add_all(periods(10, 38, 68, person_id=p.id, flow="light", note="private words"))
    db.commit()
    assert "cycle" in WITHHELD_TOOLS
    assert Tools(db, p, False).run("cycle", {}) == {"error": "private to this person"}
    out = Tools(db, p, True).run("cycle", {})
    assert len(out["periods"]) == 3 and out["periods"][0]["flow"] == "light" and "fertile" in out["note"]
    assert "private words" not in str(out)  # a note stays out of the AI's sight
