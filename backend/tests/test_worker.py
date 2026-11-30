"""Reminders, notifications, backups, image types and MCP reachability:
the bug fixes from the pre-release review."""

from __future__ import annotations

import io
import subprocess
import tarfile
import uuid
from datetime import date, datetime

import httpx
import pyrage
import pytest
from conftest import make_person
from sqlalchemy import delete, select
from sqlalchemy.exc import OperationalError

from tabberhealth import backup, jobs, notify, worker
from tabberhealth.backup import run_backup, save_backup_settings
from tabberhealth.config import get_settings
from tabberhealth.db import session_factory
from tabberhealth.ingest import storage
from tabberhealth.ingest.pipeline import _prefers_dmy, _to_png
from tabberhealth.models import Document, DoseLog, Job, Medication, Person, Setting


@pytest.fixture
def sent(monkeypatch):
    out: list[dict] = []

    def post(url, **kw):
        out.append({"url": url, **kw})
        return httpx.Response(200)

    monkeypatch.setattr(notify, "_post", post)
    return out


def _med(db, times=("08:00", "21:00")):
    p = make_person(db)
    m = Medication(person_id=p.id, name="Atorvastatin", kind="rx", dose="10 mg", times=list(times), reminders=True,
                   started_on=date(2026, 1, 1))
    db.add(m)
    db.merge(Setting(key="general", value={"ntfy_url": "https://push.home.lan/meds", "ha_webhook": "http://ha.lan/api/webhook/x"}))
    db.commit()
    return p, m


def test_a_reminder_missed_while_busy_is_still_sent(db, sent):
    _med(db)
    db.merge(Setting(key="reminders_sent", value={"upto": "2026-11-04T07:30:00"}))
    db.commit()
    worker.send_reminders(db, datetime(2026, 11, 4, 8, 40))  # the worker was busy from 07:30 to 08:40
    ntfy, ha = sent
    assert ntfy["url"] == "https://push.home.lan/meds" and b"Atorvastatin 10 mg (due 08:00)" in ntfy["content"]
    assert ha["json"]["person"] == "Alex" and "Atorvastatin" in ha["json"]["message"]  # JSON for Home Assistant
    sent.clear()
    worker.send_reminders(db, datetime(2026, 11, 4, 8, 41))
    assert not sent  # each dose once


def test_taken_doses_and_stale_slots_are_skipped(db, sent):
    p, m = _med(db)
    db.add(DoseLog(medication_id=m.id, day=date(2026, 11, 4), slot="08:00", status="taken"))
    db.merge(Setting(key="reminders_sent", value={"upto": "2026-11-04T07:59:00"}))
    db.commit()
    worker.send_reminders(db, datetime(2026, 11, 4, 8, 0))
    assert not sent
    # down all day: a morning dose isn't announced at night, only what's within the last two hours
    db.merge(Setting(key="reminders_sent", value={"upto": "2026-11-03T22:00:00"}))
    db.commit()
    worker.send_reminders(db, datetime(2026, 11, 4, 21, 5))
    assert len(sent) == 2 and b"21:00" not in sent[0]["content"] and b"Atorvastatin" in sent[0]["content"]


def test_nightly_backup_is_tried_once(db, monkeypatch):
    calls = []
    monkeypatch.setattr(worker, "run_backup", lambda d: calls.append(1) or {"ok": False, "message": "disk full"})
    save_backup_settings(db, {"passphrase": "correct horse battery staple", "hour": 3})
    for minute in (0, 1, 30):
        worker.nightly(db, datetime(2026, 11, 4, 3, minute))
    assert calls == [1]


def _fake_pg_dump(monkeypatch):
    real = subprocess.run

    def run(cmd, *a, **kw):
        if cmd[0] == "pg_dump":
            kw["stdout"].write(b"FAKE DUMP")
            return subprocess.CompletedProcess(cmd, 0, b"", b"")
        return real(cmd, *a, **kw)

    monkeypatch.setattr(backup.subprocess, "run", run)


def _members(plain: bytes) -> set[str]:
    with tarfile.open(fileobj=io.BytesIO(plain)) as t:
        return set(t.getnames())


def test_backups_with_a_key_and_with_a_passphrase(db, monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "backup_dir", tmp_path / "backups")
    _fake_pg_dump(monkeypatch)
    sha = storage.store(b"%PDF a made-up report")
    ident = pyrage.x25519.Identity.generate()
    save_backup_settings(db, {"recipient": str(ident.to_public())})
    out = run_backup(db)
    assert out["ok"], out
    plain = pyrage.decrypt((tmp_path / "backups" / out["name"]).read_bytes(), [ident])
    assert {"database.dump", f"files/{sha[:2]}/{sha}"} <= _members(plain)
    db.merge(Setting(key="backup", value={}))
    save_backup_settings(db, {"passphrase": "correct horse battery staple"})
    out = run_backup(db)
    plain = pyrage.passphrase.decrypt((tmp_path / "backups" / out["name"]).read_bytes(), "correct horse battery staple")
    assert "database.dump" in _members(plain)
    assert not list(get_settings().data_dir.glob("backup-*"))  # the plain archive is cleaned up
    monkeypatch.setattr(backup, "PASSPHRASE_MAX", 10)
    assert "age key" in run_backup(db)["message"]  # too big for a passphrase: ask for a key, don't crash


def test_backup_now_is_queued(client):
    from test_api import setup_alex

    setup_alex(client)
    assert client.post("/api/backup/run").json()["ok"] is False  # nothing to encrypt with yet
    client.put("/api/settings/backup", json={"passphrase": "correct horse battery staple"})
    assert client.post("/api/backup/run").json().get("queued") is True


@pytest.mark.parametrize("fmt,mime", [("WEBP", "image/webp"), ("TIFF", "image/tiff"), ("HEIF", "image/heic")])
def test_photo_formats_are_recognised_and_read(fmt, mime):
    from PIL import Image
    from pillow_heif import register_heif_opener

    register_heif_opener()
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), "white").save(buf, format=fmt)
    data = buf.getvalue()
    assert storage.sniff_mime(data, "photo") == mime
    assert _to_png(data).startswith(b"\x89PNG")


def test_mcp_answers_clients_on_the_network(client):
    r = client.post("/mcp/", headers={"Host": "tabberhealth.home.lan"}, json={})
    assert r.status_code == 401  # asks for a token, instead of "421 Invalid Host header"


def test_american_reports_read_month_first():
    assert _prefers_dmy("Patient: EXAMPLE, ALEX  DOB: 02/03/1981\\nCollected: 03/09/2026") is True
    assert _prefers_dmy("2200 Harbor Point Drive, Riverton, CA 90000\\nCollected: 03/09/2026") is False
    assert _prefers_dmy("Collected: 03/09/2026  Ordering Physician: M. Demo") is False
    assert _prefers_dmy("Collected: 13/09/2026, Riverton, CA 90000") is True  # an unambiguous date wins


# ---------------------------------------------------------------- staying up


def test_a_failed_write_in_a_job_does_not_stop_the_job_loop(db):
    """A job that leaves the session needing a rollback used to take the worker down with it."""
    p = make_person(db)
    db.commit()

    @jobs.handler("fails_a_write")
    def fails(session, payload):
        session.add(Medication(person_id=uuid.uuid4(), name="nobody's", kind="rx"))
        session.flush()  # no such person

    job = jobs.enqueue(db, "fails_a_write", {})
    db.commit()
    assert jobs.run_one(db) is True
    db.refresh(job)
    assert job.status == "queued" and job.attempts == 1 and "foreign key" in job.error.lower()
    assert db.get(Person, p.id)


def test_a_job_removed_while_it_runs_is_fine(db):
    @jobs.handler("removes_itself")
    def removes(session, payload):
        session.execute(delete(Job).where(Job.kind == "removes_itself"))
        session.commit()

    @jobs.handler("removes_itself_and_fails")
    def removes_and_fails(session, payload):
        session.execute(delete(Job).where(Job.kind == "removes_itself_and_fails"))
        session.commit()
        raise RuntimeError("what it was for has gone")

    for kind in ("removes_itself", "removes_itself_and_fails"):
        jobs.enqueue(db, kind, {})
        db.commit()
        assert jobs.run_one(db) is True


def test_a_report_removed_while_it_is_read_does_not_fail_the_job(db, monkeypatch):
    from tabberhealth.ingest import pipeline
    from tabberhealth.ingest.uploads import add_document

    alex = make_person(db)
    doc = add_document(db, alex.id, b"%PDF-1.4 not really", "a.pdf")
    db.commit()
    doc_id = doc.id

    def gone(session, d):
        session.delete(d)
        session.commit()
        raise RuntimeError("the person and their reports were removed")

    monkeypatch.setattr(pipeline, "_process", gone)
    assert jobs.run_one(db) is True
    assert db.get(Document, doc_id) is None and db.scalar(select(Job)).status == "done"


def test_the_loop_carries_on_after_any_error(monkeypatch):
    def boom(db):
        raise OperationalError("select 1", {}, Exception("the database is restarting"))

    monkeypatch.setattr(worker, "run_one", boom)
    assert worker.work_once(session_factory()) is False  # logged, not raised


def test_a_job_that_keeps_stopping_the_worker_is_given_up_on(db):
    from tabberhealth.ingest.uploads import add_document

    alex = make_person(db)
    doc = add_document(db, alex.id, b"%PDF-1.4 a huge report", "a.pdf")
    db.commit()
    job = db.scalar(select(Job))
    for attempt in range(1, jobs.MAX_ATTEMPTS + 1):
        assert jobs.claim(db).id == job.id  # it runs, and the worker dies part way
        db.refresh(job)
        assert job.attempts == attempt
        jobs.recover_stuck(db)
        db.refresh(job)
    assert job.status == "failed" and jobs.claim(db) is None
    db.refresh(doc)
    assert doc.status == "failed" and "left unread" in doc.error


def test_a_job_is_due_by_the_databases_clock_not_the_apps(db, monkeypatch):
    # An app whose clock runs ahead of the database's would otherwise queue jobs that aren't due yet.
    from datetime import UTC, datetime, timedelta

    import tabberhealth.jobs as jobs_mod

    class Ahead(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz or UTC) + timedelta(minutes=5)

    monkeypatch.setattr(jobs_mod, "datetime", Ahead, raising=False)
    ran = []

    @jobs.handler("clock_check")
    def check(session, payload):
        ran.append(True)

    jobs.enqueue(db, "clock_check", {})
    db.commit()
    assert jobs.run_one(db) is True and ran
