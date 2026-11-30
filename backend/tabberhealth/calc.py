"""Validated calculators. Deterministic code; the AI only explains results."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date


@dataclass
class CalcResult:
    key: str
    name: str
    value: float
    unit: str
    band: str
    note: str
    inputs: dict


def age_on(birth: date, on: date) -> int:
    return on.year - birth.year - ((on.month, on.day) < (birth.month, birth.day))


def under_18(birth: date | None, on: date | None = None) -> bool:
    """Whether someone was a child on a date (today if none). Adult-only
    formulas and ranges depend on this. Without a birth date it can't be known,
    and the answer is no: most people in a record are adults, and screens say
    their ranges are adult ones."""
    return bool(birth and age_on(birth, on or date.today()) < 18)


VITAL_METRICS = ("weight", "bp", "heart_rate", "hrv", "hrv_rmssd", "sleep", "steps", "waist", "height", "body_fat", "glucose_home", "temperature",
                 "spo2", "respiratory_rate", "skin_temp", "sleep_efficiency", "sleep_performance", "whoop_recovery", "whoop_strain",
                 "sleep_deep", "sleep_rem", "sleep_light", "sleep_awake", "sleep_need", "sleep_disturbances", "sleep_consistency", "energy",
                 "max_heart_rate", "muscle_mass", "body_water", "bone_mass", "protein", "visceral_fat", "bmr", "metabolic_age")

# A wearable maker's own scores. They aren't measurements and have no normal range:
# nothing here flags them, and the AI is told not to call them high, low or healthy.
OWN_SCORES = ("whoop_recovery", "whoop_strain", "sleep_performance", "sleep_consistency", "sleep_need", "visceral_fat", "metabolic_age")

# What a body can't do, in the unit stored (kg, cm, bpm...), wide enough for a newborn and a marathon runner.
# A reading outside this is a broken sensor or a broken file, and is left out of an import and counted.
POSSIBLE = {
    "weight": (0.2, 650), "height": (20, 280), "heart_rate": (15, 350), "hrv": (1, 1000), "hrv_rmssd": (1, 1000), "sleep": (0.01, 24),
    "steps": (1, 300_000), "body_fat": (1, 80), "glucose_home": (10, 1500), "temperature": (20, 46), "spo2": (40, 100),
    "respiratory_rate": (2, 120), "skin_temp": (15, 46), "sleep_efficiency": (1, 100), "sleep_performance": (0, 100),
    "whoop_recovery": (0, 100), "whoop_strain": (0, 21), "bp": (30, 350), "bp_dia": (10, 250),
    "sleep_deep": (0, 24), "sleep_rem": (0, 24), "sleep_light": (0, 24), "sleep_awake": (0, 24), "sleep_need": (0.01, 24),
    "sleep_disturbances": (0, 300), "sleep_consistency": (0, 100), "energy": (1, 30_000), "max_heart_rate": (60, 250),
    "muscle_mass": (0.5, 300), "body_water": (10, 90), "bone_mass": (0.1, 15), "protein": (1, 50), "visceral_fat": (1, 60),
    "bmr": (300, 6000), "metabolic_age": (5, 120),
}


# What someone can note about a reading they add by hand, because it changes what the number means. True is a tick box,
# a tuple is a choice, a string is a number as plausible as that metric. All of it is optional, and an unticked box
# says nothing rather than "no". The web's lib/readingContext.ts words these.
VITAL_CONTEXT: dict[str, dict[str, object]] = {
    "weight": {"morning": True, "clothing": ("none", "light", "full")},
    "body_fat": {"morning": True},
    "heart_rate": {"morning": True},
    "bp": {"pulse": "heart_rate", "position": ("sitting", "standing", "lying"), "arm": ("left", "right"), "medicine": ("before", "after"), "rested": True},
    "glucose_home": {"timing": ("fasting", "before_meal", "after_meal", "bedtime"), "after_meal": ("under_1h", "1h", "2h", "3h_plus")},
    "temperature": {"site": ("mouth", "ear", "forehead", "armpit", "rectum"), "fever_medicine": True},
    "spo2": {"activity": ("rest", "after_activity"), "on_oxygen": True},
}

# The note that splits a metric's readings into kinds worth comparing only with themselves.
VITAL_COMPARE = {"weight": "morning", "body_fat": "morning", "heart_rate": "morning", "bp": "position", "glucose_home": "timing",
                 "temperature": "site", "spo2": "activity"}


def clean_context(metric: str, context: dict | None) -> dict | None:
    """What's worth keeping of a reading's context. Raises ValueError for anything this metric doesn't have."""
    allowed = VITAL_CONTEXT.get(metric, {})
    out: dict = {}
    for key, value in (context or {}).items():
        if value is None or value is False or value == "":
            continue
        spec = allowed.get(key)
        if spec is None:
            raise ValueError(f"{metric} readings don't have {key}")
        if spec is True:
            ok = value is True
        elif isinstance(spec, tuple):
            ok = value in spec
        else:
            low, high = POSSIBLE[spec]
            ok = isinstance(value, int | float) and not isinstance(value, bool) and low <= value <= high
            value = round(value) if ok else value
        if not ok:
            raise ValueError(f"{value!r} isn't a value for {key}")
        out[key] = value
    if "after_meal" in out and out.get("timing") != "after_meal":
        raise ValueError("after_meal only goes with a reading taken after a meal")
    return out or None


def possible(metric: str, value: float, value2: float | None = None) -> bool:
    low, high = POSSIBLE[metric]
    if not (low <= value <= high):  # also False for NaN
        return False
    if metric == "bp" and value2 is not None:
        low, high = POSSIBLE["bp_dia"]
        return low <= value2 <= high and value2 < value
    return True

# How much of the base unit (kg, cm) one of each is, as forms and health
# record files write them.
_KG = {"kg": 1.0, "kgs": 1.0, "g": 0.001, "lb": 0.45359237, "lbs": 0.45359237, "pound": 0.45359237, "pounds": 0.45359237,
       "[lb_av]": 0.45359237, "oz": 0.028349523, "[oz_av]": 0.028349523}
_CM = {"cm": 1.0, "mm": 0.1, "m": 100.0, "in": 2.54, "inch": 2.54, "inches": 2.54, "[in_i]": 2.54}
_UNITS = {"weight": _KG, "height": _CM, "waist": _CM}


def in_unit(metric: str, value: float, unit: str | None, target: str | None) -> float | None:
    """A reading in another unit, or None when it can't be converted, so a
    value in a unit nobody recognises is never used as if it were the target.
    Metrics with one usual unit come back as they are."""
    table = _UNITS.get(metric)
    if table is None:
        return value
    have, want = (unit or "").strip().lower(), (target or "").strip().lower()
    if have == want:
        return value
    if have not in table or want not in table:
        return None
    return round(value * table[have] / table[want], 2)


def egfr_ckd_epi_2021(creatinine_mg_dl: float, age: int, sex: str) -> float:
    """CKD-EPI 2021 creatinine equation (race-free)."""
    female = sex == "female"
    k = 0.7 if female else 0.9
    a = -0.241 if female else -0.302
    ratio = creatinine_mg_dl / k
    v = 142 * (min(ratio, 1) ** a) * (max(ratio, 1) ** -1.200) * (0.9938 ** age)
    if female:
        v *= 1.012
    return round(v)


def egfr_band(v: float) -> str:
    if v >= 90:
        return "Normal (G1)"
    if v >= 60:
        return "Mildly decreased (G2)"
    if v >= 45:
        return "Mild to moderate decrease (G3a)"
    if v >= 30:
        return "Moderate to severe decrease (G3b)"
    if v >= 15:
        return "Severe decrease (G4)"
    return "Kidney failure range (G5)"


def fib4(age: int, ast: float, alt: float, platelets_k: float) -> float:
    return round(age * ast / (platelets_k * math.sqrt(alt)), 2)


def fib4_band(v: float, age: int) -> str:
    low = 2.0 if age >= 65 else 1.3
    if v < low:
        return "Low score"
    if v <= 2.67:
        return "Indeterminate score"
    return "High score"


def homa_ir(glucose_mg_dl: float, insulin_uiu_ml: float) -> float:
    return round(glucose_mg_dl * insulin_uiu_ml / 405, 2)


def bmi(weight_kg: float, height_cm: float) -> float:
    return round(weight_kg / (height_cm / 100) ** 2, 1)


def bmi_band(v: float) -> str:
    """WHO's adult bands. They don't apply to children."""
    if v < 18.5:
        return "Below the usual range"
    if v < 25:
        return "Usual range"
    if v < 30:
        return "Above the usual range"
    return "Well above the usual range"


def waist_to_height(waist_cm: float, height_cm: float) -> float:
    return round(waist_cm / height_cm, 2)


ABOUT = {
    "egfr": "eGFR from creatinine, age and sex using the CKD-EPI 2021 equation (no race term).",
    "fib4": "FIB-4 combines age, AST, ALT and platelets to estimate liver scarring risk. Doctors use it to decide on further tests; it is not a diagnosis.",
    "homa_ir": "HOMA-IR estimates insulin resistance from fasting glucose and fasting insulin taken on the same morning.",
    "bmi": "Body mass index from weight and height. It does not tell muscle from fat.",
    "whtr": "Waist-to-height ratio; under 0.5 is the usual guide.",
}
