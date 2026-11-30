"""Adding a report from a phone with no form: sharing it from another app, the
camera. The name printed on the report says whose it is. The iPhone's key is in
test_phone_key, the message when it's read in test_ready_message."""

from __future__ import annotations

import io
import uuid
from datetime import date
from types import SimpleNamespace

import pytest
from pypdf import PdfReader, PdfWriter
from test_api import run_jobs, setup_alex

from tabberhealth.demo import reports as R
from tabberhealth.ingest import pipeline
from tabberhealth.models import Account, Document, Grant, ImagingStudy, LabResult, Person, Role

ON = date(2026, 3, 9)
ALEX = R.Patient("Alex", "Example", date(1981, 2, 14), "male")
JAMIE = R.Patient("Jamie", "Example", date(1983, 6, 2), "female")
VALUES = {"ldl": 120, "hdl": 50}


def report(patient=ALEX, values=VALUES, on=ON) -> bytes:
    return R.us_report(patient, on, values)[0]


def scan_report(name: str = "Alex Example", born: str = "14/02/1981") -> bytes:
    """A scan's written report, as a text PDF."""
    from reportlab.pdfgen import canvas

    text = f"""Sunrise Imaging Centre
Patient: {name}   DOB: {born}
Date of study: 15 Oct 2026
X-RAY CHEST PA VIEW

FINDINGS:
The lungs are clear.

IMPRESSION:
Normal chest radiograph.
"""
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    for i, line in enumerate(text.splitlines()):
        c.drawString(40, 780 - i * 16, line)
    c.save()
    return buf.getvalue()


def film(dark: bool = True) -> bytes:
    """A picture of a film, near enough: mostly black, with something pale in the middle."""
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (400, 500), "black" if dark else "white")
    ImageDraw.Draw(img).ellipse((120, 150, 280, 350), fill="gray" if dark else "lightgray")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def share(client, data: bytes, name: str = "lab.pdf", **form):
    return client.post("/api/reports", files=[("files", (name, data, "application/pdf"))], data=form)


def add_family(client, db, *people) -> list[str]:
    """People this account can edit, besides Alex."""
    acc = db.query(Account).one()
    ids = []
    for name, full, born in people:
        p = Person(name=name, full_name=full, birth_date=born)
        db.add(p)
        db.flush()
        db.add(Grant(account_id=acc.id, person_id=p.id, role=Role.caregiver))
        ids.append(str(p.id))
    db.commit()
    return ids


def doc_of(client, did: str) -> dict:
    return client.get(f"/api/documents/{did}").json()


# ---------------------------------------------------------------- sharing


def test_shared_report_needs_no_person_and_says_how_many_pages(client, db):
    pid = setup_alex(client)
    r = share(client, report())
    assert r.status_code == 200, r.text
    assert r.json()["person_id"] == pid
    d = r.json()["added"][0]
    assert d["status"] == "queued" and d["pages"] == 1 and d["source"] == "share"  # "Reading… 1 page" before reading starts
    run_jobs()
    out = doc_of(client, d["id"])
    assert out["document"]["status"] == "review" and out["document"]["person_check"] == "match"
    assert out["document"]["collected_on"] == ON.isoformat()  # the date came off the page too
    assert {v["status"] for v in out["results"]} == {"pending"}  # read, not filed: a person still confirms


def test_needs_a_session(client, db):
    setup_alex(client)
    client.post("/api/logout")
    assert share(client, report()).status_code == 401


def test_goes_to_the_person_it_names(client, db):
    pid = setup_alex(client)
    jamie = add_family(client, db, ("Jamie", "Jamie Example", JAMIE.birth_date))[0]
    did = share(client, report(JAMIE), person_id=pid).json()["added"][0]["id"]
    run_jobs()
    out = doc_of(client, did)
    assert out["document"]["person_id"] == jamie and out["document"]["person_check"] == "match"
    assert {v["person_id"] for v in out["results"]} == {jamie}
    assert out["document"]["status"] == "review"  # still waits for review on Jamie's record


def test_a_name_alone_files_it_when_only_one_person_fits(client, db):
    # labs in India often print an age, not a birth date
    pid = setup_alex(client)
    jamie = add_family(client, db, ("Jamie", "Jamie Example", JAMIE.birth_date))[0]
    data = R.indian_report(JAMIE, ON, VALUES)[0]
    did = share(client, data, person_id=pid).json()["added"][0]["id"]
    run_jobs()
    out = doc_of(client, did)["document"]
    assert out["printed_birth_date"] is None and out["person_id"] == jamie and out["person_check"] == "match"


def test_a_report_for_someone_not_in_the_family_stays_held(client, db):
    pid = setup_alex(client)
    did = share(client, report(R.Patient("Robin", "Demo", date(1990, 5, 30), "female"))).json()["added"][0]["id"]
    run_jobs()
    out = doc_of(client, did)
    assert out["document"]["person_id"] == pid and out["document"]["person_check"] == "mismatch"
    assert client.post(f"/api/documents/{did}/confirm").status_code == 409


def test_two_people_with_the_name_stays_held(client, db):
    pid = setup_alex(client)
    add_family(client, db, ("Jamie", "Jamie Example", JAMIE.birth_date), ("Grandpa", "Robin Example", date(1950, 1, 5)),
               ("Uncle", "Robin Example", date(1950, 9, 7)))  # near enough in age that a printed age can't tell them apart
    data = R.indian_report(R.Patient("Robin", "Example", date(1950, 1, 5), "male"), ON, VALUES)[0]
    did = share(client, data, person_id=pid).json()["added"][0]["id"]
    run_jobs()
    out = doc_of(client, did)["document"]
    assert out["person_id"] == pid and out["person_check"] == "mismatch" and len(out["person_hint"]["suggest"]) == 2


def test_choosing_a_person_in_the_sheet_is_never_overruled(client, db):
    # the upload sheet asks whose it is, so a report that doesn't match waits to be sorted out
    pid = setup_alex(client)
    add_family(client, db, ("Jamie", "Jamie Example", JAMIE.birth_date))
    r = client.post(f"/api/people/{pid}/documents", files=[("files", ("r.pdf", report(JAMIE), "application/pdf"))])
    did = r.json()["added"][0]["id"]
    run_jobs()
    out = doc_of(client, did)["document"]
    assert out["person_id"] == pid and out["person_check"] == "mismatch"


def test_filing_never_reaches_a_record_the_account_cant_edit(client, db):
    pid = setup_alex(client)
    db.add(Person(name="Jamie", full_name="Jamie Example", birth_date=JAMIE.birth_date))  # in the house, no grant
    db.commit()
    did = share(client, report(JAMIE)).json()["added"][0]["id"]
    run_jobs()
    assert doc_of(client, did)["document"]["person_id"] == pid


def test_starts_on_the_record_asked_for_only_if_it_may_be_edited(client, db):
    pid = setup_alex(client)
    other = Person(name="Robin", full_name="Robin Demo")
    db.add(other)
    db.commit()
    assert share(client, report(), person_id=str(other.id)).json()["person_id"] == pid


def test_view_only_accounts_cant_add(client, db):
    pid = setup_alex(client)
    acc = db.query(Account).one()
    grant = db.get(Grant, (acc.id, uuid.UUID(pid)))
    grant.role = Role.viewer
    db.commit()
    assert share(client, report()).status_code == 403


def test_sharing_twice_is_one_report_even_after_it_was_filed_elsewhere(client, db):
    setup_alex(client)
    add_family(client, db, ("Jamie", "Jamie Example", JAMIE.birth_date))
    data = report(JAMIE)
    assert share(client, data).json()["added"]
    run_jobs()
    again = share(client, data).json()
    assert not again["added"] and again["skipped"][0]["reason"] == "Already in Jamie’s record"


def test_camera_pdf_with_three_pages_says_three(client, db):
    w = PdfWriter()
    for _ in range(3):
        w.append(PdfReader(io.BytesIO(report())))
    out = io.BytesIO()
    w.write(out)
    setup_alex(client)
    d = share(client, out.getvalue(), name="scan.pdf", source="camera").json()["added"][0]
    assert d["pages"] == 3 and d["source"] == "camera"


def test_only_known_sources(client, db):
    setup_alex(client)
    assert share(client, report(), source="phone").status_code == 422  # that one is the key's way in


def test_share_without_service_worker_says_so(client):
    r = client.post("/share", files=[("files", ("a.pdf", b"%PDF", "application/pdf"))], follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/share?lost=1"


def test_sharing_takes_pdfs_and_photos_only(client, db):
    setup_alex(client)
    r = client.post("/api/reports", files=[("files", ("many.zip", b"PK\x03\x04 not really", "application/zip"))])
    assert r.status_code == 200 and not r.json()["added"] and r.json()["skipped"][0]["reason"] == "Not a PDF or a photo"


# ---------------------------------------------------------------- another website


def test_a_sibling_site_cant_post_with_the_session(client, db):
    # SameSite=lax keeps the cookie from another site, but not from another address on the same domain
    setup_alex(client)
    for site in ("same-site", "cross-site", "none"):
        r = client.post("/api/reports", files=[("files", ("a.pdf", report(), "application/pdf"))], headers={"Sec-Fetch-Site": site})
        assert r.status_code == 403, site
    assert db.query(Document).count() == 0
    assert client.post("/api/reports", files=[("files", ("a.pdf", report(), "application/pdf"))], headers={"Sec-Fetch-Site": "same-origin"}).status_code == 200


def test_a_post_to_share_keeps_nothing_on_the_server(client, db):
    # with no service worker, even signed in: only the page sends a file, and it asks first
    setup_alex(client)
    r = client.post("/share", files=[("files", ("a.pdf", report(), "application/pdf"))], follow_redirects=False)
    assert r.status_code == 303 and db.query(Document).count() == 0


# ---------------------------------------------------------------- scans


def test_a_scans_report_goes_to_scans_not_labs(client, db):
    setup_alex(client)
    did = client.post("/api/reports", files=[("files", ("x.pdf", scan_report(), "application/pdf"))]).json()["added"][0]["id"]
    run_jobs()
    db.expire_all()
    doc = db.get(Document, uuid.UUID(did))
    assert doc.kind == "imaging" and doc.status == "review" and db.query(LabResult).count() == 0
    assert db.query(ImagingStudy).one().impression == "Normal chest radiograph."


def test_a_scans_report_is_filed_by_its_name_too(client, db):
    setup_alex(client)
    jamie = add_family(client, db, ("Jamie", "Jamie Example", JAMIE.birth_date))[0]
    share(client, scan_report("Jamie Example", "02/06/1983"))
    run_jobs()
    db.expire_all()
    doc, study = db.query(Document).one(), db.query(ImagingStudy).one()
    assert str(doc.person_id) == jamie and str(study.person_id) == jamie and doc.person_check == "match" and doc.kind == "imaging"


@pytest.fixture
def no_ai_allowed(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("a picture went to an AI")

    monkeypatch.setattr(pipeline, "extract_image", boom)
    monkeypatch.setattr(pipeline, "extract_text", boom)
    monkeypatch.setattr(pipeline.imaging, "read_report", boom)
    monkeypatch.setattr(pipeline, "load_config", lambda db: SimpleNamespace(enabled=True, provider="server", base_url="http://127.0.0.1:1", reads_images=True))
    monkeypatch.setattr(pipeline, "LLM", lambda cfg: object())
    monkeypatch.setattr(pipeline.privacy, "outside", lambda cfg: False)


@pytest.mark.parametrize("name,data", [("IMG_2041.png", True), ("chest-xray.png", False), ("MRI_knee.png", False)])
def test_a_picture_of_a_scan_goes_to_scans_and_no_ai(client, db, no_ai_allowed, monkeypatch, name, data):
    monkeypatch.setattr(pipeline.pdf, "ocr_image", lambda png: "Ry Rae erg Ce\nLee cas oo sae Stick ea Naragiene was ae oe s oo\nPiece NN aguas oe oo a")
    pid = setup_alex(client)
    did = client.post("/api/reports", files=[("files", (name, film(dark=data), "image/png"))]).json()["added"][0]["id"]
    run_jobs()
    db.expire_all()
    doc, study = db.get(Document, uuid.UUID(did)), db.query(ImagingStudy).one()
    assert doc.kind == "imaging" and doc.status == "review" and db.query(LabResult).count() == 0
    assert study.findings is None and str(study.person_id) == pid
    assert doc.person_check == "unknown"  # no name on a film: held for someone to say whose


def test_a_photo_of_a_lab_report_is_still_read_as_one(client, db):
    # a dim photo with values on it isn't a film, whatever else it looks like
    assert not pipeline._a_picture_of_a_scan(SimpleNamespace(source="share", mime="image/png", filename="lab.png"), film(dark=True), ["x"], "ocr", 2)
    assert not pipeline._a_picture_of_a_scan(SimpleNamespace(source="share", mime="image/png", filename="IMG_1.png"), film(dark=False), ["x"], "ocr", 0)


def test_a_picture_chosen_on_the_upload_sheet_is_as_main_has_it(client, db):
    assert not pipeline._a_picture_of_a_scan(SimpleNamespace(source="upload", mime="image/png", filename="xray.png"), film(), ["x"], "ocr", 0)


# ---------------------------------------------------------------- leaving what a person decided alone


def test_reading_again_doesnt_undo_what_a_person_decided(client, db):
    pid = setup_alex(client)
    add_family(client, db, ("Jamie", "Jamie Example", JAMIE.birth_date))
    did = share(client, report(JAMIE)).json()["added"][0]["id"]
    run_jobs()
    assert client.patch(f"/api/documents/{did}", json={"person_id": pid}).status_code == 200  # "no, it's Alex's"
    client.post(f"/api/documents/{did}/reprocess")
    run_jobs()
    assert doc_of(client, did)["document"]["person_id"] == pid


def test_a_report_for_someone_else_doesnt_send_their_birth_date_to_an_outside_ai(db):
    from tabberhealth.ai import privacy

    alex = Person(name="Alex", full_name="Alex Example", birth_date=ALEX.birth_date)
    db.add(alex)
    db.flush()
    out = privacy.redact_report("Name: Robin Demo\nDOB: 30/05/1990\nLDL Cholesterol  120 mg/dL\n", privacy.Shield(db, alex))
    assert "1990" not in out and "Robin" not in out and "120" in out
