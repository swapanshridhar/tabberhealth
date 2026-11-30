"""Results printed as a word, such as an ANA profile's "Negative" and "Positive (++)": judged by what the test usually shows."""

from __future__ import annotations

from datetime import date

import pytest
from conftest import make_person
from sqlalchemy import select
from test_pipeline import ON, codes, upload

from tabberhealth.analytes import worded
from tabberhealth.demo import reports as R
from tabberhealth.insights import other_results
from tabberhealth.models import LabResult


@pytest.mark.parametrize("name, value, ref, want", [
    ("ANTI KU", "Negative", None, "ok"),
    ("ANTI KU", "Positive (++)", None, "abnormal"),
    ("DFS70", "Borderline (+)", None, "border"),
    ("ANTI-SSA-RO 60 ANTI BODIES", "Negative", None, "ok"),
    ("DS DNA ANTIBODIES", "Weakly positive", None, "border"),
    ("ANA (IFA)", "Positive 1:320, speckled", None, "abnormal"),
    ("HBsAg", "Non Reactive", None, "ok"),
    ("HIV I & II antibodies", "Reactive", None, "abnormal"),
    ("Urine sugar", "Nil", None, "ok"),
    ("A test it doesn't know", "Positive", "Negative", "abnormal"),  # the report's own reference
    ("A test it doesn't know", "Negative", None, None),  # nothing to go on: not guessed
    ("ANTI KU", "Negative", "Negative < 0.9, Positive > 1.1", None),  # a scale, not one usual answer
    ("Blood group", "B Positive", None, None),
    ("Rh factor", "Positive", None, None),
    ("Anti HBs", "Positive", None, None),  # immunity after the vaccine
    ("Rubella IgG antibody", "Positive", None, None),
    ("Urine colour", "Pale yellow", None, None),
])
def test_a_worded_result_is_judged_by_what_the_test_usually_shows(name, value, ref, want):
    assert worded.judge(name, value, ref) == want


def test_one_test_however_a_lab_prints_its_name():
    key = worded.same_test_key
    assert key("ANTI-JO-1(IMMUNOBLOT)") == key("Anti-Jo-1 antibodies") == key("Antibody to Jo 1")
    assert key("DS DNA ANTIBODIES") == key("Anti dsDNA")
    assert key("ANTI BODY TO SS-A RO-52") != key("ANTI-SSA-RO 60 ANTI BODIES")


def test_an_ana_profile_needs_a_look_only_at_what_isnt_negative(db, monkeypatch):
    from tabberhealth.ai.llm import save_config
    from tabberhealth.ingest import pipeline

    save_config(db, {"base_url": "http://fake-ai.local/v1", "model": "fake-7b"})
    rows = [("ANTI MI 2", "Negative"), ("ANTI KU", "Negative"), ("DFS70", "Borderline (+)"), ("ANTI-JO-1(IMMUNOBLOT)", "Positive (++)"),
            ("DS DNA ANTIBODIES", "Not detected"), ("Blood group", "B Positive")]

    def fake_extract(llm, text, header_hint=""):
        return {"report": {"patient_name": "EXAMPLE, ALEX", "birth_date": "1981-02-14", "collected_on": ON.isoformat(), "kind": "lab"},
                "results": [{"test": t, "value": v, "unit": None, "range": None, "flag": None} for t, v in rows]}

    monkeypatch.setattr(pipeline, "extract_text", fake_extract)
    doc = upload(db, make_person(db), R.us_report(R.ALEX, ON, {"ldl": 88})[0])
    rs = {r.printed_name: r for r in db.scalars(select(LabResult).where(LabResult.document_id == doc.id))}
    for name in ("ANTI MI 2", "ANTI KU", "DS DNA ANTIBODIES"):
        assert rs[name].flag == "ok" and codes(rs[name]) == set() and rs[name].analyte is None  # nothing to check one by one
    assert rs["DFS70"].flag == "border" and codes(rs["DFS70"]) == {"unusual"}
    jo1 = rs["ANTI-JO-1(IMMUNOBLOT)"]
    assert jo1.flag == "abnormal" and codes(jo1) == {"unusual"} and "Positive (++)" in jo1.issues[0]["text"]
    assert rs["Blood group"].flag is None and codes(rs["Blood group"]) == set()  # a fact, never flagged


def test_a_repeat_test_shows_the_result_before_it(db):
    alex = make_person(db)

    def add(name, text, on, flag):
        db.add(LabResult(person_id=alex.id, printed_name=name, value_text=text, collected_on=on, flag=flag, status="confirmed"))

    add("Anti-Ku antibodies", "Negative", date(2023, 5, 2), "ok")
    add("ANTI KU", "Positive (+)", date(2024, 7, 8), "abnormal")
    add("Urine colour", "Pale yellow", date(2024, 7, 8), None)
    db.commit()
    rows = {r["name"]: r for r in other_results(db, alex)}
    assert set(rows) == {"ANTI KU", "Urine colour"}  # one test, under its latest name
    ku = rows["ANTI KU"]
    assert ku["value_text"] == "Positive (+)" and ku["flag"] == "abnormal"
    assert ku["before"] == {"value": None, "value_text": "Negative", "unit": None, "flag": "ok", "on": "2023-05-02"}
    assert rows["Urine colour"]["before"] is None
