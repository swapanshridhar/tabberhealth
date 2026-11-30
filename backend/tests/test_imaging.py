"""Scans and X-rays: the written report is read, checked against the page, and confirmed by a person. Images go to no AI."""

from __future__ import annotations

import uuid
from datetime import date, timedelta

import pytest
from conftest import make_person
from sqlalchemy import select
from test_api import run_jobs, setup_alex

from tabberhealth.ai.privacy import WITHHELD_TOOLS
from tabberhealth.ai.tools import Tools
from tabberhealth.demo import reports as R
from tabberhealth.ingest import imaging, pipeline
from tabberhealth.ingest.imaging import follow_up_date, looks_like_report, on_the_page, sections
from tabberhealth.models import Document, ImagingStudy, LabResult, Person, Reminder

TEXT = """Sunrise Imaging Centre
Patient: EXAMPLE, ALEX    Date of study: 12 Mar 2026
Referred by: Dr Morgan Demo
MRI LEFT KNEE WITHOUT CONTRAST

FINDINGS:
There is a horizontal tear of the posterior horn of the medial meniscus.
Small joint effusion.

IMPRESSION:
Medial meniscal tear.

RECOMMENDATION:
Orthopaedic review. Repeat MRI in 6 months if symptoms persist.
"""


def test_finding_a_report_and_its_sections():
    assert looks_like_report(TEXT, 0)
    assert imaging.modality_in(TEXT) == "mri"
    assert imaging.report_date(TEXT) == date(2026, 3, 12)
    got = sections(TEXT)
    assert got["impression"] == "Medial meniscal tear." and "posterior horn" in got["findings"] and "Repeat MRI" in got["follow_up"]


def test_a_lab_report_is_not_a_scan():
    assert not looks_like_report("Patient: Alex\nX-ray clinic\nFindings: see below\n", 5)  # it has lab values
    assert not looks_like_report("LDL 88 mg/dL\nHDL 46 mg/dL\nTSH 1.9\nGlucose 90", 4)
    assert not looks_like_report("Findings: normal\nNo scan named here at all\n", 0)


@pytest.mark.parametrize("text,on,due", [
    ("Repeat in 6 months", date(2026, 3, 12), date(2026, 9, 12)),
    ("Follow up after 2 weeks", date(2026, 3, 12), date(2026, 3, 26)),
    ("Repeat in one year", date(2026, 3, 12), date(2027, 3, 12)),
    ("Repeat in 3 months", date(2026, 11, 30), date(2027, 2, 28)),  # a shorter month
    ("Clinical correlation advised", date(2026, 3, 12), None),
    ("Repeat in 6 months", None, None),
])
def test_when_a_follow_up_falls(text, on, due):
    assert follow_up_date(text, on) == due


class FakeLLM:
    def __init__(self, reply):
        self.reply, self.calls = reply, []

    def json(self, msgs, schema, **kw):
        self.calls.append(msgs)
        return self.reply


def test_what_the_ai_says_counts_only_if_it_is_on_the_page():
    llm = FakeLLM({"modality": "mri", "body_part": "Left knee", "facility": "Sunrise Imaging Centre", "ordered_by": "Dr Someone Else",
                   "findings": "Everything is normal and nothing is wrong.", "impression": "Medial meniscal tear.", "follow_up": None})
    read = imaging.read_report(llm, TEXT)
    assert read["findings"].startswith("There is a horizontal tear")  # its invention lost to the printed section
    assert read["impression"] == "Medial meniscal tear." and read["body_part"] == "Left knee"
    assert read["ordered_by"] == "Dr Morgan Demo" and set(read["not_on_page"]) == {"findings", "ordered_by"}
    assert on_the_page("medial   MENISCAL\ntear", TEXT)


def test_a_shortened_copy_never_replaces_the_printed_section():
    printed = TEXT.replace("Medial meniscal tear.", "1. Medial meniscal tear.\n2. Suspicious lesion, biopsy recommended.")
    llm = FakeLLM({"modality": "mri", "body_part": None, "facility": None, "ordered_by": None, "findings": None,
                   "impression": "1. Medial meniscal tear.", "follow_up": None})
    assert "biopsy" in imaging.read_report(llm, printed)["impression"]


def test_the_scan_named_first_is_the_scan():
    assert imaging.modality_in("CT CHEST\nFINDINGS: nodule.\nRecommend MRI.") == "ct"
    assert imaging.modality_in("PET-CT whole body") == "pet"
    llm = FakeLLM({"modality": "xray", "body_part": None, "facility": None, "ordered_by": None, "findings": None, "impression": None, "follow_up": None})
    assert imaging.read_report(llm, TEXT)["modality"] == "mri"  # no X-ray is named on the page


ADDENDUM = """CT ABDOMEN
FINDINGS:
A lesion in segment VI.
IMPRESSION:
Segment VI liver lesion, likely a haemangioma.
Digitally signed 21-Jan-2026
ADDENDUM (22-Jan-2026):
The lesion shows washout.
REVISED IMPRESSION: Suspicious for hepatocellular carcinoma. The impression of haemangioma above is withdrawn.
"""


@pytest.mark.parametrize("llm", [None, "shorter", "the withdrawn opinion only"])
def test_an_addendum_that_changes_the_conclusion_comes_first_and_is_never_lost(llm):
    fake = llm and FakeLLM({"modality": "ct", "body_part": None, "facility": None, "ordered_by": None, "findings": None,
                            "impression": "Segment VI liver lesion, likely a haemangioma.", "follow_up": None})
    got = imaging.read_report(fake, ADDENDUM)["impression"]
    assert got.startswith("ADDENDUM") and "hepatocellular carcinoma" in got and "withdrawn" in got and "haemangioma" in got
    assert got.index("hepatocellular") < got.index("likely a haemangioma")


def test_a_signature_and_page_number_stay_out_of_the_words():
    got = sections(TEXT + "\nElectronically signed by Dr Demo\nPage 1 of 1\n")
    assert got["follow_up"].endswith("if symptoms persist.")


def test_headings_and_titles_differ_by_country_and_clinic():
    assert looks_like_report("Name: Pat\nX-RAY CHEST PA VIEW\nOBSERVATIONS:\nClear.\nOPINION:\nNo active lesion.\n", 0)
    assert not looks_like_report("Dear colleague,\nThe MRI you arranged is still awaited.\n\nConclusion: review in a month.\n", 0)


@pytest.mark.parametrize("line,want", [
    ("Date of examination: 22-Jan-2026", date(2026, 1, 22)),
    ("Study Date : 12th January 2026       Report No. : MR/26/0188", date(2026, 1, 12)),
    ("Exam Date/Time: 09/27/2026 13:42", date(2026, 9, 27)),
    ("Date : 05.02.2026", date(2026, 2, 5)),
    ("DOB: 1948/11/02\nDATE OF EXAMINATION: 2026/05/07\nDATE OF REPORT: 2026/05/08", date(2026, 5, 7)),
    ("Birth date: 14/02/1981\nDate of birth: 14/02/1981\nReport date: 01/03/2026", None),
    ("Report date: 01/03/2026\nScan date: 20/02/2026", date(2026, 2, 20)),
])
def test_finding_the_date_of_the_scan(line, want):
    assert imaging.report_date(line) == want


def test_ocr_marks_dont_hide_a_heading_or_an_interval():
    got = sections("REPORT.\nLiver: normal.\nCONCLUSION ;\nNo lesion.\nADVICE .\nRepeat X-ray after. 3 months.\n")
    assert got == {"findings": "Liver: normal.", "impression": "No lesion.", "follow_up": "Repeat X-ray after. 3 months."}
    assert follow_up_date(got["follow_up"], date(2026, 2, 5)) == date(2026, 5, 5)
    assert on_the_page("segment 7, concerning", "lesion in segment .7, concerning for")
    assert not on_the_page("segment 7.5", "lesion in segment 75")
    assert not on_the_page("T-score 2.7", "T-score -2.7")


def test_pet_ct_is_a_pet_scan_and_an_uppercase_title_can_end_in_an_ocr_mark():
    assert imaging.modality_in("EXAM: FDG PET/CT, SKULL BASE TO MID THIGH") == "pet"
    assert looks_like_report("X-RAY CHEST PA VIEW.\nOBSERVATION:\nClear.\n", 0)


def test_a_report_the_ai_calls_a_scan_is_filed_as_one_though_its_headings_didnt_show_it(client, db, monkeypatch):
    from tabberhealth.ai.llm import save_config

    plain = "Sample Radiology\nPatient: Example, Alex\nRIGHT ANKLE - 3 VIEWS\nFindings\nNo acute fracture is seen.\nConclusion\nNo acute fracture.\n"
    monkeypatch.setattr(pipeline, "extract_text", lambda *a, **kw: {"report": {"kind": "imaging"}, "results": []})
    monkeypatch.setattr(imaging.LLM, "json", lambda *a, **kw: {"modality": "xray", "study_date": None, "body_part": "RIGHT ANKLE", "facility": None, "ordered_by": None,
                                                               "findings": None, "impression": None, "follow_up": None})
    pid = setup_alex(client)
    save_config(db, {"base_url": "http://fake-ai.local/v1", "model": "fake-7b"})
    db.commit()
    client.post(f"/api/people/{pid}/documents", files=[("files", ("ankle.pdf", _pdf(plain), "application/pdf"))])
    run_jobs()
    db.expire_all()
    study = db.scalar(select(ImagingStudy))
    assert db.scalar(select(Document)).kind == "imaging" and study.body_part == "RIGHT ANKLE" and study.impression == "No acute fracture."


def test_a_discharge_summary_mentioning_an_xray_is_not_a_scan():
    assert not looks_like_report("Discharge Summary\nChest X-ray done.\nConclusion: improved\n", 0)
    assert not looks_like_report("Patient\n" + "line\n" * 20 + "Chest X-ray\nFindings: clear\n", 0)  # named only in passing, far down


def _pdf(body: str = TEXT) -> bytes:
    import io

    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    y = 780
    for line in body.splitlines():
        c.drawString(40, y, line)
        y -= 16
    c.save()
    return buf.getvalue()


def _alex(db, pid: str) -> Person:
    return db.get(Person, uuid.UUID(pid))


def test_a_report_becomes_a_record_a_person_confirms(client, db):
    pid = setup_alex(client)
    assert client.post(f"/api/people/{pid}/documents", files=[("files", ("knee.pdf", _pdf(), "application/pdf"))]).status_code == 200
    run_jobs()
    db.expire_all()
    doc = db.scalar(select(Document))
    assert doc.kind == "imaging" and doc.status == "review" and db.scalar(select(LabResult)) is None  # "6 months" and "12 Mar" aren't lab values
    study = client.get(f"/api/people/{pid}/imaging").json()["studies"][0]
    assert study["status"] == "pending" and study["modality"] == "mri" and study["studied_on"] == "2026-03-12"
    assert study["impression"] == "Medial meniscal tear."
    assert [e for e in client.get(f"/api/people/{pid}/timeline").json()["events"] if e["type"] == "imaging"] == []  # not until it's confirmed
    done = client.post(f"/api/people/{pid}/imaging/{study['id']}/confirm").json()
    assert done["study"]["status"] == "confirmed"
    db.expire_all()
    assert db.scalar(select(Document)).status == "done"
    events = client.get(f"/api/people/{pid}/timeline").json()["events"]
    assert [e["title"] for e in events if e["type"] == "imaging"] == ["MRI"] and not [e for e in events if e["type"] == "document"]


def test_a_follow_up_becomes_a_reminder_only_when_confirmed(client, db):
    pid = setup_alex(client)
    soon = (date.today() - timedelta(days=30)).isoformat()
    made = client.post(f"/api/people/{pid}/imaging", json={"modality": "ct", "studied_on": soon, "follow_up": "Repeat CT in 6 months."}).json()
    assert made["reminder"]["text"].startswith("CT scan follow-up") and db.scalar(select(Reminder))
    old = client.post(f"/api/people/{pid}/imaging", json={"modality": "ct", "studied_on": "2019-01-01", "follow_up": "Repeat in 6 months."}).json()
    assert old["reminder"] is None  # long past
    missed = (date.today() - timedelta(days=270)).isoformat()
    made = client.post(f"/api/people/{pid}/imaging", json={"modality": "ct", "studied_on": missed, "follow_up": "Repeat in 6 months."}).json()
    assert made["reminder"]["due_on"] < date.today().isoformat()  # overdue, and worth seeing


def test_a_photo_of_a_film_goes_to_no_ai_and_waits_to_be_filled_in(client, db, monkeypatch):
    from tabberhealth.ai.llm import save_config

    def no(*a, **kw):
        raise AssertionError("an image must not go to an AI")

    monkeypatch.setattr(pipeline, "extract_image", no)
    monkeypatch.setattr(imaging.LLM, "json", no)
    monkeypatch.setattr(pipeline.pdf, "ocr_image", lambda png: "Ry Rae erg Ce\nLee cas oo sae Stick ea Naragiene was ae oe s oo\nPiece NN aguas oe oo a")  # what OCR makes of a film
    pid = setup_alex(client)
    save_config(db, {"base_url": "http://fake-ai.local/v1", "model": "fake-7b", "supports_vision": True})
    db.commit()
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("L", (40, 40), 128).save(buf, "PNG")
    out = client.post(f"/api/people/{pid}/documents", files=[("files", ("film.png", buf.getvalue(), "image/png"))], data={"kind": "imaging"})
    assert out.status_code == 200
    run_jobs()
    db.expire_all()
    study = db.scalar(select(ImagingStudy))
    assert study.status == "pending" and study.impression is None and study.findings is None and db.scalar(select(Document)).error is None


def test_someone_elses_report_has_to_be_placed_first(client, db):
    pid = setup_alex(client)
    other = TEXT.replace("EXAMPLE, ALEX", "PRETEND, JAMIE")
    client.post(f"/api/people/{pid}/documents", files=[("files", ("knee.pdf", _pdf(other), "application/pdf"))])
    run_jobs()
    db.expire_all()
    assert db.scalar(select(Document)).person_check == "mismatch"
    sid = db.scalar(select(ImagingStudy)).id
    assert client.post(f"/api/people/{pid}/imaging/{sid}/confirm").status_code == 409


def test_reading_again_keeps_what_was_confirmed_and_deleting_the_report_removes_it(client, db):
    pid = setup_alex(client)
    client.post(f"/api/people/{pid}/documents", files=[("files", ("knee.pdf", _pdf(), "application/pdf"))])
    run_jobs()
    db.expire_all()
    doc = db.scalar(select(Document))
    assert client.post(f"/api/documents/{doc.id}/confirm").json() and db.scalar(select(ImagingStudy)).status == "pending"  # "looks right" isn't confirming this
    assert db.scalar(select(Document)).status == "review"
    client.post(f"/api/documents/{doc.id}/reprocess")
    run_jobs()
    db.expire_all()
    assert len(list(db.scalars(select(ImagingStudy)))) == 1  # read again, not doubled
    sid = db.scalar(select(ImagingStudy)).id
    client.post(f"/api/people/{pid}/imaging/{sid}/confirm")
    client.post(f"/api/documents/{doc.id}/reprocess")
    run_jobs()
    db.expire_all()
    study = db.scalar(select(ImagingStudy))
    assert study.id == sid and study.status == "confirmed" and len(list(db.scalars(select(ImagingStudy)))) == 1
    client.delete(f"/api/documents/{doc.id}")
    db.expire_all()
    assert db.scalar(select(ImagingStudy)) is None


def test_ask_sees_only_confirmed_records_and_no_ai_outside_the_house_does(db):
    p = make_person(db)
    db.add_all([ImagingStudy(person_id=p.id, modality="mri", impression="Medial meniscal tear.", status="confirmed", studied_on=date(2026, 3, 12)),
                ImagingStudy(person_id=p.id, modality="ct", impression="Not looked at yet.", status="pending")])
    db.commit()
    out = Tools(db, p, False).run("imaging", {})
    assert [s["impression"] for s in out["studies"]] == ["Medial meniscal tear."] and "images" in out["note"]
    db.add(ImagingStudy(person_id=p.id, modality="ct", follow_up="Repeat CT in 6 months.", status="confirmed", studied_on=date(2026, 2, 20)))
    db.commit()
    assert [s["follow_up_counted"] for s in Tools(db, p, False).run("imaging", {})["studies"]] == [None, "2026-08-20"]  # newest first
    assert "imaging" in WITHHELD_TOOLS


def test_ask_is_told_which_scans_exist_unless_the_tool_is_withheld(db):
    from tabberhealth.ai import chat
    from tabberhealth.ai.tools import openai_tools

    p = make_person(db)
    db.add(ImagingStudy(person_id=p.id, modality="ct", body_part="Chest", status="confirmed", studied_on=date(2026, 2, 20), impression="A nodule."))
    db.commit()

    class Model:
        def chat(self, messages, **kw):
            self.sent = messages
            return {"content": "Fine.", "tool_calls": []}

    outside = [t for t in openai_tools() if t["function"]["name"] not in WITHHELD_TOOLS]
    for specs, shown in ((None, True), (outside, False)):
        m = Model()
        chat.respond(m, Tools(db, p, False), [{"role": "user", "content": "How is my chest?"}], "How is my chest?", True, "How is my chest?", helping=False, specs=specs)
        said = str(m.sent)
        assert ("CT scan, Chest, 2026-02-20" in said) is shown and "A nodule" not in said


def test_a_model_that_looks_and_says_nothing_is_asked_to_answer(db):
    from tabberhealth.ai import chat

    p = make_person(db)
    db.add(ImagingStudy(person_id=p.id, modality="mri", body_part="Left knee", status="confirmed", studied_on=date(2026, 3, 12), impression="Medial meniscal tear."))
    db.commit()

    class Model:
        def __init__(self):
            self.n = 0

        def chat(self, messages, **kw):
            self.n += 1
            if self.n == 1:
                return {"content": "", "tool_calls": [{"id": "a", "function": {"name": "imaging", "arguments": "{}"}}]}
            if messages[-1]["content"] != chat.ANSWER_NOW:
                return {"content": "", "tool_calls": []}
            return {"content": "It found a medial meniscal tear.", "tool_calls": []}

    text, _, _ = chat.respond(Model(), Tools(db, p, False), [{"role": "user", "content": "What did it find?"}], "What did it find?", True, "What did it find?", helping=False)
    assert text == "It found a medial meniscal tear."


def test_the_radiologists_words_are_encrypted(db):
    from sqlalchemy import text

    from tabberhealth.sealed import PREFIX

    p = make_person(db)
    db.add(ImagingStudy(person_id=p.id, modality="mri", impression="SECRET words", status="confirmed"))
    db.commit()
    assert db.execute(text("SELECT impression FROM imaging_study")).scalar().startswith(PREFIX)


def test_demo_reports_are_still_lab_reports(db):
    for layout in R.LAYOUTS:
        data, _ = R.LAYOUTS[layout](R.ALEX, date(2026, 3, 9), {"ldl": 88, "hdl": 46, "tsh": 1.9, "hba1c": 5.9})
        text = "\n".join(pipeline.pdf.page_texts(data))
        assert not looks_like_report(text, 4), layout


# ---------------------------------------------------------------- a printed report that was photographed

PRINTED = """Made-up Foot Clinic
Clinic address: 1 Made-up Road, Exampleville
Date : 09-07-2024    Complaint :
Referred by: Dr Morgan Demo
Foot pressure study
Area : 59 cm2
Thrust : 20 %
Age : 45
"""


def _picture(shade: int) -> bytes:
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("L", (400, 400), shade).save(buf, "PNG")
    return buf.getvalue()


def _upload(client, db, monkeypatch, shade: int, words: str):
    monkeypatch.setattr(pipeline.pdf, "tesseract_available", lambda: True)
    monkeypatch.setattr(pipeline.pdf, "ocr_image", lambda png: words)
    pid = setup_alex(client)
    out = client.post(f"/api/people/{pid}/documents", files=[("files", ("report.png", _picture(shade), "image/png"))], data={"kind": "imaging"})
    assert out.status_code == 200
    run_jobs()
    db.expire_all()
    return pid, db.scalar(select(ImagingStudy))


def test_a_photographed_printout_is_read_and_filled_in(client, db, monkeypatch):
    _, study = _upload(client, db, monkeypatch, 235, PRINTED)
    assert study.status == "pending" and study.modality == "gait" and study.test_name == "Foot pressure study"
    assert study.studied_on is not None and study.ordered_by == "Dr Morgan Demo" and study.clinic_address == "1 Made-up Road, Exampleville"
    assert {(m["label"], m["value"], m["unit"]) for m in study.measurements} == {("Area", "59", "cm2"), ("Thrust", "20", "%")}  # never the age
    assert "Foot pressure study" in study.report_text


def test_a_film_with_letters_on_it_is_not_read(client, db, monkeypatch):
    _, study = _upload(client, db, monkeypatch, 20, PRINTED)
    assert study.report_text is None and study.measurements == [] and study.test_name is None


def test_a_pale_picture_of_nonsense_is_not_read(client, db, monkeypatch):
    _, study = _upload(client, db, monkeypatch, 235, "Ry Rae erg Ce\nLee cas oo sae Stick ea Naragiene was ae oe s oo\nPiece NN aguas oe oo a")
    assert study.report_text is None and study.measurements == []


def test_reading_again_keeps_a_persons_notes(client, db, monkeypatch):
    pid, study = _upload(client, db, monkeypatch, 235, PRINTED)
    assert client.put(f"/api/people/{pid}/imaging/{study.id}/notes", json={"my_understanding": "Made-up note", "doctor_said": "Made-up advice"}).status_code == 200
    assert client.post(f"/api/documents/{study.document_id}/reprocess").status_code == 200
    run_jobs()
    db.expire_all()
    again = db.scalar(select(ImagingStudy))
    assert again.my_understanding == "Made-up note" and again.doctor_said == "Made-up advice" and again.measurements


def test_a_figure_the_ai_gave_counts_only_if_its_on_the_page():
    class Fake:
        def json(self, msgs, schema, max_tokens=0):
            assert "measurements" in schema["properties"]
            return {"measurements": [{"label": "Left foot area", "value": "59", "unit": "cm2"}, {"label": "Area", "value": "99", "unit": "cm2"}]}

    text = "Foot pressure study\nLeft foot area 59 cm2\n"
    assert imaging.read_report(Fake(), text)["measurements"] == [{"label": "Left foot area", "value": "59", "unit": "cm2"}]


def test_what_someone_types_on_a_test_is_kept(client, db):
    pid = setup_alex(client)
    out = client.post(f"/api/people/{pid}/imaging", json={"modality": "gait", "report_text": "Made-up words", "measurements": [{"label": "Area", "value": "59", "unit": "cm2"}]})
    assert out.status_code == 200, out.text
    assert out.json()["study"]["report_text"] == "Made-up words" and out.json()["study"]["measurements"][0]["label"] == "Area"



def test_a_tests_details_change_where_shown_and_its_figures_keep_their_marks(client, db, monkeypatch):
    pid, study = _upload(client, db, monkeypatch, 235, PRINTED)
    marks = [m.get("unchecked") for m in study.measurements]
    base = f"/api/people/{pid}/imaging/{study.id}/details"
    r = client.patch(base, json={"facility": "Made-up Imaging Centre", "ordered_by": "  ", "performed_by": "Made-up Technician"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["facility"] == "Made-up Imaging Centre" and out["ordered_by"] is None and out["performed_by"] == "Made-up Technician"
    assert out["details_to_check"] is False
    db.expire_all()
    again = db.get(ImagingStudy, study.id)
    assert again.test_name == "Foot pressure study" and [m.get("unchecked") for m in again.measurements] == marks  # only what was sent
    doc = db.get(Document, study.document_id)
    assert doc.lab_name == "Made-up Imaging Centre" and doc.ordering_doctor is None  # the page's header follows
    on = (date.today() - timedelta(days=3)).isoformat()
    assert client.patch(base, json={"studied_on": on}).status_code == 200
    db.expire_all()
    assert db.get(Document, study.document_id).collected_on.isoformat() == on
