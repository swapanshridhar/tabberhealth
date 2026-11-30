"""The analyte catalog: names, aliases, units, conversions, ranges.

Matching, unit conversion and range classification happen here, in code,
never in the language model.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

CATALOG_PATH = Path(__file__).with_name("catalog.yaml")
# The tests US labs report most, from LOINC, beyond the ones above (scripts/build_loinc_vocabulary.py). Named,
# grouped and tracked, judged only by the range the lab prints, with no explainer; matched only when the catalog's
# own names don't, so a LOINC synonym never takes a name the catalog knows.
LOINC_PATH = Path(__file__).with_name("loinc_common.yaml")
COUNT_UNITS = {"10^3/µL", "10^9/L", "/µL", "/cumm"}
# How a test was done, sent in the same form as a result. Kept with the record, and left off the list of results.
METHOD_NOTES = {"differential type", "diff type"}
# What a urine report answers in words. Nothing to choose a test for: "Colour: Pale yellow" is complete as it stands.
WORDED_ITEMS = {"colour", "color", "urine colour", "urine color", "appearance", "urine appearance", "reaction", "urine reaction", "sugar", "urine sugar",
                "urine glucose", "urine protein", "epithelial cells", "urine epithelial cells", "casts", "urine casts", "crystals", "urine crystals",
                "bacteria", "urine bacteria", "rbcs"}
# What a printed name is learned as when a person keeps a test TabberHealth doesn't know under the name the report gives it.
AS_PRINTED = "as-printed"
# An answer with no amount in it. A blood test's name beside one of these is a urine strip's line: "Albumin: Nil".
NO_AMOUNT = re.compile(r"nil|absent|negative|neg|trace|present|positive|\+{1,4}|[1-4]\+", re.I)


@dataclass(frozen=True)
class Range:
    low: float | None = None
    high: float | None = None


@dataclass(frozen=True)
class Analyte:
    slug: str
    name: str
    system: str
    unit: str
    common: str | None = None
    loinc: tuple[str, ...] = ()
    aliases: tuple[str, ...] = ()
    convert: dict[str, float | str] = field(default_factory=dict)
    range: Range = Range()
    range_female: Range | None = None
    border: Range = Range()
    critical: Range = Range()
    about: str = ""
    related: tuple[str, ...] = ()
    # From LOINC's list rather than written here: any unit the lab prints is kept as printed (no conversions known).
    loose: bool = False

    def default_range(self, sex: str | None) -> Range:
        if sex == "female" and self.range_female:
            return self.range_female
        return self.range


def norm_name(s: str) -> str:
    """Normalise a printed test name for matching."""
    s = s.lower().replace("’", "'").replace("–", "-")
    s = re.sub(r"\s*\[[^\]]*\]", "", s)  # bracketed method notes
    s = re.sub(r"[,:;*]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip(" .-")
    return s


# Shorthand US labs print (LabCorp, Quest) and the words they add that don't change which test it is.
_SHORT = {
    "lymphs": "lymphocytes", "lymph": "lymphocytes", "lym": "lymphocytes", "lymphocyte": "lymphocytes",
    "basos": "basophils", "baso": "basophils", "basophil": "basophils",
    "eos": "eosinophils", "eo": "eosinophils", "eosinophil": "eosinophils",
    "monos": "monocytes", "mono": "monocytes", "monocyte": "monocytes",
    "neuts": "neutrophils", "neut": "neutrophils", "neutrophil": "neutrophils", "segs": "neutrophils",
    "grans": "granulocytes", "gran": "granulocytes", "granulocyte": "granulocytes", "imm": "immature",
    "abs": "absolute", "#": "absolute", "antibodies": "antibody", "ab": "antibody", "abs.": "absolute",
    "sed": "sedimentation", "hemoglobin": "haemoglobin", "hematocrit": "haematocrit", "chol": "cholesterol",
    "anti": "antibody", "antibody": "antibody", "ag": "antigen", "sm": "smith", "ds": "dsdna", "dsdna": "dsdna",
}
_FILLER = {"serum", "plasma", "blood", "level", "test", "qn", "quant", "quantitative", "westergren", "result", "s", "the", "calc", "calculated",
           "sjogren's", "sjogrens", "sjogren", "syndrome", "extractable", "nuclear", "ena"}


def canon(s: str) -> frozenset[str]:
    """A printed name as the set of words that say which test it is, whatever their order or shorthand: "Lymphs
    (Absolute)", "Absolute lymphocytes" and "Lymphocytes, Abs" are one."""
    s = s.lower().replace("’", "'").replace("–", "-")
    s = re.sub(r"(?<=[a-z])-(?=\d)", "", s)  # "Jo-1" is "jo1"
    s = re.sub(r"\bdna\s+\(?ds\)?|\bds\s*-?\s*dna\b|\bdna double strand\b", " dsdna ", s)  # "DNA (DS)", "ds-DNA", "DNA double strand"
    s = re.sub(r"[(),:;*\[\]]|(?<=[a-z])-(?=[a-z])|\s-\s", " ", s)
    words = (_SHORT.get(w, w) for w in s.split())
    return frozenset(w for w in words if w and w not in _FILLER)


def same_words(printed: str, analyte: Analyte) -> bool:
    """Is the printed name one of the test's names in other words or shorthand?"""
    forms = {canon(printed), canon(re.sub(r"\s*\([^)]*\)\s*$", "", printed))}
    return any(canon(x) in forms for x in (analyte.name, *analyte.aliases))


def norm_unit(u: str | None) -> str:
    if not u:
        return ""
    u = u.strip().replace("μ", "µ").replace("micro", "µ").replace("mcg", "µg")
    u = re.sub(r"\((calc|calculated)\)$", "", u.replace(" ", ""), flags=re.I) or u  # "mg/dL (calc)": the unit, and how it was arrived at
    low = u.lower()
    # Common OCR slips in units: l/I and i/l swaps, "dL" read as "di" or "d1".
    low = re.sub(r"/d[i1|]$", "/dl", low)
    low = re.sub(r"^([uµ]?)[l1|]u/", r"\1iu/", low)
    low = re.sub(r"/m[i1|]$", "/ml", low)
    aliases = {
        "mg/dl": "mg/dL", "g/dl": "g/dL", "mmol/l": "mmol/L", "µmol/l": "µmol/L", "umol/l": "µmol/L",
        "nmol/l": "nmol/L", "pmol/l": "pmol/L", "ng/ml": "ng/mL", "pg/ml": "pg/mL", "µg/dl": "µg/dL",
        "ug/dl": "µg/dL", "ng/dl": "ng/dL", "u/l": "U/L", "iu/l": "IU/L", "mg/l": "mg/L", "g/l": "g/L",
        "miu/l": "mIU/L", "µiu/ml": "µIU/mL", "uiu/ml": "µIU/mL", "miu/ml": "mIU/mL", "mu/l": "mU/L",
        "meq/l": "mEq/L", "fl": "fL", "%": "%", "mmol/mol": "mmol/mol", "mg/g": "mg/g", "mg/mmol": "mg/mmol",
        "µg/l": "µg/L", "ug/l": "µg/L", "mm/hr": "mm/hr", "mm/h": "mm/hr", "mm/1sthr": "mm/hr",
        "10^3/µl": "10^3/µL", "10^3/ul": "10^3/µL", "x10^3/µl": "10^3/µL", "x10^3/ul": "10^3/µL",
        "10^9/l": "10^9/L", "x10^9/l": "10^9/L", "10^12/l": "10^12/L", "x10^12/l": "10^12/L",
        "10^6/µl": "10^6/µL", "x10^6/ul": "10^6/µL", "k/ul": "10^3/µL", "k/µl": "10^3/µL",
        # US commercial labs print x10E3/uL; FHIR/UCUM uses 10*3/uL
        "x10e3/ul": "10^3/µL", "x10e3/µl": "10^3/µL", "10e3/ul": "10^3/µL", "10e3/µl": "10^3/µL",
        "10*3/ul": "10^3/µL", "10*3/µl": "10^3/µL", "x10e6/ul": "10^6/µL", "x10e6/µl": "10^6/µL",
        "10*6/ul": "10^6/µL", "10*6/µl": "10^6/µL", "10*9/l": "10^9/L", "10*12/l": "10^12/L",
        "thou/µl": "10^3/µL", "thou/ul": "10^3/µL", "thousand/µl": "10^3/µL",
        "/cumm": "/cumm", "cells/cumm": "/cumm", "cells/µl": "/µL", "cells/ul": "/µL", "/µl": "/µL", "/ul": "/µL",
        "lakhs/cumm": "lakhs/cumm", "lakh/cumm": "lakhs/cumm", "lakhs/µl": "lakhs/cumm",
        "mill/cumm": "10^6/µL", "million/cumm": "10^6/µL", "million/µl": "10^6/µL", "mill/µl": "10^6/µL",
        "ml/min/1.73m2": "mL/min/1.73m²", "ml/min/1.73m²": "mL/min/1.73m²", "ml/min": "mL/min/1.73m²",
        "l/l": "L/L",
        # As US hospitals send them: M/uL is millions, K/mcL thousands. (Lowercase, and "mcg" is handled above but "mcL" isn't.)
        "m/ul": "10^6/µL", "m/µl": "10^6/µL", "m/mcl": "10^6/µL", "mil/ul": "10^6/µL", "mil/µl": "10^6/µL", "mil/mcl": "10^6/µL",
        "million/ul": "10^6/µL", "million/mcl": "10^6/µL", "10*6/mcl": "10^6/µL", "10^6/mcl": "10^6/µL", "x10^6/µl": "10^6/µL",
        "x10^6/mcl": "10^6/µL", "x10e6/mcl": "10^6/µL", "10(6)/ul": "10^6/µL", "10(6)/µl": "10^6/µL", "x10(6)/ul": "10^6/µL",
        "k/mcl": "10^3/µL", "thou/mcl": "10^3/µL", "10*3/mcl": "10^3/µL", "10^3/mcl": "10^3/µL", "x10^3/mcl": "10^3/µL",
        "x10e3/mcl": "10^3/µL", "10(3)/ul": "10^3/µL", "10(3)/µl": "10^3/µL", "x10(3)/ul": "10^3/µL",
        "k/mm3": "10^3/µL", "10*3/mm3": "10^3/µL", "thou/mm3": "10^3/µL",
        "/mcl": "/µL", "cells/mcl": "/µL", "/mm3": "/cumm",
        # As Indian labs print them
        "gm/dl": "g/dL", "gms/dl": "g/dL", "g%": "g/dL", "gm%": "g/dL", "gms%": "g/dL", "mg%": "mg/dL",
        "/cmm": "/cumm", "cells/cmm": "/cumm", "cumm": "/cumm", "/cu.mm": "/cumm", "/c.mm": "/cumm", "/mm³": "/cumm",
        "mill/cmm": "10^6/µL", "mill/cu.mm": "10^6/µL", "million/cmm": "10^6/µL", "million/mm3": "10^6/µL", "million/cu.mm": "10^6/µL",
        "10^6/mm3": "10^6/µL", "10^6/cumm": "10^6/µL", "10^3/cumm": "10^3/µL", "10^3/mm3": "10^3/µL",
        "thou/cumm": "10^3/µL", "thou/cmm": "10^3/µL", "thousand/cumm": "10^3/µL", "thousand/cmm": "10^3/µL",
        "lakhs/cmm": "lakhs/cumm", "lakh/cmm": "lakhs/cumm", "lakh/mm3": "lakhs/cumm", "lakhs/mm3": "lakhs/cumm", "lakh/cu.mm": "lakhs/cumm",
        "mmin1sthr": "mm/hr", "mm/1hr": "mm/hr", "mm/hour": "mm/hr", "mm/1sthour": "mm/hr", "mmat1hr": "mm/hr",
        "/h.p.f": "/HPF", "/h.p.f.": "/HPF", "cells/h.p.f": "/HPF",
        # As Canadian labs print them
        "xe9/l": "10^9/L", "e9/l": "10^9/L", "x10e9/l": "10^9/L", "10e9/l": "10^9/L", "giga/l": "10^9/L",
        "xe12/l": "10^12/L", "e12/l": "10^12/L", "x10e12/l": "10^12/L", "10e12/l": "10^12/L", "tera/l": "10^12/L",
        "/hpf": "/HPF", "/[hpf]": "/HPF", "perhpf": "/HPF", "rbc/hpf": "/HPF", "wbc/hpf": "/HPF", "cells/hpf": "/HPF",
        "/100wbc": "/100 WBC", "/100{wbcs}": "/100 WBC", "/100wbcs": "/100 WBC", "nrbc/100wbc": "/100 WBC",
        "ml/min/1.73": "mL/min/1.73m²", "ml/min/1.73m^2": "mL/min/1.73m²", "ml/min/{1.73_m2}": "mL/min/1.73m²", "ml/min/1.73sqm": "mL/min/1.73m²",
        # A note where the unit goes
        "seecmnt": "", "seecomment": "", "seecomments": "", "seenote": "", "seenotes": "", "seebelow": "", "seereport": "",
        # No unit at all, however it's written
        "index": "", "{index}": "", "ratio": "", "{ratio}": "", "(calc)": "", "{calc}": "", "calc": "", "1": "", "ph": "", "[ph]": "", "{ph}": "",
    }
    return aliases.get(low, u)


def _range(d: dict | None) -> Range:
    d = d or {}
    return Range(d.get("low"), d.get("high"))


@dataclass
class Catalog:
    analytes: dict[str, Analyte]
    systems: dict[str, str]
    by_alias: dict[str, str]
    by_loinc: dict[str, str]
    by_canon: dict[frozenset[str], str] = field(default_factory=dict)
    # LOINC's common tests: tried last.
    loinc_alias: dict[str, str] = field(default_factory=dict)
    loinc_canon: dict[frozenset[str], str] = field(default_factory=dict)

    def get(self, slug: str | None) -> Analyte | None:
        return self.analytes.get(slug or "")

    def match(self, printed: str, learned: dict[str, str] | None = None) -> str | None:
        n = norm_name(printed)
        if learned and n in learned:
            return learned[n]
        if n in self.by_alias:
            return self.by_alias[n]
        # drop trailing method words: "ldl cholesterol direct", "tsh ultrasensitive"
        # and the "S." (serum) prefix of Indian reports: "s. ferritin"
        stripped = re.sub(r"^s\.\s*", "", n)
        # (never "direct" on bilirubin, where it names a different test)
        words = "serum|plasma|blood|calculated|calc|ultrasensitive|level" if "bilirubin" in stripped else "serum|plasma|blood|direct|calculated|calc|ultrasensitive|level"
        stripped = re.sub(rf"\b({words})\b", "", stripped).replace("()", "")  # "ldl cholesterol (calculated)"
        stripped = re.sub(r"\s+", " ", stripped).strip()
        if hit := self.by_alias.get(stripped):
            return hit
        # The same words in another order or shorthand; and without a trailing abbreviation, "Rheumatoid Factor (RF)".
        for form in (printed, re.sub(r"\s*\([^)]*\)\s*$", "", printed)):
            if (hit := self.by_canon.get(canon(form))) and canon(form):
                return hit
        return None

    def match_common(self, printed: str) -> str | None:
        """The tests US labs report most, by LOINC's own names for them: tried after the catalog's names and its unit
        check, so "Lymphocytes" in % is still the catalog's lymphocyte percentage."""
        n = norm_name(printed)
        if hit := self.loinc_alias.get(n):
            return hit
        for form in (printed, re.sub(r"\s*\([^)]*\)\s*$", "", printed)):
            if (c := canon(form)) and (hit := self.loinc_canon.get(c)):
                return hit
        return None

    def match_by_unit(self, printed: str, unit: str | None) -> str | None:
        """"Lymphocytes" alone could be the percentage or the count. The unit says which."""
        u = norm_unit(unit)
        if u in ("%", "/100 WBC"):
            return self.by_alias.get(norm_name(f"{printed} %")) or self.by_canon.get(canon(f"{printed} %"))
        if u in COUNT_UNITS:
            return self.by_alias.get(norm_name(f"absolute {printed}")) or self.by_canon.get(canon(f"absolute {printed}"))
        return None

    def match_loinc(self, code: str | None) -> str | None:
        return self.by_loinc.get(code or "")


@lru_cache
def catalog() -> Catalog:
    raw = yaml.safe_load(CATALOG_PATH.read_text())
    analytes: dict[str, Analyte] = {}
    by_alias: dict[str, str] = {}
    by_loinc: dict[str, str] = {}
    by_canon: dict[frozenset[str], str] = {}
    for a in raw["analytes"]:
        conv = {norm_unit(k): v for k, v in (a.get("convert") or {}).items()}
        an = Analyte(
            slug=a["slug"], name=a["name"], system=a["system"], unit=norm_unit(a["unit"]) or a["unit"],
            common=a.get("common"), loinc=tuple(a.get("loinc", [])),
            aliases=tuple(a.get("aliases", [])), convert=conv,
            range=_range(a.get("range")),
            range_female=_range(a["range_female"]) if a.get("range_female") else None,
            border=_range(a.get("border")), critical=_range(a.get("critical")),
            about=a.get("about", "").strip(), related=tuple(a.get("related", [])),
        )
        analytes[an.slug] = an
        for alias in (an.name, *an.aliases):
            by_alias.setdefault(norm_name(alias), an.slug)
            if c := canon(alias):
                by_canon.setdefault(c, an.slug)
        for code in an.loinc:
            by_loinc[code] = an.slug
    systems = dict(raw["systems"])
    loinc_alias: dict[str, str] = {}
    loinc_canon: dict[frozenset[str], str] = {}
    if LOINC_PATH.exists():
        extra = yaml.safe_load(LOINC_PATH.read_text()) or {}
        for k, v in (extra.get("systems") or {}).items():
            systems.setdefault(k, v)
        for a in extra.get("analytes") or []:
            if a["slug"] in analytes or any(code in by_loinc for code in a.get("loinc", [])):
                continue  # the catalog has it, with its explainer and ranges
            an = Analyte(slug=a["slug"], name=a["name"], system=a["system"], unit=norm_unit(a.get("unit")) or (a.get("unit") or ""),
                         loinc=tuple(a.get("loinc", [])), aliases=tuple(a.get("aliases", [])), loose=True)
            analytes[an.slug] = an
            for alias in (an.name, *an.aliases):
                if norm_name(alias) not in by_alias:
                    loinc_alias.setdefault(norm_name(alias), an.slug)
                if (c := canon(alias)) and c not in by_canon:
                    loinc_canon.setdefault(c, an.slug)
            for code in an.loinc:
                by_loinc.setdefault(code, an.slug)
    return Catalog(analytes, systems, by_alias, by_loinc, by_canon, loinc_alias, loinc_canon)


class UnitError(ValueError):
    pass


def to_standard(analyte: Analyte, value: float, unit: str | None) -> float:
    """Convert a value to the analyte's standard unit, or raise UnitError."""
    u = norm_unit(unit)
    if not u or u == analyte.unit or analyte.loose:
        return value
    # display variants of the standard unit
    std_variants = {
        "10^3/µL": {"10^9/L"},
        "10^6/µL": {"10^12/L"},
        "mIU/L": {"µIU/mL", "mU/L"},
        "U/L": {"IU/L"},
        "mmol/L": {"mEq/L"},
        "ng/mL": {"µg/L"},
    }
    if u in std_variants.get(analyte.unit, set()):
        return value
    f = analyte.convert.get(u)
    if f is None:
        raise UnitError(f"{analyte.name}: unknown unit {unit!r}")
    if f == "formula_hba1c":  # IFCC mmol/mol -> NGSP %
        return round(value / 10.929 + 2.15, 2)
    return value * float(f)


def classify(
    analyte: Analyte | None,
    value_std: float | None,
    ref_low: float | None,
    ref_high: float | None,
    sex: str | None = None,
    child: bool = False,
) -> str | None:
    """ok | border | low | high | critical, using the lab's range when printed.

    The catalog's typical ranges and borderline bands are for adults, so a child
    is judged only against a range the lab printed; with none there is no verdict
    (None), rather than a wrong one or a false "in range", as for any test with no
    range to go on. Urgent limits still
    apply: missing an urgent value is the worse mistake."""
    if value_std is None:
        return None
    lo, hi = ref_low, ref_high
    if analyte and lo is None and hi is None and not child:
        r = analyte.default_range(sex)
        lo, hi = r.low, r.high
    if analyte and analyte.critical.low is not None and value_std <= analyte.critical.low:
        return "critical"
    if analyte and analyte.critical.high is not None and value_std >= analyte.critical.high:
        return "critical"
    if lo is None and hi is None:
        return None
    if hi is not None and value_std > hi:
        if not child and analyte and analyte.border.high is not None and value_std <= analyte.border.high:
            return "border"
        return "high"
    if lo is not None and value_std < lo:
        if not child and analyte and analyte.border.low is not None and value_std >= analyte.border.low:
            return "border"
        return "low"
    return "ok"
