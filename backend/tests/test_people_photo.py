"""A person's photo: who may change it, who may see it, and that what's kept is only the picture."""

from __future__ import annotations

import io
import uuid

import pytest
from sqlalchemy import select
from test_api import setup_alex
from test_cycle import _someone_with_access
from test_upgrade import other_db  # noqa: F401  (a fixture)

from tabberhealth.api import people
from tabberhealth.ingest import storage
from tabberhealth.models import AuditEvent, Paper, Person, Role


def photo(colour=(200, 120, 60), size=(1600, 900), fmt="JPEG", **save) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", size, colour).save(buf, format=fmt, **save)
    return buf.getvalue()


def send(client, pid: str, data: bytes | None = None, name: str = "face.jpg"):
    return client.post(f"/api/people/{pid}/photo", files={"photo": (name, photo() if data is None else data, "application/octet-stream")})


def sha_of(db, pid: str) -> str | None:
    db.expire_all()
    return db.get(Person, uuid.UUID(pid)).photo_sha256


def me_person(client, pid: str) -> dict:
    return next(p for p in client.get("/api/me").json()["people"] if p["id"] == pid)


def test_add_replace_and_remove(client, db):
    pid = setup_alex(client)
    assert me_person(client, pid)["photo_url"] is None
    assert client.get(f"/api/people/{pid}/photo").status_code == 404
    r = send(client, pid)
    assert r.status_code == 200, r.text
    first = r.json()["photo_url"]
    assert first.startswith(f"/api/people/{pid}/photo?v=") and me_person(client, pid)["photo_url"] == first
    got = client.get(first)
    assert got.status_code == 200 and got.headers["content-type"] == "image/jpeg" and got.headers["cache-control"].startswith("private")
    old = sha_of(db, pid)
    assert storage.path_for(old).exists()

    second = send(client, pid, photo((10, 200, 90))).json()["photo_url"]
    assert second != first and client.get(second).content != got.content  # a new address, so no browser shows the old one
    assert not storage.path_for(old).exists()  # replaced, the old picture is really gone

    now = sha_of(db, pid)
    assert client.delete(f"/api/people/{pid}/photo").json()["photo_url"] is None
    assert sha_of(db, pid) is None and not storage.path_for(now).exists()
    assert client.get(f"/api/people/{pid}/photo").status_code == 404
    assert client.delete(f"/api/people/{pid}/photo").status_code == 200  # twice is once
    assert [e.detail["change"] for e in db.scalars(select(AuditEvent).where(AuditEvent.action == "person.photo").order_by(AuditEvent.at))] == ["set", "set", "remove"]


def test_only_a_small_upright_picture_is_kept_and_not_where_it_was_taken(client, db):
    from PIL import Image

    pid = setup_alex(client)
    exif = Image.Exif()
    exif[0x0112] = 6  # the camera was on its side
    exif[0x010F] = "A MADE UP CAMERA"
    gps = exif.get_ifd(0x8825)
    gps[2] = (37.0, 46.0, 30.0)
    original = photo(size=(1600, 900), exif=exif)
    assert b"MADE UP CAMERA" in original
    send(client, pid, original)
    kept = storage.read(sha_of(db, pid))
    img = Image.open(io.BytesIO(kept))
    assert img.size == (288, 512)  # turned upright and made small
    assert b"MADE UP CAMERA" not in kept and not img.getexif()


@pytest.mark.parametrize("name,data,status", [
    ("report.pdf", b"%PDF-1.7 a report", 415),
    ("notes.csv", b"a,b,c", 415),
    ("trick.svg", b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>", 415),
    ("broken.jpg", b"\xff\xd8\xff not really a picture", 415),
])
def test_what_isnt_a_photo_is_refused(client, db, name, data, status):
    pid = setup_alex(client)
    assert send(client, pid, data, name).status_code == status
    assert sha_of(db, pid) is None


def test_too_large_is_refused(client, db, monkeypatch):
    pid = setup_alex(client)
    monkeypatch.setattr(people, "MAX_PHOTO", 100)
    r = send(client, pid)
    assert r.status_code == 413 and "30 MB" in r.json()["detail"]
    assert sha_of(db, pid) is None


def test_who_may_see_and_change_it(client, new_client, db):
    pid = setup_alex(client)
    url = send(client, pid).json()["photo_url"]
    viewer = _someone_with_access(new_client, db, pid, Role.viewer, False)
    emergency = _someone_with_access(new_client, db, pid, Role.emergency, False)
    caregiver = _someone_with_access(new_client, db, pid, Role.caregiver, False)
    for who in (viewer, emergency, caregiver):
        assert who.get(url).status_code == 200
    for who in (viewer, emergency):
        assert send(who, pid, photo((1, 2, 3))).status_code == 404
        assert who.delete(f"/api/people/{pid}/photo").status_code == 404
    assert client.get(url).content == viewer.get(url).content  # unchanged by them
    assert send(caregiver, pid, photo((4, 5, 6))).status_code == 200

    sam = client.post("/api/people", json={"name": "Sam"}).json()["id"]
    send(client, sam, photo((9, 9, 9)))
    assert viewer.get(f"/api/people/{sam}/photo").status_code == 404  # not someone they can see
    assert new_client().get(url).status_code == 401  # never public


def test_seeing_a_photo_isnt_noted_as_opening_the_record(client, new_client, db):
    pid = setup_alex(client)
    url = send(client, pid).json()["photo_url"]
    em = _someone_with_access(new_client, db, pid, Role.emergency, False)
    em.get(url)
    db.expire_all()
    assert db.scalars(select(AuditEvent).where(AuditEvent.action == "record.view", AuditEvent.person_id == uuid.UUID(pid),
                                               AuditEvent.account_id != db.scalar(select(AuditEvent.account_id).where(AuditEvent.action == "person.photo")))).all() == []


def test_deleting_a_person_takes_their_photo_but_not_one_still_used(client, db):
    pid = setup_alex(client)
    sam = client.post("/api/people", json={"name": "Sam"}).json()["id"]
    twin = client.post("/api/people", json={"name": "Twin"}).json()["id"]
    send(client, sam)
    send(client, twin)  # the same picture for two people is one file
    sha = sha_of(db, sam)
    assert sha == sha_of(db, twin)
    assert client.delete(f"/api/people/{sam}").status_code == 200
    assert storage.path_for(sha).exists()
    assert client.delete(f"/api/people/{twin}").status_code == 200
    assert not storage.path_for(sha).exists()
    assert db.scalars(select(Paper)).all() == [] and db.get(Person, uuid.UUID(pid))


def test_a_photo_can_share_its_file_with_a_paper(client, db):
    from test_paperwork import add, on

    pid = setup_alex(client)
    on(client)
    send(client, pid)
    sha = sha_of(db, pid)
    kept = storage.read(sha)
    made = add(client, pid, files=[("same.jpg", kept)], dated_on="2026-01-01").json()
    assert client.delete(f"/api/people/{pid}/photo").status_code == 200
    assert storage.path_for(sha).exists()  # the paper still uses it
    assert client.delete(f"/api/people/{pid}/paperwork/{made['id']}").status_code == 200
    assert not storage.path_for(sha).exists()


def test_the_update_adds_the_column_and_can_be_undone(other_db):  # noqa: F811
    from alembic import command
    from sqlalchemy import create_engine, inspect

    from tabberhealth import upgrade

    upgrade.migrate(other_db, keep_copy=False)
    cfg = upgrade.config(other_db)
    e = create_engine(other_db)
    assert "photo_sha256" in {c["name"] for c in inspect(e).get_columns("person")}
    e.dispose()
    command.downgrade(cfg, "b5d2e8f1a374")  # the revision before this one
    e = create_engine(other_db)
    assert "photo_sha256" not in {c["name"] for c in inspect(e).get_columns("person")}
    e.dispose()
    command.upgrade(cfg, "head")
