"""Small made-up structured records: a C-CDA document and a FHIR Bundle.

Both carry the same invented results and vitals, so the structured
importers can be tested without any real record. Each builder returns
``(bytes, expected)`` with ``expected = {"results": [...], "vitals": [...]}``;
results use catalog slugs and standard units.
"""

from __future__ import annotations

import json
from datetime import date
from xml.sax.saxutils import escape

from .reports import ALEX, Patient

# (slug, LOINC, display name, value, unit, low, high)
RESULTS = [
    ("ldl", "13457-7", "LDL Cholesterol (calculated)", 101.0, "mg/dL", None, 99.0),
    ("hdl", "2085-9", "HDL Cholesterol", 44.0, "mg/dL", 39.0, None),
    ("hba1c", "4548-4", "Hemoglobin A1c", 5.8, "%", 4.8, 5.6),
    ("glucose_fasting", "1558-6", "Glucose, fasting", 99.0, "mg/dL", 70.0, 99.0),
    ("tsh", "3016-3", "TSH", 2.0, "uIU/mL", 0.45, 4.5),
    ("platelets", "777-3", "Platelets", 251.0, "10*3/uL", 150.0, 450.0),
]
# (metric, LOINC, display, value, unit)
VITALS = [
    ("weight", "29463-7", "Body weight", 78.4, "kg"),
    ("height", "8302-2", "Body height", 175.0, "cm"),
    ("heart_rate", "8867-4", "Heart rate", 68.0, "/min"),
]
BP = (128.0, 82.0)


def _expected(on: date) -> dict:
    return {
        "results": [{"analyte": s, "value": v, "collected_on": on, "loinc": code} for s, code, _, v, *_ in RESULTS],
        "vitals": [{"metric": m, "value": v} for m, _, _, v, _ in VITALS] + [{"metric": "bp", "value": BP[0], "value2": BP[1]}],
    }


def _obs(code: str, display: str, value: float, unit: str, when: str, low: float | None, high: float | None) -> str:
    rng = ""
    if low is not None or high is not None:
        lo = f'<low value="{low:g}" unit="{escape(unit)}"/>' if low is not None else ""
        hi = f'<high value="{high:g}" unit="{escape(unit)}"/>' if high is not None else ""
        text = f"{low:g}-{high:g}" if low is not None and high is not None else (f"&lt;{high:g}" if high is not None else f"&gt;{low:g}")
        rng = (f'<referenceRange><observationRange><text>{text}</text>'
               f'<value xsi:type="IVL_PQ">{lo}{hi}</value></observationRange></referenceRange>')
    return (
        f'<component><observation classCode="OBS" moodCode="EVN">'
        f'<templateId root="2.16.840.1.113883.10.20.22.4.2"/>'
        f'<code code="{code}" codeSystem="2.16.840.1.113883.6.1" codeSystemName="LOINC" displayName="{escape(display)}"/>'
        f'<statusCode code="completed"/><effectiveTime value="{when}"/>'
        f'<value xsi:type="PQ" value="{value:g}" unit="{escape(unit)}"/>{rng}'
        f'</observation></component>'
    )


def make_ccda(patient: Patient = ALEX, on: date = date(2026, 4, 8),
              custodian: str = "Lakeside Family Medicine (made-up)") -> tuple[bytes, dict]:
    """A minimal C-CDA Continuity of Care Document with a results and a vitals section."""
    when = on.strftime("%Y%m%d") + "0830"
    gender = "M" if patient.sex == "male" else "F"
    results = "".join(_obs(code, disp, v, u, when, lo, hi) for _, code, disp, v, u, lo, hi in RESULTS)
    vitals = "".join(_obs(code, disp, v, u, when, None, None) for _, code, disp, v, u in VITALS)
    vitals += _obs("8480-6", "Systolic blood pressure", BP[0], "mm[Hg]", when, None, None)
    vitals += _obs("8462-4", "Diastolic blood pressure", BP[1], "mm[Hg]", when, None, None)
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<ClinicalDocument xmlns="urn:hl7-org:v3" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:sdtc="urn:hl7-org:sdtc">
  <realmCode code="US"/>
  <typeId root="2.16.840.1.113883.1.3" extension="POCD_HD000040"/>
  <templateId root="2.16.840.1.113883.10.20.22.1.1" extension="2015-08-01"/>
  <templateId root="2.16.840.1.113883.10.20.22.1.2" extension="2015-08-01"/>
  <id root="2.16.840.1.113883.19.5.99999.1" extension="TABBERHEALTH-DEMO-1"/>
  <code code="34133-9" codeSystem="2.16.840.1.113883.6.1" displayName="Summarization of Episode Note"/>
  <title>Health summary (made-up demo record)</title>
  <effectiveTime value="{when}"/>
  <confidentialityCode code="N" codeSystem="2.16.840.1.113883.5.25"/>
  <languageCode code="en-US"/>
  <recordTarget>
    <patientRole>
      <id root="2.16.840.1.113883.19.5" extension="DEMO-0001"/>
      <patient>
        <name use="L"><given>{escape(patient.first)}</given><family>{escape(patient.last)}</family></name>
        <administrativeGenderCode code="{gender}" codeSystem="2.16.840.1.113883.5.1"/>
        <birthTime value="{patient.birth_date.strftime('%Y%m%d')}"/>
      </patient>
    </patientRole>
  </recordTarget>
  <author><time value="{when}"/><assignedAuthor><id root="2.16.840.1.113883.4.6" extension="0000000000"/>
    <assignedPerson><name><given>Morgan</given><family>Demo</family></name></assignedPerson></assignedAuthor></author>
  <custodian><assignedCustodian><representedCustodianOrganization>
    <id root="2.16.840.1.113883.19.5"/><name>{escape(custodian)}</name>
  </representedCustodianOrganization></assignedCustodian></custodian>
  <component><structuredBody>
    <component><section>
      <templateId root="2.16.840.1.113883.10.20.22.2.3.1" extension="2015-08-01"/>
      <code code="30954-2" codeSystem="2.16.840.1.113883.6.1" displayName="Relevant diagnostic tests and/or laboratory data"/>
      <title>Results</title><text>Lipid panel, HbA1c, glucose, TSH, platelets</text>
      <entry typeCode="DRIV"><organizer classCode="BATTERY" moodCode="EVN">
        <templateId root="2.16.840.1.113883.10.20.22.4.1" extension="2015-08-01"/>
        <code code="24331-1" codeSystem="2.16.840.1.113883.6.1" displayName="Lipid panel"/>
        <statusCode code="completed"/><effectiveTime value="{when}"/>
        {results}
      </organizer></entry>
    </section></component>
    <component><section>
      <templateId root="2.16.840.1.113883.10.20.22.2.4.1" extension="2015-08-01"/>
      <code code="8716-3" codeSystem="2.16.840.1.113883.6.1" displayName="Vital signs"/>
      <title>Vital signs</title><text>Weight, height, heart rate, blood pressure</text>
      <entry typeCode="DRIV"><organizer classCode="CLUSTER" moodCode="EVN">
        <templateId root="2.16.840.1.113883.10.20.22.4.26" extension="2015-08-01"/>
        <code code="46680005" codeSystem="2.16.840.1.113883.6.96" displayName="Vital signs"/>
        <statusCode code="completed"/><effectiveTime value="{when}"/>
        {vitals}
      </organizer></entry>
    </section></component>
  </structuredBody></component>
</ClinicalDocument>
"""
    return xml.encode(), _expected(on)


def make_fhir_bundle(patient: Patient = ALEX, on: date = date(2026, 4, 8),
                     performer: str = "Lakeside Family Medicine (made-up)") -> tuple[bytes, dict]:
    """A FHIR R4 collection Bundle: Patient, lab Observations, vitals and a BP panel."""
    when = f"{on.isoformat()}T08:30:00+05:30"
    entries: list[dict] = [{
        "fullUrl": "urn:uuid:patient-1",
        "resource": {"resourceType": "Patient", "id": "patient-1",
                     "name": [{"family": patient.last, "given": [patient.first]}],
                     "gender": patient.sex, "birthDate": patient.birth_date.isoformat()},
    }]

    def obs(i: int, code: str, display: str, value: float, unit: str, category: str,
            low: float | None = None, high: float | None = None) -> dict:
        r: dict = {
            "resourceType": "Observation", "id": f"obs-{i}", "status": "final",
            "category": [{"coding": [{"system": "http://terminology.hl7.org/CodeSystem/observation-category", "code": category}]}],
            "code": {"coding": [{"system": "http://loinc.org", "code": code, "display": display}], "text": display},
            "subject": {"reference": "urn:uuid:patient-1"}, "effectiveDateTime": when,
            "valueQuantity": {"value": value, "unit": unit, "system": "http://unitsofmeasure.org", "code": unit},
            "performer": [{"display": performer}],
        }
        if low is not None or high is not None:
            rr: dict = {}
            if low is not None:
                rr["low"] = {"value": low, "unit": unit}
            if high is not None:
                rr["high"] = {"value": high, "unit": unit}
            r["referenceRange"] = [rr]
        return {"fullUrl": f"urn:uuid:obs-{i}", "resource": r}

    i = 0
    for _, code, disp, v, u, lo, hi in RESULTS:
        i += 1
        entries.append(obs(i, code, disp, v, u, "laboratory", lo, hi))
    for _, code, disp, v, u in VITALS:
        i += 1
        entries.append(obs(i, code, disp, v, u, "vital-signs"))
    i += 1
    entries.append({"fullUrl": f"urn:uuid:obs-{i}", "resource": {
        "resourceType": "Observation", "id": f"obs-{i}", "status": "final",
        "code": {"coding": [{"system": "http://loinc.org", "code": "85354-9", "display": "Blood pressure panel"}]},
        "subject": {"reference": "urn:uuid:patient-1"}, "effectiveDateTime": when,
        "component": [
            {"code": {"coding": [{"system": "http://loinc.org", "code": "8480-6"}]},
             "valueQuantity": {"value": BP[0], "unit": "mmHg"}},
            {"code": {"coding": [{"system": "http://loinc.org", "code": "8462-4"}]},
             "valueQuantity": {"value": BP[1], "unit": "mmHg"}},
        ],
    }})
    bundle = {"resourceType": "Bundle", "id": "tabberhealth-demo", "type": "collection", "entry": entries}
    return json.dumps(bundle, indent=1).encode(), _expected(on)
