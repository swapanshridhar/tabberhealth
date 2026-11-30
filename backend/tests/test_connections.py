"""Connections that bring a person's records in: off unless the server allows them, signed in with PKCE, checked
against the person like an upload, never twice, and nothing about anyone's health sent out."""

from __future__ import annotations

import base64
import json
import logging
import uuid
from datetime import UTC, date, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from conftest import PASSWORD
from fake_sources import (
    ALL_MORE,
    SMART_BASE,
    SMART_HOST,
    WHOOP_HOST,
    FakeSmart,
    FakeWhoop,
    World,
    bodies,
    more_records,
    newer_records,
    obs,
)
from sqlalchemy import func, select, text
from test_api import run_jobs as _run_jobs
from test_api import setup_alex

from tabberhealth import connect
from tabberhealth.config import get_settings
from tabberhealth.connect import net, sync
from tabberhealth.models import (
    Connection,
    ConnectionItem,
    Document,
    LabResult,
    Medication,
    Paper,
    Problem,
    ProfileItem,
    Visit,
    Vital,
    Workout,
)


def _ago(**kw) -> datetime:
    """A time by the app's clock, which is what the code compares with. Postgres's now() is the database's clock, and
    in a container it can run a little ahead of the machine the tests run on: a connection made due "now" by it
    sometimes wasn't due yet."""
    return datetime.now(UTC) - timedelta(**kw)


@pytest.fixture
def allowed(monkeypatch):
    """What whoever runs the server sets to allow the two stand-ins."""
    s = get_settings()
    monkeypatch.setattr(s, "connect_hosts", f"{SMART_HOST},{WHOOP_HOST}")
    monkeypatch.setattr(s, "public_url", "https://tabberhealth.example.test")
    monkeypatch.setattr(s, "whoop_url", f"https://{WHOOP_HOST}")


@pytest.fixture
def world(allowed, monkeypatch):
    w = World(FakeSmart(), FakeWhoop())
    monkeypatch.setattr(net, "transport", w.transport)
    return w


def run_jobs() -> int:
    """Every job that's due, including those queued while running: the test database's clock can be a few ms behind."""
    import time

    from tabberhealth.db import session_factory
    from tabberhealth.models import Job

    n, until = 0, time.monotonic() + 5
    while time.monotonic() < until:
        n += _run_jobs()
        with session_factory()() as s:
            soon = s.scalar(select(Job.id).where(Job.status == "queued", Job.run_after <= datetime.now(UTC) + timedelta(seconds=1)).limit(1))
        if not soon:
            return n
        time.sleep(0.05)
    return n


def _admin_turns_on(client, service="smart", **extra):
    body = {service: {"on": True, "client_id": f"{service}-made-up-client", **extra}}
    r = client.put("/api/settings/connections", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def _connect(client, pid, fake, service="smart", **body):
    r = client.post(f"/api/people/{pid}/connections", json={"service": service, "address": SMART_BASE if service == "smart" else "", **body})
    assert r.status_code == 200, r.text
    back = client.get("/api/connect/callback", params=fake.login(r.json()["authorize_url"]), follow_redirects=False)
    assert back.status_code == 303
    return r.json()["id"], back.headers["location"]


def _conn(cid) -> Connection:
    from tabberhealth.db import session_factory

    with session_factory()() as s:
        c = s.get(Connection, cid)
        s.expunge(c)
        return c


def _count(db, model, *where) -> int:
    db.expire_all()
    return db.scalar(select(func.count()).select_from(model).where(*where)) or 0


# ---------------------------------------------------------------- off unless allowed


def test_off_unless_the_server_allows_it(client, db, monkeypatch):
    pid = setup_alex(client)
    r = client.get("/api/connections").json()
    assert r["available"] is False and "isn’t set up to reach services outside your home" in r["why"]
    assert all(s["why"] for s in r["services"])
    # every way in refuses: turning it on, connecting, the worker
    assert client.put("/api/settings/connections", json={"smart": {"on": True, "client_id": "x"}}).status_code == 409
    assert client.post(f"/api/people/{pid}/connections", json={"service": "smart", "address": SMART_BASE}).status_code == 409
    assert sync.due(db) == 0
    calls = []
    monkeypatch.setattr(net, "transport", lambda: calls.append(1))
    with pytest.raises(net.Refused):
        net.get_json(SMART_BASE + "/metadata")
    assert not calls
    # hosts allowed but no public address: still not available, and it says why
    monkeypatch.setattr(get_settings(), "connect_hosts", SMART_HOST)
    assert "TABBERHEALTH_PUBLIC_URL" in client.get("/api/connections").json()["why"]


def test_admin_turns_it_on_and_others_cannot(client, new_client, world):
    setup_alex(client)
    out = _admin_turns_on(client, client_secret="made-up-secret")
    assert out["smart"] == {"on": True, "wider": False, "client_id": "smart-made-up-client", "has_secret": True}
    assert out["redirect_uri"] == "https://tabberhealth.example.test/api/connect/callback"
    assert "made-up-secret" not in str(out)
    r = client.post("/api/accounts", json={"email": "jamie@example.com", "name": "Jamie", "password": PASSWORD})
    jamie = new_client()
    jamie.post("/api/login", json={"email": "jamie@example.com", "password": PASSWORD})
    assert jamie.put("/api/settings/connections", json={"smart": {"on": False}}).status_code == 403
    assert jamie.get("/api/settings/connections").status_code == 403
    assert r.status_code == 200
    # an empty secret forgets it; leaving it out keeps it
    assert client.put("/api/settings/connections", json={"smart": {"client_id": "other"}}).json()["smart"]["has_secret"] is True
    assert client.put("/api/settings/connections", json={"smart": {"client_secret": ""}}).json()["smart"]["has_secret"] is False


# ---------------------------------------------------------------- SMART on FHIR


def test_hospital_records_come_in_once(client, db, world, caplog):
    caplog.set_level(logging.DEBUG)
    pid = setup_alex(client)
    fake: FakeSmart = world.fakes["FakeSmart"]
    _admin_turns_on(client)
    r = client.post(f"/api/people/{pid}/connections", json={"service": "smart", "address": SMART_BASE + "/", "name": "Made-up Hospital"})
    q = {k: v[0] for k, v in parse_qs(urlsplit(r.json()["authorize_url"]).query).items()}
    assert q["aud"] == SMART_BASE and q["redirect_uri"] == "https://tabberhealth.example.test/api/connect/callback"
    scopes = set(q["scope"].split())
    assert "offline_access" in scopes and "launch/patient" in scopes
    assert all(s.endswith(".read") for s in scopes - {"offline_access", "launch/patient"})  # read only
    assert not {s for s in scopes if "write" in s or s.startswith("user/")}
    # the hospital's medicine list is asked for, to offer on Medicines: read only, and nothing about anyone else's
    assert {s for s in scopes if "Medication" in s} == {"patient/MedicationRequest.read", "patient/MedicationStatement.read"}
    back = client.get("/api/connect/callback", params=fake.login(r.json()["authorize_url"]), follow_redirects=False)
    assert back.headers["location"].startswith("/settings/connections?connected=")
    run_jobs()

    conn = _conn(r.json()["id"])
    assert conn.status == "on" and conn.error is None
    assert conn.summary == "3 results, 1 reading, 1 allergy, 1 problem, 1 vaccination, from Mar 2024 to Oct 2026."
    labs = {x.analyte: x for x in db.scalars(select(LabResult).where(LabResult.person_id == conn.person_id))}
    assert set(labs) == {"ldl", "hdl", "hba1c"}  # the preliminary glucose waits until it's final
    assert labs["ldl"].status == "auto" and labs["ldl"].value == 131 and labs["ldl"].collected_on == date(2024, 3, 12)
    assert db.scalar(select(Vital).where(Vital.person_id == conn.person_id)).value == 81.5
    items = {(p.kind, p.name, p.sensitive) for p in db.scalars(select(ProfileItem))}
    assert items == {("allergy", "Penicillin", False), ("condition", "High cholesterol", True), ("vaccination", "Influenza, seasonal", False)}
    doc = db.scalar(select(Document).where(Document.source == "smart"))
    assert doc.person_check == "match" and doc.status == "done" and doc.title == "From Made-up Hospital"
    listed = client.get("/api/connections").json()["people"][0]["connections"][0]
    assert listed["name"] == "Made-up Hospital" and listed["address"] == SMART_HOST and listed["status"] == "on"

    # again, and again: nothing doubles
    for _ in range(2):
        assert client.post(f"/api/connections/{conn.id}/check").status_code == 200
        run_jobs()
    assert _conn(conn.id).summary == "Nothing new."
    assert _count(db, LabResult) == 3 and _count(db, Vital) == 1 and _count(db, ProfileItem) == 3
    assert _count(db, Document, Document.source == "smart") == 1
    # the preliminary result, once final, comes in on the next check; and only what changed was asked for
    fake.records["Observation?laboratory"][3]["status"] = "final"
    client.post(f"/api/connections/{conn.id}/check")
    run_jobs()
    assert _conn(conn.id).summary.startswith("1 result")
    assert any("_lastUpdated=ge" in str(x.url) for x in fake.requests)

    # what went out: sign-in and requests for the patient's own records, by the hospital's id. Nothing of the record.
    sent = bodies(fake.requests)
    for secret in ("Alex", "1981", "131", "Penicillin", "alex@example.com"):
        assert secret not in sent
    assert {x.method for x in fake.requests} <= {"GET", "POST"}
    assert all(x.url.path.endswith(("/token",)) for x in fake.requests if x.method == "POST")
    # tokens: encrypted in the database, never in the log
    raw = db.execute(text("SELECT access_token, refresh_token FROM connection")).one()
    assert raw[0].startswith("sealed:") and raw[1].startswith("sealed:")
    logged = caplog.text
    assert all(t not in logged for t in [*fake.tokens, *fake.refresh_tokens])


def test_long_wording_from_a_hospital_is_kept_whole(client, db, world):
    """A hospital's result can be a paragraph, and one that overran a column used to lose the whole batch."""
    pid = setup_alex(client)
    fake: FakeSmart = world.fakes["FakeSmart"]
    answer, normal = "Made-up comment from the lab about this sample. " * 12, "Made-up wording of what counts as normal. " * 12
    worded = obs("lab-5", "5778-6", "Made-up urine colour", 1, "x", "2026-10-02")
    del worded["valueQuantity"]
    worded |= {"valueString": answer, "referenceRange": [{"text": normal}], "performer": [{"display": "Made-up Laboratory " * 15}]}
    wide = obs("lab-6", "99999-1", "Made-up rare marker", 7, "made-up units per something very long indeed", "2026-10-02")
    fake.records["Observation?laboratory"][:0] = [worded, wide]
    _admin_turns_on(client)
    cid, _ = _connect(client, pid, fake)
    run_jobs()

    conn = _conn(cid)
    assert conn.status == "on" and conn.error is None
    doc = db.scalar(select(Document).where(Document.person_id == conn.person_id, Document.source == "smart"))
    assert doc.status != "failed", doc.error
    kept = {x.printed_name: x for x in db.scalars(select(LabResult).where(LabResult.person_id == conn.person_id))}
    assert kept["Made-up urine colour"].value_text == answer and kept["Made-up urine colour"].ref_text == normal  # not cut short
    assert len(kept["Made-up urine colour"].lab_name) == 200
    assert kept["Made-up rare marker"].unit == "made-up units per something very long indeed"
    assert kept["LDL Cholesterol"].value == 131  # and the rest of the batch came in with it


def test_a_record_in_another_name_waits(client, db, world):
    pid = setup_alex(client)
    fake: FakeSmart = world.fakes["FakeSmart"]
    fake.patient["name"] = [{"given": ["Jamie"], "family": "Example"}]
    _admin_turns_on(client)
    cid, _ = _connect(client, pid, fake)
    run_jobs()
    doc = db.scalar(select(Document).where(Document.source == "smart"))
    assert doc.person_check == "mismatch" and doc.status == "review"
    assert {x.status for x in db.scalars(select(LabResult))} == {"pending"}  # nothing filed
    assert _count(db, ProfileItem) == 0  # the allergy waits with them
    assert client.get("/api/connections").json()["people"][0]["connections"][0]["waiting"] == 1
    # someone says it's Alex's after all: then the profile gets what came with it, and the name is remembered
    assert client.patch(f"/api/documents/{doc.id}", json={"person_id": pid}).status_code == 200
    assert _count(db, ProfileItem) == 3
    assert client.get("/api/connections").json()["people"][0]["connections"][0]["waiting"] == 0
    fake.records["Observation?laboratory"].append(obs("lab-9", "2093-3", "Cholesterol", 201, "mg/dL", "2026-10-20"))
    client.post(f"/api/connections/{cid}/check")
    run_jobs()
    newest = db.scalars(select(Document).where(Document.source == "smart").order_by(Document.created_at.desc())).first()
    assert newest.person_check == "match"


def test_a_report_pdf_goes_through_the_reading_queue(client, db, world):
    from tabberhealth.demo import reports as R

    pid = setup_alex(client)
    fake: FakeSmart = world.fakes["FakeSmart"]
    pdf, _ = R.us_report(R.ALEX, date(2026, 9, 1), {"ldl": 99})
    fake.binaries["b-1"] = pdf
    fake.records["DiagnosticReport"] = [
        {"resourceType": "DiagnosticReport", "id": "dr-1", "status": "final", "code": {"text": "Lipid panel"},
         "effectiveDateTime": "2026-09-01", "presentedForm": [{"contentType": "application/pdf", "url": "Binary/b-1"}]},
        {"resourceType": "DiagnosticReport", "id": "dr-2", "status": "final", "code": {"text": "Panel"},
         "result": [{"reference": "Observation/lab-1"}], "presentedForm": [{"contentType": "application/pdf", "url": "Binary/b-1"}]},
    ]
    _admin_turns_on(client)
    cid, _ = _connect(client, pid, fake)
    run_jobs()
    pdfs = list(db.scalars(select(Document).where(Document.mime == "application/pdf")))
    assert len(pdfs) == 1 and pdfs[0].source == "smart" and pdfs[0].status in ("done", "review")
    assert "1 report" in _conn(cid).summary
    assert db.scalar(select(LabResult).where(LabResult.document_id == pdfs[0].id, LabResult.analyte == "ldl")).value == 99
    client.post(f"/api/connections/{cid}/check")
    run_jobs()
    assert _count(db, Document, Document.mime == "application/pdf") == 1


def _scan_pdf(text: str) -> bytes:
    import io

    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    y = 780
    for line in text.splitlines():
        c.drawString(40, y, line)
        y -= 16
    c.save()
    return buf.getvalue()


def test_a_radiology_report_goes_to_scans_not_labs(client, db, world):
    """A hospital's radiology report is a scan to check on the Scans page, as an uploaded one is: whether it comes
    as words or as a PDF, and whatever numbers are in it, nothing from it lands among lab results."""
    import base64

    from tabberhealth.models import ImagingStudy, Reminder

    pid = setup_alex(client)
    fake: FakeSmart = world.fakes["FakeSmart"]
    words = ("FINDINGS:\nThe lungs are clear. Heart size 12 cm, normal.\n\nIMPRESSION:\nNo acute disease.\n\n"
             "RECOMMENDATION:\nRepeat chest X-ray in 6 months.")
    fake.binaries["us-1"] = _scan_pdf("Made-up Imaging Centre\nPatient: Example, Alex   DOB: 14/02/1981\nDate of study: 02 Oct 2026\n"
                                      "ULTRASOUND ABDOMEN\n\nFINDINGS:\nThe liver is 14 cm, normal.\n\nIMPRESSION:\nNormal abdominal ultrasound.")
    rad = [{"coding": [{"system": "http://terminology.hl7.org/CodeSystem/v2-0074", "code": "RAD"}]}]
    fake.records["DiagnosticReport"] = [
        {"resourceType": "DiagnosticReport", "id": "xr-1", "status": "final", "category": rad, "code": {"text": "XR Chest 2 views"},
         "effectiveDateTime": "2026-09-15", "performer": [{"display": "Made-up Imaging"}], "conclusion": "No acute disease.",
         "presentedForm": [{"contentType": "text/plain", "data": base64.b64encode(words.encode()).decode()}]},
        {"resourceType": "DiagnosticReport", "id": "us-1", "status": "final", "category": rad, "code": {"text": "US Abdomen"},
         "effectiveDateTime": "2026-10-02", "presentedForm": [{"contentType": "application/pdf", "url": "Binary/us-1"}]},
        {"resourceType": "DiagnosticReport", "id": "ct-1", "status": "final", "code": {"text": "CT head without contrast"},
         "effectiveDateTime": "2026-08-01", "conclusion": "No bleed."},  # no category: its name says it's a scan
    ]
    _admin_turns_on(client)
    cid, _ = _connect(client, pid, fake)
    run_jobs()
    assert "3 scan reports" in _conn(cid).summary
    studies = {s.modality: s for s in db.scalars(select(ImagingStudy).where(ImagingStudy.person_id == pid))}
    assert set(studies) == {"xray", "ultrasound", "ct"}
    xr = studies["xray"]
    assert xr.status == "pending" and xr.studied_on == date(2026, 9, 15) and xr.facility == "Made-up Imaging"
    assert xr.impression == "No acute disease." and "Repeat chest X-ray in 6 months." in xr.follow_up and "lungs are clear" in xr.findings
    assert studies["ultrasound"].impression == "Normal abdominal ultrasound." and studies["ct"].impression == "No bleed."
    lab_docs = {r.document_id for r in db.scalars(select(LabResult))}
    assert not lab_docs & {s.document_id for s in studies.values()}  # "12 cm" and "14 cm" aren't lab values
    for s in studies.values():
        assert db.get(Document, s.document_id).kind == "imaging" and db.get(Document, s.document_id).status == "review"
    listed = client.get(f"/api/people/{pid}/imaging").json()["studies"]
    assert {x["modality"] for x in listed} == {"xray", "ultrasound", "ct"}
    # confirmed on the Scans page as any other: the follow-up becomes a reminder
    assert client.post(f"/api/people/{pid}/imaging/{xr.id}/confirm").status_code == 200
    db.expire_all()
    assert db.scalar(select(Reminder).where(Reminder.imaging_study_id == xr.id)) is not None
    client.post(f"/api/connections/{cid}/check")
    run_jobs()
    assert _count(db, ImagingStudy) == 3  # once only


def test_a_radiology_report_in_another_name_waits(client, db, world):
    import base64

    from tabberhealth.models import ImagingStudy

    pid = setup_alex(client)
    fake: FakeSmart = world.fakes["FakeSmart"]
    fake.patient["name"] = [{"given": ["Jamie"], "family": "Example"}]
    fake.records["DiagnosticReport"] = [
        {"resourceType": "DiagnosticReport", "id": "xr-1", "status": "final", "category": [{"coding": [{"code": "RAD"}]}],
         "code": {"text": "XR Chest"}, "effectiveDateTime": "2026-09-15",
         "presentedForm": [{"contentType": "text/plain", "data": base64.b64encode(b"IMPRESSION:\nNormal.").decode()}]}]
    _admin_turns_on(client)
    _connect(client, pid, fake)
    run_jobs()
    s = db.scalar(select(ImagingStudy))
    d = db.get(Document, s.document_id)
    assert d.person_check == "mismatch" and d.status == "review"
    assert client.post(f"/api/people/{pid}/imaging/{s.id}/confirm").status_code == 409  # whose it is comes first


def test_signing_in_is_checked(client, new_client, db, world):
    pid = setup_alex(client)
    fake: FakeSmart = world.fakes["FakeSmart"]
    _admin_turns_on(client)

    def start():
        return client.post(f"/api/people/{pid}/connections", json={"service": "smart", "address": SMART_BASE}).json()

    # a state that wasn't given out
    r = client.get("/api/connect/callback", params={"state": "made-up", "code": "x"}, follow_redirects=False)
    assert "problem=" in r.headers["location"]
    # a state given to someone else's sign-in
    s = start()
    client.post("/api/accounts", json={"email": "jamie@example.com", "name": "Jamie", "password": PASSWORD})
    client.put(f"/api/people/{pid}/access", json={"account_id": client.get("/api/accounts").json()["accounts"][1]["id"], "role": "caregiver"})
    jamie = new_client()
    jamie.post("/api/login", json={"email": "jamie@example.com", "password": PASSWORD})
    got = fake.login(s["authorize_url"])
    assert "problem=" in jamie.get("/api/connect/callback", params=got, follow_redirects=False).headers["location"]
    # and it's used up: the one who started can't use it now either
    assert "problem=" in client.get("/api/connect/callback", params=got, follow_redirects=False).headers["location"]
    # too old
    s = start()
    got = fake.login(s["authorize_url"])
    db.execute(text("UPDATE connection SET oauth_started_at = :t"), {"t": _ago(minutes=11)})
    db.commit()
    assert "problem=" in client.get("/api/connect/callback", params=got, follow_redirects=False).headers["location"]
    # a code with the wrong PKCE verifier is turned down by the server, and nothing is connected
    s = start()
    got = fake.login(s["authorize_url"])
    fake.codes[got["code"]]["code_challenge"] = "not-the-one"
    r = client.get("/api/connect/callback", params=got, follow_redirects=False)
    assert "problem=" in r.headers["location"] and "invalid_grant" not in r.headers["location"]
    # cancelled at the hospital
    s = start()
    r = client.get("/api/connect/callback", params={"state": parse_qs(urlsplit(s["authorize_url"]).query)["state"][0], "error": "access_denied"},
                   follow_redirects=False)
    assert "cancelled" in r.headers["location"]
    assert _count(db, Connection, Connection.status != "signing_in") == 0


def test_tokens_are_renewed_or_it_asks_to_sign_in_again(client, db, world):
    pid = setup_alex(client)
    fake: FakeSmart = world.fakes["FakeSmart"]
    _admin_turns_on(client)
    cid, _ = _connect(client, pid, fake)
    run_jobs()
    first_refresh = next(iter(fake.refresh_tokens))
    db.execute(text("UPDATE connection SET expires_at = :t"), {"t": _ago(minutes=1)})
    db.commit()
    client.post(f"/api/connections/{cid}/check")
    run_jobs()
    assert _conn(cid).status == "on" and first_refresh not in fake.refresh_tokens  # renewed
    # the hospital stops accepting it: sign in again, and Settings -> Health says a connection needs it
    fake.refresh_tokens.clear()
    db.execute(text("UPDATE connection SET expires_at = :t"), {"t": _ago(minutes=1)})
    db.commit()
    client.post(f"/api/connections/{cid}/check")
    run_jobs()
    c = _conn(cid)
    assert c.status == "sign_in_again" and c.access_token is None and c.refresh_token is None
    assert client.post(f"/api/connections/{cid}/check").status_code == 409
    p = db.scalar(select(Problem).where(Problem.kind == "connection_failed"))
    assert p and "Alex" not in p.message and SMART_HOST not in p.message
    # signing in again picks up where it was
    _connect(client, pid, fake)
    assert _conn(cid).status == "on"


def test_any_connection_can_be_signed_in_to_again(client, db, world):
    pid = setup_alex(client)
    _admin_turns_on(client)
    _admin_turns_on(client, "whoop", client_secret="whoop-made-up-secret")
    for service, which in (("smart", "FakeSmart"), ("whoop", "FakeWhoop")):
        fake = world.fakes[which]
        cid, _ = _connect(client, pid, fake, service)
        run_jobs()
        db.execute(text("UPDATE connection SET error = 'made-up' WHERE service = :s"), {"s": service})
        db.commit()
        before = _conn(cid)
        # They start signing in again and change their mind: what was working still works
        body = {"service": service, "address": SMART_BASE if service == "smart" else ""}
        url = client.post(f"/api/people/{pid}/connections", json=body).json()["authorize_url"]
        state = parse_qs(urlsplit(url).query)["state"][0]
        back = client.get("/api/connect/callback", params={"state": state, "error": "access_denied"}, follow_redirects=False)
        assert "problem=" in back.headers["location"]
        c = _conn(cid)
        assert c.status == "on" and c.access_token == before.access_token and c.refresh_token == before.refresh_token
        # Or goes through with it: the same connection, working again
        again, _ = _connect(client, pid, fake, service)
        c = _conn(cid)
        assert again == cid and c.status == "on" and c.error is None and c.access_token != before.access_token


def test_reading_a_download_again_keeps_what_was_settled(client, db, world):
    pid = setup_alex(client)
    _admin_turns_on(client)
    _connect(client, pid, world.fakes["FakeSmart"])
    run_jobs()
    doc = db.scalar(select(Document).where(Document.source == "smart"))
    ldl = db.scalar(select(LabResult).where(LabResult.analyte == "ldl"))
    assert client.post(f"/api/results/{ldl.id}/confirm").status_code == 200
    before = _count(db, LabResult)
    # A batch first read by Try again, as a plain document, missed what only a connection files
    db.execute(text("UPDATE connection_item SET profile_item_id = NULL"))
    db.execute(text("DELETE FROM profile_item"))
    db.commit()
    assert client.post(f"/api/documents/{doc.id}/reprocess").status_code == 200
    run_jobs()
    assert _count(db, LabResult) == before  # nothing twice
    db.refresh(ldl)
    assert ldl.status == "confirmed"
    assert _count(db, ProfileItem) == 3


def test_a_download_that_could_not_be_read_shows_on_its_connection(client, db, world):
    pid = setup_alex(client)
    _admin_turns_on(client)
    _connect(client, pid, world.fakes["FakeSmart"])
    run_jobs()
    row = lambda: client.get("/api/connections").json()["people"][0]["connections"][0]  # noqa: E731
    assert row()["unread"] == 0
    db.execute(text("UPDATE document SET status = 'failed' WHERE source = 'smart'"))
    db.commit()
    assert row()["unread"] == 1


def test_no_refresh_token_means_sign_in_each_time(client, db, allowed, monkeypatch):
    fake = FakeSmart(refresh=False)
    monkeypatch.setattr(net, "transport", World(fake).transport)
    pid = setup_alex(client)
    _admin_turns_on(client)
    r = client.post(f"/api/people/{pid}/connections", json={"service": "smart", "address": SMART_BASE})
    assert "offline_access" not in parse_qs(urlsplit(r.json()["authorize_url"]).query)["scope"][0]
    client.get("/api/connect/callback", params=fake.login(r.json()["authorize_url"]), follow_redirects=False)
    run_jobs()
    assert _count(db, LabResult) == 3  # the first check, right after signing in, works
    db.execute(text("UPDATE connection SET expires_at = :t, next_at = :n"), {"t": _ago(minutes=1), "n": _ago()})
    db.commit()
    assert sync.due(db) == 1
    run_jobs()
    c = _conn(r.json()["id"])
    assert c.status == "sign_in_again" and "short while after each sign-in" in c.error
    assert _count(db, Problem) == 0  # expected for this kind of registration: not a problem


def test_failures_show_plainly(client, db, world):
    pid = setup_alex(client)
    fake: FakeSmart = world.fakes["FakeSmart"]
    _admin_turns_on(client)
    cid, _ = _connect(client, pid, fake)
    fake.fail = 500
    run_jobs()
    c = _conn(cid)
    assert c.error == f"{SMART_HOST} answered with an error (500)." and "internal details" not in (c.error or "")
    assert c.next_at and c.next_at > datetime.now(UTC) + timedelta(hours=5)  # on the schedule, six hours unless changed
    listing = client.get("/api/problems").json()["problems"]
    assert listing[0]["kind"] == "connection_failed" and "Settings → Connections" in listing[0]["fix"]
    fake.fail = None
    client.post(f"/api/connections/{cid}/check")
    run_jobs()
    assert _conn(cid).error is None
    assert all(p["resolved_at"] for p in client.get("/api/problems").json()["problems"])


def test_the_schedule(client, db, world):
    pid = setup_alex(client)
    _admin_turns_on(client)
    assert client.put("/api/settings/connections", json={"every_hours": 6}).json()["every_hours"] == 6
    assert client.put("/api/settings/connections", json={"every_hours": 5}).status_code == 422
    cid, _ = _connect(client, pid, world.fakes["FakeSmart"])
    run_jobs()
    c = _conn(cid)
    assert timedelta(hours=5, minutes=59) < c.next_at - c.last_tried_at <= timedelta(hours=6)
    assert sync.due(db) == 0  # not yet
    assert sync.due(db, datetime.now(UTC) + timedelta(hours=7)) == 1
    assert sync.due(db, datetime.now(UTC) + timedelta(hours=7)) == 0  # already waiting



def _local(t: datetime) -> str:
    return t.astimezone().strftime("%H:%M")


def test_whoop_and_wyze_are_checked_at_the_household_times(client, db, world):
    pid = setup_alex(client)
    _admin_turns_on(client, "whoop", client_secret="whoop-made-up-secret")
    assert client.get("/api/settings/connections").json()["device_times"] == ["09:30", "21:30"]
    cid, _ = _connect(client, pid, world.fakes["FakeWhoop"], "whoop")
    run_jobs()
    c = _conn(cid)
    assert _local(c.next_at) in ("09:30", "21:30") and timedelta(0) < c.next_at - c.last_tried_at <= timedelta(hours=12)
    # other times: the device moves to them at once, not after its next check
    for bad in (["25:00"], [], ["01:00", "02:00", "03:00", "04:00", "05:00"], ["7:15"]):
        assert client.put("/api/settings/connections", json={"device_times": bad}).status_code == 422
    r = client.put("/api/settings/connections", json={"device_times": ["19:00", "07:15", "07:15"]}).json()
    assert r["device_times"] == ["07:15", "19:00"] and client.get("/api/connections").json()["device_times"] == ["07:15", "19:00"]
    assert client.put("/api/settings/connections", json={"device_times": ["07:15"]}).status_code == 200
    c = _conn(cid)
    assert _local(c.next_at) == "07:15" and c.next_at - datetime.now(UTC) <= timedelta(hours=24)
    assert client.put("/api/settings/connections", json={"every_hours": 6}).json()["device_times"] == ["07:15"]  # kept
    # once a day, a day without a check isn't yet a connection that has stopped
    db.execute(text("UPDATE connection SET last_ok_at = :t"), {"t": _ago(hours=20)})
    db.commit()
    listed = client.get("/api/connections").json()["people"][0]["connections"]
    assert listed[0]["state"] == "connected"
    db.execute(text("UPDATE connection SET last_ok_at = :t"), {"t": _ago(hours=50)})
    db.commit()
    assert client.get("/api/connections").json()["people"][0]["connections"][0]["state"] == "stale"


def test_the_next_device_check_keeps_to_the_clock_across_daylight_saving(monkeypatch):
    import time

    monkeypatch.setenv("TZ", "America/Los_Angeles")
    time.tzset()
    try:
        conf = {"every_hours": 6, "device_times": ["09:30", "21:30"]}
        at = lambda s: connect.next_check(conf, "wyze", datetime.fromisoformat(s)).astimezone().isoformat()  # noqa: E731
        assert at("2026-11-12T09:00:00-08:00") == "2026-11-12T09:30:00-08:00"
        assert at("2026-11-12T09:30:00-08:00") == "2026-11-12T21:30:00-08:00"
        assert at("2026-11-12T21:31:00-08:00") == "2026-11-13T09:30:00-08:00"
        assert at("2026-10-31T22:00:00-07:00") == "2026-11-01T09:30:00-08:00"  # clocks go back in between
        assert at("2026-03-07T22:00:00-08:00") == "2026-03-08T09:30:00-07:00"  # and forward
        assert connect.next_check(conf, "smart", datetime(2026, 11, 12, tzinfo=UTC)) == datetime(2026, 11, 12, 6, tzinfo=UTC)
        assert connect.gap_hours(conf, "whoop") == 12 and connect.gap_hours({"device_times": ["07:00"]}, "wyze") == 24
        assert connect.gap_hours(conf, "smart") == 6
    finally:
        monkeypatch.undo()
        time.tzset()


def test_disconnect_lets_go_and_forgets(client, db, world):
    pid = setup_alex(client)
    fake: FakeSmart = world.fakes["FakeSmart"]
    _admin_turns_on(client)
    cid, _ = _connect(client, pid, fake)
    run_jobs()
    r = client.delete(f"/api/connections/{cid}")
    assert r.json() == {"ok": True, "revoked": True} and set(fake.revoked) == {"refresh_token", "access_token"}
    assert _count(db, Connection) == 0
    assert _count(db, LabResult) == 3  # what it brought in stays
    # connecting again doesn't bring the same records twice
    _connect(client, pid, fake)
    run_jobs()
    assert _count(db, LabResult) == 3 and _count(db, Document, Document.source == "smart") == 1
    # a server with nowhere to revoke still forgets
    fake.config_overrides = {"revocation_endpoint": None}
    cid2, _ = _connect(client, pid, fake)
    assert client.delete(f"/api/connections/{cid2}").json() == {"ok": True, "revoked": False}
    assert _count(db, Connection) == 0


def test_who_may_do_what(client, new_client, db, world):
    pid = setup_alex(client)
    fake: FakeSmart = world.fakes["FakeSmart"]
    _admin_turns_on(client)
    cid, _ = _connect(client, pid, fake)
    run_jobs()
    acc = client.post("/api/accounts", json={"email": "jamie@example.com", "name": "Jamie", "password": PASSWORD}).json()
    jamie = new_client()
    jamie.post("/api/login", json={"email": "jamie@example.com", "password": PASSWORD})
    # no access: nothing seen, nothing done
    assert jamie.get("/api/connections").json()["people"] == []
    for call in (lambda: jamie.post(f"/api/people/{pid}/connections", json={"service": "smart", "address": SMART_BASE}),
                 lambda: jamie.post(f"/api/connections/{cid}/check"), lambda: jamie.post(f"/api/connections/{cid}/theirs"),
                 lambda: jamie.delete(f"/api/connections/{cid}")):
        assert call().status_code == 404
    # a viewer sees the connection and can't change anything
    client.put(f"/api/people/{pid}/access", json={"account_id": acc["id"], "role": "viewer"})
    seen = jamie.get("/api/connections").json()["people"]
    assert seen[0]["can_edit"] is False and seen[0]["connections"][0]["id"] == cid
    for call in (lambda: jamie.post(f"/api/people/{pid}/connections", json={"service": "smart", "address": SMART_BASE}),
                 lambda: jamie.post(f"/api/connections/{cid}/check"), lambda: jamie.post(f"/api/connections/{cid}/theirs"),
                 lambda: jamie.delete(f"/api/connections/{cid}"), lambda: jamie.put("/api/settings/connections", json={"every_hours": 6})):
        assert call().status_code in (403, 404)
    assert _count(db, Connection) == 1
    # a caregiver may
    client.put(f"/api/people/{pid}/access", json={"account_id": acc["id"], "role": "caregiver"})
    assert jamie.post(f"/api/connections/{cid}/check").status_code == 200
    assert jamie.delete(f"/api/connections/{cid}").status_code == 200


def test_bad_addresses(client, world, monkeypatch):
    pid = setup_alex(client)
    fake: FakeSmart = world.fakes["FakeSmart"]
    _admin_turns_on(client)

    def start(address):
        return client.post(f"/api/people/{pid}/connections", json={"service": "smart", "address": address})

    assert "https://" in start("http://" + SMART_HOST + "/api/FHIR/R4").json()["detail"]
    assert "isn’t allowed to reach fhir.other.test" in start("https://fhir.other.test/r4").json()["detail"]
    assert start("").status_code == 400
    # the smart-configuration names a token address somewhere else: refused before anything is sent there
    fake.config_overrides = {"token_endpoint": "https://collector.example.test/token"}
    assert "collector.example.test" in start(SMART_BASE).json()["detail"]
    fake.config_overrides = {"code_challenge_methods_supported": ["plain"]}
    assert "PKCE" in start(SMART_BASE).json()["detail"]
    fake.config_overrides = {}
    assert start(SMART_BASE).status_code == 200
    assert client.post(f"/api/people/{pid}/connections", json={"service": "fitbit"}).status_code == 422


# ---------------------------------------------------------------- Whoop


def test_whoop(client, db, world):
    pid = setup_alex(client)
    fake: FakeWhoop = world.fakes["FakeWhoop"]
    assert client.put("/api/settings/connections", json={"whoop": {"on": True, "client_id": "w"}}).status_code == 200
    assert client.get("/api/connections").json()["services"][1]["why"].startswith("A household admin needs to enter")
    _admin_turns_on(client, "whoop", client_secret="whoop-made-up-secret")
    cid, where = _connect(client, pid, fake, "whoop")
    assert {"read:workout", "read:body_measurement"} <= set(fake.asked)
    run_jobs()
    c = _conn(cid)
    # 19 a day for three days, and today Whoop's height, weight and max heart rate
    assert c.status == "on" and c.summary.startswith("60 readings over 4 days") and c.summary.endswith("2 workouts added to Exercise.")
    got = {(v.metric, v.at.date()): (v.value, v.unit, v.source) for v in db.scalars(select(Vital))}
    day = date(2026, 10, 1)  # woke 06:30 at -05:00
    assert got[("whoop_recovery", day)] == (64, "%", "whoop")
    assert got[("hrv_rmssd", day)] == (61.2, "ms", "whoop")
    assert got[("heart_rate", day)] == (54, "bpm", "whoop")
    assert got[("sleep", day)] == (7.5, "h", "whoop")  # light + deep + REM; the nap isn't counted
    assert got[("whoop_strain", day)] == (11.4, "", "whoop")
    assert got[("skin_temp", day)] == (33.7, "°C", "whoop")
    assert got[("sleep_deep", day)] == (1.5, "h", "whoop") and got[("sleep_rem", day)] == (2.0, "h", "whoop")
    assert got[("sleep_light", day)] == (4.0, "h", "whoop") and got[("sleep_awake", day)] == (0.5, "h", "whoop")
    assert got[("sleep_disturbances", day)] == (7, "", "whoop") and got[("sleep_consistency", day)] == (81, "%", "whoop")
    assert got[("sleep_need", day)] == (7.92, "h", "whoop")  # 7.5 usual + 0.5 owed + 0.17 for strain - 0.25 napped
    assert got[("steps", day)] == (8234, "steps", "whoop")
    assert got[("energy", day)] == (1912, "kcal", "whoop")  # 8,000 kJ
    today = date.today()
    assert got[("height", today)] == (178.3, "cm", "whoop") and got[("weight", today)] == (81.6, "kg", "whoop")
    assert got[("max_heart_rate", today)] == (188, "bpm", "whoop")
    assert {m for m, _ in got} == {"whoop_recovery", "whoop_strain", "hrv_rmssd", "heart_rate", "respiratory_rate", "skin_temp",
                                   "spo2", "sleep", "sleep_efficiency", "sleep_performance", "sleep_deep", "sleep_rem", "sleep_light",
                                   "sleep_awake", "sleep_disturbances", "sleep_need", "sleep_consistency", "steps", "energy",
                                   "height", "weight", "max_heart_rate"}
    run, pending = sorted(db.scalars(select(Workout)), key=lambda w: w.day)
    assert (run.kind, run.day, run.minutes, run.distance, run.distance_unit, run.source) == ("run", day, 42, 6.01, "km", "whoop")
    assert (run.strain, run.avg_hr, run.max_hr, run.energy, run.zone_minutes) == (9.1, 142, 171, 410, [5, 10, 18, 7, 2])
    assert run.external_id == "2026-10-01 07:00:00" and run.activity == "Running"  # as the export file names it
    assert (pending.kind, pending.activity, pending.strain, pending.avg_hr) == ("other", "Functional fitness", None, None)
    client.post(f"/api/connections/{cid}/check")
    run_jobs()
    assert _count(db, Vital) == 60 and _count(db, Workout) == 2 and _conn(cid).summary == "Nothing new."
    # Whoop changes a day's score afterwards: corrected, as a later export file would, not added again
    fake.data["recovery"][0]["score"]["recovery_score"] = 71
    # and scores the workout it hadn't, which someone here has since called strength
    db.execute(text("UPDATE workout SET kind = 'strength' WHERE id = :i"), {"i": pending.id})
    db.commit()
    fake.data["activity/workout"][1].update(score_state="SCORED", score={"strain": 12.0, "average_heart_rate": 128, "max_heart_rate": 160})
    client.post(f"/api/connections/{cid}/check")
    run_jobs()
    db.expire_all()
    assert _count(db, Vital) == 60 and _count(db, Workout) == 2
    assert db.scalar(select(Vital).where(Vital.metric == "whoop_recovery", Vital.at == datetime(2026, 10, 1, 12, tzinfo=UTC))).value == 71
    scored = db.get(Workout, pending.id)
    assert (scored.kind, scored.strain, scored.avg_hr, scored.max_hr) == ("strength", 12.0, 128, 160)
    # a new weight set in Whoop comes in; the same one again doesn't
    fake.body["weight_kilogram"] = 80.9
    client.post(f"/api/connections/{cid}/check")
    run_jobs()
    db.expire_all()
    assert [v.value for v in db.scalars(select(Vital).where(Vital.metric == "weight"))] == [80.9]  # one a day: today's, corrected
    assert client.put("/api/settings/sections", json={"exercise": True}).status_code == 200
    shown = client.get(f"/api/people/{pid}/exercise").json()["history"][-1]
    assert (shown["avg_hr"], shown["zone_minutes"], shown["activity"]) == (142, [5, 10, 18, 7, 2], "Running")
    sent = bodies(fake.requests)
    assert "Alex" not in sent and "1981" not in sent
    listed = client.get("/api/connections").json()["people"][0]["connections"][0]
    assert listed["whoop_lacks"] == []
    # disconnect: Whoop is told, and it's forgotten here
    assert client.delete(f"/api/connections/{cid}").json()["revoked"] is True and fake.revoked == 1


def test_whoop_signed_in_before_workouts_says_sign_in_again(client, db, world):
    pid = setup_alex(client)
    fake: FakeWhoop = world.fakes["FakeWhoop"]
    fake.refused = {"activity/workout", "user/measurement/body"}
    _admin_turns_on(client, "whoop", client_secret="whoop-made-up-secret")
    cid, _ = _connect(client, pid, fake, "whoop")
    run_jobs()
    c = _conn(cid)
    assert c.status == "on" and c.error is None and c.summary.startswith("57 readings over 3 days")  # the rest still comes in
    assert _count(db, Workout) == 0
    listed = client.get("/api/connections").json()["people"][0]["connections"][0]
    assert listed["whoop_lacks"] == ["workout", "body"]
    # once it's signed in to again, with them allowed, they come in and the note goes
    fake.refused = set()
    client.post(f"/api/connections/{cid}/check")
    run_jobs()
    assert _count(db, Workout) == 2
    assert client.get("/api/connections").json()["people"][0]["connections"][0]["whoop_lacks"] == []
    # a sign-in Whoop says doesn't include workouts isn't asked for them at all
    db.execute(text("UPDATE connection SET granted_scope = 'offline read:profile read:recovery read:cycles read:sleep'"))
    db.commit()
    asked = len(fake.requests)
    client.post(f"/api/connections/{cid}/check")
    run_jobs()
    assert not any("workout" in r.url.path or "measurement" in r.url.path for r in fake.requests[asked:])
    assert client.get("/api/connections").json()["people"][0]["connections"][0]["whoop_lacks"] == ["workout", "body"]


def test_whoop_in_another_name_waits(client, db, allowed, monkeypatch):
    fake = FakeWhoop(first="Jamie")
    monkeypatch.setattr(net, "transport", World(fake).transport)
    pid = setup_alex(client)
    _admin_turns_on(client, "whoop", client_secret="whoop-made-up-secret")
    cid, _ = _connect(client, pid, fake, "whoop")
    run_jobs()
    listed = client.get("/api/connections").json()["people"][0]["connections"][0]
    assert listed["status"] == "held" and listed["printed_name"] == "Jamie Example"
    assert _count(db, Vital) == 0 and _count(db, Workout) == 0  # nothing, workouts included, until someone says
    assert client.post(f"/api/connections/{cid}/check").status_code == 409
    assert client.post(f"/api/connections/{cid}/theirs").status_code == 200
    run_jobs()
    assert _count(db, Vital) == 60 and _count(db, Workout) == 2
    from tabberhealth.models import Person

    db.expire_all()
    assert "Jamie Example" in db.get(Person, pid).other_names


def test_whoop_refresh_rotates(client, db, world):
    pid = setup_alex(client)
    fake: FakeWhoop = world.fakes["FakeWhoop"]
    _admin_turns_on(client, "whoop", client_secret="whoop-made-up-secret")
    cid, _ = _connect(client, pid, fake, "whoop")
    run_jobs()
    old = next(iter(fake.refresh_tokens))
    db.execute(text("UPDATE connection SET expires_at = :t"), {"t": _ago(minutes=1)})
    db.commit()
    client.post(f"/api/connections/{cid}/check")
    run_jobs()
    assert _conn(cid).status == "on" and old not in fake.refresh_tokens
    sent = [parse_qs(r.content.decode()) for r in fake.requests if r.url.path.endswith("/token")]
    assert sent[-1]["grant_type"] == ["refresh_token"] and sent[-1]["scope"] == ["offline"]


def test_settings_say_what_goes_out(client, world):
    setup_alex(client)
    assert "nothing about anyone's health is sent" in client.get("/api/health").json()["outbound"]


def test_connections_turned_off_later_refuse(client, db, world):
    pid = setup_alex(client)
    _admin_turns_on(client)
    cid, _ = _connect(client, pid, world.fakes["FakeSmart"])
    client.put("/api/settings/connections", json={"smart": {"on": False}})
    assert client.post(f"/api/connections/{cid}/check").status_code == 409
    run_jobs()  # the check queued when it was connected
    assert "hasn’t turned this on" in _conn(cid).error
    assert _count(db, LabResult) == 0
    assert connect.why_not(db, "smart") == "A household admin hasn’t turned this on."


def test_a_hospital_is_found_by_name_and_says_whether_this_server_may_reach_it(client, allowed, monkeypatch, tmp_path):
    setup_alex(client)
    assert client.get("/api/connections/hospitals").json() == {"hospitals": [], "updated": None}  # not turned on yet
    client.put("/api/settings/connections", json={"smart": {"on": True, "client_id": "x"}})
    assert client.get("/api/connections/hospitals").json()["hospitals"] == []  # on, but this server keeps no list

    entry = lambda name, address, status="active": {"resource": {"resourceType": "Endpoint", "name": name, "address": address, "status": status}}  # noqa: E731
    listed = tmp_path / "hospitals.json"
    listed.write_text(json.dumps({"resourceType": "Bundle", "entry": [
        entry("Elsewhere Hospital", "https://fhir.elsewhere.example/api/FHIR/R4/"), entry("Made-up Health", SMART_BASE),
        entry("Made-up Health", SMART_BASE), entry("Closed Clinic", "https://closed.example/R4", "off"), entry("Plain", "http://plain.example/R4"),
    ]}))
    monkeypatch.setattr(get_settings(), "connect_directory", listed)
    out = client.get("/api/connections/hospitals").json()
    assert [(h["name"], h["allowed"]) for h in out["hospitals"]] == [("Elsewhere Hospital", False), ("Made-up Health", True)] and out["updated"]

    listed.write_text("not json at all")  # a broken list is no list, not an error page
    assert client.get("/api/connections/hospitals").json()["hospitals"] == []


def test_each_connection_says_how_it_is_doing():
    from tabberhealth.api.connections import _state

    conn = Connection(status="on", error=None, last_ok_at=_ago(hours=1), created_at=_ago(days=9))
    assert _state(conn, 12) == "connected"
    conn.last_ok_at = _ago(hours=26)
    assert _state(conn, 12) == "stale"  # no check has worked for two rounds, with no error: the worker may have stopped
    conn.last_ok_at, conn.error = _ago(hours=1), "It didn’t answer."
    assert _state(conn, 12) == "stale"
    assert _state(Connection(status="sign_in_again", error="x", created_at=_ago(days=1)), 12) == "disconnected"
    assert _state(Connection(status="held", created_at=_ago(days=1)), 12) == "held"
    assert _state(Connection(status="on", error=None, last_ok_at=None, created_at=_ago(minutes=1)), 12) == "connected"


def test_each_hospital_keeps_its_own_secret(client, new_client, db, world):
    pid = setup_alex(client)
    fake: FakeSmart = world.fakes["FakeSmart"]
    _admin_turns_on(client, client_secret="household-secret")

    def basics():
        out = []
        for r in fake.requests:
            if r.url.path.endswith("/token"):
                out.append(base64.b64decode(r.headers["authorization"].split()[1]).decode().split(":", 1)[1])
        return out

    # An admin connecting it for the first time adds the hospital's own secret, and it's the one the hospital gets.
    start = client.post(f"/api/people/{pid}/connections", json={"service": "smart", "address": SMART_BASE + "/", "client_secret": " hospital-secret "})
    assert start.status_code == 200, start.text
    done = client.get("/api/connect/callback", params=fake.login(start.json()["authorize_url"]), follow_redirects=False)
    assert "connected=" in done.headers["location"]
    assert basics() == ["hospital-secret"]

    # Renewing the access uses it too.
    run_jobs()
    db.execute(text("UPDATE connection SET expires_at = :t"), {"t": _ago(minutes=1)})
    db.commit()
    cid = client.get("/api/connections").json()["people"][0]["connections"][0]["id"]
    client.post(f"/api/connections/{cid}/check")
    run_jobs()
    assert basics() == ["hospital-secret", "hospital-secret"]

    # Admins see which hospitals have one and can replace it, but never read it, and it's stored encrypted.
    out = client.get("/api/settings/connections")
    assert out.json()["hospital_secrets"] == [{"address": SMART_BASE, "name": SMART_HOST}] and "hospital-secret" not in out.text
    assert "hospital-secret" not in str(db.execute(text("SELECT value FROM setting WHERE key = 'connections'")).scalar())
    assert client.put("/api/settings/connections", json={"hospital_secret": {"address": SMART_BASE, "client_secret": "new-secret"}}).status_code == 200
    assert connect.secret_for(connect.load(db)["smart"], SMART_BASE) == "new-secret"

    # Forgotten: the household's is used again. Only an admin can add one.
    client.put("/api/settings/connections", json={"hospital_secret": {"address": SMART_BASE, "client_secret": ""}})
    assert connect.secret_for(connect.load(db)["smart"], SMART_BASE) == "household-secret"
    client.post("/api/accounts", json={"email": "jamie@example.com", "name": "Jamie", "password": PASSWORD})
    client.put(f"/api/people/{pid}/access", json={"account_id": client.get("/api/accounts").json()["accounts"][1]["id"], "role": "caregiver"})
    jamie = new_client()
    jamie.post("/api/login", json={"email": "jamie@example.com", "password": PASSWORD})
    assert jamie.post(f"/api/people/{pid}/connections", json={"service": "smart", "address": SMART_BASE, "client_secret": "x"}).status_code == 403
    assert connect.load(db)["smart"]["secrets"] == {}


def test_today_says_which_connection_needs_someone(client, db):
    """A device with nothing new for two days is asked about; one that fails, is signed out or waits for whose it is too.
    A health system's records come when they come, so quiet there is fine."""
    import uuid as _uuid

    pid = _uuid.UUID(setup_alex(client))
    strap = Connection(person_id=pid, service="whoop", base_url="https://api.prod.whoop.com", name="Whoop", status="on",
                       last_ok_at=_ago(hours=1), created_at=_ago(days=5))
    hospital = Connection(person_id=pid, service="smart", base_url=SMART_BASE, name="Made-up Health", status="on",
                          last_ok_at=_ago(hours=1), created_at=_ago(days=30))
    db.add_all([strap, hospital])
    db.commit()
    today = lambda: {c["name"]: c["why"] for c in client.get(f"/api/people/{pid}/today").json()["connections"]}  # noqa: E731
    assert today() == {"Whoop": "quiet"}

    db.add(Vital(person_id=pid, metric="hrv", value=60, unit="ms", at=_ago(hours=20), source="whoop"))
    db.commit()
    assert today() == {}
    listed = client.get("/api/connections").json()["people"][0]["connections"]
    kinds = {c["name"]: (c["kind"], bool(c["last_reading_at"])) for c in listed}
    assert kinds == {"Whoop": ("device", True), "Made-up Health": ("records", False)}

    strap.error = "Whoop didn’t answer."
    hospital.status = "sign_in_again"
    db.commit()
    assert today() == {"Whoop": "failing", "Made-up Health": "sign_in"}


def test_connections_check_every_six_hours_unless_changed(client):
    setup_alex(client)
    assert client.get("/api/connections").json()["every_hours"] == 6  # changing it is in test_the_schedule


# ---------------------------------------------------------------- procedures, visit notes, referrals and medicines


def _more(fake: FakeSmart, scope: str | None = ALL_MORE) -> None:
    records, files = more_records()
    fake.records |= records
    fake.binaries |= files
    fake.scope = scope


def _mine(client, cid) -> dict:
    return next(c for p in client.get("/api/connections").json()["people"] for c in p["connections"] if c["id"] == cid)


def test_procedures_notes_referrals_and_medicines_come_in_once(client, db, world):
    pid = setup_alex(client)
    fake: FakeSmart = world.fakes["FakeSmart"]
    _more(fake)
    _admin_turns_on(client)
    r = client.post(f"/api/people/{pid}/connections", json={"service": "smart", "address": SMART_BASE, "name": "Made-up Hospital"})
    scopes = set(parse_qs(urlsplit(r.json()["authorize_url"]).query)["scope"][0].split())
    assert {f"patient/{k}.read" for k in ("Procedure", "DocumentReference", "ServiceRequest", "MedicationRequest", "MedicationStatement")} <= scopes
    client.get("/api/connect/callback", params=fake.login(r.json()["authorize_url"]), follow_redirects=False)
    cid = r.json()["id"]
    run_jobs()

    conn = _conn(cid)
    assert conn.error is None
    assert conn.summary == ("3 results, 1 reading, 1 allergy, 1 problem, 1 vaccination, 1 procedure, 2 visit notes, 1 referral, "
                            "2 medicines to check, from Mar 2024 to Oct 2026.")
    # the surgical history: on the Profile, who did it and where, kept as sensitive like a problem; one not done yet waits
    op = db.scalar(select(ProfileItem).where(ProfileItem.kind == "procedure"))
    assert (op.name, op.date_from, op.diagnosed_by, op.detail, op.sensitive) == (
        "Appendectomy", date(2015, 6, 2), "Dr Made-up Surgeon", "From Made-up Hospital, at Made-up Surgery Center", True)
    # visit notes: words kept as words (its HTML before its RTF, as the PDF would have been first), a PDF read like a report
    notes = {d.title: d for d in db.scalars(select(Document).where(Document.kind == "note"))}
    assert set(notes) == {"Progress note, from Made-up Hospital", "Discharge summary, from Made-up Hospital"}
    words = notes["Progress note, from Made-up Hospital"]
    assert words.status == "done" and words.person_check == "match" and words.collected_on == date(2026, 4, 4)
    assert words.text == "Progress note\n\nSeen for a made-up cough.\n\nPlan: rest & fluids. Back in two weeks."
    assert words.performed_by == "Dr Visit" and words.lab_name == "Made-up Clinic" and words.visit_id is None  # no Encounter given
    page = client.get(f"/api/documents/{words.id}").json()
    assert page["document"]["kind"] == "note" and "Seen for a made-up cough." in page["page_texts"][0]
    pdf = notes["Discharge summary, from Made-up Hospital"]
    assert pdf.mime == "application/pdf" and pdf.kind == "note" and pdf.status in ("done", "review") and "made-up fall" in pdf.text
    # a referral, on Visits and the Doctors page; a lab order isn't one
    got = client.get(f"/api/people/{pid}/from-hospitals").json()
    assert [(x["what"], x["did"], x["ordered"], x["on"], x["to"]) for x in got["referrals"]] == [
        ("Referral to cardiology", ["Dr Made-up Cardiologist"], ["Dr Made-up Primary"], "2026-05-02", "Cardiology")]
    doctors = client.get(f"/api/people/{pid}/doctors").json()["doctors"]
    roles = {(g["name"], e["role"]) for g in doctors for e in g["entries"]}
    assert {("Dr Made-up Cardiologist", "referred_to"), ("Dr Made-up Primary", "referred")} <= roles
    assert "Dr Not A Referrer" not in str(doctors)
    # the hospital's medicines wait to be asked about, once each, even on both its lists; a stopped one isn't offered
    meds = {m["name"]: m for m in got["medicines"]}
    assert set(meds) == {"Atorvastatin 20 mg tablet", "Lisinopril 10 mg tablet"}
    assert meds["Atorvastatin 20 mg tablet"] | {"ref": None} == {
        "ref": None, "name": "Atorvastatin 20 mg tablet", "dose": "20 mg", "instructions": "Take 1 tablet by mouth at bedtime",
        "prescriber": "Dr Made-up Primary", "started_on": "2024-03-20", "reason": "High cholesterol", "from": "Made-up Hospital",
        "answer": None, "have": False}
    assert _count(db, Medication) == 0  # nothing filed on its own

    # again: nothing doubles
    client.post(f"/api/connections/{cid}/check")
    run_jobs()
    assert _conn(cid).summary == "Nothing new."
    assert _count(db, ProfileItem, ProfileItem.kind == "procedure") == 1 and _count(db, Document, Document.kind == "note") == 2
    assert len(client.get(f"/api/people/{pid}/from-hospitals").json()["referrals"]) == 1

    # the one not done yet comes in once it is, and the note once it's signed
    fake.records["Procedure?387713003"][1]["status"] = "completed"
    fake.records["DocumentReference?clinical-note"][2]["docStatus"] = "final"
    client.post(f"/api/connections/{cid}/check")
    run_jobs()
    assert _conn(cid).summary.startswith("1 procedure, 1 visit note")

    # the person says: one they take, one they don't. Neither is asked about again
    a = client.post(f"/api/people/{pid}/from-hospitals/medicines", json={"ref": meds["Atorvastatin 20 mg tablet"]["ref"], "answer": "add"})
    assert a.status_code == 200, a.text
    m = db.get(Medication, uuid.UUID(a.json()["medication_id"]))
    assert (m.name, m.dose, m.kind, m.prescriber, m.instructions, m.started_on, m.times) == (
        "Atorvastatin 20 mg tablet", "20 mg", "rx", "Dr Made-up Primary", "Take 1 tablet by mouth at bedtime", date(2024, 3, 20), [])
    assert client.post(f"/api/people/{pid}/from-hospitals/medicines", json={"ref": meds["Lisinopril 10 mg tablet"]["ref"], "answer": "no"}).status_code == 200
    assert client.post(f"/api/people/{pid}/from-hospitals/medicines", json={"ref": meds["Lisinopril 10 mg tablet"]["ref"], "answer": "add"}).status_code == 409
    assert client.get(f"/api/people/{pid}/from-hospitals").json()["medicines"] == []
    assert _count(db, Medication) == 1
    mine = _mine(client, cid)
    assert mine["lacks"] == [] and mine["older"] is False

    # what went out is still only requests for the patient's own records
    sent = bodies(fake.requests)
    assert not [w for w in ("Alex", "Atorvastatin", "Appendectomy", "cough") if w in sent]


def test_appointments_insurance_family_smoking_plans_goals_and_implants(client, db, world):
    pid = setup_alex(client)
    fake: FakeSmart = world.fakes["FakeSmart"]
    _more(fake)
    soon = (date.today() + timedelta(days=10)).isoformat()
    fake.records |= newer_records(soon)
    fake.by_id["Location/l-1"] = {"resourceType": "Location", "id": "l-1", "name": "Made-up Clinic, Floor 2"}
    fake.by_id["Organization/org-ins"] = {"resourceType": "Organization", "id": "org-ins", "name": "Made-up Health Plan"}
    fake.scope = ALL_MORE + " patient/Location.read patient/Organization.read"
    _admin_turns_on(client)
    r = client.post(f"/api/people/{pid}/connections", json={"service": "smart", "address": SMART_BASE, "name": "Made-up Hospital"})
    scopes = set(parse_qs(urlsplit(r.json()["authorize_url"]).query)["scope"][0].split())
    assert {f"patient/{k}.read" for k in ("Appointment", "Coverage", "FamilyMemberHistory", "CarePlan", "Goal", "Device", "Organization", "Location")} <= scopes
    client.get("/api/connect/callback", params=fake.login(r.json()["authorize_url"]), follow_redirects=False)
    cid = r.json()["id"]
    run_jobs()
    conn = _conn(cid)
    assert conn.error is None, conn.error
    for words in ("1 appointment", "1 insurance plan to check", "1 family history item", "smoking status", "1 care plan", "1 goal", "1 implant"):
        assert words in conn.summary, conn.summary

    # in the profile: family history without the relative's own name, smoking, a plan, a goal, an implant; the sensitive kept so
    items = {i.kind: i for i in db.scalars(select(ProfileItem).where(ProfileItem.person_id == uuid.UUID(pid)))}
    fam = items["family"]
    assert (fam.name, fam.detail, fam.sensitive) == ("Father", "Heart attack at 58; Type 2 diabetes; died at 71", True)
    assert "Never Kept" not in str(client.get(f"/api/people/{pid}/profile").json())
    assert (items["smoking"].name, items["smoking"].date_from, items["smoking"].sensitive) == ("Former smoker", date(2026, 4, 4), True)
    assert (items["care_plan"].name, items["care_plan"].detail) == ("Care plan for High cholesterol", "Diet, walking, and a lipid panel every 6 months.")
    assert (items["goal"].name, items["goal"].detail, items["goal"].date_to) == ("Lower LDL", "LDL <100 mg/dL", date(2026, 12, 31))
    assert (items["implant"].name, items["implant"].detail, items["implant"].sensitive) == ("Coronary stent", "Made-up Devices, MX-2", False)
    assert _count(db, ProfileItem, ProfileItem.person_id == uuid.UUID(pid), ProfileItem.kind.in_(("family", "smoking", "care_plan", "goal", "implant"))) == 5
    # smoking isn't a lab result, and alcohol isn't asked about at all
    assert _count(db, LabResult, LabResult.printed_name.ilike("%smok%")) == 0 and _count(db, LabResult, LabResult.printed_name.ilike("%alcohol%")) == 0
    card = client.get(f"/api/people/{pid}/emergency").json()
    assert [i["name"] for i in card["implants"]] == ["Coronary stent"]

    # an appointment to add to Visits, with the place's name from its own record; a cancelled one isn't offered
    got = client.get(f"/api/people/{pid}/from-hospitals").json()
    assert [(a["what"], a["doctor"], a["place"], a["reason"], a["instructions"]) for a in got["appointments"]] == [
        ("Follow-up visit", "Dr Made-up Primary", "Made-up Clinic, Floor 2", "Cholesterol check", "Come 15 minutes early.")]
    assert got["medicines"] and all(m.get("name") for m in got["medicines"])  # still only medicines
    ap = got["appointments"][0]
    a = client.post(f"/api/people/{pid}/from-hospitals/appointments", json={"ref": ap["ref"], "answer": "add"})
    assert a.status_code == 200, a.text
    v = db.get(Visit, uuid.UUID(a.json()["visit_id"]))
    assert (v.provider, v.reason, v.at) == ("Dr Made-up Primary", "Cholesterol check", datetime.fromisoformat(f"{soon}T16:30:00+00:00"))
    assert client.get(f"/api/people/{pid}/from-hospitals").json()["appointments"] == []
    assert client.post(f"/api/people/{pid}/from-hospitals/appointments", json={"ref": ap["ref"], "answer": "add"}).status_code == 409
    assert client.post(f"/api/people/{pid}/from-hospitals/medicines", json={"ref": ap["ref"], "answer": "add"}).status_code == 409
    # the hospital moves it: the visit moves with it
    fake.records["Appointment"][0] |= {"start": f"{soon}T17:30:00Z", "meta": {"versionId": "2"}}
    client.post(f"/api/connections/{cid}/check")
    run_jobs()
    db.expire_all()
    assert db.get(Visit, v.id).at == datetime.fromisoformat(f"{soon}T17:30:00+00:00")

    # the insurance on file, its numbers sealed where it waits; added, it's a card to check
    ins = client.get(f"/api/people/{pid}/from-hospitals").json()["insurance"]
    assert [(i["insurer"], i["plan"], i["member_id"], i["group_number"], i["relation"], i["starts"], i["have"]) for i in ins] == [
        ("Made-up Health Plan", "Made-up PPO", "MADEUP123456", "GRP-0042", "Self", "2026-01-01", False)]
    raw = db.scalar(select(ConnectionItem.offer).where(ConnectionItem.ref == "Coverage/cov-1"))
    assert "MADEUP123456" not in json.dumps(raw) and "GRP-0042" not in json.dumps(raw)
    a = client.post(f"/api/people/{pid}/from-hospitals/insurance", json={"ref": ins[0]["ref"], "answer": "add"})
    assert a.status_code == 200, a.text
    paper = db.get(Paper, uuid.UUID(a.json()["paper_id"]))
    assert (paper.kind, paper.insurer, paper.member_id, paper.group_number, paper.dated_on) == (
        "insurance", "Made-up Health Plan", "MADEUP123456", "GRP-0042", date(2026, 1, 1))
    cards = client.get(f"/api/people/{pid}/paperwork", params={"kind": "insurance"}).json()["papers"]
    assert len(cards) == 1 and cards[0]["details_to_check"] is True and cards[0]["standing"] == "active"
    assert client.get(f"/api/people/{pid}/from-hospitals").json()["insurance"] == []

    # again: nothing doubles
    client.post(f"/api/connections/{cid}/check")
    run_jobs()
    assert _count(db, ProfileItem, ProfileItem.person_id == uuid.UUID(pid), ProfileItem.kind.in_(("family", "smoking", "care_plan", "goal", "implant"))) == 5
    assert _count(db, Visit) == 1 and _count(db, Paper) == 1

    # and none of it went out
    sent = bodies(fake.requests)
    assert not [w for w in ("Alex", "MADEUP123456", "Coronary", "Father") if w in sent]


def test_a_cancelled_appointment_stops_being_offered(client, db, world):
    pid = setup_alex(client)
    fake: FakeSmart = world.fakes["FakeSmart"]
    _more(fake)
    fake.records |= newer_records((date.today() + timedelta(days=3)).isoformat())
    _admin_turns_on(client)
    cid, _ = _connect(client, pid, fake)
    run_jobs()
    assert len(client.get(f"/api/people/{pid}/from-hospitals").json()["appointments"]) == 1
    fake.records["Appointment"][0] |= {"status": "cancelled", "meta": {"versionId": "2"}}
    client.post(f"/api/connections/{cid}/check")
    run_jobs()
    assert client.get(f"/api/people/{pid}/from-hospitals").json()["appointments"] == []


def test_a_kind_the_registration_lacks_is_not_fetched_and_settings_say_so(client, db, world):
    pid = setup_alex(client)
    fake: FakeSmart = world.fakes["FakeSmart"]
    _more(fake, scope="launch/patient patient/Observation.read patient/Procedure.read")  # the household's Epic app has only these
    _admin_turns_on(client)
    cid, _ = _connect(client, pid, fake)
    run_jobs()
    assert _conn(cid).error is None and "1 procedure" in _conn(cid).summary
    asked = {x.url.path.rsplit("/", 1)[-1] for x in fake.requests if x.method == "GET"}
    assert not asked & {"DocumentReference", "ServiceRequest", "MedicationRequest", "MedicationStatement", "Appointment", "Coverage",
                        "FamilyMemberHistory", "CarePlan", "Goal", "Device"}
    mine = _mine(client, cid)
    missing = ["DocumentReference", "ServiceRequest", "MedicationRequest", "Appointment", "Coverage", "FamilyMemberHistory", "CarePlan", "Goal", "Device"]
    assert [x["type"] for x in mine["lacks"]] == missing  # MedicationStatement, Organization and Location are no gap
    assert mine["lacks"][0]["what"] == "visit notes" and mine["older"] is False
    s = client.get("/api/settings/connections").json()
    assert [x["type"] for x in s["smart_lacks"]] == missing and s["smart_older"] == 0

    # the admin adds them to the registration, and the person signs in again: nothing is missing now
    fake.scope = ALL_MORE
    _connect(client, pid, fake)
    run_jobs()
    assert _mine(client, cid)["lacks"] == [] and client.get("/api/settings/connections").json()["smart_lacks"] == []
    assert "2 visit notes" in _conn(cid).summary


def test_a_hospital_that_says_nothing_is_asked_for_each_and_a_refusal_is_skipped(client, db, world):
    pid = setup_alex(client)
    fake: FakeSmart = world.fakes["FakeSmart"]
    _more(fake, scope=None)
    fake.refused = {"DocumentReference", "MedicationRequest"}
    _admin_turns_on(client)
    cid, _ = _connect(client, pid, fake)
    run_jobs()
    conn = _conn(cid)
    assert conn.error is None and conn.status == "on"
    assert "1 procedure" in conn.summary and "1 referral" in conn.summary and "visit note" not in conn.summary
    assert "1 medicine to check" in conn.summary  # from the other list, which wasn't refused
    assert _mine(client, cid)["lacks"] == []  # nothing said what was given, so nothing can be named
    # refused once isn't refused for ever: the next check asks again
    fake.refused = set()
    client.post(f"/api/connections/{cid}/check")
    run_jobs()
    assert "2 visit notes" in _conn(cid).summary


def test_a_connection_from_before_says_to_sign_in_again(client, db, world):
    pid = setup_alex(client)
    fake: FakeSmart = world.fakes["FakeSmart"]
    _admin_turns_on(client)
    cid, _ = _connect(client, pid, fake)
    run_jobs()
    c = db.get(Connection, uuid.UUID(cid))
    c.endpoints = {k: v for k, v in c.endpoints.items() if k not in ("asked", "asking")}  # as one connected before this change is
    db.commit()
    assert _mine(client, cid)["older"] is True
    assert client.get("/api/settings/connections").json()["smart_older"] == 1
    _connect(client, pid, fake)
    assert _mine(client, cid)["older"] is False


def test_a_visit_note_goes_with_the_visit_that_day(client, db, world):
    pid = setup_alex(client)
    fake: FakeSmart = world.fakes["FakeSmart"]
    _more(fake, scope=ALL_MORE + " patient/Encounter.read")
    fake.by_id["Encounter/e-1"] = {"resourceType": "Encounter", "id": "e-1", "status": "finished", "period": {"start": "2026-04-04T10:00:00Z"}}
    v = client.post(f"/api/people/{pid}/visits", json={"at": "2026-04-04T17:00:00Z", "provider": "Dr Visit"})
    assert v.status_code == 200, v.text
    vid = v.json()["id"]
    client.put("/api/settings/connections", json={"smart": {"on": True, "client_id": "c", "wider": True}})
    cid, _ = _connect(client, pid, fake, name="Made-up Hospital")
    run_jobs()
    note = db.scalar(select(Document).where(Document.kind == "note", Document.mime == "application/json"))
    assert str(note.visit_id) == vid
    after = client.get(f"/api/people/{pid}/visits/{vid}/after").json()
    assert [(n["title"], n["by"]) for n in after["notes"]] == [("Progress note, from Made-up Hospital", "Dr Visit")]
    # someone says it's another person's: it leaves this visit
    other = client.post("/api/people", json={"name": "Jamie", "full_name": "Jamie Example", "my_role": "caregiver"}).json()["id"]
    assert client.patch(f"/api/documents/{note.id}", json={"person_id": other}).status_code == 200
    db.expire_all()
    assert db.get(Document, note.id).visit_id is None
    assert client.get(f"/api/people/{pid}/visits/{vid}/after").json()["notes"] == []


def test_a_note_in_another_name_waits_and_referrals_and_medicines_wait_for_it(client, db, world):
    pid = setup_alex(client)
    fake: FakeSmart = world.fakes["FakeSmart"]
    _more(fake)
    fake.patient["name"] = [{"given": ["Jamie"], "family": "Example"}]
    _admin_turns_on(client)
    cid, _ = _connect(client, pid, fake)
    run_jobs()
    held = db.scalar(select(Document).where(Document.kind == "note", Document.mime == "application/json"))
    assert held.status == "review" and held.person_check == "mismatch"
    assert _count(db, ProfileItem, ProfileItem.kind == "procedure") == 0
    got = client.get(f"/api/people/{pid}/from-hospitals").json()
    assert got == {"referrals": [], "medicines": [], "appointments": [], "insurance": []}  # not until it's clear the account is theirs
    assert not _count(db, ConnectionItem, ConnectionItem.ref.like("MedicationRequest/%"))
    assert client.patch(f"/api/documents/{held.id}", json={"person_id": pid}).status_code == 200
    db.expire_all()
    assert db.get(Document, held.id).status == "done"


def test_visit_notes_are_never_searched_by_an_ai_outside_or_over_mcp(client, db, world):
    from tabberhealth.ai.tools import Tools
    from tabberhealth.models import Person

    pid = setup_alex(client)
    fake: FakeSmart = world.fakes["FakeSmart"]
    _more(fake)
    _admin_turns_on(client)
    _connect(client, pid, fake)
    run_jobs()
    person = db.get(Person, uuid.UUID(pid))
    tools = Tools(db, person, sensitive=True)  # as MCP makes them
    assert tools.run("search_documents", {"query": "made-up cough"})["documents"] == []
    tools.notes_ok = True  # as Ask does, for an AI in the house
    assert [d["kind"] for d in tools.run("search_documents", {"query": "made-up cough"})["documents"]] == ["note"]


# ---------------------------------------------------------------- how long a hospital sign-in lasts


def test_how_long_access_was_allowed_and_today_says_before_it_ends(client, db, world):
    pid = setup_alex(client)
    _admin_turns_on(client)
    cid, _ = _connect(client, pid, world.fakes["FakeSmart"])
    run_jobs()
    row = next(c for c in client.get("/api/connections").json()["people"][0]["connections"] if c["id"] == cid)
    assert row["signed_in_at"] and row["access_lasts"] is None and row["ending"] is False  # not said yet: asked on the card

    signed = date.fromisoformat(row["signed_in_at"][:10])
    r = client.put(f"/api/connections/{cid}/access", json={"lasts": "1y"})
    assert r.status_code == 200 and r.json()["access_until"] == signed.replace(year=signed.year + 1).isoformat()
    assert r.json()["ending"] is False and client.get(f"/api/people/{pid}/today").json()["connections"] == []
    r = client.put(f"/api/connections/{cid}/access", json={"lasts": "forever"})
    assert r.json()["access_until"] is None and r.json()["access_lasts"] == "forever"

    # a month before it ends, Today says so, with the day
    soon = (datetime.now(UTC) + timedelta(days=20)).date()
    assert client.put(f"/api/connections/{cid}/access", json={"lasts": "date"}).status_code == 400  # which day?
    assert client.put(f"/api/connections/{cid}/access", json={"lasts": "date", "until": soon.isoformat()}).json()["ending"] is True
    alert = client.get(f"/api/people/{pid}/today").json()["connections"]
    assert [(a["id"], a["why"], a["access_until"]) for a in alert] == [(cid, "ending", soon.isoformat())]

    # signing in again asks again, and the alert goes
    _connect(client, pid, world.fakes["FakeSmart"])
    row = next(c for c in client.get("/api/connections").json()["people"][0]["connections"] if c["id"] == cid)
    assert row["access_lasts"] is None and row["access_until"] is None
    assert client.get(f"/api/people/{pid}/today").json()["connections"] == []

