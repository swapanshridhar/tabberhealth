"""Calculators and the number check on AI answers."""

from __future__ import annotations

from datetime import date

import pytest

from tabberhealth import calc
from tabberhealth.ai.numcheck import check


@pytest.mark.parametrize(
    ("cr", "age", "sex", "expected"),
    [
        # Worked by hand from the CKD-EPI 2021 equation (Inker et al., NEJM 2021):
        # 142 x min(Scr/k,1)^a x max(Scr/k,1)^-1.200 x 0.9938^age [x 1.012 if female],
        # k = 0.7 (F) / 0.9 (M), a = -0.241 (F) / -0.302 (M).
        (1.0, 60, "male", 86),  # 142 x 1.111^-1.2 (0.8812) x 0.9938^60 (0.6886) = 86.2
        (0.7, 50, "female", 105),  # 142 x 1 x 1 x 0.9938^50 (0.7327) x 1.012 = 105.3
        (1.0, 50, "female", 69),  # 142 x 1.4286^-1.2 (0.6518) x 0.7327 x 1.012 = 68.6
        (0.8, 45, "male", 111),  # 142 x 0.8889^-0.302 (1.0362) x 0.9938^45 (0.7559) = 111.2
        (2.0, 70, "male", 35),  # 142 x 2.222^-1.2 (0.3836) x 0.9938^70 (0.6470) = 35.2
    ],
)
def test_egfr_ckd_epi_2021(cr, age, sex, expected):
    assert calc.egfr_ckd_epi_2021(cr, age, sex) == expected


@pytest.mark.parametrize(("v", "band"), [(95, "Normal (G1)"), (90, "Normal (G1)"), (75, "Mildly decreased (G2)"),
                                         (50, "Mild to moderate decrease (G3a)"), (35, "Moderate to severe decrease (G3b)"),
                                         (20, "Severe decrease (G4)"), (10, "Kidney failure range (G5)")])
def test_egfr_band(v, band):
    assert calc.egfr_band(v) == band


def test_fib4():
    # FIB-4 = age x AST / (platelets x sqrt(ALT))
    assert calc.fib4(50, 40, 25, 200) == 2.0  # 50*40 / (200*5)
    assert calc.fib4(45, 26, 34, 240) == pytest.approx(0.84, abs=0.005)  # 1170 / (240*5.831) = 0.836
    assert calc.fib4_band(1.0, 50) == "Low score"
    assert calc.fib4_band(1.5, 50) == "Indeterminate score"
    assert calc.fib4_band(1.5, 70) == "Low score"  # the low cut-off is 2.0 from 65
    assert calc.fib4_band(2.67, 50) == "Indeterminate score"
    assert calc.fib4_band(2.68, 50) == "High score"


def test_small_calculators():
    assert calc.homa_ir(90, 9) == 2.0
    assert calc.bmi(80, 175) == 26.1
    assert calc.bmi_band(26.1) == "Above the usual range"
    assert calc.bmi_band(18.4) == "Below the usual range"
    assert calc.waist_to_height(88, 175) == 0.5
    assert calc.age_on(date(1981, 2, 14), date(2026, 2, 13)) == 44
    assert calc.age_on(date(1981, 2, 14), date(2026, 2, 14)) == 45


# ---------------------------------------------------------------- number check

TOOL_OUT = [{"analyte": "ldl", "name": "LDL cholesterol", "unit": "mg/dL",
             "results": [{"date": "2023-04-02", "value": 166.0}, {"date": "2026-04-08", "value": 101.0},
                         {"date": "2026-10-28", "value": 88.0}]},
            {"pivot": "2023-10-15", "rows": [{"analyte": "ldl", "before": 164.25, "after": 101.4, "change_pct": -38.3}]}]


def test_numcheck_verified_guideline_unverified():
    answer = ("Your LDL fell from 166 mg/dL to 88 mg/dL, and the average after the statin was 101.4 "
              "(down 38.3%). The usual limit is 100 mg/dL. A value of 123 is not in your record.")
    out = check(answer, TOOL_OUT)
    assert out["verified"] == ["166", "88", "101.4", "38.3"]
    assert out["guideline"] == ["100"]
    assert out["unverified"] == ["123"]


def test_numcheck_ignores_years_dates_and_small_counts():
    answer = "Between 2021 and 2026 you had 9 tests; the last on 2026-10-28 was 88. 3 rises in a row."
    out = check(answer, TOOL_OUT)
    assert out == {"verified": ["88"], "guideline": [], "unverified": [], "yours": [], "dates_unverified": []}


def test_numcheck_marks_a_wrong_value_right_after_a_date():
    # the list format models use: the value sits next to a real date, not inside it
    assert check("* 2026-10-28: 7.4%", TOOL_OUT)["unverified"] == ["7.4"]
    assert check("* 2026-10-28: 88 mg/dL", TOOL_OUT)["verified"] == ["88"]
    assert check("7.4% on 2026-10-28", TOOL_OUT)["unverified"] == ["7.4"]
    assert check("Tested on 2026-10-28.", TOOL_OUT) == {"verified": [], "guideline": [], "unverified": [], "yours": [], "dates_unverified": []}


def test_numcheck_leaves_help_lines_alone():
    for answer in ("Please call or text 988 right now, or call 911 if you are in danger.",
                   "In the US, call 988. In India, Tele-MANAS 14416. Samaritans 116 123 in the UK and Ireland.",
                   "**Call 112** now. The 988 Suicide & Crisis Lifeline is open all day.",
                   "You can reach people by calling or texting 988 in the US, or by calling 116 123 in the UK.",
                   "Call your local emergency number now (911 in the US/Canada, 999 in the UK, 112 in Europe).",
                   "This is an emergency: dial 999. They answer 24/7, 24 hours a day.",
                   "Call Poison Help on 1-800-222-1222 now.",
                   "In India, the National Poisons Information Centre is on 1800 116 117."):
        assert check(answer, TOOL_OUT)["unverified"] == [], answer


def test_numcheck_still_marks_lab_values_and_made_up_help_lines():
    # the same digits as a help line, but a lab value
    assert check("Your LDL was 112.", TOOL_OUT)["unverified"] == ["112"]
    assert check("Call your doctor, as your LDL of 112 is high.", TOOL_OUT)["unverified"] == ["112"]
    assert check("Call your doctor about the 111 mg/dL.", TOOL_OUT)["unverified"] == ["111"]
    assert check("Call 911, as your LDL of 112 is high.", TOOL_OUT)["unverified"] == ["112"]
    # a help line nobody has checked
    assert check("Call the crisis line on 4417.", TOOL_OUT)["unverified"] == ["4417"]


def test_numcheck_numbers_the_person_gave():
    out = check("A glucose of 420 is an emergency. Your LDL was 88.", TOOL_OUT, said="My meter says 420, is that bad?")
    assert out["yours"] == ["420"] and out["unverified"] == [] and out["verified"] == ["88"]
    # not given, so still marked; given numbers never count as matching the record
    assert check("A glucose of 421.", TOOL_OUT, said="My meter says 420")["unverified"] == ["421"]
    assert check("Your LDL was 88.", TOOL_OUT, said="was it 88?")["verified"] == ["88"]


def test_numcheck_dates_the_person_asked_about():
    answer = "There is no LDL on 1 June 2025. The latest was 88 on 2026-10-28."
    assert check(answer, TOOL_OUT)["dates_unverified"] == ["1 June 2025"]
    assert check(answer, TOOL_OUT, said="What was my LDL on 2025-06-01?")["dates_unverified"] == []


def test_numcheck_tolerance():
    out = check("Roughly 164.3 before and 101 after.", TOOL_OUT)
    assert out["verified"] == ["164.3", "101"]
    out = check("A drop of about 38%.", TOOL_OUT)  # percentages may be rounded by up to a point
    assert out["verified"] == ["38"]
    out = check("A drop of about 37%.", TOOL_OUT)
    assert out["unverified"] == ["37"]
    out = check("A drop of about 30%.", TOOL_OUT)
    assert out["verified"] == [] and out["guideline"] == ["30"]


def test_numcheck_decimals_and_thousands():
    out = check("Platelets 2,47,000 is not a format we use; 247,000 is.", [{"value": 247000}])
    assert "247,000" in out["verified"]
    out = check("HbA1c 5.9 and 6.5 are different.", [{"value": 5.9}])
    assert out["verified"] == ["5.9"] and out["guideline"] == ["6.5"]


def test_numcheck_empty():
    assert check("No numbers here.", []) == {"verified": [], "guideline": [], "unverified": [], "yours": [], "dates_unverified": []}


def test_numcheck_ignores_written_dates():
    out = check("It fell to 88 mg/dL on October 28, 2026, from 166 on 2 April 2023 and 118 on the 18th of Jan.",
                [{"results": [{"value": 88}, {"value": 166}, {"value": 118}]}])
    assert out["unverified"] == [] and out["verified"] == ["88", "166", "118"]
    assert check("Your LDL is 28 mg/dL.", [{"value": 88}])["unverified"] == ["28"]  # not a date


def test_numcheck_marks_dates_not_in_the_record():
    tool = [{"pivot": "2023-01-01", "rows": [{"analyte": "ldl", "before": 163.67, "after": 117.0}]},
            {"medications": [{"name": "Atorvastatin", "started": "2023-10-15"}]}]
    out = check("Since starting the statin on 2023-01-01, LDL fell from 163.67 to 117.0.", tool, today=date(2026, 11, 4))
    assert out["unverified"] == [] and out["dates_unverified"] == ["2023-01-01"]  # the guessed pivot isn't a record date
    out = check("Since you started it on October 15, 2023, LDL fell from 163.67 to 117.0.", tool, today=date(2026, 11, 4))
    assert out["dates_unverified"] == []
    assert check("As of 2026-11-04 nothing is due.", [], today=date(2026, 11, 4))["dates_unverified"] == []
