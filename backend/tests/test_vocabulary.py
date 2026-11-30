"""The tests US labs report most, from LOINC, as a second list after the catalog's own; LabCorp's names; the names Indian labs
print; and results filed before a test was known, named once the vocabulary knows it."""

from __future__ import annotations

import uuid
from datetime import date

import pytest
from test_api import setup_alex

from tabberhealth.analytes import catalog
from tabberhealth.ingest import pipeline
from tabberhealth.models import LabResult, Setting


@pytest.mark.parametrize("printed, unit, name", [
    ("Rheumatoid Factor (RF)", "IU/mL", "Rheumatoid factor"),
    ("Anti-DNA (DS) Ab Qn", "IU/mL", "DNA double strand antibody"),
    ("RNP Antibodies", "AI", "Ribonucleoprotein extractable nuclear antibody"),
    ("Smith Antibodies", "AI", "Smith extractable nuclear antibody"),
    ("Sjogren's Anti-SS-A", "AI", "Sjogrens syndrome-A extractable nuclear antibody"),
    ("Sjogren's Anti-SS-B", "AI", "Sjogrens syndrome-B extractable nuclear antibody"),
    ("Jo-1 Polymyositis and/or Dermatomyositis", "AI", "Jo-1 extractable nuclear antibody"),
    ("Centromere B Scleroderma - Crest Variant", "AI", "Centromere protein B antibody"),
    ("Hepatitis B Surface Ag", None, "Hepatitis B virus surface antigen"),
    ("TPO Ab", "IU/mL", "Thyroperoxidase antibody"),
    ("Lipase", "U/L", "Triacylglycerol lipase"),
])
def test_common_us_tests_are_known(printed, unit, name):
    c = catalog()
    slug = c.match(printed) or c.match_by_unit(printed, unit) or c.match_common(printed)
    assert slug and c.get(slug).name == name and c.get(slug).loose


@pytest.mark.parametrize("printed, slug", [
    ("SGPT (ALT)", "alt"), ("SGOT", "ast"), ("Haemoglobin", "hemoglobin"), ("Total Leucocyte Count (TLC)", "wbc"),
    ("Polymorphs", "neutrophils_pct"), ("Packed Cell Volume", "hematocrit"), ("Glycosylated Haemoglobin", "hba1c"),
    ("Blood Urea", "urea"), ("Post Prandial Blood Sugar", "glucose_pp"), ("Urine Pus Cells", "urine_wbc"),
    ("Total Neutrophil Count", "neutrophils_abs"), ("Vitamin B9", "folate"), ("Microalbumin/Creatinine Ratio", "uacr"),
])
def test_indian_names_for_catalog_tests(printed, slug):
    assert catalog().match(printed) == slug


@pytest.mark.parametrize("printed, loinc", [
    ("Apo A1", "1869-7"), ("Urine Sugar", "5792-7"), ("Ketone Bodies", "2514-8"), ("Bile Pigments", "5770-3"),
    ("Leucocyte Esterase", "5799-2"), ("ASO Titre", "5370-2"), ("RA Factor", "11572-5"), ("Blood Group", "883-9"),
    ("Malaria Parasite", "32700-7"), ("Dengue NS1 Antigen", "75377-2"), ("CPK", "2157-6"), ("HOMA-IR", "47214-2"),
    ("S. Typhi O", "23930-1"), ("S. Typhi H", "14227-3"), ("S. Paratyphi AH", "21511-1"), ("S. Paratyphi BH", "21513-7"),
])
def test_indian_names_from_loinc(printed, loinc):
    c = catalog()
    slug = c.match(printed) or c.match_common(printed)
    assert slug and loinc in c.get(slug).loinc


def test_the_catalog_comes_first():
    c = catalog()
    # LOINC has "Lymphocytes" too; the unit still decides between the catalog's percentage and count
    assert c.match_by_unit("Lymphocytes", "%") == "lymphocytes_pct" and c.match_by_unit("Lymphocytes", "x10E3/uL") == "lymphocytes_abs"
    assert c.match("Ferritin") == "ferritin" and not c.get("ferritin").loose  # with its explainer and ranges
    assert not any(a.loose and set(a.loinc) & set(c.get("hba1c").loinc) for a in c.analytes.values())  # no LOINC twin of a catalog test


def test_results_filed_before_are_named_and_labcorps_lab_code_stops_disagreeing(client, db):
    pid = uuid.UUID(setup_alex(client))
    on = date(2023, 6, 5)
    rf = LabResult(person_id=pid, analyte=None, printed_name="Rheumatoid Factor (RF)", value=10.0, unit="IU/mL", ref_text="<14.0",
                   collected_on=on, status="pending", issues=[{"code": "unmapped"}])
    kept = LabResult(person_id=pid, analyte=None, printed_name="Zebra Factor Panel", value=3.0, collected_on=on, status="pending", issues=[{"code": "unmapped"}])
    rejected = LabResult(person_id=pid, analyte=None, printed_name="Lipase", value=30.0, collected_on=on, status="rejected", issues=[])
    disagree = [LabResult(person_id=pid, analyte="wbc", printed_name="WBC", value=4.5 + i, collected_on=on, status="pending", confidence=0.53,
                          issues=[{"code": "rules_disagree", "other": "1"}]) for i in range(5)]
    db.add_all([rf, kept, rejected, *disagree])
    db.commit()

    pipeline.vocabulary_check(db)
    db.expire_all()
    assert rf.analyte == "loinc_11572_5" and rf.value_std == 10.0 and rf.unit_std == "IU/mL" and rf.ref_high == 14.0 and rf.flag == "ok"
    assert rf.issues == [] and rf.status == "pending"  # named, still for someone to confirm
    assert kept.analyte is None and rejected.analyte is None
    assert all(r.issues == [] and r.confidence > 0.8 for r in disagree)
    assert db.get(Setting, pipeline.VOCABULARY_KEY).value["named"] == 1

    rf.analyte = None
    db.commit()
    pipeline.vocabulary_check(db)  # the same vocabulary: not looked at again
    db.expire_all()
    assert rf.analyte is None
