"""Small parsers and the rule reader on generated report PDFs (no database)."""

from __future__ import annotations

import io
from datetime import date

import pytest
from pypdf import PdfReader

from tabberhealth.analytes import catalog, to_standard
from tabberhealth.demo import reports as R
from tabberhealth.ingest import pdf
from tabberhealth.ingest.pipeline import (
    check_person,
    find_header,
    learn_name,
    page_dates,
    parse_date,
    parse_value,
)
from tabberhealth.ingest.rules import (
    clean_names,
    name_matches,
    name_tokens,
    parse_range,
    parse_text,
    to_float,
)
from tabberhealth.models import Person

VALUES = {"ldl": 158, "hdl": 42, "triglycerides": 172, "chol_total": 234, "glucose_fasting": 92, "hba1c": 5.4,
          "creatinine": 0.94, "alt": 44, "ast": 30, "tsh": 2.1, "vitd": 16, "hemoglobin": 14.8, "platelets": 245,
          "wbc": 7.2, "ferritin": 88, "b12": 410, "sodium": 140, "potassium": 4.3}
ON = date(2021, 3, 10)


# ---------------------------------------------------------------- parse_range


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("3.9 - 5.5", (3.9, 5.5)),
        ("3.9-5.5", (3.9, 5.5)),
        ("3.9 – 5.5", (3.9, 5.5)),
        ("30 to 100", (30, 100)),
        ("< 100", (None, 100)),
        ("<100", (None, 100)),
        ("<= 5.6", (None, 5.6)),
        ("Less than 200", (None, 200)),
        ("Up to 40", (None, 40)),
        ("> 40", (40, None)),
        (">39", (39, None)),
        ("≥ 60", (60, None)),
        ("(< 3.00)", (None, 3.0)),
        ("(0.27 - 4.20)", (0.27, 4.2)),
        ("4,000 - 11,000", (4000, 11000)),  # thousands separators
        ("3,9 - 5,5", (3.9, 5.5)),  # decimal commas
        ("Optimal: < 100", (None, 100)),
        ("Negative", (None, None)),
        ("", (None, None)),
        (None, (None, None)),
    ],
)
def test_parse_range(text, expected):
    assert parse_range(text) == expected


@pytest.mark.parametrize(("s", "v"), [("5.6", 5.6), ("<0.5", 0.5), ("> 90", 90), ("7,200", 7200), ("5,6", 5.6), ("abc", None)])
def test_to_float(s, v):
    assert to_float(s) == v


@pytest.mark.parametrize(
    ("s", "expected"),
    [("158", (158, None)), ("7,200", (7200, None)), ("1,23,456", (123456, None)),  # Indian lakh grouping
     ("Negative", (None, "Negative")), ("<0.5", (0.5, None)), (None, (None, None)), ("", (None, None))],
)
def test_parse_value(s, expected):
    assert parse_value(s) == expected


# ---------------------------------------------------------------- parse_date


@pytest.mark.parametrize(
    ("s", "dmy", "expected"),
    [
        ("2026-10-28", True, date(2026, 10, 28)),
        ("2026-10-28T08:30:00Z", True, date(2026, 10, 28)),
        ("28/10/2026", True, date(2026, 10, 28)),
        ("28/10/2026 08:10", True, date(2026, 10, 28)),
        ("28.10.2026", True, date(2026, 10, 28)),
        ("28-10-2026", True, date(2026, 10, 28)),
        ("03/10/2021", True, date(2021, 10, 3)),  # ambiguous: day first by default
        ("03/10/2021", False, date(2021, 3, 10)),  # ... month first for US reports
        ("02/14/1981", True, date(1981, 2, 14)),  # unambiguous month-first even when day-first preferred
        ("14/02/1981", False, date(1981, 2, 14)),  # unambiguous day-first even when month-first preferred
        ("14 Feb 1981", True, date(1981, 2, 14)),
        ("14 February, 1981", True, date(1981, 2, 14)),
        ("Feb 14, 1981", True, date(1981, 2, 14)),
        ("October 28 2026", True, date(2026, 10, 28)),
        ("31/02/2026", True, None),  # no such day
        ("13/13/2026", True, None),
        ("soon", True, None),
        ("", True, None),
        (None, True, None),
    ],
)
def test_parse_date(s, dmy, expected):
    assert parse_date(s, prefer_dmy=dmy) == expected


def test_find_header_us_dates_are_month_first():
    text = ("Patient: EXAMPLE, ALEX  DOB: 02/14/1981   Sex: Male\n"
            "Collected: 03/10/2021 07:42   Reported: 03/11/2021\nFasting: Yes")
    h = find_header(text)
    assert h["patient_name"] == "EXAMPLE, ALEX"
    assert h["birth_date"] == date(1981, 2, 14)
    assert h["collected_on"] == date(2021, 3, 10)  # not 3 October
    assert h["fasting"] is True


def test_find_header_indian():
    text = ("Patient Name : Mr. ALEX EXAMPLE   Age/Sex : 45 Y / Male\n"
            "Ref. By : Dr. Morgan Demo   Sample Collected On : 04/11/2026 08:10\n")
    h = find_header(text)
    assert h["patient_name"] == "Mr. ALEX EXAMPLE"
    assert h["collected_on"] == date(2026, 11, 4)
    assert "birth_date" not in h


def test_find_header_nothing():
    assert find_header("LDL 158 mg/dL") == {}


def test_name_tokens_and_check_person():
    p = Person(name="Alex", full_name="Alex Example", birth_date=date(1981, 2, 14))
    assert name_tokens("EXAMPLE, ALEX") == {"example", "alex"}
    assert check_person(p, "Mr. ALEX EXAMPLE", None) == "match"
    assert check_person(p, "EXAMPLE, ALEX", date(1981, 2, 14)) == "match"
    assert check_person(p, "DEMO, ROBIN", None) == "mismatch"
    assert check_person(p, "EXAMPLE, ALEX", date(1990, 5, 30)) == "mismatch"
    assert check_person(p, None, None) == "unknown"


def test_report_names_with_variants():
    p = Person(name="Alex", full_name="Alex Jordan Example", birth_date=date(1981, 2, 14),
               other_names=["Alex J Example", "Alex Example"])
    for printed in ("Alex Example", "Alex Jordan Example", "Alex J", "Alex J Example", "EXAMPLE, ALEX J.",
                    "Mr. ALEX JORDAN EXAMPLE", "Alex Jordan"):
        assert check_person(p, printed, None) == "match", printed
    # a relative who shares the surname is not a match (any shared word used to be)
    assert check_person(p, "Jamie Example", None) == "mismatch"
    assert check_person(p, "Alex Demo", None) == "mismatch"
    assert check_person(p, "Alex J Demo", None) == "mismatch"
    # one word could be anyone in the family: only the birth date can tell
    assert check_person(p, "EXAMPLE", None) == "unknown"
    assert check_person(p, "EXAMPLE", date(1981, 2, 14)) == "match"
    assert name_matches("Alex J", "Alex Jordan Example") and not name_matches("Alex J J J", "Alex Jordan Example")


def test_clean_names_and_learning():
    assert clean_names(["  Alex  J ", "", "alex j", "ALEX JORDAN EXAMPLE", "Example, Alex J"], "Alex Jordan Example") == ["Alex J", "Example, Alex J"]
    p = Person(name="Alex", full_name="Alex Example", other_names=[])
    assert learn_name(p, "EXAMPLE, ALEX JORDAN") and p.other_names == ["EXAMPLE, ALEX JORDAN"]
    assert not learn_name(p, "Alex Jordan Example")  # already matches
    assert not learn_name(p, "EXAMPLE")  # one word teaches nothing


# ---------------------------------------------------------------- PDFs


@pytest.mark.parametrize("layout", ["us", "india", "two_page"])
def test_rules_read_every_value(layout):
    data, expected = R.LAYOUTS[layout](R.ALEX, ON, VALUES)
    pages, method = pdf.texts_with_ocr(data)
    assert method == "text"
    assert len(pages) == (2 if layout == "two_page" else 1)
    hits = {h.analyte: h for h in parse_text(pages)}
    cat = catalog()
    assert {e["analyte"] for e in expected} == set(hits), "every printed marker, and nothing else"
    for e in expected:
        h = hits[e["analyte"]]
        std = to_standard(cat.get(e["analyte"]), h.value, h.unit)
        assert std == pytest.approx(e["value"], rel=0.005), e
        assert h.page == e["page"]
        assert e["printed_name"].lower() in h.raw.lower()


@pytest.mark.parametrize("layout", ["us", "india", "two_page"])
def test_header_from_generated_pdf(layout):
    data, _ = R.LAYOUTS[layout](R.ALEX, date(2026, 10, 28), VALUES)
    pages = pdf.page_texts(data)
    h = find_header(pages[0])
    assert name_tokens(h["patient_name"]) == {"alex", "example"} | ({"mr"} if layout == "india" else set())
    assert h["collected_on"] == date(2026, 10, 28)
    if layout != "india":
        assert h["birth_date"] == date(1981, 2, 14)


def test_page_text_keeps_table_rows_on_one_line():
    data, _ = R.us_report(R.ALEX, ON, {"ldl": 158})
    text = pdf.page_texts(data)[0]
    row = next(ln for ln in text.splitlines() if "LDL Cholesterol" in ln)
    assert "158" in row and "mg/dL" in row and "0 - 99" in row
    assert "\n\n\n" not in text


def test_two_page_report_has_two_pages():
    data, expected = R.two_page_report(R.ALEX, ON, VALUES)
    assert len(PdfReader(io.BytesIO(data)).pages) == 2
    assert {e["page"] for e in expected} == {1, 2}


def test_generated_pdfs_are_deterministic():
    a, _ = R.indian_report(R.JAMIE, ON, VALUES)
    b, _ = R.indian_report(R.JAMIE, ON, VALUES)
    assert a == b


def test_expected_values_are_in_standard_units():
    _, exp = R.indian_report(R.ALEX, ON, {"glucose_fasting": 101, "platelets": 247, "wbc": 7.2, "ferritin": 42})
    by = {e["analyte"]: e for e in exp}
    assert by["glucose_fasting"]["printed_value"] == "5.6" and by["glucose_fasting"]["value"] == pytest.approx(100.8)
    assert by["platelets"]["printed_value"] == "2.47" and by["platelets"]["value"] == pytest.approx(247)
    assert by["wbc"]["printed_value"] == "7,200" and by["wbc"]["value"] == pytest.approx(7.2)
    assert by["ferritin"]["printed_name"] == "S. Ferritin"
    _, exp = R.two_page_report(R.ALEX, ON, {"hba1c": 5.9, "vitd": 34})
    by = {e["analyte"]: e for e in exp}
    assert by["hba1c"]["printed_value"] == "41" and by["hba1c"]["value"] == pytest.approx(5.9, abs=0.01)
    assert by["vitd"]["unit"] == "nmol/L"


def test_flags_follow_the_printed_range():
    _, exp = R.us_report(R.JAMIE, ON, {"hemoglobin": 11.0, "ldl": 158, "hdl": 45})
    by = {e["analyte"]: e["flag"] for e in exp}
    assert by == {"hemoglobin": "L", "ldl": "H", "hdl": "L"}  # HDL > 49 for women on this layout


def test_scanned_report_has_no_text_layer():
    data, expected = R.scanned_report(R.ALEX, ON, VALUES, seed=3)
    pages = pdf.page_texts(data)
    assert len(pages) == 1 and len(pages[0].strip()) < pdf.MIN_TEXT_CHARS
    assert len(expected) == len(VALUES)
    png = pdf.render_page(data, 0, scale=0.5)
    assert png.startswith(b"\x89PNG")


@pytest.mark.skipif(not pdf.tesseract_available(), reason="tesseract is not installed")
def test_scanned_report_ocr_finds_most_values():
    data, expected = R.scanned_report(R.ALEX, ON, VALUES, seed=3)
    pages, method = pdf.texts_with_ocr(data)
    assert method == "ocr"
    hits = {h.analyte for h in parse_text(pages)}
    found = sum(e["analyte"] in hits for e in expected)
    assert found >= len(expected) * 0.7


@pytest.mark.parametrize("label", ["Collected: 2023-04-29", "Collection Date: 2023-04-29", "Date Collected: 2023-04-29", "Collected Date 29-Apr-2023", "Collected: Apr 29, 2023", "Collected: 2023-Apr-29", "Collection Date/Time: 2023-04-29 08:15", "Collected Date & Time: 2023-Apr-29", "Date of Service: 2023-04-29", "Date of Service: Apr 29 2023 12:11\nReported on: May 1 2023 12:22", "Collection: 2023-04-29", "Collection site: Made-up Lab\nCollected: 2023-04-29"])
def test_collection_date_labels(label):
    assert find_header(label)["collected_on"] == date(2023, 4, 29)


def test_a_report_covering_two_visits_dates_each_page():
    pages = ["Collected: 2023-04-29\nMade-up results", "Made-up continuation", "Collected: 2022-11-05\nMade-up results"]
    assert page_dates(pages) == {1: date(2023, 4, 29), 2: date(2023, 4, 29), 3: date(2022, 11, 5)}


def test_the_usual_report_has_one_date():
    assert page_dates(["Collected: 2023-04-29", "Collected: 2023-04-29", "Made-up continuation"]) == {}
    assert page_dates(["No date printed anywhere"]) == {}



def test_labcorp_rows_skip_the_lab_code_and_the_previous_result():
    """LabCorp prints which of its labs did a test ("01") after the name, and the last result with its date beside
    this one. Neither is this result: read as one, every value "disagreed" with the AI's reading."""
    from tabberhealth.ingest.rules import parse_text

    text = """WBC 01 4.5 x10E3/uL 3.4-10.8
Glucose 01 85 92 06/01/2022 mg/dL 65-99
Creatinine 01 0.61 L 0.76-1.27
BUN/Creatinine Ratio 01 15 9-20
Lymphs (Absolute) 01 1.3 x10E3/uL 0.7-3.1
Sodium 139 mmol/L 134-144"""
    got = {h.analyte: (h.value, h.unit, h.ref_text, h.flag) for h in parse_text([text])}
    assert got == {
        "wbc": (4.5, "10^3/µL", "3.4-10.8", None),
        "glucose_fasting": (85.0, "mg/dL", "65-99", None),
        "creatinine": (0.61, None, "0.76-1.27", "l"),
        "bun_creatinine_ratio": (15.0, None, "9-20", None),
        "lymphocytes_abs": (1.3, "10^3/µL", "0.7-3.1", None),
        "sodium": (139.0, "mmol/L", "134-144", None),
    }
