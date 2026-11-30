"""Catalog: unit conversion, range classification and name matching."""

from __future__ import annotations

import pytest

from tabberhealth.analytes import UnitError, catalog, classify, norm_name, norm_unit, to_standard


def a(slug: str):
    an = catalog().get(slug)
    assert an is not None, slug
    return an


# ---------------------------------------------------------------- conversions


@pytest.mark.parametrize(
    ("slug", "value", "unit", "expected"),
    [
        ("glucose_fasting", 5.6, "mmol/L", 100.8),  # x 18
        ("glucose_fasting", 5.6, "mmol/l", 100.8),  # unit spelling
        ("ldl", 2.59, "mmol/L", 100.155),  # x 38.67
        ("triglycerides", 1.7, "mmol/L", 150.569),
        ("creatinine", 88.4, "µmol/L", 0.99980),
        ("creatinine", 88.4, "umol/L", 0.99980),
        ("hemoglobin", 148, "g/L", 14.8),
        ("vitd", 75, "nmol/L", 30.045),
        ("platelets", 2.45, "lakhs/cumm", 245),
        ("platelets", 2.45, "Lakhs/cumm", 245),
        ("platelets", 245000, "/cumm", 245),
        ("platelets", 245, "x10^9/L", 245),  # display variant of the standard unit
        ("platelets", 245, "x10E3/uL", 245),  # US commercial lab spelling
        ("platelets", 245, "10*3/uL", 245),  # FHIR / UCUM
        ("wbc", 7200, "cells/cumm", 7.2),
        ("tsh", 2.1, "µIU/mL", 2.1),
        ("tsh", 2.1, "uIU/mL", 2.1),
        ("ferritin", 42, "ug/L", 42),
        ("ldl", 158, "mg/dL", 158),
        ("ldl", 158, None, 158),
        ("sodium", 140, "mEq/L", 140),
        ("b12", 300, "pmol/L", 406.5),
    ],
)
def test_to_standard(slug, value, unit, expected):
    assert to_standard(a(slug), value, unit) == pytest.approx(expected, rel=1e-4)


@pytest.mark.parametrize(("mmol_mol", "pct"), [(48, 6.54), (42, 5.99), (31, 4.99), (53, 7.0)])
def test_hba1c_ifcc_formula(mmol_mol, pct):
    # NGSP % = IFCC / 10.929 + 2.15 (48 mmol/mol is the 6.5 % diagnostic line)
    assert to_standard(a("hba1c"), mmol_mol, "mmol/mol") == pytest.approx(pct, abs=0.01)


def test_unknown_unit_raises():
    with pytest.raises(UnitError):
        to_standard(a("ldl"), 3, "furlongs")
    with pytest.raises(UnitError):
        to_standard(a("lpa"), 75, "nmol/L")  # Lp(a) units do not convert


@pytest.mark.parametrize(
    ("raw", "norm"),
    [("mg/dl", "mg/dL"), ("MMOL/L", "mmol/L"), ("umol/l", "µmol/L"), ("μmol/L", "µmol/L"), ("mcg/dL", "µg/dL"),
     ("x10E3/uL", "10^3/µL"), ("K/uL", "10^3/µL"), ("lakh/cumm", "lakhs/cumm"), ("mm/1st hr", "mm/hr"), (None, "")],
)
def test_norm_unit(raw, norm):
    assert norm_unit(raw) == norm


# ---------------------------------------------------------------- classification


def test_classify_uses_typical_range_and_border():
    ldl = a("ldl")
    assert classify(ldl, 88, None, None) == "ok"
    assert classify(ldl, 100, None, None) == "ok"  # the limit itself is inside
    assert classify(ldl, 101, None, None) == "border"  # 100-159 borderline
    assert classify(ldl, 159, None, None) == "border"
    assert classify(ldl, 160, None, None) == "high"
    assert classify(ldl, None, None, None) is None


def test_classify_printed_range_wins():
    ldl = a("ldl")
    assert classify(ldl, 120, None, 130) == "ok"  # the lab's own range says fine
    assert classify(ldl, 95, None, 90) == "border"  # above the lab's limit but within LDL's border band


def test_classify_low_and_border_low():
    vitd = a("vitd")
    assert classify(vitd, 27, None, None) == "border"  # 20-30 insufficient
    assert classify(vitd, 14, None, None) == "low"
    assert classify(vitd, 34, None, None) == "ok"


def test_classify_female_ranges():
    hb = a("hemoglobin")
    assert classify(hb, 12.5, None, None, sex="female") == "ok"
    assert classify(hb, 12.5, None, None, sex="male") == "low"
    hdl = a("hdl")
    assert classify(hdl, 45, None, None, sex="male") == "ok"
    assert classify(hdl, 45, None, None, sex="female") == "low"
    assert classify(hdl, 45, None, None, sex=None) == "ok"


def test_classify_critical():
    g = a("glucose_fasting")
    assert classify(g, 35, None, None) == "critical"
    assert classify(g, 520, 70, 99) == "critical"  # critical beats the printed range
    assert classify(g, 130, 70, 99) == "high"
    assert classify(g, 110, 70, 99) == "border"


def test_classify_unknown_analyte_uses_printed_range_only():
    assert classify(None, 5, 1, 4) == "high"
    assert classify(None, 5, None, None) is None  # no range anywhere: no verdict, not a false "in range"


# ---------------------------------------------------------------- names


@pytest.mark.parametrize(
    ("printed", "slug"),
    [
        ("LDL Cholesterol", "ldl"), ("LDL-C", "ldl"), ("LDL Cholesterol, Direct", "ldl"), ("ldl cholesterol calc", "ldl"),
        ("Cholesterol, Total", "chol_total"), ("HDL Cholesterol", "hdl"), ("Triglycerides", "triglycerides"),
        ("Glucose, Fasting", "glucose_fasting"), ("Fasting Blood Sugar", "glucose_fasting"), ("FBS", "glucose_fasting"),
        ("HbA1c (Glycosylated Hemoglobin)", "hba1c"), ("Hemoglobin A1c", "hba1c"), ("Haemoglobin (Hb)", "hemoglobin"),
        ("Hb", "hemoglobin"), ("Platelet Count", "platelets"), ("Total Leucocyte Count", "wbc"), ("SGPT (ALT)", "alt"),
        ("ALT (SGPT)", "alt"), ("S. Creatinine", "creatinine"), ("TSH (3rd Gen)", "tsh"), ("TSH, Ultrasensitive", "tsh"),
        ("Vitamin D, 25-Hydroxy", "vitd"), ("25-OH Vitamin D", "vitd"), ("Serum Ferritin", "ferritin"),
        ("S. Ferritin", "ferritin"), ("Ferritin [CLIA]", "ferritin"), ("Vitamin B12", "b12"),
    ],
)
def test_match_names(printed, slug):
    assert catalog().match(printed) == slug


@pytest.mark.parametrize("printed", ["Patient ID", "Page", "Remarks", "Lab No", "Age/Sex", "Mystery marker 7"])
def test_match_rejects_non_tests(printed):
    assert catalog().match(printed) is None


def test_s_ferritin_matches_only_by_fallback():
    """'S. Ferritin' maps to ferritin but is not an exact catalog name, so review asks once (design 5.2)."""
    cat = catalog()
    ferritin = a("ferritin")
    assert norm_name("S. Ferritin") not in {norm_name(x) for x in (ferritin.name, *ferritin.aliases)}
    assert cat.match("S. Ferritin") == "ferritin"


def test_learned_alias_wins():
    cat = catalog()
    assert cat.match("Chol-LDL (Friedewald)") == "ldl"  # the same words as "LDL cholesterol", and how it was worked out
    assert cat.match("Zebra Factor Panel") is None
    learned = {norm_name("Zebra Factor Panel"): "ldl"}
    assert cat.match("Zebra Factor Panel", learned) == "ldl"
    # a learned mapping can also override a catalog one
    assert cat.match("Glucose", {"glucose": "glucose_pp"}) == "glucose_pp"


def test_norm_name():
    assert norm_name("  LDL Cholesterol, Direct [Enzymatic] ") == "ldl cholesterol direct"
    assert norm_name("Vitamin D – Total:") == "vitamin d - total"
    assert norm_name("S. Ferritin") == "s. ferritin"


def test_match_loinc():
    cat = catalog()
    assert cat.match_loinc("13457-7") == "ldl"
    assert cat.match_loinc("4548-4") == "hba1c"
    assert cat.match_loinc("0000-0") is None
    assert cat.match_loinc(None) is None


def test_catalog_is_consistent():
    cat = catalog()
    for slug, an in cat.analytes.items():
        assert an.system in cat.systems, slug
        for r in an.related:
            assert cat.get(r), f"{slug} relates to unknown {r}"
        if an.range.low is not None and an.range.high is not None:
            assert an.range.low < an.range.high, slug


# ---------------------------------------------------------------- as printed in the US and in India


@pytest.mark.parametrize("printed,slug", [
    ("Direct Bilirubin", "bilirubin_direct"), ("Bilirubin, Direct", "bilirubin_direct"), ("S. Direct Bilirubin", "bilirubin_direct"),
    ("Indirect Bilirubin", "bilirubin_indirect"), ("Bilirubin Total", "bilirubin_total"), ("Direct LDL", "ldl"),
    ("SGOT", "ast"), ("SGPT", "alt"), ("Polymorphs", "neutrophils_pct"), ("Absolute Eosinophil Count", "eosinophils_abs"), ("AEC", "eosinophils_abs"),
    ("RBS", "glucose_random"), ("Random Blood Sugar", "glucose_random"), ("Post Prandial Blood Sugar", "glucose_pp"),
    ("Glycosylated Haemoglobin", "hba1c"), ("TLC", "wbc"), ("PCV", "hematocrit"), ("Total Proteins", "protein_total"),
    ("TC/HDL Ratio", "chol_hdl_ratio"), ("TIBC", "tibc"), ("Pus Cells", "urine_wbc"), ("Ionised Calcium", "calcium_ionized"),
])
def test_match_names_both_countries(printed, slug):
    assert catalog().match(printed) == slug


@pytest.mark.parametrize("printed,unit,slug", [
    ("Lymphocytes", "%", "lymphocytes_pct"), ("Lymphocytes", "K/uL", "lymphocytes_abs"), ("Neutrophils", "/cumm", "neutrophils_abs"), ("Monocytes", "/cmm", "monocytes_abs"),
])
def test_the_unit_says_which_it_is(printed, unit, slug):
    assert catalog().match_by_unit(printed, unit) == slug


@pytest.mark.parametrize("slug,value,unit,expected", [
    ("hemoglobin", 13.5, "gm/dl", 13.5), ("hemoglobin", 13.5, "g%", 13.5), ("glucose_random", 110, "mg%", 110), ("wbc", 7000, "/cmm", 7), ("wbc", 7000, "cells/cmm", 7),
    ("rbc", 4.8, "mill/cmm", 4.8), ("rbc", 4.8, "M/uL", 4.8), ("platelets", 2.5, "lakhs/cmm", 250), ("platelets", 250, "K/mcL", 250), ("urine_ph", 6, "(calc)", 6),
    ("lymphocytes_abs", 2100, "/cumm", 2.1), ("esr", 10, "mm in 1st hr", 10),
])
def test_units_as_printed_both_countries(slug, value, unit, expected):
    assert to_standard(catalog().get(slug), value, unit) == pytest.approx(expected)


@pytest.mark.parametrize("raw,norm", [("mg/dL (calc)", "mg/dL"), ("mL/min/1.73", "mL/min/1.73m²"), ("mL/min/{1.73_m2}", "mL/min/1.73m²"), ("See Cmnt", ""), ("see comment", "")])
def test_units_as_hospitals_really_send_them(raw, norm):
    assert norm_unit(raw) == norm
    if norm == "":
        assert to_standard(catalog().get("egfr"), 101, raw) == 101


@pytest.mark.parametrize("raw,norm", [("x E9/L", "10^9/L"), ("x E12/L", "10^12/L"), ("E9/L", "10^9/L"), ("x10E12/L", "10^12/L")])
def test_units_as_canadian_labs_print_them(raw, norm):
    assert norm_unit(raw) == norm


@pytest.mark.parametrize("printed,slug", [
    ("Hemoglobin A1C/Total Hemoglobin", "hba1c"), ("Glomerular Filtration Rate (eGFR)", "egfr"), ("LDL Cholesterol (Calculated)", "ldl"),
    ("Cholesterol/HDL Cholesterol", "chol_hdl_ratio"), ("Transferrin", "transferrin"), ("Helicobacter pylori IgG Ab", "h_pylori_igg"), ("Transferrin Saturation", "transferrin_saturation"),
])
def test_match_names_as_canadian_labs_print_them(printed, slug):
    assert catalog().match(printed) == slug


@pytest.mark.parametrize("printed,unit,slug", [
    ("Neutrophils", "x E9/L", "neutrophils_abs"), ("Basophils", "x E9/L", "basophils_abs"), ("Immature Granulocytes", "x E9/L", "immature_granulocytes_abs"),
    ("Nucleated RBC", "x E9/L", "nrbc_abs"), ("Nucleated RBC", "/100 WBC", "nrbc_ratio"),
])
def test_the_unit_says_which_one_in_canadian_units(printed, unit, slug):
    assert catalog().match_by_unit(printed, unit) == slug


def test_index_is_no_unit_at_all():
    assert norm_unit("Index") == ""
    assert to_standard(catalog().get("h_pylori_igg"), 0.4, "Index") == 0.4



@pytest.mark.parametrize("printed, unit, slug", [
    # As LabCorp prints them: shorthand, parentheses, a comma before the qualifier, words in another order.
    ("Lymphs", "%", "lymphocytes_pct"), ("Basos", "%", "basophils_pct"), ("Monos", "%", "monocytes_pct"),
    ("Lymphs (Absolute)", None, "lymphocytes_abs"), ("Neutrophils (Absolute)", None, "neutrophils_abs"),
    ("Monocytes(Absolute)", None, "monocytes_abs"), ("Eos (Absolute)", None, "eosinophils_abs"), ("Baso (Absolute)", None, "basophils_abs"),
    ("Immature Grans (Abs)", None, "immature_granulocytes_abs"), ("Immature Granulocytes", "%", "immature_granulocytes_pct"),
    ("Carbon Dioxide, Total", None, "bicarbonate"), ("Sedimentation Rate-Westergren", None, "esr"),
    ("Protein, Total", None, "protein_total"), ("Bilirubin, Direct", None, "bilirubin_direct"), ("T4,Free(Direct)", None, "free_t4"),
    ("LDL Chol Calc (NIH)", None, "ldl"), ("Vitamin D, 25-Hydroxy", None, "vitd"),
])
def test_us_lab_names(printed, unit, slug):
    cat = catalog()
    assert (cat.match(printed) or cat.match_by_unit(printed, unit)) == slug
