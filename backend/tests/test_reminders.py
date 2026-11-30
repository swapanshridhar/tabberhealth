"""The reminders list: everything a person has been told to come back to, whenever it falls, and what a scan's card says about it."""

from __future__ import annotations

import uuid
from datetime import date, timedelta

import pytest
from alembic import command
from conftest import make_person
from sqlalchemy import create_engine, select, text
from test_api import setup_alex
from test_cycle import _someone_with_access
from test_upgrade import other_db  # noqa: F401  (a fixture)

from tabberhealth import upgrade
from tabberhealth.ai.tools import Tools
from tabberhealth.models import Document, ImagingStudy, Reminder, Role
from tabberhealth.sealed import PREFIX, seal


def day(n: int) -> str:
    return (date.today() + timedelta(days=n)).isoformat()


def _add(client, pid: str, words: str = "Repeat lipid panel", due: int = 200, **more):
    return client.post(f"/api/people/{pid}/reminders", json={"text": words, "due_on": day(due), **more})


def test_all_of_them_are_listed_past_due_first_however_far_off(client):
    pid = setup_alex(client)
    late, soon, far, old = [_add(client, pid, w, n).json()["id"] for w, n in (("late", -3), ("soon", 2), ("far", 400), ("old", -900))]
    done = _add(client, pid, "finished", 10).json()["id"]
    today = _add(client, pid, "today", 0).json()["id"]
    assert client.post(f"/api/people/{pid}/reminders/{done}/done").json() == {"ok": True}
    got = client.get(f"/api/people/{pid}/reminders").json()
    assert [r["id"] for r in got["overdue"]] == [old, late]
    assert [r["id"] for r in got["upcoming"]] == [today, soon, far]
    assert [r["id"] for r in got["done"]] == [done]


def test_today_stays_within_60_days_and_counts_the_rest(client):
    pid = setup_alex(client)
    _add(client, pid, "at the edge", 60)
    _add(client, pid, "past the edge", 61)
    finished = _add(client, pid, "finished", 300).json()["id"]
    client.post(f"/api/people/{pid}/reminders/{finished}/done")
    got = client.get(f"/api/people/{pid}/today").json()
    assert [r["text"] for r in got["reminders"]] == ["at the edge"]
    assert got["reminders_later"] == 1


def test_change_its_words_and_date_finish_it_undo_it_and_delete_it(client):
    pid = setup_alex(client)
    base = f"/api/people/{pid}/reminders"
    rid = _add(client, pid).json()["id"]
    r = client.patch(f"{base}/{rid}", json={"text": "  Repeat it  ", "due_on": day(5)}).json()
    assert r["text"] == "Repeat it" and r["due_on"] == day(5) and r["done"] is False
    assert client.patch(f"{base}/{rid}", json={"done": True}).json()["done"] is True
    assert [x["id"] for x in client.get(base).json()["done"]] == [rid]
    r = client.patch(f"{base}/{rid}", json={"done": False}).json()
    assert r["done"] is False and r["text"] == "Repeat it"  # only what was sent changes
    assert [x["id"] for x in client.get(f"/api/people/{pid}/today").json()["reminders"]] == [rid]
    assert client.delete(f"{base}/{rid}").json() == {"ok": True}
    assert client.delete(f"{base}/{rid}").json() == {"ok": True}  # twice is the same as once
    assert client.get(base).json() == {"overdue": [], "upcoming": [], "done": []}
    assert client.patch(f"{base}/{rid}", json={"done": True}).status_code == 404


@pytest.mark.parametrize("body", [
    {"text": "", "due_on": "2027-01-01"},
    {"text": "   ", "due_on": "2027-01-01"},
    {"text": "x" * 301, "due_on": "2027-01-01"},
    {"text": "No date"},
    {"text": "Not a date", "due_on": "soon"},
    {"text": "A long marker", "due_on": "2027-01-01", "analyte": "x" * 61},
    {"text": "Not a scan", "due_on": "2027-01-01", "imaging_study_id": "nope"},
])
def test_bad_new_reminders_are_refused(client, body):
    pid = setup_alex(client)
    assert client.post(f"/api/people/{pid}/reminders", json=body).status_code == 422
    assert client.get(f"/api/people/{pid}/reminders").json()["upcoming"] == []


@pytest.mark.parametrize("body", [{"text": None}, {"due_on": None}, {"done": None}, {"text": " "}, {"text": "x" * 301}, {"due_on": "soon"}])
def test_bad_changes_are_refused_and_change_nothing(client, body):
    pid = setup_alex(client)
    made = _add(client, pid).json()
    assert client.patch(f"/api/people/{pid}/reminders/{made['id']}", json=body).status_code == 422
    assert client.get(f"/api/people/{pid}/reminders").json()["upcoming"][0]["text"] == made["text"]


def test_a_viewer_can_read_but_not_change(client, new_client, db):
    pid = setup_alex(client)
    base = f"/api/people/{pid}/reminders"
    rid = _add(client, pid, due=-1).json()["id"]
    v = _someone_with_access(new_client, db, pid, Role.viewer, False)
    assert v.get(base).json()["overdue"][0]["id"] == rid
    assert _add(v, pid).status_code == 404
    assert v.patch(f"{base}/{rid}", json={"text": "changed"}).status_code == 404
    assert v.patch(f"{base}/{rid}", json={"done": True}).status_code == 404
    assert v.post(f"{base}/{rid}/done").status_code == 404
    assert v.delete(f"{base}/{rid}").status_code == 404
    got = client.get(base).json()["overdue"]
    assert [(r["text"], r["done"]) for r in got] == [("Repeat lipid panel", False)]


def test_a_caregiver_can_change_and_a_stranger_cant_see(client, new_client, db):
    pid = setup_alex(client)
    base = f"/api/people/{pid}/reminders"
    rid = _add(client, pid).json()["id"]
    c = _someone_with_access(new_client, db, pid, Role.caregiver, False)
    assert c.patch(f"{base}/{rid}", json={"text": "changed"}).status_code == 200
    e = _someone_with_access(new_client, db, pid, Role.emergency, False)  # the emergency card, and nothing else
    assert e.get(base).status_code == 404
    assert e.delete(f"{base}/{rid}").status_code == 404
    assert client.get(base).json()["upcoming"][0]["text"] == "changed"


def test_one_persons_reminder_cant_be_reached_through_another(client, db):
    pid = setup_alex(client)
    rid = _add(client, pid).json()["id"]
    other = client.post("/api/people", json={"name": "Sam", "relationship": "child"})
    assert other.status_code == 200, other.text
    sam = other.json()["id"]
    assert client.patch(f"/api/people/{sam}/reminders/{rid}", json={"text": "changed"}).status_code == 404
    client.delete(f"/api/people/{sam}/reminders/{rid}")
    client.post(f"/api/people/{sam}/reminders/{rid}/done")
    got = client.get(f"/api/people/{pid}/reminders").json()["upcoming"]
    assert [(r["id"], r["text"], r["done"]) for r in got] == [(rid, "Repeat lipid panel", False)]
    # nor can a reminder be pinned on someone else's scan
    scan = client.post(f"/api/people/{pid}/imaging", json={"modality": "ct", "follow_up": "Review."}).json()["study"]["id"]
    assert _add(client, sam, imaging_study_id=scan).status_code == 404
    assert _add(client, pid, imaging_study_id=str(uuid.uuid4())).status_code == 404


def test_deleting_a_person_takes_their_reminders(client, db):
    pid = setup_alex(client)
    other = client.post("/api/people", json={"name": "Sam", "relationship": "child"}).json()["id"]
    client.post(f"/api/people/{other}/imaging", json={"modality": "ct", "studied_on": day(-10), "follow_up": "Repeat in 6 months."})
    _add(client, other)
    _add(client, pid)
    assert len(db.scalars(select(Reminder)).all()) == 3
    assert client.delete(f"/api/people/{other}").status_code == 200
    db.expire_all()
    assert [str(x.person_id) for x in db.scalars(select(Reminder))] == [pid]


def test_where_it_came_from(client, db):
    pid = setup_alex(client)
    base = f"/api/people/{pid}/reminders"
    scan = client.post(f"/api/people/{pid}/imaging", json={"modality": "mri", "body_part": "left knee", "studied_on": day(-10), "follow_up": "Repeat in 6 months."}).json()
    assert scan["reminder"]["imaging_study_id"] == scan["study"]["id"]
    _add(client, pid, "Retest LDL", 30, analyte="ldl")
    _add(client, pid, "Just because", 40)
    visit = client.post(f"/api/people/{pid}/visits", json={"at": "2026-01-02T10:00:00+00:00", "provider": "Dr Demo"}).json()
    fu = [{"text": "Repeat lipids", "due_on": day(50)}]
    assert client.patch(f"/api/people/{pid}/visits/{visit['id']}", json={"at": visit["at"], "provider": "Dr Demo", "followups": fu}).status_code == 200
    got = {r["text"]: r["source"] for r in client.get(base).json()["upcoming"]}
    assert got["Retest LDL"]["kind"] == "marker" and got["Retest LDL"]["id"] == "ldl" and "LDL" in got["Retest LDL"]["label"]
    assert got["Just because"] is None
    assert got["Repeat lipids"] == {"kind": "visit", "id": visit["id"], "label": "Dr Demo", "on": got["Repeat lipids"]["on"]}
    from_scan = next(v for k, v in got.items() if k.startswith("MRI"))
    assert from_scan == {"kind": "scan", "id": scan["study"]["id"], "label": "MRI · left knee", "on": day(-10)}
    # The scan goes; the reminder stays, and no longer claims it.
    assert client.delete(f"/api/people/{pid}/imaging/{scan['study']['id']}").status_code == 200
    db.expire_all()
    got = {r["text"]: r for r in client.get(base).json()["upcoming"]}
    left = next(v for k, v in got.items() if k.startswith("MRI"))
    assert left["source"] is None and left["imaging_study_id"] is None


def _visit_with_followup(client, pid: str) -> tuple[dict, str]:
    v = client.post(f"/api/people/{pid}/visits", json={"at": "2026-01-02T10:00:00+00:00", "provider": "Dr Demo"}).json()
    fu = [{"text": "Repeat lipids", "due_on": day(50)}, {"text": "No date on this one"}]
    v = client.patch(f"/api/people/{pid}/visits/{v['id']}", json={"at": v["at"], "provider": "Dr Demo", "followups": fu}).json()
    return v, v["followups"][0]["reminder_id"]


def test_a_visit_keeps_saying_what_its_reminder_says(client):
    pid = setup_alex(client)
    v, rid = _visit_with_followup(client, pid)
    assert client.patch(f"/api/people/{pid}/reminders/{rid}", json={"text": "Repeat lipids fasting", "due_on": day(70)}).status_code == 200
    f = client.get(f"/api/people/{pid}/visits").json()["past"][0]["followups"]
    assert f[0] == {"text": "Repeat lipids fasting", "due_on": day(70), "reminder_id": rid} and f[1] == {"text": "No date on this one"}


def test_deleting_a_visits_reminder_stays_deleted_when_the_visit_is_saved(client, db):
    pid = setup_alex(client)
    v, rid = _visit_with_followup(client, pid)
    assert client.delete(f"/api/people/{pid}/reminders/{rid}").status_code == 200
    f = client.get(f"/api/people/{pid}/visits").json()["past"][0]["followups"]
    assert f[0] == {"text": "Repeat lipids"}  # what the doctor asked for is still there, and doesn't say a reminder is set
    r = client.patch(f"/api/people/{pid}/visits/{v['id']}", json={"at": v["at"], "provider": "Dr Demo", "followups": f})
    assert r.status_code == 200
    db.expire_all()
    assert db.scalars(select(Reminder)).all() == []


def test_a_reminders_words_are_encrypted_in_the_database(client, db):
    pid = setup_alex(client)
    client.post(f"/api/people/{pid}/imaging", json={"modality": "ct", "studied_on": day(-10), "follow_up": "SECRET repeat in 6 months."})
    _add(client, pid, "SECRET typed")
    raws = db.execute(text("SELECT text FROM reminder")).scalars().all()
    assert len(raws) == 2 and all(r.startswith(PREFIX) and "SECRET" not in r for r in raws)
    assert sorted(r["text"] for r in client.get(f"/api/people/{pid}/reminders").json()["upcoming"]) == ["CT scan follow-up: SECRET repeat in 6 months.", "SECRET typed"]


# ---------------------------------------------------------------- on a scan's card


def _status(client, pid: str, study_id: str) -> dict | None:
    return next(s for s in client.get(f"/api/people/{pid}/imaging").json()["studies"] if s["id"] == study_id)["follow_up_status"]


def _scan(client, pid: str, **body) -> dict:
    return client.post(f"/api/people/{pid}/imaging", json={"modality": "ct", **body}).json()


def test_a_scan_with_a_reminder_points_to_it_and_shows_its_real_date(client):
    pid = setup_alex(client)
    made = _scan(client, pid, studied_on=day(-30), follow_up="Repeat CT in 6 months.")
    sid, rid = made["study"]["id"], made["reminder"]["id"]
    st = _status(client, pid, sid)
    assert st["state"] == "reminder" and st["reminder"]["id"] == rid and st["due_on"] == made["reminder"]["due_on"]
    client.patch(f"/api/people/{pid}/reminders/{rid}", json={"due_on": day(10), "done": True})
    st = _status(client, pid, sid)
    assert st["reminder"]["due_on"] == day(10) and st["reminder"]["done"] is True and st["due_on"] == made["reminder"]["due_on"]


def test_a_scan_with_no_reminder_says_why(client, db):
    pid = setup_alex(client)
    # No follow-up at all: nothing to say.
    assert _status(client, pid, _scan(client, pid, studied_on=day(-30), follow_up=None)["study"]["id"]) is None
    # No interval in the words.
    s = _scan(client, pid, studied_on=day(-30), follow_up="Orthopaedic review.")
    assert s["reminder"] is None and _status(client, pid, s["study"]["id"]) == {"state": "no_date", "due_on": None, "reminder": None}
    # An interval, but no scan date to count from.
    s = _scan(client, pid, follow_up="Repeat in 6 months.")
    assert s["reminder"] is None and _status(client, pid, s["study"]["id"]) == {"state": "no_scan_date", "due_on": None, "reminder": None}
    # Long past.
    s = _scan(client, pid, studied_on="2019-01-01", follow_up="Repeat in 6 months.")
    assert s["reminder"] is None and _status(client, pid, s["study"]["id"]) == {"state": "too_old", "due_on": "2019-07-01", "reminder": None}
    # Added to the scan after it was confirmed: nothing was set then.
    s = _scan(client, pid, studied_on=day(-30))
    body = {"modality": "ct", "studied_on": day(-30), "follow_up": "Repeat in 6 months."}
    assert client.put(f"/api/people/{pid}/imaging/{s['study']['id']}", json=body).status_code == 200
    st = _status(client, pid, s["study"]["id"])
    assert st["state"] == "not_set" and st["due_on"] and st["reminder"] is None
    # Waiting to be checked: not yet.
    p = db.get(ImagingStudy, uuid.UUID(s["study"]["id"]))
    p.status = "pending"
    db.commit()
    assert _status(client, pid, s["study"]["id"])["state"] == "to_check"
    assert client.get(f"/api/people/{pid}/reminders").json() == {"overdue": [], "upcoming": [], "done": []}


def test_a_deleted_reminder_isnt_implied_and_can_be_set_again_once(client):
    pid = setup_alex(client)
    made = _scan(client, pid, studied_on=day(-30), follow_up="Repeat CT in 6 months.")
    sid = made["study"]["id"]
    client.delete(f"/api/people/{pid}/reminders/{made['reminder']['id']}")
    assert _status(client, pid, sid)["state"] == "not_set"
    r = _add(client, pid, "Repeat the CT", 150, imaging_study_id=sid)
    assert r.status_code == 200 and r.json()["imaging_study_id"] == sid
    assert _status(client, pid, sid)["state"] == "reminder"
    assert _add(client, pid, "Repeat the CT", 150, imaging_study_id=sid).status_code == 409
    assert len(client.get(f"/api/people/{pid}/reminders").json()["upcoming"]) == 1


def test_confirming_twice_or_after_setting_one_by_hand_doesnt_double(client, db):
    pid = setup_alex(client)
    p = uuid.UUID(pid)
    d = Document(person_id=p, filename="ct.pdf", mime="application/pdf", size=1, kind="imaging", status="review", sha256="a" * 64, person_check="match")
    db.add(d)
    db.flush()
    s = ImagingStudy(person_id=p, document_id=d.id, modality="ct", studied_on=date.today() - timedelta(days=30), follow_up="Repeat in 6 months.", status="pending")
    h = ImagingStudy(person_id=p, modality="ct", studied_on=date.today() - timedelta(days=30), follow_up="Repeat in 3 months.", status="pending")
    db.add_all([s, h])
    db.commit()
    assert client.post(f"/api/people/{pid}/imaging/{s.id}/confirm").json()["reminder"]
    assert client.post(f"/api/people/{pid}/imaging/{s.id}/confirm").json()["reminder"] is None
    assert _add(client, pid, "By hand", 60, imaging_study_id=str(h.id)).status_code == 200
    assert client.post(f"/api/people/{pid}/imaging/{h.id}/confirm").json()["reminder"] is None
    assert len(db.scalars(select(Reminder)).all()) == 2


def test_a_scan_moved_to_someone_else_takes_its_reminder_along(client, db):
    pid = setup_alex(client)
    sam = client.post("/api/people", json={"name": "Sam", "relationship": "child"}).json()["id"]
    d = Document(person_id=uuid.UUID(pid), filename="ct.pdf", mime="application/pdf", size=1, kind="imaging", status="done", sha256="b" * 64, person_check="match")
    db.add(d)
    db.flush()
    s = ImagingStudy(person_id=d.person_id, document_id=d.id, modality="ct", studied_on=date.today() - timedelta(days=30), follow_up="Repeat in 6 months.", status="pending")
    db.add(s)
    db.commit()
    assert client.post(f"/api/people/{pid}/imaging/{s.id}/confirm").status_code == 200
    r = client.patch(f"/api/documents/{d.id}", json={"person_id": sam})
    assert r.status_code == 200, r.text
    assert client.get(f"/api/people/{pid}/reminders").json()["upcoming"] == []
    got = client.get(f"/api/people/{sam}/reminders").json()["upcoming"]
    assert len(got) == 1 and got[0]["source"]["id"] == str(s.id)


def test_ask_counts_from_the_report_and_doesnt_claim_a_reminder(db):
    """It knows what the report says, not what became of the reminder. Its note says the date is a sum, so that stays true when a reminder moves."""
    p = make_person(db)
    s = ImagingStudy(person_id=p.id, modality="ct", follow_up="Repeat CT in 6 months.", status="confirmed", studied_on=date(2026, 2, 20))
    db.add(s)
    db.flush()
    db.add(Reminder(person_id=p.id, text="Moved", due_on=date(2027, 1, 1), imaging_study_id=s.id))
    db.commit()
    got = Tools(db, p, False).run("imaging", {})
    assert got["studies"][0]["follow_up_counted"] == "2026-08-20" and "not on the report" in got["note"]
    assert "reminder" not in str(got).lower()


# ---------------------------------------------------------------- the migration


def test_the_update_links_old_reminders_to_their_scans_and_encrypts_them(other_db):  # noqa: F811
    upgrade.migrate(other_db, keep_copy=False)
    cfg = upgrade.config(other_db)
    command.downgrade(cfg, "b5e1c7a39d24")
    e = create_engine(other_db)
    p, twin, typed = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    with e.begin() as c:
        c.execute(text("insert into person (id, name, full_name, other_names, is_demo, color, created_at) "
                       "values (:id, 'Alex', 'Alex Example', '[]', false, '#4F46E5', now())"), {"id": p})
        for sid, on in ((uuid.uuid4(), "2026-01-10"), (twin, "2026-03-10")):  # the same words on two scans: the date tells them apart
            c.execute(text("insert into imaging_study (id, person_id, modality, studied_on, follow_up, status, not_on_page, created_at, updated_at) "
                           "values (:id, :p, 'ct', :on, :fu, 'confirmed', '[]', now(), now())"), {"id": sid, "p": p, "on": on, "fu": seal("Repeat in 6 months.")})
        for rid, words, due in ((uuid.uuid4(), "CT scan follow-up: Repeat in 6 months.", "2026-09-10"), (typed, "Typed by someone", "2026-09-10")):
            c.execute(text("insert into reminder (id, person_id, text, due_on, done, created_at) values (:id, :p, :t, :d, false, now())"),
                      {"id": rid, "p": p, "t": words, "d": due})
    command.upgrade(cfg, "head")
    with e.connect() as c:
        rows = {r.id: r for r in c.execute(text("select id, text, imaging_study_id from reminder")).all()}
    assert rows[typed].imaging_study_id is None and rows[typed].text.startswith(PREFIX)
    other = next(r for i, r in rows.items() if i != typed)
    assert other.imaging_study_id == twin and other.text.startswith(PREFIX)
    command.downgrade(cfg, "b5e1c7a39d24")
    with e.connect() as c:
        assert sorted(c.execute(text("select text from reminder")).scalars()) == ["CT scan follow-up: Repeat in 6 months.", "Typed by someone"]
    e.dispose()
