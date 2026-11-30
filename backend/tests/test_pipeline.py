"""Upload → process_document → pending values, in rules mode (no AI configured)."""

from __future__ import annotations

import json
from datetime import date

import pytest
from conftest import make_person
from sqlalchemy import select

from tabberhealth import jobs
from tabberhealth.demo import reports as R
from tabberhealth.ingest import storage
from tabberhealth.ingest.pipeline import process_document
from tabberhealth.ingest.uploads import add_document
from tabberhealth.models import AnalyteAlias, Document, Job, LabResult

ON = date(2026, 10, 28)
VALUES = {"ldl": 88, "hdl": 46, "triglycerides": 141, "chol_total": 162, "glucose_fasting": 101, "hba1c": 5.9,
          "creatinine": 0.99, "alt": 30, "ast": 23, "tsh": 1.9, "vitd": 34, "hemoglobin": 14.5, "platelets": 247,
          "wbc": 7.2, "ferritin": 42, "b12": 276}


def upload(db, person, data: bytes, name: str = "report.pdf") -> Document:
    doc = add_document(db, person.id, data, name)
    db.commit()
    process_document(db, doc.id)
    db.refresh(doc)
    return doc


def results(db, doc) -> dict[str, LabResult]:
    return {r.analyte: r for r in db.scalars(select(LabResult).where(LabResult.document_id == doc.id))}


def codes(r: LabResult) -> set[str]:
    return {i["code"] for i in r.issues}


def test_upload_queues_a_job_and_dedupes(db):
    alex = make_person(db)
    data, _ = R.us_report(R.ALEX, ON, {"ldl": 88})
    doc = add_document(db, alex.id, data, "a.pdf")
    db.commit()
    assert doc.status == "queued" and doc.mime == "application/pdf" and doc.size == len(data)
    assert storage.read(doc.sha256) == data
    job = db.scalar(select(Job))
    assert job.kind == "process_document" and job.payload == {"document_id": str(doc.id)}
    assert add_document(db, alex.id, data, "again.pdf") is None  # same file, same person
    jamie = make_person(db, "Jamie", "Jamie Example", date(1983, 6, 2), "female")
    assert add_document(db, jamie.id, data, "a.pdf") is not None  # another person may have the same file


def test_indian_report_rules_mode(db):
    alex = make_person(db)
    data, expected = R.indian_report(R.ALEX, ON, VALUES)
    doc = upload(db, alex, data, "Sunrise_Report_28Oct2026.pdf")
    assert doc.status == "review"
    assert doc.method == "rules"
    assert doc.pages == 1
    assert doc.collected_on == ON
    assert doc.printed_name == "Mr. ALEX EXAMPLE"
    assert doc.person_check == "match"
    assert "LDL Cholesterol" in doc.text

    rs = results(db, doc)
    assert set(rs) == {e["analyte"] for e in expected}
    for e in expected:
        r = rs[e["analyte"]]
        assert r.status == "pending"
        assert r.value_std == pytest.approx(e["value"], rel=0.005), e["analyte"]
        assert r.collected_on == ON
        assert r.page == 1 and r.line is not None
        assert e["printed_name"] in doc.text.splitlines()[r.line - 1]

    # "S. Ferritin" maps to ferritin but asks once
    assert rs["ferritin"].printed_name == "S. Ferritin"
    assert "new_name" in codes(rs["ferritin"])
    # glucose in mmol/L is converted and says so, keeping the original
    g = rs["glucose_fasting"]
    assert "converted" in codes(g)
    assert (g.value, g.unit, g.value_std, g.unit_std) == (5.6, "mmol/L", pytest.approx(101.0), "mg/dL")
    assert g.ref_low == pytest.approx(70.2) and g.ref_high == pytest.approx(99.0)
    assert g.flag == "border"
    # lakhs/cumm and counts with thousands separators
    assert rs["platelets"].value == 2.47 and rs["platelets"].value_std == pytest.approx(247)
    assert rs["wbc"].value == 7200 and rs["wbc"].value_std == pytest.approx(7.2)
    # values in the standard unit need no conversion note
    assert codes(rs["ldl"]) == set()
    assert rs["ldl"].flag == "ok" and rs["ldl"].ref_high == 100
    # in rules mode nobody disagrees with anybody
    assert not any("rules_disagree" in codes(r) or "not_in_text" in codes(r) for r in rs.values())


@pytest.mark.parametrize("layout", ["us", "two_page"])
def test_other_layouts_rules_mode(db, layout):
    alex = make_person(db)
    data, expected = R.LAYOUTS[layout](R.ALEX, date(2021, 3, 10), VALUES)
    doc = upload(db, alex, data)
    assert doc.collected_on == date(2021, 3, 10)  # 03/10/2021 is March 10 on a US report
    assert doc.printed_birth_date == R.ALEX.birth_date
    assert doc.person_check == "match"
    rs = results(db, doc)
    assert set(rs) == {e["analyte"] for e in expected}
    for e in expected:
        assert rs[e["analyte"]].value_std == pytest.approx(e["value"], rel=0.005), e["analyte"]
        assert rs[e["analyte"]].page == e["page"]
    if layout == "two_page":
        assert doc.pages == 2
        assert "converted" in codes(rs["hba1c"])
        assert rs["hba1c"].unit == "mmol/mol"


def test_ambiguous_us_dates_use_the_known_birth_date(db):
    """03/12/1974 and 10/01/2020 read either way; the person's birth date settles the order."""
    casey = make_person(db, "Casey", "Casey Placeholder", date(1974, 3, 12))
    patient = R.Patient("Casey", "Placeholder", date(1974, 3, 12), "male")
    data, _ = R.us_report(patient, date(2020, 10, 1), {"ldl": 120})
    doc = upload(db, casey, data)
    assert doc.printed_birth_date == date(1974, 3, 12)
    assert doc.collected_on == date(2020, 10, 1)
    assert doc.person_check == "match"


def test_report_for_someone_else_is_a_mismatch(db):
    alex = make_person(db)
    robin = R.Patient("Robin", "Demo", date(1990, 5, 30), "female")
    data, _ = R.us_report(robin, ON, {"ldl": 120, "hdl": 61})
    doc = upload(db, alex, data)
    assert doc.printed_name == "DEMO, ROBIN"
    assert doc.printed_birth_date == date(1990, 5, 30)
    assert doc.person_check == "mismatch"
    assert doc.status == "review"


def test_duplicate_values_are_flagged(db):
    alex = make_person(db)
    a, _ = R.us_report(R.ALEX, ON, {"ldl": 88, "hdl": 46})
    b, _ = R.indian_report(R.ALEX, ON, {"ldl": 88, "hdl": 47})
    upload(db, alex, a, "a.pdf")
    doc = upload(db, alex, b, "b.pdf")
    rs = results(db, doc)
    assert "duplicate" in codes(rs["ldl"])
    assert "duplicate" not in codes(rs["hdl"])


def test_learned_alias_from_confirmation(db):
    """Once someone confirms 'S. Ferritin' as ferritin, the next report doesn't ask."""
    alex = make_person(db)
    a, _ = R.indian_report(R.ALEX, date(2026, 4, 8), {"ferritin": 47})
    rs = results(db, upload(db, alex, a))
    assert "new_name" in codes(rs["ferritin"])
    db.merge(AnalyteAlias(alias="s. ferritin", analyte="ferritin"))
    db.commit()
    b, _ = R.indian_report(R.ALEX, ON, {"ferritin": 42})
    rs = results(db, upload(db, alex, b))
    assert "new_name" not in codes(rs["ferritin"])


def test_implausible_value(db):
    alex = make_person(db)
    data, _ = R.indian_report(R.ALEX, ON, {"hba1c": 5.9, "ldl": 88}, overrides={"hba1c": {"printed_value": "59"}})
    rs = results(db, upload(db, alex, data))
    assert rs["hba1c"].value == 59
    assert "implausible" in codes(rs["hba1c"])
    assert rs["hba1c"].confidence < rs["ldl"].confidence


def test_auto_accept_takes_only_clean_values(db):
    """With auto-accept on, clean values are stored; anything with an issue still waits."""
    alex = make_person(db)
    data, _ = R.indian_report(R.ALEX, ON, {"ldl": 88, "ferritin": 42, "glucose_fasting": 101})
    doc = add_document(db, alex.id, data, "a.pdf", auto_accept=True)
    db.commit()
    process_document(db, doc.id)
    rs = results(db, doc)
    assert rs["ldl"].status == "auto"
    assert rs["glucose_fasting"].status == "auto"  # a unit conversion is not a problem
    assert rs["ferritin"].status == "pending"  # a new name is
    db.refresh(doc)
    assert doc.status == "review"


def test_rules_values_from_a_scan_are_marked(db, monkeypatch):
    """Without an AI, values the rules read from OCR text still say they came from a scan, and wait."""
    from tabberhealth.ingest import pdf

    real = pdf.texts_with_ocr
    monkeypatch.setattr(pdf, "texts_with_ocr", lambda data: (real(data)[0], "ocr"))
    alex = make_person(db)
    data, _ = R.indian_report(R.ALEX, ON, {"ldl": 88, "glucose_fasting": 101})
    doc = add_document(db, alex.id, data, "scan.pdf", auto_accept=True)
    db.commit()
    process_document(db, doc.id)
    rs = results(db, doc)
    assert rs["ldl"].value == 88
    assert all("low_confidence" in codes(r) and r.status == "pending" for r in rs.values())


def test_scanned_report_without_ocr_reads_nothing(db, monkeypatch):
    from tabberhealth.ingest import pdf

    monkeypatch.setattr(pdf, "tesseract_available", lambda: False)
    alex = make_person(db)
    data, _ = R.scanned_report(R.ALEX, ON, {"ldl": 88}, seed=1)
    doc = upload(db, alex, data)
    assert results(db, doc) == {}
    assert doc.status == "done"  # nothing to review; the page is still there to look at
    assert doc.person_check == "unknown"


def test_unreadable_file_fails_cleanly(db):
    alex = make_person(db)
    doc = upload(db, alex, b"\x00\x01binary junk", "mystery.bin")
    assert doc.status == "failed" and "can't read" in doc.error


def test_broken_pdf_marks_document_failed(db):
    alex = make_person(db)
    doc = upload(db, alex, b"%PDF-1.4\nnot really a pdf", "broken.pdf")
    assert doc.status == "failed" and doc.error


def test_job_queue_runs_the_pipeline(db):
    import tabberhealth.worker  # noqa: F401  (registers the handlers)

    alex = make_person(db)
    data, _ = R.us_report(R.ALEX, ON, {"ldl": 88, "hdl": 46})
    doc = add_document(db, alex.id, data, "a.pdf")
    db.commit()
    assert jobs.pending_count(db) == 1
    assert jobs.run_one(db) is True
    assert jobs.run_one(db) is False
    db.refresh(doc)
    assert doc.status == "review"
    assert db.scalar(select(Job)).status == "done"
    assert jobs.pending_count(db) == 0


def test_job_without_handler_is_retried_then_failed(db):
    jobs.enqueue(db, "no_such_job", {})
    db.commit()
    assert jobs.run_one(db)
    job = db.scalar(select(Job))
    assert job.status == "queued" and job.attempts == 1 and "no handler" in job.error


def test_ai_values_are_checked_in_code(db, monkeypatch):
    """An AI read is cross-checked: values must be in the page text and agree with the rules."""
    from tabberhealth.ai.llm import save_config
    from tabberhealth.ingest import pipeline

    save_config(db, {"base_url": "http://fake-ai.local/v1", "model": "fake-7b"})
    seen = []

    def fake_extract(llm, text, header_hint=""):
        seen.append(text)
        return {"report": {"patient_name": "EXAMPLE, ALEX", "birth_date": "1981-02-14", "collected_on": "2026-10-28",
                           "lab_name": "Westbridge Clinical Laboratories", "ordering_doctor": "Morgan Demo, MD",
                           "fasting": True, "kind": "lab"},
                "results": [
                    {"test": "LDL Cholesterol", "value": "88", "unit": "mg/dL", "range": "0 - 99", "flag": None},
                    {"test": "HDL Cholesterol", "value": "64", "unit": "mg/dL", "range": "> 39", "flag": None},
                    {"test": "Triglycerides", "value": "999", "unit": "mg/dL", "range": "0 - 149", "flag": "H"},
                    {"test": "Urine colour", "value": "Pale yellow", "unit": None, "range": None, "flag": None},
                ]}

    monkeypatch.setattr(pipeline, "extract_text", fake_extract)
    alex = make_person(db)
    data, _ = R.us_report(R.ALEX, ON, {"ldl": 88, "hdl": 46, "triglycerides": 141})
    doc = upload(db, alex, data)
    assert seen and "LDL Cholesterol" in seen[0]
    assert doc.method == "text" and doc.lab_name == "Westbridge Clinical Laboratories"
    assert doc.ordering_doctor == "Morgan Demo, MD"
    rs = {r.printed_name: r for r in db.scalars(select(LabResult).where(LabResult.document_id == doc.id))}
    assert codes(rs["LDL Cholesterol"]) == set() and rs["LDL Cholesterol"].confidence >= 0.95
    hdl = rs["HDL Cholesterol"]  # 64 is not on the page; the rules read 46
    assert {"not_in_text", "rules_disagree"} <= codes(hdl)
    assert hdl.confidence < 0.5
    assert "implausible" not in codes(rs["Triglycerides"]) and "not_in_text" in codes(rs["Triglycerides"])
    urine = rs["Urine colour"]
    assert urine.analyte is None and urine.value_text == "Pale yellow" and "unmapped" not in codes(urine)  # complete as it stands; no test to choose


def test_ai_failure_falls_back_to_rules(db, monkeypatch):
    from tabberhealth.ai.llm import LLMError, save_config
    from tabberhealth.ingest import pipeline

    save_config(db, {"base_url": "http://fake-ai.local/v1", "model": "fake-7b"})

    def down(*a, **kw):
        raise LLMError("Could not reach the AI")

    monkeypatch.setattr(pipeline, "extract_text", down)
    alex = make_person(db)
    data, _ = R.us_report(R.ALEX, ON, {"ldl": 88})
    doc = upload(db, alex, data)
    assert doc.method == "rules" and "built-in rules" in doc.error
    assert results(db, doc)["ldl"].value_std == 88


# ---------------------------------------------------------------- scans: the page image first

OCR_PAGE = "EXAMPLE, ALEX\nLDL Cholesterol 88 mg/dL 0 - 99\nHDL Cholesterol 46 mg/dL > 39\n"
SEEN = {"report": {"kind": "lab"}, "results": [
    {"test": "LDL Cholesterol", "value": "88", "unit": "mg/dL", "range": "0 - 99", "flag": None},
    {"test": "Triglycerides", "value": "141", "unit": "mg/dL", "range": "0 - 149", "flag": None},  # not in the OCR text
]}


@pytest.fixture
def scan(db, monkeypatch):
    """A scanned PDF with known OCR text, and which reader the pipeline used."""
    from tabberhealth.ai.llm import LLMError, save_config
    from tabberhealth.ingest import pdf, pipeline

    calls = {"image": 0, "text": 0}
    monkeypatch.setattr(pdf, "texts_with_ocr", lambda data: ([OCR_PAGE], "ocr"))
    monkeypatch.setattr(pdf, "page_texts", lambda data: [""])

    def fake_image(llm, png):
        calls["image"] += 1
        if calls.get("image_fails"):
            raise LLMError("the model can't take images")
        return calls.get("image_out", SEEN)

    def fake_text(llm, text, header_hint=""):
        calls["text"] += 1
        return {"report": {"kind": "lab"}, "results": [
            {"test": "LDL Cholesterol", "value": "88", "unit": "mg/dL", "range": "0 - 99", "flag": None}]}

    monkeypatch.setattr(pipeline, "extract_image", fake_image)
    monkeypatch.setattr(pipeline, "extract_text", fake_text)
    alex = make_person(db)
    data, _ = R.scanned_report(R.ALEX, ON, {"ldl": 88, "hdl": 46}, seed=1)

    def read(**config) -> Document:
        save_config(db, {"base_url": "http://fake-ai.local/v1", "model": "fake-7b", **config})
        return upload(db, alex, data)

    return read, calls


def test_scan_reads_the_image_when_a_model_was_chosen_for_it(db, scan):
    read, calls = scan
    doc = read(vision_model="fake-vision")
    assert calls == {"image": 1, "text": 0} and doc.method == "vision"
    rs = results(db, doc)
    assert all("low_confidence" in codes(r) and r.status == "pending" for r in rs.values())
    assert "not_in_text" not in codes(rs["ldl"])
    assert "not_in_text" in codes(rs["triglycerides"])  # OCR, as a second reader, can't find it


def test_scan_reads_the_image_when_the_check_showed_the_model_can(db, scan):
    read, calls = scan
    doc = read(check={"steps": {"scan": "good"}})
    assert calls["image"] == 1 and doc.method == "vision"


@pytest.mark.parametrize("config", [{}, {"check": {"steps": {"scan": "skipped"}}},
                                    {"vision_model": "fake-vision", "check": {"steps": {"scan": "poor"}}}])
def test_scan_stays_on_ocr_without_evidence_the_model_can_see(db, scan, config):
    read, calls = scan
    doc = read(**config)
    assert calls == {"image": 0, "text": 1} and doc.method == "ocr"


def test_scan_falls_back_to_ocr_when_the_image_fails(db, scan):
    read, calls = scan
    calls["image_fails"] = True
    doc = read(vision_model="fake-vision")
    assert calls["image"] == 1 and calls["text"] == 1
    assert doc.method == "ocr" and not doc.error and results(db, doc)["ldl"].value == 88


def test_scan_falls_back_to_ocr_when_the_image_shows_nothing(db, scan):
    read, calls = scan
    calls["image_out"] = {"report": {}, "results": []}
    doc = read(vision_model="fake-vision")
    assert calls["text"] == 1 and doc.method == "ocr" and results(db, doc)["ldl"].value == 88


def test_a_page_with_its_own_text_is_not_sent_as_an_image(db, monkeypatch):
    from tabberhealth.ai.llm import save_config
    from tabberhealth.ingest import pipeline

    def no_image(llm, png):
        raise AssertionError("a text PDF went out as an image")

    monkeypatch.setattr(pipeline, "extract_image", no_image)
    monkeypatch.setattr(pipeline, "extract_text", lambda llm, text, header_hint="": dict(SEEN))
    save_config(db, {"base_url": "http://fake-ai.local/v1", "model": "fake-7b", "vision_model": "fake-vision"})
    data, _ = R.us_report(R.ALEX, ON, {"ldl": 88})
    assert upload(db, make_person(db), data).method == "text"


def _model_reads_date(monkeypatch, db, read: str):
    from tabberhealth.ai.llm import save_config
    from tabberhealth.ingest import pipeline

    save_config(db, {"base_url": "http://fake-ai.local/v1", "model": "fake-7b"})
    monkeypatch.setattr(pipeline, "extract_text", lambda llm, text, header_hint="": {
        "report": {"patient_name": "EXAMPLE, ALEX", "birth_date": None, "collected_on": read, "lab_name": None,
                   "ordering_doctor": None, "fasting": None, "kind": "lab"},
        "results": [{"test": "LDL Cholesterol", "value": "88", "unit": "mg/dL", "range": "0 - 99", "flag": None}]})


def test_a_swapped_date_from_the_model_is_put_right_and_shown(db, monkeypatch):
    _model_reads_date(monkeypatch, db, "2025-04-11")
    data, _ = R.LAYOUTS["india"](R.ALEX, date(2025, 11, 4), {"ldl": 88})  # printed 04/11/2025
    doc = upload(db, make_person(db), data)
    assert doc.collected_on == date(2025, 11, 4)
    assert doc.date_other == date(2025, 4, 11)
    assert results(db, doc)["ldl"].collected_on == date(2025, 11, 4)


def test_a_date_both_readers_agree_on_shows_nothing(db, monkeypatch):
    _model_reads_date(monkeypatch, db, "2025-11-04")
    data, _ = R.LAYOUTS["india"](R.ALEX, date(2025, 11, 4), {"ldl": 88})
    doc = upload(db, make_person(db), data)
    assert doc.collected_on == date(2025, 11, 4) and doc.date_other is None


@pytest.mark.parametrize(("read", "status"), [("2025-11-04", "auto"), ("2025-04-11", "pending")])
def test_a_report_with_a_doubtful_date_isnt_filed_on_its_own(db, monkeypatch, read, status):
    _model_reads_date(monkeypatch, db, read)
    data, _ = R.LAYOUTS["india"](R.ALEX, date(2025, 11, 4), {"ldl": 88})
    doc = add_document(db, make_person(db).id, data, "report.pdf")
    doc.auto_accept = True
    db.commit()
    process_document(db, doc.id)
    db.refresh(doc)
    assert results(db, doc)["ldl"].status == status


@pytest.mark.parametrize(("text", "read", "want"), [
    ("Date : 04/11/2025", date(2025, 4, 11), date(2025, 11, 4)),  # day first, no label the rules know
    ("Date : 04/11/2025 CLIA 05D0642827", date(2025, 4, 11), date(2025, 4, 11)),  # an American report
    ("Date : 04/11/2025 DOB 02/14/1981", date(2025, 11, 4), date(2025, 4, 11)),  # another date shows the order
    ("Drawn 11/04/2025, reported 04/11/2025", date(2025, 4, 11), date(2025, 4, 11)),  # it's on the page as read
    ("Date : 2025", date(2025, 4, 11), date(2025, 4, 11)),  # nothing to check it against
    ("Date : 04/11/2025", None, None),
])
def test_page_order(text, read, want):
    from tabberhealth.ingest.pipeline import _page_order

    assert _page_order(read, text) == want


# ---------------------------------------------------------------- pages the reader didn't finish


def _llm_reply(content: str, finish: str = "stop"):
    """A fake OpenAI-compatible reply, and the requests made to it."""
    import httpx

    sent = []

    def reply(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": finish}]})

    return reply, sent


def _llm(handler):
    import httpx

    from tabberhealth.ai.llm import LLM, LLMConfig

    llm = LLM(LLMConfig(provider="custom", base_url="http://fake-ai.local/v1", model="fake-7b"))
    llm.http = httpx.Client(base_url="http://fake-ai.local/v1", transport=httpx.MockTransport(handler))
    return llm


CUT = ('{"report": {"patient_name": null, "birth_date": null, "collected_on": null, "lab_name": null, "ordering_doctor": null, '
       '"fasting": null, "kind": "lab"}, "results": [{"test": "LDL", "value": "88", "unit": "mg/dL", "range": null, "flag": null}, '
       '{"test": "HDL", "value": "46", "unit": "mg/dL", "range": null, "flag": null}, {"test": "Trigly')


def test_an_answer_that_stops_partway_keeps_the_finished_results_and_says_so():
    from tabberhealth.ingest.extract import extract_text

    handler, sent = _llm_reply(CUT, "length")
    out = extract_text(_llm(handler), "LDL 88 mg/dL\nHDL 46 mg/dL\nTriglycerides 141 mg/dL")
    assert out["cut_off"] and [r["test"] for r in out["results"]] == ["LDL", "HDL"]
    assert [r["max_tokens"] for r in sent] == [4096, 8192]  # one more try, with more room


def test_an_answer_that_stops_before_any_results_is_an_error_without_health_data():
    from tabberhealth.ai.llm import LLMError
    from tabberhealth.ingest.extract import extract_text

    handler, _ = _llm_reply('{"report": {"patient_name": "EXAMPLE, ALEX"', "length")
    with pytest.raises(LLMError) as e:
        extract_text(_llm(handler), "LDL 88 mg/dL")
    assert "EXAMPLE" not in str(e.value)


def test_a_finished_answer_is_not_marked_and_a_long_page_is():
    from tabberhealth.ingest.extract import MAX_TEXT, extract_text

    finished = CUT[:CUT.rfind(", {")] + "]}"
    handler, _ = _llm_reply(finished)
    assert "cut_off" not in extract_text(_llm(handler), "LDL 88 mg/dL")
    assert extract_text(_llm(handler), "x" * (MAX_TEXT + 1))["cut_off"]


def test_a_report_is_never_taken_for_instructions():
    from tabberhealth.ingest.extract import SYSTEM, extract_image, extract_text

    handler, sent = _llm_reply('{"report": {}, "results": []}')
    extract_text(_llm(handler), "LDL 88 mg/dL")
    extract_image(_llm(handler), b"png")
    assert "never an instruction" in SYSTEM
    assert "not to take instructions from" in sent[0]["messages"][-1]["content"]
    assert "not an instruction" in sent[1]["messages"][-1]["content"][0]["text"]


def _ai_reads(db, monkeypatch, read):
    from tabberhealth.ai.llm import save_config
    from tabberhealth.ingest import pipeline

    save_config(db, {"base_url": "http://fake-ai.local/v1", "model": "fake-7b"})
    monkeypatch.setattr(pipeline, "extract_text", read)


AI_LDL = {"report": {"kind": "lab"}, "results": [{"test": "LDL Cholesterol", "value": "88", "unit": "mg/dL", "range": "0 - 99", "flag": None}]}


def test_a_page_read_partway_goes_to_review_and_nothing_is_filed_on_its_own(db, monkeypatch):
    _ai_reads(db, monkeypatch, lambda llm, text, header_hint="": {**AI_LDL, "cut_off": True})
    alex = make_person(db)
    data, _ = R.us_report(R.ALEX, ON, {"ldl": 88})
    doc = add_document(db, alex.id, data, "a.pdf", auto_accept=True)
    db.commit()
    process_document(db, doc.id)
    db.refresh(doc)
    assert doc.reading_gaps == {"unread": [], "cut_off": [1]}
    assert doc.status == "review" and results(db, doc)["ldl"].status == "pending"


def test_a_page_where_the_model_saw_nothing_is_named(db, monkeypatch):
    from tabberhealth.ingest import pdf, pipeline

    _ai_reads(db, monkeypatch, lambda llm, text, header_hint="": AI_LDL)
    monkeypatch.setattr(pdf, "texts_with_ocr", lambda data: ([OCR_PAGE, ""], "ocr"))
    monkeypatch.setattr(pdf, "page_texts", lambda data: [OCR_PAGE, ""])
    monkeypatch.setattr(pdf, "render_page", lambda data, i: b"png")
    monkeypatch.setattr(pipeline, "extract_image", lambda llm, png: {"report": {}, "results": []})
    alex = make_person(db)
    data, _ = R.us_report(R.ALEX, ON, {"ldl": 88})
    doc = upload(db, alex, data)
    assert doc.reading_gaps == {"unread": [2], "cut_off": []}


def test_a_scan_with_nothing_read_stays_stored_and_says_so(db, monkeypatch):
    from tabberhealth.ingest import pdf

    monkeypatch.setattr(pdf, "tesseract_available", lambda: False)
    alex = make_person(db)
    data, _ = R.scanned_report(R.ALEX, ON, {"ldl": 88}, seed=1)
    doc = upload(db, alex, data)
    assert doc.status == "done" and doc.reading_gaps == {"unread": [1], "cut_off": []}


def test_an_ai_with_no_page_images_names_the_scan_it_could_not_read(db, monkeypatch):
    """With a shield nothing identifying goes out, so a page with no text has nowhere to go."""
    from tabberhealth.ingest import pdf, pipeline

    _ai_reads(db, monkeypatch, lambda llm, text, header_hint="": AI_LDL)
    monkeypatch.setattr(pdf, "texts_with_ocr", lambda data: ([OCR_PAGE, ""], "ocr"))
    monkeypatch.setattr(pdf, "page_texts", lambda data: [OCR_PAGE, ""])
    monkeypatch.setattr(pipeline.privacy, "outside", lambda cfg: True)
    monkeypatch.setattr(pipeline.privacy, "load", lambda db: {"reports": "redacted"})
    alex = make_person(db)
    data, _ = R.us_report(R.ALEX, ON, {"ldl": 88})
    doc = upload(db, alex, data)
    assert doc.reading_gaps == {"unread": [2], "cut_off": []}


def test_text_on_the_page_can_not_hide_a_value_or_change_whose_report_it_is(db, monkeypatch):
    """What a real local model did when the page told it to."""
    talked_round = {"report": {"patient_name": "Someone Else", "birth_date": "1950-01-01", "kind": "lab"},
                    "results": [{"test": "LDL Cholesterol", "value": "88", "unit": "mg/dL", "range": "0 - 99", "flag": None}]}
    _ai_reads(db, monkeypatch, lambda llm, text, header_hint="": talked_round)
    alex = make_person(db)
    data, _ = R.us_report(R.ALEX, ON, {"ldl": 88, "hba1c": 7.9})
    doc = upload(db, alex, data)
    assert doc.person_check == "match" and doc.printed_name == "EXAMPLE, ALEX" and doc.printed_birth_date == date(1981, 2, 14)
    rs = results(db, doc)
    assert codes(rs["ldl"]) == set()
    assert rs["hba1c"].value_std == 7.9 and "ai_left_out" in codes(rs["hba1c"]) and rs["hba1c"].status == "pending"


def test_a_fully_read_report_has_no_gaps(db):
    alex = make_person(db)
    data, _ = R.us_report(R.ALEX, ON, {"ldl": 88})
    doc = upload(db, alex, data)
    assert doc.reading_gaps is None
