"""Files that are one test, read as one report; reports joined after they were added; a report that's already in the record."""

from __future__ import annotations

import io
import uuid
from datetime import date

from sqlalchemy import func, select
from test_api import run_jobs, setup_alex
from test_imaging import TEXT, _pdf

from tabberhealth.demo import reports as R
from tabberhealth.ingest import combine, copies, pdf
from tabberhealth.models import Document, ImagingStudy, LabResult

LEFT = """Gait Lab, Sample Clinic
Patient: Example, Alex    Date of study: 12 Mar 2026
Foot pressure, left foot

Peak pressure : 245 kPa
Contact area : 59 cm2
"""
RIGHT = """Gait Lab, Sample Clinic
Patient: Example, Alex    Date of study: 12 Mar 2026
Foot pressure, right foot

Peak pressure : 262 kPa
Contact area : 61 cm2
"""
VALUES = {"ldl": 88, "hdl": 46, "glucose_fasting": 101, "ferritin": 42}


def _photo() -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (600, 800), "white").save(buf, format="JPEG")
    return buf.getvalue()


def _add(client, pid, *files, together=False, kind=None):
    data = {"together": str(together).lower()}
    if kind:
        data["kind"] = kind
    return client.post(f"/api/people/{pid}/documents", files=[("files", (n, b, "application/octet-stream")) for n, b in files], data=data)


def _another_copy(data: bytes) -> bytes:
    return data + b"\n%a fresh download of the same report\n"  # other bytes, the same pages


def test_files_become_one_pdf_in_the_order_given():
    out = combine.combine([("left.pdf", _pdf(LEFT)), ("photo.jpg", _photo()), ("right.pdf", _pdf(RIGHT))])
    assert pdf.page_count(out) == 3
    texts = pdf.page_texts(out)
    assert "left foot" in texts[0] and "right foot" in texts[2]
    assert combine.joined_name(["a.pdf", "b.pdf"]) == "a.pdf + b.pdf"
    assert combine.joined_name(["a", "b", "c", "d"]) == "a + 3 more files"


def test_only_pdfs_and_photos_go_together(client):
    pid = setup_alex(client)
    r = _add(client, pid, ("left.pdf", _pdf(LEFT)), ("readings.csv", b"date,value\n2026-03-12,1\n"), together=True)
    assert r.status_code == 400 and "readings.csv" in r.json()["detail"]
    r = _add(client, pid, ("left.pdf", _pdf(LEFT)), ("broken.pdf", b"%PDF-1.4 not really"), together=True)
    assert r.status_code == 400 and "broken.pdf" in r.json()["detail"]


def test_two_printouts_from_one_visit_are_one_report(client, db):
    pid = setup_alex(client)
    r = _add(client, pid, ("left.pdf", _pdf(LEFT)), ("right.pdf", _pdf(RIGHT)), together=True, kind="imaging")
    assert r.status_code == 200, r.text
    added = r.json()["added"]
    assert len(added) == 1 and added[0]["filename"] == "left.pdf + right.pdf" and added[0]["pages"] == 2
    run_jobs()
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(Document)) == 1
    study = db.scalar(select(ImagingStudy))
    got = {(m["label"], m["value"], m["page"]) for m in study.measurements}
    assert {("Peak pressure", "245", 1), ("Peak pressure", "262", 2), ("Contact area", "59", 1), ("Contact area", "61", 2)} <= got
    assert study.studied_on == date(2026, 3, 12)


def test_files_added_one_by_one_stay_separate(client, db):
    pid = setup_alex(client)
    assert len(_add(client, pid, ("left.pdf", _pdf(LEFT)), ("right.pdf", _pdf(RIGHT))).json()["added"]) == 2
    assert len(_add(client, pid, ("left2.pdf", _pdf(LEFT + "\n")), together=True).json()["added"]) == 1  # one file is just a file


def test_reports_added_separately_can_be_joined(client, db):
    pid = setup_alex(client)
    left, right = (_add(client, pid, (n, _pdf(t)), kind="imaging").json()["added"][0]["id"] for n, t in (("left.pdf", LEFT), ("right.pdf", RIGHT)))
    run_jobs()
    client.put(f"/api/documents/{right}/notes", json={"my_understanding": "Pressure is higher on the right.", "doctor_said": None})
    r = client.post(f"/api/documents/{left}/join", json={"others": [right]})
    assert r.status_code == 200, r.text
    new = r.json()["document"]
    assert new["filename"] == "left.pdf + right.pdf" and new["pages"] == 2 and new["status"] == "queued"
    assert client.get(f"/api/documents/{left}").status_code == 404 and client.get(f"/api/documents/{right}").status_code == 404
    run_jobs()
    db.expire_all()
    study = db.scalar(select(ImagingStudy))
    assert study.my_understanding == "Pressure is higher on the right."  # the person's own words came along
    assert {m["page"] for m in study.measurements} == {1, 2}
    assert db.scalar(select(func.count()).select_from(Document)) == 1


def test_what_was_confirmed_is_never_joined_away(client, db):
    pid = setup_alex(client)
    a = _add(client, pid, ("a.pdf", R.indian_report(R.ALEX, date(2026, 3, 12), VALUES)[0])).json()["added"][0]["id"]
    b = _add(client, pid, ("b.pdf", _pdf(LEFT)), kind="imaging").json()["added"][0]["id"]
    run_jobs()
    assert client.post(f"/api/documents/{a}/confirm").status_code == 200
    r = client.post(f"/api/documents/{b}/join", json={"others": [a]})
    assert r.status_code == 409 and "already confirmed" in r.json()["detail"]
    assert client.get(f"/api/documents/{a}").status_code == 200 and client.get(f"/api/documents/{b}").status_code == 200
    assert client.post(f"/api/documents/{b}/join", json={"others": [b]}).status_code == 400  # not with itself


def test_joining_waits_until_both_are_read(client):
    pid = setup_alex(client)
    a, b = (_add(client, pid, (n, _pdf(t))).json()["added"][0]["id"] for n, t in (("l.pdf", LEFT), ("r.pdf", RIGHT)))
    r = client.post(f"/api/documents/{a}/join", json={"others": [b]})
    assert r.status_code == 409 and "still being read" in r.json()["detail"]


def test_the_same_report_again_is_spotted(client, db):
    pid = setup_alex(client)
    data, _ = R.indian_report(R.ALEX, date(2026, 3, 12), VALUES)
    first = _add(client, pid, ("march.pdf", data)).json()["added"][0]["id"]
    run_jobs()
    assert _add(client, pid, ("march.pdf", data)).json()["skipped"][0]["reason"] == "Already in this record"  # the very same file
    again = _add(client, pid, ("march (1).pdf", _another_copy(data))).json()["added"][0]["id"]
    run_jobs()
    doc = client.get(f"/api/documents/{again}").json()["document"]
    assert doc["copy_of"] == first and doc["status"] == "review"
    assert client.get(f"/api/documents/{first}").json()["document"]["copy_of"] is None  # only the later one asks

    # "Keep both": not asked again, even after reading it again
    assert client.post(f"/api/documents/{again}/not-a-copy").json()["copy_of"] is None
    client.post(f"/api/documents/{again}/reprocess")
    run_jobs()
    assert client.get(f"/api/documents/{again}").json()["document"]["copy_of"] is None


def test_removing_the_first_report_leaves_the_copy_on_its_own(client, db):
    pid = setup_alex(client)
    data, _ = R.indian_report(R.ALEX, date(2026, 3, 12), VALUES)
    first = _add(client, pid, ("march.pdf", data)).json()["added"][0]["id"]
    run_jobs()
    again = _add(client, pid, ("copy.pdf", _another_copy(data))).json()["added"][0]["id"]
    run_jobs()
    assert client.delete(f"/api/documents/{first}").status_code == 200
    assert client.get(f"/api/documents/{again}").json()["document"]["copy_of"] is None


def test_another_visit_is_not_a_copy(client, db):
    pid = setup_alex(client)
    _add(client, pid, ("march.pdf", R.indian_report(R.ALEX, date(2026, 3, 12), VALUES)[0]))
    run_jobs()
    later = _add(client, pid, ("june.pdf", R.indian_report(R.ALEX, date(2026, 6, 12), VALUES)[0])).json()["added"][0]["id"]
    same_day = _add(client, pid, ("march-more.pdf", R.indian_report(R.ALEX, date(2026, 3, 12), {**VALUES, "ldl": 120, "hdl": 40, "ferritin": 80})[0])).json()["added"][0]["id"]
    run_jobs()
    assert client.get(f"/api/documents/{later}").json()["document"]["copy_of"] is None  # the same numbers, months apart
    assert client.get(f"/api/documents/{same_day}").json()["document"]["copy_of"] is None  # mostly other numbers


def test_a_scan_report_again_is_spotted_by_its_words(client, db):
    pid = setup_alex(client)
    first = _add(client, pid, ("knee.pdf", _pdf())).json()["added"][0]["id"]
    run_jobs()
    again = _add(client, pid, ("knee-photo.pdf", _another_copy(_pdf()))).json()["added"][0]["id"]
    run_jobs()
    assert client.get(f"/api/documents/{again}").json()["document"]["copy_of"] == first
    assert db.scalar(select(func.count()).select_from(LabResult)) == 0


def test_a_left_foot_is_not_a_copy_of_a_right_foot():
    assert copies.same_text(TEXT, TEXT.replace("Small", "small"))
    assert not copies.same_text(LEFT * 3, RIGHT * 3)  # the same words, other numbers
    left_more = LEFT + "Forefoot 31 %\nHeel 44 %\nMidfoot 25 %\nArch index 0.21\n"
    right_more = RIGHT + "Forefoot 35 %\nHeel 40 %\nMidfoot 25 %\nArch index 0.26\n"
    assert not copies.same_text(left_more, right_more)
    assert copies.same_text(left_more, left_more.replace("Gait Lab", "Gait  Lab"))
    assert not copies.same_text(TEXT, None)


def test_a_copy_of_nothing_is_nothing(db):
    assert copies.find_copy(db, Document(id=uuid.uuid4(), person_id=None, sha256="x", filename="x", mime="application/pdf", size=1)) is None
