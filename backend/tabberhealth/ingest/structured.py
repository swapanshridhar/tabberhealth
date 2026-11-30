"""Structured health records: C-CDA (MyChart "download summary"), FHIR
bundles including ABHA's, and Apple Health exports. No AI needed: values arrive coded."""

from __future__ import annotations

import io
import json
import zipfile
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime

from lxml import etree

from .. import calc

LOINC = "2.16.840.1.113883.6.1"
NS = {"c": "urn:hl7-org:v3", "xsi": "http://www.w3.org/2001/XMLSchema-instance"}

VITAL_LOINC = {
    "29463-7": ("weight", "kg"), "3141-9": ("weight", "kg"), "8302-2": ("height", "cm"),
    "8867-4": ("heart_rate", "bpm"), "8480-6": ("bp_sys", "mmHg"), "8462-4": ("bp_dia", "mmHg"),
    "56086-2": ("waist", "cm"), "8280-0": ("waist", "cm"),
}


SQLITE_MAGIC = b"SQLite format 3\x00"
MAX_ZIP_ENTRIES_LOOKED_AT = 2000


class UnreadableFile(Exception):
    """A file that can't be imported, with what to tell the person. Not a fault in TabberHealth."""


def on_day(d: date) -> datetime:
    """A figure for a whole day. Noon UTC, as Apple's step totals, so the person's own date reads the same on any screen."""
    return datetime(d.year, d.month, d.day, 12, tzinfo=UTC)


@dataclass
class SResult:
    printed_name: str
    loinc: str | None
    value: float | None
    value_text: str | None
    unit: str | None
    ref_low: float | None
    ref_high: float | None
    ref_text: str | None
    on: date | None
    lab: str | None = None
    flagged: str | None = None  # the source's own verdict: abnormal | urgent


@dataclass
class SVital:
    metric: str
    value: float
    value2: float | None
    unit: str
    at: datetime
    summary: bool = False  # a day's figure from a device: a later file from the same source can correct it
    date_only: bool = False  # the file gave a date and no time: the same value that day is the same reading


@dataclass
class SWorkout:
    """One workout from a device's export, for Exercise (exercise.add_imported). external_id is the export's own
    way of naming it, so the same workout imported again is recognised."""
    external_id: str
    kind: str  # exercise.KINDS
    day: date
    minutes: int
    distance: float | None = None
    distance_unit: str | None = None
    started_at: datetime | None = None
    # What the device measured, when it says: its name for the activity, its own strain score, heart rate, energy, and
    # minutes in each heart-rate zone, 1 to 5 (exercise.DETAIL)
    activity: str | None = None
    strain: float | None = None
    avg_hr: int | None = None
    max_hr: int | None = None
    energy: int | None = None
    zone_minutes: list[int] | None = None


@dataclass
class Attachment:
    """A file carried inside a FHIR document bundle, still base64."""
    data: str
    content_type: str | None
    title: str | None


@dataclass
class Structured:
    kind: str
    results: list[SResult] = field(default_factory=list)
    vitals: list[SVital] = field(default_factory=list)
    workouts: list[SWorkout] = field(default_factory=list)
    patient_name: str | None = None
    birth_date: date | None = None
    title: str | None = None
    source: str | None = None  # the name on each vital, when it isn't the document's own
    document_bundle: bool = False  # a FHIR document bundle, such as ABHA's
    report_kind: str = "lab"
    dropped: dict[str, int] = field(default_factory=lambda: defaultdict(int))  # metric -> readings that can't be right
    notes: list[str] = field(default_factory=list)  # plain sentences for the import's note
    attachments: list[Attachment] = field(default_factory=list)
    vaccinations: list[tuple[str, date | None, str | None]] = field(default_factory=list)  # name, date, lot
    medicines: list[str] = field(default_factory=list)
    record_date: date | None = None  # the date on a document bundle itself


def _hl7_date(v: str | None) -> date | None:
    if not v or len(v) < 8:
        return None
    try:
        return date(int(v[:4]), int(v[4:6]), int(v[6:8]))
    except ValueError:
        return None


def _iso_date(v: str | None) -> date | None:
    if not v:
        return None
    try:
        return date.fromisoformat(v[:10])
    except ValueError:
        return None


def _iso_dt(v: str | None) -> datetime | None:
    if not v:
        return None
    try:
        return datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        try:
            return datetime.strptime(v, "%Y-%m-%d %H:%M:%S %z")
        except ValueError:
            return None


def _float(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- C-CDA


def is_ccda(data: bytes) -> bool:
    return b"urn:hl7-org:v3" in data[:4000] and b"ClinicalDocument" in data[:4000]


def parse_ccda(data: bytes) -> Structured:
    try:
        root = etree.fromstring(data, parser=etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False))
    except etree.XMLSyntaxError as e:  # the parser's words mean nothing to the person
        raise UnreadableFile("This health record is damaged or incomplete, so it couldn’t be read. Download it again and add the new file.") from e
    out = Structured(kind="record")
    name = root.find(".//c:recordTarget//c:patient/c:name", NS)
    if name is not None:
        out.patient_name = " ".join(t.strip() for t in name.itertext() if t.strip())
    bt = root.find(".//c:recordTarget//c:patient/c:birthTime", NS)
    if bt is not None:
        out.birth_date = _hl7_date(bt.get("value"))
    out.title = (root.findtext("c:title", namespaces=NS) or "").strip() or None
    lab = root.findtext(".//c:custodian//c:name", namespaces=NS)

    for obs in root.iter("{urn:hl7-org:v3}observation"):
        code = obs.find("c:code", NS)
        if code is None or code.get("codeSystem") != LOINC:
            continue
        loinc = code.get("code")
        printed = code.get("displayName") or (code.findtext("c:originalText", namespaces=NS) or loinc)
        eff = obs.find("c:effectiveTime", NS)
        when = None
        if eff is not None:
            when = _hl7_date(eff.get("value")) or _hl7_date(eff.find("c:low", NS).get("value") if eff.find("c:low", NS) is not None else None)
        val = obs.find("c:value", NS)
        if val is None:
            continue
        vtype = val.get(f"{{{NS['xsi']}}}type", "")
        value = value_text = unit = None
        if vtype == "PQ":
            value, unit = _float(val.get("value")), val.get("unit")
        elif vtype in ("ST", "CD", "CO"):
            value_text = (val.text or val.get("displayName") or "").strip() or None
        else:
            continue
        if loinc in VITAL_LOINC and value is not None and when:
            metric, std = VITAL_LOINC[loinc]
            out.vitals.append(SVital(metric, value, None, unit or std, datetime(when.year, when.month, when.day)))
            continue
        lo = hi = None
        rtext = None
        rr = obs.find(".//c:referenceRange/c:observationRange", NS)
        if rr is not None:
            low, high = rr.find("c:value/c:low", NS), rr.find("c:value/c:high", NS)
            lo = _float(low.get("value")) if low is not None else None
            hi = _float(high.get("value")) if high is not None else None
            rtext = (rr.findtext("c:text", namespaces=NS) or "").strip() or None
        out.results.append(SResult(printed, loinc, value, value_text, unit, lo, hi, rtext, when, lab))
    _pair_bp(out)
    return out


def _pair_bp(out: Structured) -> None:
    sys_ = {v.at: v for v in out.vitals if v.metric == "bp_sys"}
    dia = {v.at: v for v in out.vitals if v.metric == "bp_dia"}
    rest = [v for v in out.vitals if v.metric not in ("bp_sys", "bp_dia")]
    for at, s in sys_.items():
        d = dia.get(at)
        rest.append(SVital("bp", s.value, d.value if d else None, "mmHg", at))
    out.vitals = rest


# ---------------------------------------------------------------- FHIR


def is_fhir(data: bytes) -> bool:
    head = data[:2000]
    return b'"resourceType"' in head


def parse_fhir(data: bytes) -> Structured:
    try:
        obj = json.loads(data)
    except ValueError as e:
        raise UnreadableFile("This file looks like a health record but it’s damaged, so it couldn’t be read. Download it again and add the new file.") from e
    if not isinstance(obj, dict):
        raise UnreadableFile("This file isn’t a health record TabberHealth can read.")
    if _is_document_bundle(obj):
        return _parse_document_bundle(obj)
    out = Structured(kind="record")
    resources = []
    if obj.get("resourceType") == "Bundle":
        resources = [e.get("resource", {}) for e in obj.get("entry", [])]
    else:
        resources = [obj]
    for r in resources:
        rt = r.get("resourceType")
        if rt == "Patient" and not out.patient_name:
            n = (r.get("name") or [{}])[0]
            out.patient_name = n.get("text") or " ".join([*n.get("given", []), n.get("family", "")]).strip() or None
            out.birth_date = _iso_date(r.get("birthDate"))
        if rt != "Observation" or _social(r):
            continue  # smoking status and the like go in the profile (fhir_profile_items), never in Labs
        codings = r.get("code", {}).get("coding", [])
        loinc = next((c.get("code") for c in codings if "loinc" in (c.get("system") or "")), None)
        printed = r.get("code", {}).get("text") or next((c.get("display") for c in codings if c.get("display")), loinc or "?")
        when = _iso_dt(r.get("effectiveDateTime") or (r.get("effectivePeriod") or {}).get("start") or r.get("issued"))
        comps = r.get("component") or []
        if comps and loinc in ("85354-9", "55284-4"):  # blood pressure panel
            vals = {}
            for c in comps:
                cc = next((x.get("code") for x in c.get("code", {}).get("coding", [])), None)
                vals[cc] = _float((c.get("valueQuantity") or {}).get("value"))
            if when and vals.get("8480-6") is not None:
                out.vitals.append(SVital("bp", vals["8480-6"], vals.get("8462-4"), "mmHg", when))
            continue
        vq = r.get("valueQuantity") or {}
        value = _float(vq.get("value"))
        unit = vq.get("unit") or vq.get("code")
        value_text = r.get("valueString") or (r.get("valueCodeableConcept") or {}).get("text")
        if value is None and not value_text:
            continue
        if loinc in VITAL_LOINC and value is not None and when:
            metric, std = VITAL_LOINC[loinc]
            if metric not in ("bp_sys", "bp_dia"):
                out.vitals.append(SVital(metric, value, None, unit or std, when))
                continue
        rr = (r.get("referenceRange") or [{}])[0]
        out.results.append(SResult(
            printed, loinc, value, value_text, unit,
            _float((rr.get("low") or {}).get("value")), _float((rr.get("high") or {}).get("value")),
            rr.get("text"), when.date() if when else None,
            _lab_of(r.get("performer")), _flagged(r),
        ))
    return out


def _lab_of(performers: list | None) -> str | None:
    """Who ran a result, if that was a lab. A person named as its performer is a doctor, and doesn't go in as the lab."""
    for p in performers or []:
        if isinstance(p, dict) and p.get("display") and str(p.get("reference") or "").split("/")[-2:][0] not in ("Practitioner", "PractitionerRole"):
            return p["display"]
    return None


_URGENT = {"HH", "LL", "AA", "CRITICAL", "CRITICAL HIGH", "CRITICAL LOW", "CRITICAL ABNORMAL", "PANIC"}
_ABNORMAL = {"H", "L", "A", "HIGH", "LOW", "ABNORMAL", "POS", "POSITIVE", "DET", "DETECTED"}


def _flagged(r: dict) -> str | None:
    """What the source itself said about a result (FHIR's Observation.interpretation), by code or in words."""
    said = {str(w).strip().upper() for i in r.get("interpretation") or [] if isinstance(i, dict)
            for w in (i.get("text"), *(x for c in i.get("coding") or [] for x in (c.get("code"), c.get("display")))) if w}
    return "urgent" if said & _URGENT else "abnormal" if said & _ABNORMAL else None


# ---------------------------------------------------------------- FHIR document bundles (ABHA)

# India's ABDM shares records as FHIR R4 document Bundles on NRCES's profiles. The shape here, from NRCES's published examples:
# www.nrces.in/ndhm/fhir/r4/StructureDefinition-DocumentBundle-examples.html (Bundle-DiagnosticReport-Lab-example-03,
# Bundle-Prescription-example-06, Bundle-ImmunizationRecord-example-07, Bundle-WellnessRecord-example-01,
# Bundle-HealthDocumentRecord-example-01). Bundle.type is "document", the Composition comes first, and the PDF is in
# DocumentReference.content.attachment.data, a Binary, or DiagnosticReport.presentedForm. In those examples a value's
# code may be SNOMED where a unit belongs, display names are often just "Organization", and dates can have no time.

# code -> (metric, the unit stored). Both code systems, since NRCES lets a vital be coded either way.
DOCUMENT_VITALS = {
    "29463-7": ("weight", None), "3141-9": ("weight", None), "27113001": ("weight", None),
    "8302-2": ("height", None), "50373000": ("height", None),
    "56086-2": ("waist", None), "8280-0": ("waist", None), "276361009": ("waist", None),
    "8867-4": ("heart_rate", "bpm"), "364075005": ("heart_rate", "bpm"), "40443-4": ("heart_rate", "bpm"),
    "2708-6": ("spo2", "%"), "59408-5": ("spo2", "%"), "431314004": ("spo2", "%"),
    "9279-1": ("respiratory_rate", "breaths/min"), "86290005": ("respiratory_rate", "breaths/min"),
    "8310-5": ("temperature", "°C"), "61008-9": ("temperature", "°C"), "386725007": ("temperature", "°C"),
    "55423-8": ("steps", "steps"), "93832-4": ("sleep", "h"),
}
BP_PANEL = {"85354-9", "55284-4", "75367002"}
SYSTOLIC = {"8480-6", "271649006"}
DIASTOLIC = {"8462-4", "271650006"}
_FOR_STANDARD_UNIT = {"weight": "kg", "height": "cm", "waist": "cm"}
_FILLER_NAMES = {"organization", "practitioner", "patient", "lab", "hospital"}
_KINDS_BY_CODE = {"440545006": "prescription", "373942005": "discharge"}


def _is_document_bundle(obj: dict) -> bool:
    if obj.get("resourceType") != "Bundle":
        return False
    entries = obj.get("entry")
    first = entries[0].get("resource") if isinstance(entries, list) and entries and isinstance(entries[0], dict) else None
    return obj.get("type") == "document" or (isinstance(first, dict) and first.get("resourceType") == "Composition")


def _is_abha(obj: dict, resources: list[dict]) -> bool:
    """NRCES's profiles, or an ABDM health id. Anything else in this shape is a plain FHIR document."""
    hay = json.dumps([r.get("meta", {}).get("profile") for r in (obj, *resources)] + [
        r.get("identifier") for r in resources if r.get("resourceType") in ("Composition", "Patient")]).lower()
    return any(w in hay for w in ("nrces.in", "ndhm", "abdm", "abha"))


def _codes(concept) -> list[str]:
    return [c.get("code") for c in (concept or {}).get("coding") or [] if c.get("code")]


def _name_of(concept) -> str | None:
    concept = concept or {}
    return concept.get("text") or next((c.get("display") for c in concept.get("coding") or [] if c.get("display")), None)


def _dated(v: str | None) -> tuple[datetime | None, bool]:
    """A FHIR date, and whether it had only a date. Times without a zone can't be placed, so they count as only a date."""
    when = _iso_dt(v)
    if when is None:
        return None, False
    if when.tzinfo is None:
        return on_day(when.date()), True
    return when, False


def _quantity_unit(q: dict) -> str | None:
    """The unit printed, or else a code from the units system. NRCES's examples put a SNOMED number in code."""
    if q.get("unit"):
        return q["unit"]
    system = q.get("system") or ""
    return q.get("code") if not system or "unitsofmeasure" in system else None


def _in_stored_unit(metric: str, std: str | None, value: float, unit: str | None) -> tuple[float, str] | None:
    """A vital in the unit the app stores it in, or None if the unit can't be understood."""
    low = (unit or "").strip().lower()
    if metric in _FOR_STANDARD_UNIT:
        return (value, unit) if unit and calc.in_unit(metric, value, unit, _FOR_STANDARD_UNIT[metric]) is not None else None
    if metric == "temperature":
        if low in ("degf", "[degf]", "f", "°f", "fahrenheit"):
            return round((value - 32) * 5 / 9, 1), "°C"
        return (value, "°C") if low in ("cel", "c", "°c", "celsius", "degc") else None
    if metric == "sleep":
        if low in ("min", "mins", "minutes"):
            return round(value / 60, 2), "h"
        return (value, "h") if low in ("h", "hr", "hrs", "hour", "hours") else None
    return value, std or unit or ""


def _parse_document_bundle(obj: dict) -> Structured:
    from ..analytes import catalog

    cat = catalog()
    entries = [e for e in obj.get("entry") or [] if isinstance(e, dict) and isinstance(e.get("resource"), dict)]
    resources = [e["resource"] for e in entries]
    by_ref: dict[str, dict] = {}
    for e in entries:
        r = e["resource"]
        if e.get("fullUrl"):
            by_ref[e["fullUrl"]] = r
        if r.get("id"):
            by_ref[f"{r.get('resourceType')}/{r['id']}"] = r
            by_ref[f"urn:uuid:{r['id']}"] = r

    def who(refs) -> str | None:
        """A performer's real name: the Organization it points to, or a display that isn't just a word for what it is."""
        for ref in refs or []:
            target = by_ref.get(ref.get("reference")) or {}
            name = target.get("name") if isinstance(target.get("name"), str) else None
            shown = ref.get("display")
            if name or (shown and shown.lower() not in _FILLER_NAMES):
                return name or shown
        return None

    out = Structured(kind="record", document_bundle=True, source="abha" if _is_abha(obj, resources) else None)
    report_of: dict[str, dict] = {}
    for r in resources:
        if r.get("resourceType") == "DiagnosticReport":
            for ref in r.get("result") or []:
                target = by_ref.get(ref.get("reference"))
                if target is not None:
                    report_of[id(target)] = r
    other: list[str] = []
    fallback = None
    for r in resources:
        rt = r.get("resourceType")
        if rt == "Composition":
            out.title = r.get("title") or _name_of(r.get("type"))
            fallback = _iso_dt(r.get("date"))
            out.report_kind = next((_KINDS_BY_CODE[c] for c in _codes(r.get("type")) if c in _KINDS_BY_CODE), "lab")
        elif rt == "Patient" and not out.patient_name:
            n = (r.get("name") or [{}])[0]
            out.patient_name = n.get("text") or " ".join([*n.get("given", []), n.get("family", "")]).strip() or None
            out.birth_date = _iso_date(r.get("birthDate"))
        elif rt == "Observation":
            _document_observation(out, r, report_of.get(id(r)), cat, who, other)
        elif rt == "DiagnosticReport":
            for a in r.get("presentedForm") or []:
                _attach(out, a)
        elif rt == "DocumentReference":
            for c in r.get("content") or []:
                _attach(out, c.get("attachment") or {})
        elif rt == "Binary":
            _attach(out, {"data": r.get("data"), "contentType": r.get("contentType")})
        elif rt == "Immunization":
            name = _name_of(r.get("vaccineCode"))
            if name and r.get("status", "completed") == "completed":
                out.vaccinations.append((name, _iso_date(r.get("occurrenceDateTime")), r.get("lotNumber")))
        elif rt in ("MedicationRequest", "MedicationStatement") and r.get("status") != "entered-in-error":
            target = by_ref.get((r.get("medicationReference") or {}).get("reference")) or {}
            name = _name_of(r.get("medicationCodeableConcept")) or _name_of(target.get("code")) or (r.get("medicationReference") or {}).get("display")
            if name and name not in out.medicines:
                out.medicines.append(name)
    if other:
        out.notes.append(f"Not brought in, because TabberHealth has nowhere to show them: {', '.join(sorted(set(other))[:8])}.")
    out.record_date = fallback.date() if fallback else None
    return out


def _attach(out: Structured, a: dict) -> None:
    if isinstance(a.get("data"), str) and a["data"]:
        out.attachments.append(Attachment(a["data"], a.get("contentType"), a.get("title")))


def _document_observation(out: Structured, r: dict, report: dict | None, cat, who, other: list[str]) -> None:
    code = r.get("code") or {}
    codes = _codes(code)
    loinc = next((c.get("code") for c in code.get("coding") or [] if "loinc" in (c.get("system") or "")), None)
    printed = _name_of(code) or loinc or "?"
    report = report or {}
    when, date_only = _dated(r.get("effectiveDateTime") or (r.get("effectivePeriod") or {}).get("start") or r.get("issued")
                             or report.get("effectiveDateTime") or (report.get("effectivePeriod") or {}).get("start") or report.get("issued"))
    comps = r.get("component") or []
    if comps and BP_PANEL & set(codes):
        vals: dict[str, float | None] = {}
        for c in comps:
            for k in _codes(c.get("code")):
                vals[k] = _float((c.get("valueQuantity") or {}).get("value"))
        high = next((vals[k] for k in SYSTOLIC if vals.get(k) is not None), None)
        low = next((vals[k] for k in DIASTOLIC if vals.get(k) is not None), None)
        if when and high is not None and low is not None:
            if calc.possible("bp", high, low):
                out.vitals.append(SVital("bp", high, low, "mmHg", when, date_only=date_only))
            else:
                out.dropped["bp"] += 1
        return
    vq = r.get("valueQuantity") or {}
    value = _float(vq.get("value"))
    unit = _quantity_unit(vq)
    vital = next((DOCUMENT_VITALS[c] for c in codes if c in DOCUMENT_VITALS), None)
    if vital and value is not None and when:
        stored = _in_stored_unit(vital[0], vital[1], value, unit)
        if stored is None:
            out.dropped[vital[0]] += 1
            return
        v, u = stored
        check = calc.in_unit(vital[0], v, u, _FOR_STANDARD_UNIT[vital[0]]) if vital[0] in _FOR_STANDARD_UNIT else v
        if check is None or not calc.possible("height" if vital[0] == "waist" else vital[0], check):  # a waist has a height's limits
            out.dropped[vital[0]] += 1
            return
        out.vitals.append(SVital(vital[0], v, None, u, when, date_only=date_only))
        return
    value_text = r.get("valueString") or _name_of(r.get("valueCodeableConcept"))
    if value is None and not value_text:
        return
    # A wellness record puts calories and diet next to labs. A result is a lab's or a test TabberHealth knows; the
    # rest would wait in review as "unmapped" with nowhere to go once accepted.
    labbish = bool(report) or any("laboratory" in _codes(c) for c in r.get("category") or [])
    if not (labbish or cat.match_loinc(loinc) or cat.match(printed)):
        other.append(printed[:60])
        return
    rr = (r.get("referenceRange") or [{}])[0]
    out.results.append(SResult(
        printed, loinc, value, value_text, unit,
        _float((rr.get("low") or {}).get("value")), _float((rr.get("high") or {}).get("value")), rr.get("text"),
        when.date() if when else None, who(r.get("performer")) or who(report.get("performer")),
    ))


# ---------------------------------------------------------------- Apple Health


APPLE_TYPES = {
    "HKQuantityTypeIdentifierBodyMass": "weight",
    "HKQuantityTypeIdentifierRestingHeartRate": "heart_rate",
    "HKQuantityTypeIdentifierHeartRateVariabilitySDNN": "hrv",
    "HKQuantityTypeIdentifierBloodPressureSystolic": "bp_sys",
    "HKQuantityTypeIdentifierBloodPressureDiastolic": "bp_dia",
    "HKQuantityTypeIdentifierWaistCircumference": "waist",
    "HKQuantityTypeIdentifierStepCount": "steps",
}


def _apple_records(stream: io.BufferedIOBase):
    """export.xml's records as they're read. A damaged export says so in words, not the parser's."""
    try:
        yield from etree.iterparse(stream, events=("end",), tag="Record", resolve_entities=False, huge_tree=True)
    except etree.XMLSyntaxError as e:
        raise UnreadableFile("The Health app’s export in this ZIP is damaged or incomplete, so it couldn’t be read. "
                             "Export it again and add the new file.") from e


def parse_apple_export_xml(stream: io.BufferedIOBase) -> Structured:
    """Stream export.xml (often hundreds of MB): keep weight, BP, resting
    heart rate, HRV and waist readings; steps become daily totals. An iPhone
    and a Watch each record the same walk, so adding them up would count it
    twice: the day's total comes from the source that counted the most."""
    out = Structured(kind="phone")
    steps: dict[date, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for _, el in _apple_records(stream):
        metric = APPLE_TYPES.get(el.get("type", ""))
        if metric:
            at = _iso_dt(el.get("startDate"))
            v = _float(el.get("value"))
            unit = el.get("unit") or ""
            if at and v is not None:
                if metric == "steps":
                    steps[at.date()][el.get("sourceName") or ""] += v
                else:
                    if metric == "weight" and unit == "lb":
                        v, unit = round(v * 0.45359237, 2), "kg"
                    if metric == "waist" and unit == "in":
                        v, unit = round(v * 2.54, 1), "cm"
                    if metric == "heart_rate":
                        unit = "bpm"  # Apple writes "count/min"; every other source, and the Body page, says bpm
                    out.vitals.append(SVital(metric, v, None, unit, at))
        el.clear()
        while el.getprevious() is not None:
            del el.getparent()[0]
    for d, by_source in steps.items():
        out.vitals.append(SVital("steps", round(max(by_source.values())), None, "steps", datetime(d.year, d.month, d.day, 12)))
    _pair_bp(out)
    return out


def apple_zip_members(z: zipfile.ZipFile) -> tuple[str | None, list[str]]:
    xml = next((n for n in z.namelist() if n.endswith("export.xml") and "cda" not in n.lower()), None)
    clinical = [n for n in z.namelist() if "clinical-records/" in n and n.endswith(".json")]
    return xml, clinical


def _concept(c: dict | None) -> str | None:
    c = c or {}
    return (c.get("text") or next((x.get("display") for x in c.get("coding") or [] if x.get("display")), None) or "").strip() or None


def _status(r: dict, key: str) -> str | None:
    return next((x.get("code") for x in ((r.get(key) or {}).get("coding") or []) if x.get("code")), None)


SMOKING = {"72166-2", "11367-0", "11366-2"}  # LOINC's tobacco smoking status and history of tobacco use
GOAL_GONE = {"cancelled", "entered-in-error", "rejected"}
PLAN_SHOWN = {"active", "on-hold", "completed"}


def _social(r: dict) -> bool:
    return "social-history" in {x.get("code") for c in r.get("category") or [] for x in c.get("coding") or []}


def _loinc(r: dict) -> set[str]:
    return {c.get("code") for c in (r.get("code") or {}).get("coding") or [] if "loinc" in (c.get("system") or "")}


def _age(a: dict | None) -> str | None:
    v = (a or {}).get("value")
    return f"{v:g}" if isinstance(v, int | float) else None


def _family(r: dict) -> dict | None:
    """One relative: who they are to the person, and what they had, at what age. Their own name is never kept."""
    who = _concept(r.get("relationship"))
    had = []
    for c in r.get("condition") or []:
        if name := _concept(c.get("code")):
            had.append(f"{name} at {age}" if (age := _age(c.get("onsetAge"))) else name)
    if not who or not had or r.get("status") == "health-unknown":
        return None
    if r.get("deceasedBoolean") or r.get("deceasedAge"):
        had.append(f"died at {age}" if (age := _age(r.get("deceasedAge"))) else "died")
    return {"kind": "family", "name": who, "detail": "; ".join(had), "date_from": None, "date_to": None,
            "ref": f"FamilyMemberHistory/{r['id']}", "ended": False}


def _goal(r: dict) -> dict | None:
    name = _concept(r.get("description"))
    if not name or r.get("lifecycleStatus") in GOAL_GONE:
        return None
    target = next(iter(r.get("target") or []), {})
    q = target.get("detailQuantity") or {}
    aim = f"{q.get('comparator') or ''}{q['value']:g} {q.get('unit') or ''}".strip() if isinstance(q.get("value"), int | float) else None
    aim = aim and " ".join(filter(None, [_concept(target.get("measure")), aim]))
    done = r.get("lifecycleStatus") == "completed"
    detail = "; ".join(filter(None, [aim, "Done" if done else _concept(r.get("achievementStatus"))])) or None
    return {"kind": "goal", "name": name, "detail": detail, "date_from": _iso_date(r.get("startDate")),
            "date_to": _iso_date(target.get("dueDate")), "ref": f"Goal/{r['id']}", "ended": done}


def _care_plan(r: dict) -> dict | None:
    if r.get("status") not in PLAN_SHOWN:
        return None
    about = [n for a in r.get("addresses") or [] if (n := (a.get("display") or "").strip())]
    name = (r.get("title") or "").strip() or (about and f"Care plan for {about[0]}") or "Care plan"
    detail = (r.get("description") or "").strip() or (len(about) > 1 and "For " + ", ".join(about)) or None
    period = r.get("period") or {}
    return {"kind": "care_plan", "name": name, "detail": detail, "date_from": _iso_date(period.get("start")),
            "date_to": _iso_date(period.get("end")), "ref": f"CarePlan/{r['id']}", "ended": r.get("status") == "completed"}


def _implant(r: dict) -> dict | None:
    """Something implanted that's still in: on the emergency card, as a stent or a pacemaker matters to whoever treats them."""
    if r.get("status") == "inactive":
        return None
    name = _concept(r.get("type")) or next((n.get("name").strip() for n in r.get("deviceName") or [] if (n.get("name") or "").strip()), None)
    if not name:
        return None
    detail = ", ".join(filter(None, [(r.get("manufacturer") or "").strip(), (r.get("modelNumber") or "").strip()])) or None
    return {"kind": "implant", "name": name, "detail": detail, "date_from": None, "date_to": None, "ref": f"Device/{r['id']}", "ended": False}


def fhir_profile_items(resources: list[dict]) -> list[dict]:
    """Allergies, problems on the problem list, vaccinations, procedures, family history, smoking status, care plans, goals
    and implants, as profile items (kind, name, detail, date_from, date_to, ref). Entries marked entered in error or
    refuted are left out, as are a visit's working diagnoses."""
    out = []
    for r in resources:
        rt, rid = r.get("resourceType"), r.get("id")
        if not rid or _status(r, "verificationStatus") in ("entered-in-error", "refuted") or r.get("status") == "entered-in-error":
            continue
        if rt == "AllergyIntolerance" and (name := _concept(r.get("code"))):
            reaction = next((_concept(m) for x in r.get("reaction") or [] for m in x.get("manifestation") or [] if _concept(m)), None)
            out.append({"kind": "allergy", "name": name, "detail": reaction,
                        "date_from": _iso_date(r.get("onsetDateTime") or r.get("recordedDate")),
                        "date_to": None, "ref": f"AllergyIntolerance/{rid}",
                        "ended": _status(r, "clinicalStatus") in ("inactive", "resolved")})
        elif rt == "Condition" and (name := _concept(r.get("code"))):
            cats = {x.get("code") for c in r.get("category") or [] for x in c.get("coding") or []}
            if cats and "problem-list-item" not in cats:
                continue
            by = (r.get("asserter") or {}).get("display")  # who said so. `recorder` is only who typed it in
            ended = _status(r, "clinicalStatus") in ("inactive", "resolved", "remission")
            out.append({"kind": "condition", "name": name, "detail": None,
                        "date_from": _iso_date(r.get("onsetDateTime") or r.get("recordedDate")),
                        "date_to": _iso_date(r.get("abatementDateTime")) if ended else None,
                        "ref": f"Condition/{rid}", "ended": ended, "by": by[:200] if by else None})
        elif rt == "Immunization" and r.get("status") == "completed" and (name := _concept(r.get("vaccineCode"))):
            out.append({"kind": "vaccination", "name": name, "detail": None, "date_from": _iso_date(r.get("occurrenceDateTime")),
                        "date_to": None, "ref": f"Immunization/{rid}", "ended": False})
        elif rt == "Procedure" and r.get("status") == "completed" and (name := _concept(r.get("code"))):
            by = next((p["actor"]["display"].strip() for p in r.get("performer") or [] if ((p.get("actor") or {}).get("display") or "").strip()
                       and not str(p["actor"].get("reference") or "").startswith("Organization")), None)
            out.append({"kind": "procedure", "name": name, "detail": ((r.get("location") or {}).get("display") or "").strip() or None,
                        "date_from": _iso_date(r.get("performedDateTime") or (r.get("performedPeriod") or {}).get("start")),
                        "date_to": None, "ref": f"Procedure/{rid}", "ended": False, "by": by[:200] if by else None})
        elif rt == "Observation" and _social(r) and _loinc(r) & SMOKING and (name := _concept(r.get("valueCodeableConcept"))):
            out.append({"kind": "smoking", "name": name, "detail": None, "date_from": _iso_date(r.get("effectiveDateTime") or r.get("issued")),
                        "date_to": None, "ref": f"Observation/{rid}", "ended": False})
        elif (rt == "FamilyMemberHistory" and (i := _family(r))) or (rt == "Goal" and (i := _goal(r))) \
                or (rt == "CarePlan" and (i := _care_plan(r))) or (rt == "Device" and (i := _implant(r))):
            out.append(i)
    return [i | {"name": i["name"][:200], "detail": (i["detail"] or None) and i["detail"][:300]} for i in out]
