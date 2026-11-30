"""Recording a visit: the upload, the job that turns it into words, what's deleted, what the AI suggests and
that nothing is added until it's ticked. The speech-to-text server is a stand-in on 127.0.0.1 (fake_wyoming.py)."""

from __future__ import annotations

import io
import math
import shutil
import struct
import threading
import uuid
import wave
from datetime import UTC, datetime, timedelta

import pytest
from fake_wyoming import FakeWyoming
from sqlalchemy import func, select, text, update
from test_api import setup_alex
from test_cycle import _someone_with_access

from tabberhealth import jobs, visit_audio
from tabberhealth.ai import llm as llm_mod
from tabberhealth.ai.llm import save_config
from tabberhealth.config import get_settings
from tabberhealth.db import session_factory
from tabberhealth.models import Job, Question, Reminder, Role, Visit, VisitRecording
from tabberhealth.sealed import PREFIX

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg isn't installed here")


def wav(seconds: float = 2.0, rate: int = 44100) -> bytes:
    """A made-up recording: a quiet tone, in stereo at 44.1 kHz, so the job has something to convert."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(rate)
        frames = b"".join(struct.pack("<hh", s, s) for s in (int(3000 * math.sin(2 * math.pi * 440 * i / rate)) for i in range(int(seconds * rate))))
        w.writeframes(frames)
    return buf.getvalue()


@pytest.fixture(autouse=True)
def _no_audio_left():
    yield
    shutil.rmtree(visit_audio.audio_dir(), ignore_errors=True)  # the database is wiped after each test; this goes with it


@pytest.fixture
def stt(monkeypatch):
    with FakeWyoming() as fake:
        monkeypatch.setattr(get_settings(), "stt_url", fake.url)
        yield fake


def _visit(client, pid: str, days_ago: int = 0) -> str:
    at = (datetime.now(UTC) - timedelta(days=days_ago)).isoformat()
    return client.post(f"/api/people/{pid}/visits", json={"at": at, "provider": "Dr Morgan Demo", "specialty": "Cardiology"}).json()["id"]


def _upload(client, pid: str, vid: str, data: bytes | None = None, mime: str = "audio/wav"):
    return client.post(f"/api/people/{pid}/visits/{vid}/recordings", content=wav() if data is None else data, headers={"content-type": mime})


def _state(client, pid: str, vid: str) -> dict:
    return client.get(f"/api/people/{pid}/visits/{vid}/recording").json()


def _audio_files() -> list:
    d = visit_audio.audio_dir()
    return sorted(d.iterdir()) if d.exists() else []


def _due_now(db) -> None:
    db.execute(update(Job).values(run_after=func.now() - timedelta(seconds=1)))
    db.commit()


def _local_ai(db) -> None:
    save_config(db, {"provider": "server", "base_url": "http://127.0.0.1:9/v1", "model": "local-1"})


@pytest.fixture
def ai(monkeypatch):
    """The household's AI, answering with these suggestions; `asked` holds what it was sent."""
    asked: list[list[dict]] = []
    answer = {"items": [
        {"kind": "followup", "text": "Repeat cholesterol test", "in_days": 90},
        {"kind": "reminder", "text": "Book the eye check", "in_days": 30},
        {"kind": "question", "text": "Ask whether the new tablets can be taken at night", "in_days": None},
        {"kind": "question", "text": "Ask whether the new tablets can be taken at night", "in_days": None},  # twice: kept once
        {"kind": "advice", "text": "Not a kind there is", "in_days": None},
    ]}

    def json_(self, messages, schema, **kw):
        asked.append(messages)
        return answer

    monkeypatch.setattr(llm_mod.LLM, "json", json_)
    return asked


# ---------------------------------------------------------------- not set up


def test_without_a_speech_to_text_server_it_says_so_and_takes_nothing(client, db, monkeypatch):
    monkeypatch.setattr(get_settings(), "stt_url", "")
    pid = setup_alex(client)
    vid = _visit(client, pid)
    s = _state(client, pid, vid)
    assert s["stt"] == {"ready": False, "note": "Recording a visit isn't set up on this server."}
    r = _upload(client, pid, vid)
    assert r.status_code == 409 and r.json()["detail"] == "Recording a visit isn't set up on this server."
    assert _audio_files() == [] and db.scalar(select(func.count()).select_from(VisitRecording)) == 0


@pytest.mark.parametrize("url", ["http://whisper:10300", "tcp://8.8.8.8:10300"])
def test_an_address_it_cant_use_or_outside_the_network_isnt_used(client, monkeypatch, url):
    monkeypatch.setattr(get_settings(), "stt_url", url)
    pid = setup_alex(client)
    vid = _visit(client, pid)
    s = _state(client, pid, vid)["stt"]
    assert s["ready"] is False and s["note"].startswith("Recording a visit isn't set up on this server.")
    assert _upload(client, pid, vid).status_code == 409


# ---------------------------------------------------------------- the job


@needs_ffmpeg
def test_a_recording_becomes_words_on_the_visit_and_the_audio_is_deleted(client, db, stt):
    pid = setup_alex(client)
    vid = _visit(client, pid)
    s = _upload(client, pid, vid).json()
    assert [r["status"] for r in s["recordings"]] == ["queued"] and s["transcript"] is None
    assert len(_audio_files()) == 1
    assert jobs.run_one(db) is True
    s = _state(client, pid, vid)
    assert s["transcript"] == "Come back in three months for a repeat cholesterol test."
    assert s["recordings"][0]["status"] == "done" and s["recordings"][0]["seconds"] == 2
    assert _audio_files() == []  # never kept
    sent = stt.audio[0]
    assert sent["format"] == {"rate": 16000, "width": 2, "channels": 1} and sent["language"] == "en"
    assert abs(len(sent["pcm"]) - 2 * 16000 * 2) < 16000 * 2 * 0.1  # two seconds of 16 kHz mono, converted from stereo 44.1 kHz
    raw = db.execute(text("SELECT transcript FROM visit WHERE id = :v"), {"v": vid}).scalar()
    assert raw.startswith(PREFIX) and "cholesterol" not in raw  # sealed in the database
    # A second recording of the same visit adds to the words.
    stt.words = "And keep walking every day."
    _upload(client, pid, vid)
    jobs.run_one(db)
    assert _state(client, pid, vid)["transcript"].endswith("cholesterol test.\n\nAnd keep walking every day.")


@needs_ffmpeg
def test_iphone_and_chrome_recordings_are_read(client, db, stt, tmp_path):
    """Safari records MP4 with AAC; Chrome and Firefox record WebM with Opus."""
    import subprocess

    src = tmp_path / "in.wav"
    src.write_bytes(wav(1.5))
    pid = setup_alex(client)
    vid = _visit(client, pid)
    for ext, codec, mime in (("m4a", "aac", "audio/mp4"), ("webm", "libopus", "audio/webm;codecs=opus")):
        out = tmp_path / f"rec.{ext}"
        made = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-c:a", codec, str(out)], check=False)
        if made.returncode != 0:
            pytest.skip(f"this ffmpeg can't write {codec}")
        assert _upload(client, pid, vid, out.read_bytes(), mime).status_code == 200
        jobs.run_one(db)
        assert _state(client, pid, vid)["recordings"][0]["status"] == "done"
    assert len(stt.audio) == 2 and _audio_files() == []


def test_a_recording_that_cant_be_read_fails_at_once_and_is_deleted(client, db, stt):
    pid = setup_alex(client)
    vid = _visit(client, pid)
    _upload(client, pid, vid, b"this is not audio at all" * 100, "audio/webm")
    jobs.run_one(db)
    r = _state(client, pid, vid)["recordings"][0]
    assert r["status"] == "failed" and "couldn't be read" in r["error"]
    assert _audio_files() == [] and stt.connections == 0
    assert db.scalar(select(Job.status)) == "done"  # not tried again: it wouldn't help


@needs_ffmpeg
def test_failing_after_the_last_try_deletes_the_audio(client, db, monkeypatch):
    with FakeWyoming() as gone:
        port = gone.port
    monkeypatch.setattr(get_settings(), "stt_url", f"tcp://127.0.0.1:{port}")  # nothing listens there now
    pid = setup_alex(client)
    vid = _visit(client, pid)
    _upload(client, pid, vid)
    for n in range(1, jobs.MAX_ATTEMPTS + 1):
        _due_now(db)
        assert jobs.run_one(db) is True
        r = _state(client, pid, vid)["recordings"][0]
        if n < jobs.MAX_ATTEMPTS:
            assert r["status"] == "queued" and "try again" in r["error"]
            assert len(_audio_files()) == 1  # kept for the next try
    assert r["status"] == "failed" and "deleted" in r["error"]
    assert _audio_files() == []
    assert db.scalar(select(Job.status)) == "failed"


@needs_ffmpeg
def test_longer_than_an_hour_is_refused_plainly(client, db, stt, monkeypatch):
    monkeypatch.setattr(visit_audio, "MAX_SECONDS", 1)
    pid = setup_alex(client)
    vid = _visit(client, pid)
    _upload(client, pid, vid, wav(3))
    jobs.run_one(db)
    r = _state(client, pid, vid)["recordings"][0]
    assert r["status"] == "failed" and r["error"] == "This recording is longer than 60 minutes. Record up to an hour at a time."
    assert _audio_files() == [] and stt.connections == 0


def test_too_large_is_refused_and_nothing_is_kept(client, db, stt, monkeypatch):
    monkeypatch.setattr(visit_audio, "MAX_BYTES", 1000)
    pid = setup_alex(client)
    vid = _visit(client, pid)
    r = _upload(client, pid, vid, b"\x00" * 5000)
    assert r.status_code == 413 and "MB" in r.json()["detail"]
    assert _audio_files() == [] and db.scalar(select(func.count()).select_from(VisitRecording)) == 0
    assert _upload(client, pid, vid, b"", "audio/webm").status_code == 422
    assert _upload(client, pid, vid, b"%PDF-1.4", "application/pdf").status_code == 415
    assert _audio_files() == []


# ---------------------------------------------------------------- one at a time


@needs_ffmpeg
def test_transcriptions_run_one_at_a_time_however_many_workers(client, db, monkeypatch):
    monkeypatch.setattr(jobs, "BUSY_DELAY_S", 0)
    with FakeWyoming(delay=0.6) as fake:
        monkeypatch.setattr(get_settings(), "stt_url", fake.url)
        pid = setup_alex(client)
        vid = _visit(client, pid)
        for _ in range(3):
            _upload(client, pid, vid)

        def worker():
            with session_factory()() as s:
                for _ in range(400):
                    if s.scalar(select(func.count()).select_from(VisitRecording).where(VisitRecording.status.in_(["queued", "working"]))) == 0:
                        return
                    jobs.run_one(s)

        threads = [threading.Thread(target=worker) for _ in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(60)
        assert [r["status"] for r in _state(client, pid, vid)["recordings"]] == ["done"] * 3
        assert len(fake.audio) == 3 and fake.most_at_once == 1


def test_a_job_that_finds_the_server_in_use_waits_without_using_a_try(client, db, stt):
    pid = setup_alex(client)
    vid = _visit(client, pid)
    _upload(client, pid, vid)
    with visit_audio.one_at_a_time():  # another worker is transcribing
        assert jobs.run_one(db) is True
    job = db.scalar(select(Job))
    db.refresh(job)
    assert (job.status, job.attempts) == ("queued", 0)
    assert _state(client, pid, vid)["recordings"][0]["status"] == "queued" and stt.connections == 0
    assert len(_audio_files()) == 1


# ---------------------------------------------------------------- suggestions


@needs_ffmpeg
def test_suggestions_are_offered_and_nothing_is_added_until_ticked(client, db, stt, ai):
    pid = setup_alex(client)
    _local_ai(db)
    vid = _visit(client, pid, days_ago=1)
    _upload(client, pid, vid)
    jobs.run_one(db)
    assert "cholesterol" in ai[0][1]["content"]  # the words went to the household's own AI
    s = _state(client, pid, vid)["suggestions"]
    assert s["status"] == "done"
    items = s["items"]
    assert [(i["kind"], i["text"], i["added"]) for i in items] == [
        ("followup", "Repeat cholesterol test", False), ("reminder", "Book the eye check", False),
        ("question", "Ask whether the new tablets can be taken at night", False)]
    visit_day = datetime.now(UTC).astimezone().date() - timedelta(days=1)
    assert items[0]["due_on"] == (visit_day + timedelta(days=90)).isoformat() and items[2]["due_on"] is None
    # Suggested is not added.
    assert db.scalar(select(func.count()).select_from(Reminder)) == 0
    assert db.scalar(select(func.count()).select_from(Question)) == 0
    assert client.get(f"/api/people/{pid}/visits").json()["past"][0]["followups"] == []

    # Two ticked, one with its words changed; the reminder isn't.
    r = client.post(f"/api/people/{pid}/visits/{vid}/suggestions/add", json={"items": [
        {"id": items[0]["id"]}, {"id": items[2]["id"], "text": "Ask if the tablets can be taken at night"}]})
    assert r.status_code == 200 and r.json()["added"] == {"followups": 1, "reminders": 0, "questions": 1}
    v = client.get(f"/api/people/{pid}/visits").json()["past"][0]
    assert [(f["text"], f["due_on"]) for f in v["followups"]] == [("Repeat cholesterol test", items[0]["due_on"])]
    assert [r.text for r in db.scalars(select(Reminder))] == ["Repeat cholesterol test"]  # the follow-up's date set its reminder
    assert [(q.text, q.source) for q in db.scalars(select(Question))] == [("Ask if the tablets can be taken at night", "Visit with Dr Morgan Demo")]
    left = {i["kind"]: i["added"] for i in r.json()["suggestions"]["items"]}
    assert left == {"followup": True, "reminder": False, "question": True}
    # Ticking one again adds nothing twice.
    again = client.post(f"/api/people/{pid}/visits/{vid}/suggestions/add", json={"items": [{"id": items[0]["id"]}]}).json()
    assert again["added"] == {"followups": 0, "reminders": 0, "questions": 0}
    # A reminder needs a date.
    r = client.post(f"/api/people/{pid}/visits/{vid}/suggestions/add", json={"items": [{"id": items[1]["id"], "due_on": None}]})
    assert r.status_code == 422 and db.scalar(select(func.count()).select_from(Reminder)) == 1
    r = client.post(f"/api/people/{pid}/visits/{vid}/suggestions/add", json={"items": [{"id": items[1]["id"], "due_on": "2027-03-01"}]})
    assert r.json()["added"]["reminders"] == 1
    assert sorted(r.text for r in db.scalars(select(Reminder))) == ["Book the eye check", "Repeat cholesterol test"]
    raw = db.execute(text("SELECT suggestions FROM visit WHERE id = :v"), {"v": vid}).scalar()
    assert raw.startswith(PREFIX)


@needs_ffmpeg
def test_with_ai_local_only_an_outside_ai_is_never_sent_the_words(client, db, stt, ai, monkeypatch):
    pid = setup_alex(client)
    save_config(db, {"provider": "openai", "base_url": "https://8.8.8.8/v1", "api_key": "k", "model": "cloud-1"})
    monkeypatch.setattr(get_settings(), "ai_local_only", True)
    vid = _visit(client, pid)
    _upload(client, pid, vid)
    jobs.run_one(db)
    s = _state(client, pid, vid)
    assert s["transcript"] and s["suggestions"]["status"] == "no_ai" and s["suggestions"]["items"] == []
    assert ai == []  # nothing was sent anywhere


@needs_ffmpeg
def test_an_ai_outside_the_network_is_not_sent_the_words_either(client, db, stt, ai, monkeypatch):
    monkeypatch.setattr(get_settings(), "ai_local_only", False)
    pid = setup_alex(client)
    save_config(db, {"provider": "openai", "base_url": "https://8.8.8.8/v1", "api_key": "k", "model": "cloud-1"})
    vid = _visit(client, pid)
    _upload(client, pid, vid)
    jobs.run_one(db)
    s = _state(client, pid, vid)["suggestions"]
    assert s["status"] == "outside" and "outside your network" in s["note"]
    assert client.post(f"/api/people/{pid}/visits/{vid}/suggestions").json()["suggestions"]["status"] == "outside"
    assert ai == []


@needs_ffmpeg
def test_edited_words_are_kept_and_suggestions_can_be_asked_for_again(client, db, stt, ai):
    pid = setup_alex(client)
    _local_ai(db)
    vid = _visit(client, pid)
    _upload(client, pid, vid)
    jobs.run_one(db)
    first = _state(client, pid, vid)["suggestions"]["items"]
    client.post(f"/api/people/{pid}/visits/{vid}/suggestions/add", json={"items": [{"id": first[2]["id"]}]})
    r = client.put(f"/api/people/{pid}/visits/{vid}/transcript", json={"text": "  Come back in six months.  "})
    assert r.json()["transcript"] == "Come back in six months."
    again = client.post(f"/api/people/{pid}/visits/{vid}/suggestions").json()["suggestions"]["items"]
    assert ai[-1][1]["content"].endswith("Come back in six months.")
    assert again[0]["id"] == first[2]["id"] and again[0]["added"] is True  # what was added stays listed as added
    assert [i["added"] for i in again[1:]] == [False, False, False]
    assert db.scalar(select(func.count()).select_from(Question)) == 1


# ---------------------------------------------------------------- who may


@needs_ffmpeg
def test_viewers_read_the_words_and_only_editors_record_or_add(client, new_client, db, stt, ai):
    pid = setup_alex(client)
    _local_ai(db)
    vid = _visit(client, pid)
    _upload(client, pid, vid)
    jobs.run_one(db)
    viewer = _someone_with_access(new_client, db, pid, Role.viewer, False)
    s = viewer.get(f"/api/people/{pid}/visits/{vid}/recording").json()
    assert s["transcript"].startswith("Come back") and s["can_record"] is False and s["suggestions"] is None
    item = _state(client, pid, vid)["suggestions"]["items"][0]["id"]
    assert _upload(viewer, pid, vid).status_code == 404
    assert viewer.put(f"/api/people/{pid}/visits/{vid}/transcript", json={"text": "x"}).status_code == 404
    assert viewer.post(f"/api/people/{pid}/visits/{vid}/suggestions/add", json={"items": [{"id": item}]}).status_code == 404
    assert viewer.post(f"/api/people/{pid}/visits/{vid}/suggestions").status_code == 404
    assert db.scalar(select(func.count()).select_from(Reminder)) == 0
    emergency = _someone_with_access(new_client, db, pid, Role.emergency, False)
    assert emergency.get(f"/api/people/{pid}/visits/{vid}/recording").status_code == 404
    caregiver = _someone_with_access(new_client, db, pid, Role.caregiver, False)
    assert caregiver.get(f"/api/people/{pid}/visits/{vid}/recording").json()["can_record"] is True
    assert caregiver.get(f"/api/people/{pid}/visits/{uuid.uuid4()}/recording").status_code == 404


def test_a_visit_deleted_while_its_recording_waits_takes_the_audio_with_it(client, db, stt):
    pid = setup_alex(client)
    vid = _visit(client, pid)
    _upload(client, pid, vid)
    assert len(_audio_files()) == 1
    client.delete(f"/api/people/{pid}/visits/{vid}")
    assert _audio_files() == []
    assert jobs.run_one(db) is True and db.scalar(select(Job.status)) == "done"
    assert stt.connections == 0
    assert db.get(Visit, uuid.UUID(vid)) is None


def test_audio_left_behind_is_swept(db, tmp_path):
    import os
    import time

    d = visit_audio.audio_dir()
    d.mkdir(parents=True, exist_ok=True)
    old, new = d / f"{uuid.uuid4()}.part", d / str(uuid.uuid4())
    old.write_bytes(b"x")
    new.write_bytes(b"x")
    os.utime(old, (time.time() - 7200, time.time() - 7200))
    visit_audio.sweep(db)
    assert not old.exists() and new.exists()  # one still arriving may be anything up to an hour old
    new.unlink()
