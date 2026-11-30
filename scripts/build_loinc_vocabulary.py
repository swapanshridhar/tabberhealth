"""Build backend/tabberhealth/analytes/loinc_common.yaml: the lab tests US labs report most, from LOINC.

LOINC ranks its tests by how often US labs report them (COMMON_TEST_RANK). This takes the ranked lab tests that have
a value a person would see (not cultures, pathology, genetics, panels or challenge protocols), with LOINC's own names
for each as the names a printed report can match, and a few names US labs print that LOINC doesn't list. The app
matches these only after its own catalog, and judges them only by the range the lab prints.

Run it when a new LOINC release comes out, with the folder (or zip) downloaded from loinc.org, which needs a free
account, so it isn't fetched here:

    backend/.venv/bin/python scripts/build_loinc_vocabulary.py /path/to/Loinc_2.83
"""

from __future__ import annotations

import csv
import io
import re
import sys
import zipfile
from pathlib import Path

import yaml

OUT = Path(__file__).resolve().parents[1] / "backend" / "tabberhealth" / "analytes" / "loinc_common.yaml"
MAX_RANK = 4000  # LOINC's own ranks: the first few thousand cover nearly all of what US labs report
SKIP_CLASSES = re.compile(r"^(RAD|PATH|MOLPATH|HLA|ABXBACT|SPEC|PANEL|CHAL|DOC|CYTO|ATTACH|H&P|CLIN|EKG|PULM|OB.US|NR STATS|ART|DENT|EYE|"
                          r"ENT|GEN|MISC|ADMIN|SURVEY|PHENX|HL7|NURSE|PROTOCOL|FUNCTION|ISOLATE|TUMRRGT)")
# Cultures and stains are on other specimens (wounds, swabs, "Isolate"): on blood and serum, MICRO is serology.
KEEP_SYSTEMS = {"Ser", "Plas", "Ser/Plas", "Bld", "BldV", "BldA", "BldC", "Urine", "RBC", "Ser/Plas/Bld", "Bld/Tiss", "Urine sed",
                "PPP", "PRP", "WBC", "Plat", "Hair"}
SPECIMEN = {"Urine": "urine", "Urine sed": "urine", "RBC": "red cells", "Hair": "hair"}
# What LOINC's short names add that a printed name never does: specimen, scale and method.
AXIS = {"ser", "serpl", "plas", "bld", "ql", "qn", "acnc", "scnc", "mcnc", "ncnc", "ccnc", "ecnc", "lcnc", "titr", "ia", "if", "id", "ib",
        "auto", "manual", "imp", "pr", "pt", "nfr", "sfr", "mfr", "vfr", "rto", "ser-acnc", "serpl-acnc", "ena", "ord", "nom",
        "eia", "elisa", "cia", "ria", "line", "blot", "ql/sq", "#", "%", "(s)", "(bld)", "(ser/plas)", "(ser)", "[#/vol]"}
# Names US labs print that LOINC's own don't cover, by LOINC code. (LabCorp's ANA panel, for one.)
EXTRA = {
    "11572-5": ["rheumatoid factor", "rf", "ra factor", "rheumatoid factor (ra)"],
    "5130-0": ["anti-dna (ds) ab qn", "anti-dsdna", "dsdna antibody", "anti-dna ds"],
    "8091-1": ["rnp antibodies", "anti-rnp", "u1 rnp antibody"],
    "31627-3": ["smith antibodies", "anti-smith", "anti-sm", "smith (ena) ab"],
    "8076-2": ["jo-1 polymyositis and/or dermatomyositis", "anti-jo-1", "jo-1 antibody"],
    "53981-7": ["centromere b scleroderma - crest variant", "centromere b antibody", "anti-centromere b"],
    "17792-3": ["sjogren's anti-ss-a", "anti-ss-a", "ss-a antibody", "ss-a (ro) antibody"],
    "17791-5": ["sjogren's anti-ss-b", "anti-ss-b", "ss-b antibody", "ss-b (la) antibody"],
    "5048-4": ["ana titer", "ana titre"],
    "8099-4": ["tpo ab", "thyroid peroxidase (tpo) ab", "anti-tpo", "thyroid peroxidase antibody"],
    "8098-6": ["thyroglobulin antibody", "anti-thyroglobulin ab", "tg ab"],
    "33935-8": ["anti-ccp", "ccp antibodies igg", "cyclic citrullinated peptide ab igg"],
    # The usual serologies, by the names US labs print
    "5195-3": ["hepatitis b surface ag", "hbsag", "hepatitis b surface antigen", "hep b surface ag"],
    "16935-9": ["hepatitis b surface ab", "hbsab", "anti-hbs", "hepatitis b surface antibody", "hep b surface ab"],
    "16933-4": ["hepatitis b core ab", "hbcab", "anti-hbc", "hepatitis b core ab total", "hep b core ab"],
    "16128-1": ["hepatitis c ab", "hcv ab", "hepatitis c antibody", "hcv antibody", "hep c virus ab"],
    "13950-1": ["hepatitis a ab igm", "hav ab igm", "hep a ab igm"],
    "56888-1": ["hiv 1/2 ag/ab", "hiv-1/hiv-2 antibody and p24 antigen", "hiv ag/ab 4th generation", "hiv screen 4th generation"],
    "20507-0": ["rpr", "rpr (diagnosis)", "rapid plasma reagin"],
    "25514-1": ["rubella ab igg", "rubella antibodies igg", "rubella immune status"],
    "19162-7": ["varicella zoster ab igg", "varicella-zoster ab igg", "vzv igg"],
    "35275-7": ["measles ab igg", "rubeola ab igg"],
    "25418-5": ["mumps ab igg"],
    # Names Indian labs print: British spellings, the routine urine examination, and the usual fever and blood-bank tests
    "1869-7": ["apo a1", "apo a-1", "apolipoprotein a1"],
    "1874-7": ["apo b/apo a1 ratio", "apo b / apo a1 ratio", "apob/apoa1 ratio", "apo b/a1 ratio"],
    "5792-7": ["urine sugar", "sugar urine", "urine glucose qualitative"],
    "2514-8": ["ketone bodies", "urine ketone bodies"],
    "5770-3": ["bile pigments", "bile pigment"],
    "43889-5": ["bile salts", "bile salt"],
    "5799-2": ["leucocyte esterase", "leucocytes esterase"],
    "56997-0": ["urea/creatinine ratio", "urea creatinine ratio", "serum urea/creatinine ratio"],
    "5370-2": ["aso titre", "aso titer", "aso", "anti streptolysin o", "antistreptolysin o"],
    "75377-2": ["dengue ns1 antigen", "dengue ns1 ag", "ns1 antigen"],
    "31201-7": ["hiv i & ii", "hiv i and ii", "hiv 1 & 2 antibodies", "hiv 1 and 2 antibody"],
    "32700-7": ["malaria parasite", "malarial parasite", "mp smear"],
    "883-9": ["blood group", "abo group", "abo blood group"],
    "10331-7": ["rh type", "rh factor", "rh typing"],
    "17849-1": ["reticulocyte count", "retic count", "reticulocytes"],
    "2157-6": ["cpk", "cpk total", "creatine phosphokinase"],
    "47214-2": ["homa-ir", "homa ir", "homa-ir index", "insulin resistance (homa-ir)", "homa insulin resistance"],
    # The Widal test, one titre per antigen
    "23930-1": ["s. typhi o", "s typhi o", "salmonella typhi o", "typhi o", "s. typhi 'o'", "widal typhi o"],
    "14227-3": ["s. typhi h", "s typhi h", "salmonella typhi h", "typhi h", "s. typhi 'h'", "widal typhi h"],
    "21511-1": ["s. paratyphi ah", "s. paratyphi a h", "s paratyphi ah", "paratyphi ah", "salmonella paratyphi a h"],
    "21513-7": ["s. paratyphi bh", "s. paratyphi b h", "s paratyphi bh", "paratyphi bh", "salmonella paratyphi b h"],
}


def table(src: Path) -> list[dict]:
    if src.is_dir():
        return list(csv.DictReader((src / "LoincTable" / "Loinc.csv").open(newline="", encoding="utf-8")))
    with zipfile.ZipFile(src) as z:
        name = next(n for n in z.namelist() if n.endswith("LoincTable/Loinc.csv"))
        return list(csv.DictReader(io.TextIOWrapper(z.open(name), encoding="utf-8", newline="")))


def friendly(component: str, specimen: str) -> str:
    """LOINC's component, readably: "Smith extractable nuclear Ab.IgG" is "Smith extractable nuclear antibody IgG"."""
    name = component.split("^")[0].replace(".", " ").replace("Ab ", "antibody ").replace(" Ab", " antibody")
    name = re.sub(r"\bAb$", "antibody", name).strip()
    name = re.sub(r"\bAg\b", "antigen", name)
    name = name[0].upper() + name[1:] if name else name
    return f"{name} ({specimen})" if specimen else name


def system_of(cls: str, component: str) -> str:
    c = component.lower()
    if cls in ("HEM/BC", "COAG", "BLDBK", "CELLMARK"):
        return "blood"
    if cls == "UA":
        return "urine"
    if cls in ("SERO", "ALLERGY") or cls.startswith("MICRO") or re.search(r"\bab\b|antibod|antigen|\bag\b", c):
        return "immune"
    if cls == "FERT" or re.search(r"testosterone|estradiol|progesterone|prolactin|follitropin|lutropin|cortisol|dhea|"
                                  r"parathyrin|choriogonadotropin|somatotropin|corticotropin|aldosterone|renin|insulin", c):
        return "hormones"
    if re.search(r"thyro|thyroxine|triiodothyronine", c):
        return "thyroid"
    if re.search(r"vitamin|folate|cobalamin|zinc|copper|selenium|carotene|tocopherol|retinol|thiamine|pyridox", c):
        return "vitamins"
    return "other"


def ucum(u: str) -> str:
    u = (u or "").split(";")[0].strip()
    return re.sub(r"[\[\]{}]", "", u).replace("10*", "10^")


SPEC_TAIL = re.compile(r"\s+(?:SerPl|Ser|Plas|Bld|BldV|BldA|BldC|Urine|Ur|RBC|PPP|PRP|WBC|Plat|Hair)\b.*$")  # "Creat SerPl-mCnc"
WHERE = re.compile(r"\s+(?:in|by|from|on)\s+(?:Serum|Plasma|Blood|Urine|Red Blood|Platelet|White|Venous|Arterial|Capillary).*$", re.I)


def aliases(r: dict) -> list[str]:
    out = []
    for n in (r["SHORTNAME"], r["DisplayName"], r["LONG_COMMON_NAME"], r["CONSUMER_NAME"], r["COMPONENT"].split("^")[0]):
        n = (n or "").strip()
        if not n:
            continue
        n = re.sub(r"\s*\[[^\]]*\]", "", n)  # "[Mass/volume]"
        n = re.sub(r"\s*\((?:S|Bld|Ser|Ser/Plas|U|Urine|Plas)\)", "", n)  # "(S)", "(Bld)"
        n = WHERE.sub("", SPEC_TAIL.sub("", n))
        words = [w for w in re.split(r"\s+", n) if w.lower() not in AXIS]
        n = re.sub(r"\s+", " ", " ".join(words)).strip(" -")
        if n and n.lower() not in (a.lower() for a in out):
            out.append(n)
    return out + EXTRA.get(r["LOINC_NUM"], [])


def main(src: str) -> None:
    rows = [r for r in table(Path(src))
            if r["LOINC_NUM"] in EXTRA or (
                r["COMMON_TEST_RANK"] not in ("", "0") and int(r["COMMON_TEST_RANK"]) <= MAX_RANK and r["STATUS"] == "ACTIVE"
                and r["CLASSTYPE"] == "1" and not SKIP_CLASSES.match(r["CLASS"]) and r["SYSTEM"] in KEEP_SYSTEMS
                and r["SCALE_TYP"] in ("Qn", "Ord", "OrdQn", "SemiQn"))]
    missing = set(EXTRA) - {r["LOINC_NUM"] for r in rows}
    assert not missing, f"not in this LOINC release: {missing}"
    rows.sort(key=lambda r: int(r["COMMON_TEST_RANK"] or 10**6))
    version = next((r["VersionLastChanged"] for r in rows), "")
    analytes = []
    for r in rows:
        analytes.append({
            "slug": "loinc_" + r["LOINC_NUM"].replace("-", "_"),
            "name": friendly(r["COMPONENT"], SPECIMEN.get(r["SYSTEM"], "")),
            "system": system_of(r["CLASS"], r["COMPONENT"]),
            "unit": ucum(r["EXAMPLE_UCUM_UNITS"]),
            "loinc": [r["LOINC_NUM"]],
            "loinc_name": r["LONG_COMMON_NAME"],  # LOINC's own name, as it is (the license asks for one with each code)
            "rank": int(r["COMMON_TEST_RANK"] or 0),
            "aliases": aliases(r),
        })
    head = (
        "# Generated by scripts/build_loinc_vocabulary.py from LOINC (Loinc.csv). Don't edit by hand: change the script and run it again.\n"
        "# `loinc_name` is LOINC's long common name, unchanged; `name` and `aliases` are TabberHealth's, for matching printed names.\n"
        f"# {len(analytes)} lab tests US labs report most (LOINC's COMMON_TEST_RANK up to {MAX_RANK}), last changed in LOINC {version}.\n"
        "#\n"
        "# This material contains content from LOINC (http://loinc.org). LOINC is copyright © Regenstrief Institute, Inc.\n"
        "# and the Logical Observation Identifiers Names and Codes (LOINC) Committee and is available at no cost under the\n"
        "# license at http://loinc.org/license. LOINC® is a registered United States trademark of Regenstrief Institute, Inc.\n"
    )
    body = {"systems": {"immune": "Immunity, infections and allergies"}, "analytes": analytes}
    OUT.write_text(head + yaml.safe_dump(body, sort_keys=False, allow_unicode=True, width=200))
    print(f"wrote {len(analytes)} tests to {OUT}")


if __name__ == "__main__":
    main(sys.argv[1])
