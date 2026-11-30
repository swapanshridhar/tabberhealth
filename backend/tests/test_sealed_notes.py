"""Notes people write are encrypted in the database, and read back as written."""

from __future__ import annotations

import base64
import hashlib
from datetime import UTC, date, datetime

from conftest import make_person
from cryptography.fernet import Fernet
from sqlalchemy import text

from tabberhealth.config import get_settings
from tabberhealth.models import CheckIn, JournalEntry, Period, Question, Visit
from tabberhealth.sealed import PREFIX, UNREADABLE, unseal


def test_notes_are_encrypted_on_disk_and_plain_in_the_app(db):
    p = make_person(db)
    now = datetime.now(UTC)
    rows = [JournalEntry(person_id=p.id, at=now, text="SECRET journal"),
            CheckIn(person_id=p.id, at=now, day=date.today(), feeling=3, note="SECRET check-in"),
            Period(person_id=p.id, started_on=date.today(), note="SECRET period"),
            Visit(person_id=p.id, at=now, provider="Dr Demo", notes="SECRET visit"),
            Question(person_id=p.id, text="SECRET question")]
    db.add_all(rows)
    db.commit()
    for table, column in (("journal", "text"), ("checkin", "note"), ("period", "note"), ("visit", "notes"), ("question", "text")):
        raw = db.execute(text(f'SELECT "{column}" FROM "{table}"')).scalar()
        assert raw.startswith(PREFIX) and "SECRET" not in raw, table
    db.expire_all()
    assert [getattr(r, c) for r, c in zip(rows, ("text", "note", "note", "notes", "text"), strict=True)] == [
        "SECRET journal", "SECRET check-in", "SECRET period", "SECRET visit", "SECRET question"]


def test_a_note_from_before_and_a_missing_note_still_read(db):
    p = make_person(db)
    e = JournalEntry(person_id=p.id, at=datetime.now(UTC), text="x")
    v = Visit(person_id=p.id, at=datetime.now(UTC), provider="Dr Demo", notes=None)
    db.add_all([e, v])
    db.commit()
    db.execute(text("UPDATE journal SET text = 'written before encryption'"))
    db.commit()
    db.expire_all()
    assert e.text == "written before encryption" and v.notes is None


def test_a_note_whose_key_is_gone_says_so(db):
    p = make_person(db)
    e = JournalEntry(person_id=p.id, at=datetime.now(UTC), text="x")
    db.add(e)
    db.commit()
    db.execute(text(f"UPDATE journal SET text = '{PREFIX}not-what-this-key-wrote'"))
    db.commit()
    db.expire_all()
    assert e.text == UNREADABLE


def test_secrets_sealed_under_the_old_name_still_open(db):
    """The key's label keeps the app's old name: installs from before the rename depend on it."""
    box = Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"kinchart settings v1:" + get_settings().secret_key().encode()).digest()))
    assert unseal(PREFIX + box.encrypt(b"from before the rename").decode()) == "from before the rename"
