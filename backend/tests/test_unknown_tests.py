"""Figures TabberHealth has no test for: a foot scan's widths and angles become one test, and a lab's own test is kept as printed."""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import select
from test_api import run_jobs, setup_alex, upload
from test_imaging import _pdf

from tabberhealth.ingest import pipeline
from tabberhealth.models import Document, ImagingStudy, LabResult

ON = date(2024, 7, 9)
FOOT = [("Foot Width (Left)", "100.8", "mm", 1), ("Foot Width (Right)", "101.2", "mm", 1), ("Foot Length (Left)", "254", "mm", 1),
        ("1-5 Met Width (Right)", "96.3", "mm", 1), ("Hallux Angle(deg) (R)", "11", None, 2), ("Arch Index (L)", "0.24", None, 2),
        ("Peak Pressure (L)", "245", "kPa", 2), ("Contact Area (L)", "59", "cm2", 2)]
OWN = [("Lab Special Index", "4.2", "U"), ("Clinic Marker B", "17", "ng/mL"), ("LDL Cholesterol", "88", "mg/dL")]


@pytest.fixture
def ai(db, monkeypatch):
    """A fake AI that copies whatever rows a test gives it."""
    from tabberhealth.ai.llm import save_config

    save_config(db, {"base_url": "http://fake-ai.local/v1", "model": "fake-7b"})
    db.commit()
    rows: list[dict] = []

    def fake_extract(llm, text, header_hint=""):
        return {"report": {"patient_name": "EXAMPLE, ALEX", "birth_date": "1981-02-14", "collected_on": ON.isoformat(), "kind": "lab"}, "results": rows}

    monkeypatch.setattr(pipeline, "extract_text", fake_extract)
    return rows


def _page(rows, leave_out=()) -> bytes:
    """The printed page: each row on its own line, except what a photo's text would have missed."""
    return _pdf("Sample Clinic\nPatient: Example, Alex    DOB: 14/02/1981\n\n" + "\n".join(f"{r['test']}   {r['value']} {r['unit'] or ''}" for r in rows if r["value"] not in leave_out))


def _report(client, pid, rows, ai, leave_out=(), name="report.pdf") -> str:
    ai[:] = rows
    doc = upload(client, pid, _page(rows, leave_out), name).json()["added"][0]["id"]
    run_jobs()
    return doc


def test_a_foot_scan_read_as_lab_values_becomes_one_test(client, db, ai):
    pid = setup_alex(client)
    doc = _report(client, pid, [{"test": t, "value": v, "unit": u, "range": None, "flag": None} for t, v, u, _ in FOOT], ai, leave_out={"100.8"})
    d = client.get(f"/api/documents/{doc}").json()
    assert d["document"]["kind"] == "imaging" and d["results"] == []
    figures = d["study"]["measurements"]
    assert [m["label"] for m in figures] == [t for t, *_ in FOOT]
    assert figures[0] == {"label": "Foot Width (Left)", "value": "100.8", "unit": "mm", "page": 1, "unchecked": True}  # not in the page's text


def test_a_lab_report_with_an_esr_is_still_a_lab_report():
    cands = [pipeline.Candidate(n, v, None, u, None, None, None, 1, None, "text") for n, v, u in
             [("ESR", 12, "mm/hr"), ("Hemoglobin", 14, "g/dL"), ("Platelets", 250, "10^3/uL"), ("WBC", 7, "10^3/uL"), ("RBC", 5, "10^6/uL"), ("MCV", 88, "fL")]]
    assert not pipeline.looks_like_a_test(cands, {})


def test_a_report_read_as_lab_values_can_be_made_a_test(client, db, ai):
    pid = setup_alex(client)
    rows = [{"test": t, "value": v, "unit": u, "range": None, "flag": None} for t, v, u, _ in FOOT[:3]]  # too few to tell on its own
    doc = _report(client, pid, rows, ai)
    rs = client.get(f"/api/documents/{doc}").json()["results"]
    assert len(rs) == 3 and all(r["status"] == "pending" for r in rs)
    client.post(f"/api/results/{rs[0]['id']}/reject")
    out = client.post(f"/api/documents/{doc}/as-test")
    assert out.status_code == 200, out.text
    d = client.get(f"/api/documents/{doc}").json()
    assert d["document"]["kind"] == "imaging" and d["results"] == [] and d["study"]["status"] == "pending"
    assert [m["label"] for m in d["study"]["measurements"]] == [t for t, *_ in FOOT[1:3]]  # what was left out stays out
    assert client.post(f"/api/documents/{doc}/as-test").status_code == 409


def test_what_was_confirmed_is_never_made_a_test(client, db, ai):
    pid = setup_alex(client)
    doc = _report(client, pid, [{"test": "LDL Cholesterol", "value": "88", "unit": "mg/dL", "range": None, "flag": None}], ai)
    rid = client.get(f"/api/documents/{doc}").json()["results"][0]["id"]
    assert client.post(f"/api/results/{rid}/confirm").status_code == 200
    r = client.post(f"/api/documents/{doc}/as-test")
    assert r.status_code == 409 and "already confirmed" in r.json()["detail"]


def test_a_labs_own_test_is_kept_as_printed_and_not_asked_about_again(client, db, ai):
    pid = setup_alex(client)
    rows = [{"test": t, "value": v, "unit": u, "range": None, "flag": None} for t, v, u in OWN]
    doc = _report(client, pid, rows, ai)
    by = {r["printed_name"]: r for r in client.get(f"/api/documents/{doc}").json()["results"]}
    assert all(i["code"] == "unmapped" for i in by["Lab Special Index"]["issues"])
    one = client.post(f"/api/results/{by['Lab Special Index']['id']}/keep-as-printed")
    assert one.status_code == 200 and one.json()["status"] == "confirmed"
    assert client.post(f"/api/results/{by['LDL Cholesterol']['id']}/keep-as-printed").status_code == 409  # a test it knows
    assert client.post(f"/api/documents/{doc}/keep-as-printed").json() == {"kept": 1}  # Clinic Marker B; LDL is left to confirm
    assert client.get(f"/api/documents/{doc}").json()["document"]["status"] == "review"

    later = _report(client, pid, rows, ai, name="again.pdf")
    again = {r["printed_name"]: r for r in client.get(f"/api/documents/{later}").json()["results"]}
    assert again["Lab Special Index"]["issues"] == [] and again["Clinic Marker B"]["issues"] == []  # remembered for the household
    assert pipeline.learned_aliases(db) == {}  # nothing to map them to


def test_keeping_all_leaves_what_else_needs_a_look(client, db, ai):
    pid = setup_alex(client)
    doc = _report(client, pid, [{"test": "Lab Special Index", "value": "4.2", "unit": "U", "range": None, "flag": None},
                                {"test": "Clinic Marker B", "value": "999", "unit": "ng/mL", "range": None, "flag": None}], ai, leave_out={"999"})  # not on the page
    assert client.post(f"/api/documents/{doc}/keep-as-printed").json() == {"kept": 1}
    left = [r for r in client.get(f"/api/documents/{doc}").json()["results"] if r["status"] == "pending"]
    assert [r["printed_name"] for r in left] == ["Clinic Marker B"]
    assert db.scalar(select(Document.status).where(Document.id == doc)) == "review"
    assert db.scalar(select(ImagingStudy.id)) is None and db.scalar(select(LabResult.analyte).where(LabResult.printed_name == "Lab Special Index")) is None
