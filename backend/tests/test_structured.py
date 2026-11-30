"""Structured records: C-CDA, FHIR and Apple Health exports."""

from __future__ import annotations

import importlib
import io
import json
import sys
import zipfile
from datetime import date
from pathlib import Path

import pytest
from conftest import make_person
from sqlalchemy import select, text

from tabberhealth.demo.ccda import make_ccda, make_fhir_bundle
from tabberhealth.demo.reports import ALEX
from tabberhealth.ingest import structured
from tabberhealth.ingest.pipeline import Candidate, build_result, process_document
from tabberhealth.ingest.rules import parse_text
from tabberhealth.ingest.uploads import add_document
from tabberhealth.insights import other_results
from tabberhealth.models import AnalyteAlias, Document, Job, LabResult, Vital

sys.path.insert(0, str(Path(__file__).parent.parent / "migrations" / "versions"))

APPLE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE HealthData [
<!ELEMENT HealthData (ExportDate,Me,(Record|Workout)*)>
]>
<HealthData locale="en_IN">
 <ExportDate value="2026-11-01 21:00:00 +0530"/>
 <Me HKCharacteristicTypeIdentifierDateOfBirth="1981-02-14" HKCharacteristicTypeIdentifierBiologicalSex="HKBiologicalSexMale"/>
 <Record type="HKQuantityTypeIdentifierBodyMass" sourceName="Scale" unit="lb" creationDate="2026-10-01 07:31:00 +0530" startDate="2026-10-01 07:30:00 +0530" endDate="2026-10-01 07:30:00 +0530" value="176.4"/>
 <Record type="HKQuantityTypeIdentifierBodyMass" sourceName="Scale" unit="kg" startDate="2026-10-08 07:30:00 +0530" endDate="2026-10-08 07:30:00 +0530" value="79.6"/>
 <Record type="HKQuantityTypeIdentifierBloodPressureSystolic" sourceName="Cuff" unit="mmHg" startDate="2026-10-02 07:45:00 +0530" endDate="2026-10-02 07:45:00 +0530" value="128"/>
 <Record type="HKQuantityTypeIdentifierBloodPressureDiastolic" sourceName="Cuff" unit="mmHg" startDate="2026-10-02 07:45:00 +0530" endDate="2026-10-02 07:45:00 +0530" value="82"/>
 <Record type="HKQuantityTypeIdentifierStepCount" sourceName="Phone" unit="count" startDate="2026-10-02 08:00:00 +0530" endDate="2026-10-02 08:30:00 +0530" value="3000"/>
 <Record type="HKQuantityTypeIdentifierStepCount" sourceName="Phone" unit="count" startDate="2026-10-02 18:00:00 +0530" endDate="2026-10-02 18:40:00 +0530" value="4500"/>
 <Record type="HKQuantityTypeIdentifierRestingHeartRate" sourceName="Watch" unit="count/min" startDate="2026-10-02 06:00:00 +0530" endDate="2026-10-02 06:00:00 +0530" value="61"/>
 <Record type="HKQuantityTypeIdentifierWaistCircumference" sourceName="Manual" unit="in" startDate="2026-10-03 09:00:00 +0530" endDate="2026-10-03 09:00:00 +0530" value="35"/>
 <Record type="HKCategoryTypeIdentifierSleepAnalysis" sourceName="Watch" startDate="2026-10-02 23:00:00 +0530" endDate="2026-10-03 06:00:00 +0530" value="HKCategoryValueSleepAnalysisAsleepCore"/>
</HealthData>
"""


def apple_zip(with_clinical: bool = False) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("apple_health_export/export.xml", APPLE_XML)
        z.writestr("apple_health_export/export_cda.xml", "<ClinicalDocument/>")
        if with_clinical:
            bundle, _ = make_fhir_bundle()
            z.writestr("apple_health_export/clinical-records/Observation-1.json", bundle)
    return buf.getvalue()


# ---------------------------------------------------------------- parsing only


def test_ccda_parse():
    data, exp = make_ccda()
    assert structured.is_ccda(data)
    s = structured.parse_ccda(data)
    assert s.patient_name == "Alex Example"
    assert s.birth_date == ALEX.birth_date
    assert s.title.startswith("Health summary")
    by = {r.loinc: r for r in s.results}
    assert len(by) == len(exp["results"])
    ldl = by["13457-7"]
    assert (ldl.value, ldl.unit, ldl.ref_low, ldl.ref_high, ldl.on) == (101.0, "mg/dL", None, 99.0, date(2026, 4, 8))
    assert ldl.lab.startswith("Lakeside")
    vit = {v.metric: v for v in s.vitals}
    assert vit["weight"].value == 78.4 and vit["height"].value == 175.0
    assert (vit["bp"].value, vit["bp"].value2) == (128.0, 82.0)
    assert "bp_sys" not in vit and "bp_dia" not in vit


def test_ccda_ignores_external_entities():
    evil = b"""<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]>
<ClinicalDocument xmlns="urn:hl7-org:v3"><title>&e;</title></ClinicalDocument>"""
    s = structured.parse_ccda(evil)
    assert "root:" not in (s.title or "")


def test_fhir_parse():
    data, exp = make_fhir_bundle()
    assert structured.is_fhir(data)
    s = structured.parse_fhir(data)
    assert s.patient_name == "Alex Example" and s.birth_date == ALEX.birth_date
    assert {r.loinc for r in s.results} == {r["loinc"] for r in exp["results"]}
    assert all(r.on == date(2026, 4, 8) for r in s.results)
    vit = {v.metric: v for v in s.vitals}
    assert (vit["bp"].value, vit["bp"].value2) == (128.0, 82.0)
    assert vit["heart_rate"].value == 68.0
    assert vit["weight"].at.utcoffset() is not None


def test_fhir_single_observation_and_text_values():
    obs = (b'{"resourceType": "Observation", "code": {"text": "Urine ketones", "coding": [{"system": "http://loinc.org",'
           b' "code": "2514-8"}]}, "effectiveDateTime": "2026-01-02", "valueString": "Negative"}')
    s = structured.parse_fhir(obs)
    assert len(s.results) == 1
    assert s.results[0].value is None and s.results[0].value_text == "Negative"


def test_apple_export_parse():
    z = zipfile.ZipFile(io.BytesIO(apple_zip()))
    xml, clinical = structured.apple_zip_members(z)
    assert xml == "apple_health_export/export.xml" and clinical == []
    with z.open(xml) as f:
        s = structured.parse_apple_export_xml(f)
    by: dict[str, list] = {}
    for v in s.vitals:
        by.setdefault(v.metric, []).append(v)
    weights = sorted(v.value for v in by["weight"])
    assert weights == [pytest.approx(79.6), pytest.approx(80.01, abs=0.01)]  # 176.4 lb -> kg
    assert all(v.unit == "kg" for v in by["weight"])
    assert [(v.value, v.value2) for v in by["bp"]] == [(128, 82)]
    assert [v.value for v in by["steps"]] == [7500]  # one total per day
    assert by["heart_rate"][0].value == 61 and by["heart_rate"][0].unit == "bpm"
    assert by["waist"][0].value == pytest.approx(88.9) and by["waist"][0].unit == "cm"
    assert "sleep" not in by


# ---------------------------------------------------------------- through the pipeline


def _process(db, person, data: bytes, filename: str) -> Document:
    doc = add_document(db, person.id, data, filename)
    db.commit()
    process_document(db, doc.id)
    db.refresh(doc)
    return doc


def test_ccda_import(db):
    alex = make_person(db)
    data, exp = make_ccda()
    doc = _process(db, alex, data, "summary.xml")
    assert doc.mime == "application/xml"
    assert (doc.status, doc.method, doc.kind, doc.person_check) == ("done", "structured", "record", "match")
    assert doc.collected_on == date(2026, 4, 8)
    rs = {r.analyte: r for r in db.scalars(select(LabResult).where(LabResult.document_id == doc.id))}
    assert set(rs) == {r["analyte"] for r in exp["results"]}
    for e in exp["results"]:
        r = rs[e["analyte"]]
        assert r.status == "auto", (r.analyte, r.issues)
        assert r.value_std == pytest.approx(e["value"])
    assert rs["ldl"].flag == "border"  # above the record's own 99, within LDL's borderline band
    vitals = {v.metric for v in db.scalars(select(Vital).where(Vital.person_id == alex.id))}
    assert vitals == {"weight", "height", "heart_rate", "bp"}
    # importing the same values again (another file) skips them silently
    data2, _ = make_ccda(custodian="Another clinic (made-up)")
    doc2 = _process(db, alex, data2, "summary-2.xml")
    assert db.scalars(select(LabResult).where(LabResult.document_id == doc2.id)).all() == []
    assert len(db.scalars(select(Vital).where(Vital.person_id == alex.id)).all()) == 4


def test_fhir_import(db):
    alex = make_person(db)
    data, exp = make_fhir_bundle()
    doc = _process(db, alex, data, "bundle.json")
    assert doc.mime == "application/json" and doc.status == "done"
    rs = list(db.scalars(select(LabResult).where(LabResult.document_id == doc.id)))
    assert {r.analyte for r in rs} == {r["analyte"] for r in exp["results"]}
    assert {r.status for r in rs} == {"auto"}
    plt = next(r for r in rs if r.analyte == "platelets")
    assert plt.value_std == 251 and plt.unit == "10*3/uL"


def test_structured_for_someone_else_is_a_mismatch(db):
    jamie = make_person(db, "Jamie", "Jamie Example", date(1983, 6, 2), "female")
    data, _ = make_ccda()  # Alex's record
    doc = _process(db, jamie, data, "summary.xml")
    assert doc.person_check == "mismatch"
    assert doc.status == "review"


def test_apple_zip_import(db):
    alex = make_person(db)
    doc = _process(db, alex, apple_zip(with_clinical=True), "export.zip")
    assert doc.mime == "application/zip"
    assert doc.status == "done" and doc.method == "structured"
    assert "Apple Health export" in doc.title
    vitals = list(db.scalars(select(Vital).where(Vital.person_id == alex.id)))
    apple = [v for v in vitals if v.source == "apple"]
    assert {v.metric for v in apple} == {"weight", "bp", "steps", "heart_rate", "waist"}
    # clinical records inside the export are read too
    assert db.scalar(select(LabResult).where(LabResult.document_id == doc.id, LabResult.analyte == "ldl")) is not None
    # no child documents (or jobs) for an Apple export: only the upload's own job
    assert len(db.scalars(select(Job)).all()) == 1
    assert len(db.scalars(select(Document)).all()) == 1


def test_damaged_records_say_so_in_words(db):
    alex = make_person(db)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("apple_health_export/export.xml", APPLE_XML[:700])  # cut off part-way through
    doc = _process(db, alex, buf.getvalue(), "export.zip")
    assert doc.status == "failed"
    assert doc.error.startswith("The Health app’s export in this ZIP is damaged or incomplete")
    assert not db.scalars(select(Vital)).all()

    data, _ = make_ccda()
    doc = _process(db, alex, data[:1500], "summary.xml")
    assert doc.status == "failed"
    assert doc.error.startswith("This health record is damaged or incomplete")


def test_zip_of_reports_becomes_child_documents(db):
    from tabberhealth.demo.reports import indian_report

    alex = make_person(db)
    a, _ = indian_report(ALEX, date(2026, 1, 5), {"ldl": 99})
    b, _ = indian_report(ALEX, date(2026, 2, 5), {"ldl": 97})
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("reports/jan.pdf", a)
        z.writestr("reports/feb.pdf", b)
        z.writestr("__MACOSX/reports/._jan.pdf", b"junk")
        z.writestr("reports/readme.txt", "hello")
    doc = _process(db, alex, buf.getvalue(), "reports.zip")
    assert doc.status == "done" and doc.method == "zip"
    children = db.scalars(select(Document).where(Document.source == "zip")).all()
    assert sorted(c.filename for c in children) == ["feb.pdf", "jan.pdf"]
    assert len(db.scalars(select(Job).where(Job.kind == "process_document")).all()) == 3
    assert doc.title == "reports.zip · 2 files"


def test_portal_summary_zip_has_one_file(db):
    """A portal's "download summary": one C-CDA in an IHE XDM folder, beside the files that travel with it."""
    alex = make_person(db)
    ccda, _ = make_ccda()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("INDEX.HTM", "<html></html>")
        z.writestr("README.TXT", "made up")
        z.writestr("IHE_XDM/SUBSET01/METADATA.XML", "<SubmitObjectsRequest/>")
        z.writestr("IHE_XDM/SUBSET01/STYLE.XSL", "<xsl:stylesheet/>")
        z.writestr("IHE_XDM/SUBSET01/DOC0001.XML", ccda)
    doc = _process(db, alex, buf.getvalue(), "HealthSummary.zip")
    assert doc.title == "HealthSummary.zip · 1 file"
    children = db.scalars(select(Document).where(Document.source == "zip")).all()
    assert [c.filename for c in children] == ["DOC0001.XML"]


# ---------------------------------------------------------------- what a hospital sends


LOINC_URL, LOCAL = "http://loinc.org", "urn:oid:1.2.840.114350.made-up"


def _hospital(*observations: dict) -> bytes:
    bundle = json.loads(make_fhir_bundle()[0])
    bundle["entry"] = [*bundle["entry"][:1], *({"resource": o} for o in observations)]
    return json.dumps(bundle).encode()


def _obs(name: str, value: float | None = None, unit: str | None = None, text: str | None = None, code: str | None = None, low: float | None = None,
         high: float | None = None, words: str | None = None, flag: str | None = None) -> dict:
    o: dict = {"resourceType": "Observation", "id": name.replace(" ", "-"), "status": "final", "effectiveDateTime": "2026-04-08",
               "code": {"text": name, "coding": [{"system": LOINC_URL if code else LOCAL, "code": code or "12345"}]}}
    if value is not None:
        o["valueQuantity"] = {"value": value, "unit": unit}
    if text:
        o["valueString"] = text
    if low is not None or high is not None or words:
        o["referenceRange"] = [{**({"low": {"value": low}} if low is not None else {}), **({"high": {"value": high}} if high is not None else {}), **({"text": words} if words else {})}]
    if flag:
        o["interpretation"] = [{"coding": [{"code": flag}]}]
    return o


def test_a_hospitals_results_are_placed_without_asking(db):
    alex = make_person(db)
    doc = _process(db, alex, _hospital(
        _obs("Some Local Name", 30, "%", code="736-9", low=20, high=40),  # the official code wins over the name
        _obs("Lymphocytes", 1.9, "K/uL"),  # the same word as a percentage or a count: the unit says which
        _obs("Neutrophil %", 60, "%", low=40, high=70),
        _obs("Red Blood Cell Count", 4.8, "M/uL", low=4.4, high=6),
        _obs("A/G Ratio", 1.5, "(calc)"),
        _obs("Made-up Marker", 9, "x", low=1, high=5),
        _obs("Made-up Worded Range", 9, "x", words="1.0 - 5.0"),
        _obs("Urine Color", text="Made-up colour"),
        _obs("Differential Type", text="Made-up method"),
    ), "hospital.json")
    by = {r.printed_name: r for r in db.scalars(select(LabResult).where(LabResult.document_id == doc.id))}
    assert doc.status == "done" and {r.status for r in by.values()} == {"auto"} and not any(r.issues for r in by.values())
    assert by["Some Local Name"].analyte == "lymphocytes_pct" and by["Lymphocytes"].analyte == "lymphocytes_abs"
    assert by["Neutrophil %"].analyte == "neutrophils_pct" and by["A/G Ratio"].analyte == "ag_ratio"
    assert by["Red Blood Cell Count"].analyte == "rbc" and by["Red Blood Cell Count"].value_std == 4.8 and by["Red Blood Cell Count"].flag == "ok"
    # No catalog entry: named as the hospital named it, and judged by the hospital's range, however it was sent
    assert by["Made-up Marker"].analyte is None and by["Made-up Marker"].flag == "high"
    assert by["Made-up Worded Range"].flag == "high" and by["Made-up Worded Range"].ref_high == 5
    others = {o["name"] for o in other_results(db, alex)}
    assert others == {"Made-up Marker", "Made-up Worded Range", "Urine Color"}  # how a test was done isn't a result


def test_only_what_is_in_doubt_is_asked_about(db):
    alex = make_person(db)
    doc = _process(db, alex, _hospital(
        _obs("Made-up Antibody", text="Made-up reactive", flag="A"),  # abnormal, and nothing here could say so otherwise
        _obs("Made-up Urgent Marker", 99, "x", flag="HH"),
        _obs("Made-up Ages", 9, "x", words="Under 5: 1-2, over 5: 3-4"),  # not one range: no verdict rather than a wrong one
    ), "hospital.json")
    by = {r.printed_name: r for r in db.scalars(select(LabResult).where(LabResult.document_id == doc.id))}
    assert doc.status == "review"
    assert by["Made-up Antibody"].status == "pending" and [i["code"] for i in by["Made-up Antibody"].issues] == ["flagged"]
    assert by["Made-up Urgent Marker"].flag == "critical" and by["Made-up Urgent Marker"].status == "pending"
    assert by["Made-up Ages"].flag is None and by["Made-up Ages"].status == "auto"


def test_a_page_that_was_read_still_asks_which_test(db):
    alex = make_person(db)
    r = build_result(db, alex, None, Candidate("Made-up Marker", 9, None, "x", 1, 5, None, 1, None, "text"), learned={}, pages=None, rule_hits={})
    assert [i["code"] for i in r.issues] == ["unmapped"] and r.status == "pending" and r.value_std is None


def test_a_urine_strips_answer_is_not_a_blood_test(db):
    alex = make_person(db)
    read = lambda name, text: build_result(db, alex, None, Candidate(name, None, text, None, None, None, None, 1, None, "text"), learned={}, pages=None, rule_hits={})  # noqa: E731
    albumin = read("Albumin", "Nil")
    assert albumin.analyte is None and albumin.issues == []  # blood albumin is never "Nil"
    assert read("Colour", "Made-up colour").issues == []
    assert [i["code"] for i in read("Made-up Worded Test", "Made-up answer").issues] == ["unmapped"]


def _read_again(db, doc):
    doc.status = "queued"
    db.commit()
    process_document(db, doc.id)
    db.expire_all()


def test_reading_again_moves_a_result_to_the_right_test_and_keeps_the_rest(db):
    alex = make_person(db)
    doc = _process(db, alex, _hospital(
        _obs("Glucose", 95, "mg/dL", code="2345-7", low=70, high=99),
        _obs("Bilirubin, Direct", 0.2, "mg/dL", code="1968-7", high=0.3),
        _obs("Glucose, Other", 88, "mg/dL", code="2345-7"),
        _obs("Made-up Choice", 4, "x"),
    ), "hospital.json")
    by = {r.printed_name: r for r in db.scalars(select(LabResult).where(LabResult.document_id == doc.id))}
    # As they were filed before the app knew better; one of them already confirmed
    by["Glucose"].analyte = "glucose_fasting"
    by["Bilirubin, Direct"].analyte, by["Bilirubin, Direct"].status = "bilirubin_total", "confirmed"
    by["Glucose, Other"].analyte, by["Glucose, Other"].corrected = "glucose_fasting", ["analyte"]  # a person's correction stays
    by["Made-up Choice"].analyte = "crp"
    db.add(AnalyteAlias(alias="made-up choice", analyte="crp"))  # a person's choice stays too
    db.commit()
    count = len(by)

    _read_again(db, doc)
    now = {r.printed_name: r for r in db.scalars(select(LabResult).where(LabResult.document_id == doc.id))}
    assert len(now) == count and sum(1 for _ in db.scalars(select(LabResult).where(LabResult.document_id == doc.id))) == count  # nothing twice
    assert now["Glucose"].analyte == "glucose_random" and now["Glucose"].value == 95 and now["Glucose"].flag == "ok"
    assert now["Bilirubin, Direct"].analyte == "bilirubin_direct" and now["Bilirubin, Direct"].status == "confirmed" and now["Bilirubin, Direct"].ref_high == 0.3
    assert now["Glucose, Other"].analyte == "glucose_fasting" and now["Made-up Choice"].analyte == "crp"


def test_bilirubin_already_filed_as_total_moves_to_its_own_test(db):
    alex = make_person(db)
    rows = {name: LabResult(person_id=alex.id, analyte="bilirubin_total", printed_name=name, value=0.2, value_std=0.2, unit="mg/dL", status="confirmed", confidence=1, issues=[])
            for name in ("Direct Bilirubin", "Bilirubin, Indirect", "S. Conjugated Bilirubin", "Unconjugated Bilirubin", "Bilirubin Total", "Total Bilirubin (direct method)")}
    rows["Direct Bilirubin"].flag = "ok"
    db.add_all(rows.values())
    db.commit()
    migration = importlib.import_module("d8a3f6b1c052_bilirubin_filed_right")
    for sql in migration.REFILE:
        db.execute(text(sql))
    db.commit()
    db.expire_all()
    assert {n: r.analyte for n, r in rows.items()} == {
        "Direct Bilirubin": "bilirubin_direct", "Bilirubin, Indirect": "bilirubin_indirect", "S. Conjugated Bilirubin": "bilirubin_direct",
        "Unconjugated Bilirubin": "bilirubin_indirect", "Bilirubin Total": "bilirubin_total", "Total Bilirubin (direct method)": "bilirubin_total"}
    assert rows["Direct Bilirubin"].value == 0.2 and rows["Direct Bilirubin"].status == "confirmed" and rows["Direct Bilirubin"].flag is None


def test_a_value_is_checked_against_its_own_page(db):
    alex = make_person(db)
    pages = ["Hemoglobin 13.5 g/dL 13.0 - 17.0\n", "Nothing here\n", "Hemoglobin 14.2 g/dL 13.0 - 17.0\n"]
    hits = {(h.analyte, h.page): h for h in parse_text(pages, per_page=True)}
    read = lambda value, page: {i["code"] for i in build_result(db, alex, None, Candidate("Hemoglobin", value, None, "g/dL", 13, 17, None, page, None, "text", on=date(2026, 4, 8)), learned={}, pages=pages, rule_hits=hits).issues}  # noqa: E731
    assert not read(13.5, 1) and not read(14.2, 3)  # different on each page, and each is right
    assert "rules_disagree" in read(15.1, 3)


def test_only_a_stretched_name_is_asked_about(db):
    alex = make_person(db)
    read = lambda name, unit: {i["code"] for i in build_result(db, alex, None, Candidate(name, 3, None, unit, None, None, None, None, None, "text", on=date(2026, 4, 8)), learned={}, pages=None, rule_hits={}).issues}  # noqa: E731
    assert "new_name" not in read("Neutrophils", "x E9/L")  # the unit settled which one
    assert "new_name" not in read("LDL Cholesterol (Calculated)", "mmol/L")
    assert "new_name" in read("S. Ferritin", "ng/mL")  # a fallback on the name still asks



def test_smoking_family_plans_goals_and_implants_are_for_the_profile_not_labs():
    smoking = {"resourceType": "Observation", "id": "s1", "status": "final",
               "category": [{"coding": [{"code": "social-history"}]}],
               "code": {"coding": [{"system": "http://loinc.org", "code": "72166-2"}], "text": "Tobacco smoking status"},
               "effectiveDateTime": "2025-02-01", "valueCodeableConcept": {"text": "Never smoker"}}
    bundle = {"resourceType": "Bundle", "entry": [{"resource": smoking}, {"resource": {
        "resourceType": "Observation", "id": "l1", "status": "final", "code": {"text": "LDL"}, "valueQuantity": {"value": 90, "unit": "mg/dL"},
        "effectiveDateTime": "2025-02-01"}}]}
    s = structured.parse_fhir(json.dumps(bundle).encode())
    assert [r.printed_name for r in s.results] == ["LDL"]
    items = structured.fhir_profile_items([
        smoking,
        {"resourceType": "FamilyMemberHistory", "id": "f1", "status": "completed", "relationship": {"text": "Mother"},
         "condition": [{"code": {"text": "Breast cancer"}, "onsetAge": {"value": 49}}]},
        {"resourceType": "FamilyMemberHistory", "id": "f2", "status": "completed", "relationship": {"text": "Brother"}},  # nothing had
        {"resourceType": "Goal", "id": "g1", "lifecycleStatus": "completed", "description": {"text": "Quit smoking"}},
        {"resourceType": "CarePlan", "id": "c1", "status": "draft", "title": "Not agreed yet"},
        {"resourceType": "Device", "id": "d1", "deviceName": [{"name": "Hip replacement", "type": "user-friendly-name"}]},
    ])
    assert [(i["kind"], i["name"], i["detail"]) for i in items] == [
        ("smoking", "Never smoker", None), ("family", "Mother", "Breast cancer at 49"), ("goal", "Quit smoking", "Done"),
        ("implant", "Hip replacement", None)]
