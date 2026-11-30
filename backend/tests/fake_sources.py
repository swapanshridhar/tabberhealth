"""Stand-ins for a health system's SMART on FHIR server and for Whoop's API, made-up people only.

Tests put one in place of the outside world (connect.net.transport), sign in
the way a browser would (`login`), and then look at what TabberHealth asked
(`requests`) and what it was given."""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
from urllib.parse import parse_qs, urlsplit

import httpx

SMART_HOST = "fhir.example-hospital.test"
SMART_BASE = f"https://{SMART_HOST}/api/FHIR/R4"
WHOOP_HOST = "whoop.example.test"


def _challenge(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


def obs(rid: str, loinc: str, name: str, value: float, unit: str, on: str, category: str = "laboratory",
        status: str = "final", low: float | None = None, high: float | None = None) -> dict:
    r = {"resourceType": "Observation", "id": rid, "status": status, "meta": {"versionId": "1"},
         "category": [{"coding": [{"system": "http://terminology.hl7.org/CodeSystem/observation-category", "code": category}]}],
         "code": {"coding": [{"system": "http://loinc.org", "code": loinc, "display": name}], "text": name},
         "effectiveDateTime": on, "valueQuantity": {"value": value, "unit": unit}}
    if low is not None or high is not None:
        r["referenceRange"] = [{"low": {"value": low}, "high": {"value": high}}]
    return r


SURGICAL = {"coding": [{"system": "http://snomed.info/sct", "code": "387713003", "display": "Surgical procedure"}]}
NOTE_HTML = (b"<html><head><style>p{margin:0}</style></head><body><h1>Progress note</h1><p>Seen for a made-up cough.</p>"
             b"<p>Plan: rest &amp; fluids. Back in two weeks.</p></body></html>")
ALL_MORE = ("launch/patient patient/Observation.read patient/Procedure.read patient/DocumentReference.read patient/ServiceRequest.read "
            "patient/MedicationRequest.read patient/MedicationStatement.read patient/Appointment.read patient/Coverage.read "
            "patient/FamilyMemberHistory.read patient/CarePlan.read patient/Goal.read patient/Device.read")


def note_pdf(lines: list[str]) -> bytes:
    import io

    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    y = 780
    for line in lines:
        c.drawString(40, y, line)
        y -= 16
    c.save()
    return buf.getvalue()


def newer_records(day: str) -> dict[str, list[dict]]:
    """Appointments (one on `day`, one cancelled), insurance, family history, smoking, a care plan, goals and implants."""
    loinc = lambda code, text: {"coding": [{"system": "http://loinc.org", "code": code}], "text": text}  # noqa: E731
    return {
        "Appointment": [
            {"resourceType": "Appointment", "id": "ap-1", "status": "booked", "start": f"{day}T16:30:00Z", "meta": {"versionId": "1"},
             "serviceType": [{"text": "Follow-up visit"}], "reasonCode": [{"text": "Cholesterol check"}],
             "patientInstruction": "Come 15 minutes early.",
             "participant": [{"actor": {"reference": "Practitioner/p-9", "display": "Dr Made-up Primary"}},
                             {"actor": {"reference": "Location/l-1"}}, {"actor": {"reference": "Patient/pat-1", "display": "Alex"}}]},
            {"resourceType": "Appointment", "id": "ap-2", "status": "cancelled", "start": f"{day}T18:00:00Z",
             "participant": [{"actor": {"reference": "Practitioner/p-8", "display": "Dr Not Seeing Them"}}]},
        ],
        "Coverage": [
            {"resourceType": "Coverage", "id": "cov-1", "status": "active", "subscriberId": "MADEUP123456",
             "payor": [{"reference": "Organization/org-ins"}], "relationship": {"text": "Self"}, "period": {"start": "2026-01-01"},
             "class": [{"type": {"coding": [{"code": "group"}]}, "value": "GRP-0042"},
                       {"type": {"coding": [{"code": "plan"}]}, "value": "PPO-1", "name": "Made-up PPO"}]},
            {"resourceType": "Coverage", "id": "cov-2", "status": "cancelled", "payor": [{"display": "Old Made-up Insurer"}]},
        ],
        "FamilyMemberHistory": [
            {"resourceType": "FamilyMemberHistory", "id": "fh-1", "status": "completed", "relationship": {"text": "Father"},
             "name": "Never Kept", "deceasedAge": {"value": 71, "unit": "yr"},
             "condition": [{"code": {"text": "Heart attack"}, "onsetAge": {"value": 58, "unit": "yr"}}, {"code": {"text": "Type 2 diabetes"}}]},
            {"resourceType": "FamilyMemberHistory", "id": "fh-2", "status": "health-unknown", "relationship": {"text": "Mother"}},
        ],
        "Observation?social-history": [
            {"resourceType": "Observation", "id": "sh-1", "status": "final", "code": loinc("72166-2", "Tobacco smoking status"),
             "category": [{"coding": [{"code": "social-history"}]}], "effectiveDateTime": "2026-04-04",
             "valueCodeableConcept": {"text": "Former smoker"}},
            {"resourceType": "Observation", "id": "sh-2", "status": "final", "code": loinc("11331-6", "History of alcohol use"),
             "category": [{"coding": [{"code": "social-history"}]}], "valueCodeableConcept": {"text": "Not asked about here"}},
        ],
        "CarePlan?38717003": [
            {"resourceType": "CarePlan", "id": "cp-1", "status": "active", "intent": "plan", "period": {"start": "2026-03-01"},
             "addresses": [{"display": "High cholesterol"}], "description": "Diet, walking, and a lipid panel every 6 months."},
            {"resourceType": "CarePlan", "id": "cp-2", "status": "revoked", "intent": "plan", "title": "An old plan"},
        ],
        "Goal": [
            {"resourceType": "Goal", "id": "g-1", "lifecycleStatus": "active", "description": {"text": "Lower LDL"}, "startDate": "2026-03-01",
             "target": [{"measure": {"text": "LDL"}, "detailQuantity": {"comparator": "<", "value": 100, "unit": "mg/dL"}, "dueDate": "2026-12-31"}]},
            {"resourceType": "Goal", "id": "g-2", "lifecycleStatus": "cancelled", "description": {"text": "A dropped goal"}},
        ],
        "Device": [
            {"resourceType": "Device", "id": "d-1", "status": "active", "type": {"text": "Coronary stent"}, "manufacturer": "Made-up Devices",
             "modelNumber": "MX-2"},
            {"resourceType": "Device", "id": "d-2", "status": "inactive", "type": {"text": "Removed pacemaker"}},
        ],
    }


def more_records(name: str = "Alex Example", birth: str = "02/14/1981") -> tuple[dict[str, list[dict]], dict]:
    """Made-up procedures, visit notes, referrals and medicines, as Epic sends them, and the notes' files (Binary)."""
    records = {
        "Procedure?387713003": [
            {"resourceType": "Procedure", "id": "pr-1", "status": "completed", "category": SURGICAL, "code": {"text": "Appendectomy"},
             "performedDateTime": "2015-06-02", "location": {"display": "Made-up Surgery Center"},
             "performer": [{"actor": {"reference": "Practitioner/s-1", "display": "Dr Made-up Surgeon"}},
                           {"actor": {"reference": "Organization/o-1", "display": "Made-up Surgical Group"}}]},
            {"resourceType": "Procedure", "id": "pr-2", "status": "in-progress", "category": SURGICAL, "code": {"text": "Knee arthroscopy"},
             "performedPeriod": {"start": "2026-11-01"}},
            {"resourceType": "Procedure", "id": "pr-3", "status": "entered-in-error", "category": SURGICAL, "code": {"text": "Wrong patient's operation"}},
        ],
        "DocumentReference?clinical-note": [
            {"resourceType": "DocumentReference", "id": "dn-1", "status": "current", "docStatus": "final", "type": {"text": "Progress note"},
             "category": [{"coding": [{"code": "clinical-note"}]}], "date": "2026-04-04T11:00:00Z",
             "author": [{"reference": "Practitioner/v", "display": "Dr Visit"}], "custodian": {"display": "Made-up Clinic"},
             "content": [{"attachment": {"contentType": "text/rtf", "url": "Binary/note-1-rtf"}},
                         {"attachment": {"contentType": "text/html", "url": "Binary/note-1"}}],
             "context": {"encounter": [{"reference": "Encounter/e-1"}], "period": {"start": "2026-04-04T10:00:00Z"}}},
            {"resourceType": "DocumentReference", "id": "dn-2", "status": "current", "docStatus": "final", "type": {"text": "Discharge summary"},
             "category": [{"coding": [{"code": "clinical-note"}]}], "date": "2025-08-10T09:00:00Z", "author": [{"display": "Dr Made-up Hospitalist"}],
             "content": [{"attachment": {"contentType": "application/pdf", "url": "Binary/note-2"}}]},
            {"resourceType": "DocumentReference", "id": "dn-3", "status": "current", "docStatus": "preliminary", "type": {"text": "Note not signed yet"},
             "category": [{"coding": [{"code": "clinical-note"}]}], "content": [{"attachment": {"contentType": "text/plain", "data": "bm90IHlldA=="}}]},
            {"resourceType": "DocumentReference", "id": "dn-4", "status": "entered-in-error", "type": {"text": "Wrong chart"},
             "category": [{"coding": [{"code": "clinical-note"}]}], "content": [{"attachment": {"contentType": "text/plain", "data": "d3Jvbmc="}}]},
        ],
        "ServiceRequest": [
            {"resourceType": "ServiceRequest", "id": "rf-1", "status": "active", "intent": "order",
             "category": [{"coding": [{"system": "http://snomed.info/sct", "code": "3457005", "display": "Patient referral"}]}],
             "code": {"text": "Referral to cardiology"}, "authoredOn": "2026-05-02", "requester": {"display": "Dr Made-up Primary"},
             "performer": [{"reference": "Practitioner/c-1", "display": "Dr Made-up Cardiologist"}], "performerType": {"text": "Cardiology"}},
            {"resourceType": "ServiceRequest", "id": "lab-order-1", "status": "completed", "intent": "order",
             "category": [{"coding": [{"system": "http://snomed.info/sct", "code": "108252007", "display": "Laboratory procedure"}]}],
             "code": {"text": "Lipid panel"}, "requester": {"display": "Dr Not A Referrer"}},
        ],
        "MedicationRequest": [
            {"resourceType": "MedicationRequest", "id": "mr-1", "status": "active", "intent": "order",
             "medicationCodeableConcept": {"text": "Atorvastatin 20 mg tablet"}, "authoredOn": "2024-03-20",
             "requester": {"display": "Dr Made-up Primary"}, "reasonCode": [{"text": "High cholesterol"}],
             "dosageInstruction": [{"text": "Take 1 tablet by mouth at bedtime", "doseAndRate": [{"doseQuantity": {"value": 20, "unit": "mg"}}]}]},
            {"resourceType": "MedicationRequest", "id": "mr-2", "status": "stopped", "intent": "order",
             "medicationCodeableConcept": {"text": "Amoxicillin 500 mg capsule"}},
            {"resourceType": "MedicationRequest", "id": "mr-3", "status": "active", "intent": "order",
             "medicationReference": {"reference": "Medication/m-3", "display": "Lisinopril 10 mg tablet"}, "authoredOn": "2025-01-15",
             "dosageInstruction": [{"patientInstruction": "One a day in the morning"}]},
        ],
        "MedicationStatement": [
            {"resourceType": "MedicationStatement", "id": "ms-1", "status": "active", "medicationCodeableConcept": {"text": "Atorvastatin 20 mg tablet"}},
        ],
    }
    B = chr(92)
    rtf = (f"{{{B}rtf1{B}ansi{{{B}fonttbl{{{B}f0 Arial;}}}}{B}f0 Progress note{B}par Seen for a made-up cough.{B}par "
           f"Plan: rest and fluids.{B}par}}").encode()
    pdf = note_pdf(["Made-up Hospital", "DISCHARGE SUMMARY", f"Patient: {name}", f"DOB: {birth}",
                    "Admitted for a made-up fall. Home after two days.", "Follow up with Dr Made-up Primary in one week."])
    return records, {"note-1": (NOTE_HTML, "text/html"), "note-1-rtf": (rtf, "text/rtf"), "note-2": pdf}


class FakeSmart:
    """A SMART server with one made-up patient. `records` holds what each search returns."""

    def __init__(self, name: str = "Alex Example", birth: str = "1981-02-14", refresh: bool = True) -> None:
        self.patient = {"resourceType": "Patient", "id": "pat-1", "name": [{"given": name.split()[:-1], "family": name.split()[-1]}],
                        "birthDate": birth}
        self.refresh = refresh
        self.records: dict[str, list[dict]] = {
            "Observation?laboratory": [
                obs("lab-1", "13457-7", "LDL Cholesterol", 131, "mg/dL", "2024-03-12", low=0, high=100),
                obs("lab-2", "2085-9", "HDL Cholesterol", 48, "mg/dL", "2024-03-12", low=40, high=None),
                obs("lab-3", "4548-4", "Hemoglobin A1c", 5.9, "%", "2026-10-01"),
                obs("lab-4", "2345-7", "Glucose", 99, "mg/dL", "2026-10-01", status="preliminary"),
            ],
            "Observation?vital-signs": [obs("vit-1", "29463-7", "Body weight", 81.5, "kg", "2026-10-01T09:30:00Z", category="vital-signs"),
                                        obs("vit-2", "39156-5", "Body mass index", 24.8, "kg/m2", "2026-10-01T09:30:00Z", category="vital-signs")],
            "DiagnosticReport": [],
            "AllergyIntolerance": [{"resourceType": "AllergyIntolerance", "id": "al-1", "code": {"text": "Penicillin"},
                                    "clinicalStatus": {"coding": [{"code": "active"}]},
                                    "reaction": [{"manifestation": [{"text": "Hives"}]}], "recordedDate": "2019-05-01"}],
            "Condition": [
                {"resourceType": "Condition", "id": "c-1", "code": {"text": "High cholesterol"},
                 "category": [{"coding": [{"code": "problem-list-item"}]}], "clinicalStatus": {"coding": [{"code": "active"}]},
                 "onsetDateTime": "2024-03-20"},
                {"resourceType": "Condition", "id": "c-2", "code": {"text": "Sore throat"},
                 "category": [{"coding": [{"code": "encounter-diagnosis"}]}]},
            ],
            "Immunization": [{"resourceType": "Immunization", "id": "im-1", "status": "completed",
                              "vaccineCode": {"text": "Influenza, seasonal"}, "occurrenceDateTime": "2025-10-04"}],
        }
        self.binaries: dict[str, bytes | tuple[bytes, str]] = {}  # a file, or a file and what it is
        self.codes: dict[str, dict] = {}
        self.tokens: dict[str, str] = {}  # access token -> patient
        self.refresh_tokens: set[str] = set()
        self.revoked: list[str] = []
        self.requests: list[httpx.Request] = []
        self.fail: int | None = None  # answer every FHIR read with this status
        self.page_size = 3
        self.last_updated = True
        self.config_overrides: dict = {}
        self.scope: str | None = "launch/patient patient/Observation.read"  # what a sign-in says it was given; None says nothing
        self.by_id: dict[str, dict] = {}  # read one at a time, as "ServiceRequest/o-1"
        self.refused: set[str] = set()  # kinds of record this hospital won't give

    # what a browser does: the person signs in at the health system and is sent back with a code
    def login(self, authorize_url: str) -> dict:
        q = {k: v[0] for k, v in parse_qs(urlsplit(authorize_url).query).items()}
        assert q["code_challenge_method"] == "S256" and q["response_type"] == "code"
        code = secrets.token_urlsafe(16)
        self.codes[code] = q
        return {"state": q["state"], "code": code}

    def smart_configuration(self) -> dict:
        return {"authorization_endpoint": f"https://{SMART_HOST}/oauth2/authorize", "token_endpoint": f"https://{SMART_HOST}/oauth2/token",
                "revocation_endpoint": f"https://{SMART_HOST}/oauth2/revoke", "code_challenge_methods_supported": ["S256"],
                "token_endpoint_auth_methods_supported": ["client_secret_basic"],
                "capabilities": ["launch-standalone", "client-public", "context-standalone-patient", "permission-patient",
                                 "permission-v1", *(["permission-offline"] if self.refresh else [])], **self.config_overrides}

    def _token(self, form: dict) -> httpx.Response:
        if form.get("grant_type") == "authorization_code":
            asked = self.codes.pop(form.get("code", ""), None)
            if not asked or _challenge(form.get("code_verifier", "")) != asked["code_challenge"] or form.get("redirect_uri") != asked["redirect_uri"]:
                return httpx.Response(400, json={"error": "invalid_grant"})
        elif form.get("grant_type") == "refresh_token":
            if form.get("refresh_token") not in self.refresh_tokens:
                return httpx.Response(400, json={"error": "invalid_grant"})
            self.refresh_tokens.discard(form["refresh_token"])
        else:
            return httpx.Response(400, json={"error": "unsupported_grant_type"})
        access = secrets.token_urlsafe(24)
        self.tokens[access] = self.patient["id"]
        out = {"access_token": access, "token_type": "Bearer", "expires_in": 3600, "patient": self.patient["id"],
               **({"scope": self.scope} if self.scope is not None else {})}
        if self.refresh:
            out["refresh_token"] = secrets.token_urlsafe(24)
            self.refresh_tokens.add(out["refresh_token"])
        return httpx.Response(200, json=out)

    def handle(self, req: httpx.Request) -> httpx.Response:
        self.requests.append(req)
        if req.url.host != SMART_HOST:
            return httpx.Response(502)
        path = req.url.path.removeprefix("/api/FHIR/R4")
        form = {k: v[0] for k, v in parse_qs(req.content.decode()).items()} if req.method == "POST" else {}
        if path == "/.well-known/smart-configuration":
            return httpx.Response(200, json=self.smart_configuration())
        if path == "/metadata":
            params = [{"name": "patient"}, *([{"name": "_lastUpdated"}] if self.last_updated else [])]
            return httpx.Response(200, json={"resourceType": "CapabilityStatement", "rest": [{"resource": [
                {"type": t, "searchParam": params} for t in ("Observation", "DiagnosticReport", "Condition")]}]})
        if path == "/oauth2/token":
            return self._token(form)
        if path == "/oauth2/revoke":
            self.revoked.append(form.get("token_type_hint", ""))
            self.refresh_tokens.discard(form.get("token", ""))
            self.tokens.pop(form.get("token", ""), None)
            return httpx.Response(200)
        token = req.headers.get("authorization", "").removeprefix("Bearer ")
        if token not in self.tokens:
            return httpx.Response(401)
        if self.fail:
            return httpx.Response(self.fail, text="internal details that must not reach the screen")
        if path == f"/Patient/{self.patient['id']}":
            return httpx.Response(200, json=self.patient)
        if path.strip("/").split("/")[0] in self.refused:
            return httpx.Response(403)
        if path.startswith("/Binary/"):
            got = self.binaries.get(path.removeprefix("/Binary/"))
            data, mime = got if isinstance(got, tuple) else (got, "application/pdf")
            if data and "fhir+json" in req.headers.get("accept", ""):  # asked for as a resource, as Epic sends it then
                return httpx.Response(200, json={"resourceType": "Binary", "contentType": mime, "data": base64.b64encode(data).decode()},
                                      headers={"content-type": "application/fhir+json"})
            return httpx.Response(200, content=data, headers={"content-type": mime}) if data else httpx.Response(404)
        if path.strip("/") in self.by_id:
            return httpx.Response(200, json=self.by_id[path.strip("/")])
        rtype = path.strip("/")
        q = {k: v[0] for k, v in parse_qs(req.url.query.decode()).items()}
        if q.get("patient") != self.patient["id"]:
            return httpx.Response(403)
        key = f"{rtype}?{q['category']}" if "category" in q else rtype
        rows = self.records.get(key, [])
        start = int(q.get("page", "0"))
        page = rows[start:start + self.page_size]
        bundle = {"resourceType": "Bundle", "type": "searchset", "entry": [{"resource": r} for r in page]}
        if start + self.page_size < len(rows):
            nq = "&".join(f"{k}={v}" for k, v in {**q, "page": str(start + self.page_size)}.items())
            bundle["link"] = [{"relation": "next", "url": f"{SMART_BASE}/{rtype}?{nq}"}]
        return httpx.Response(200, json=bundle)


def whoop_records(days: list[str], tz: str = "-05:00") -> dict:
    """Made-up nights and days: each `day` is the morning someone woke up."""
    cycles, sleeps, recoveries = [], [], []
    for i, d in enumerate(days):
        sid = f"00000000-0000-4000-8000-{i:012d}"
        sleeps.append({"id": sid, "cycle_id": 1000 + i, "start": f"{d}T03:00:00.000Z", "end": f"{d}T11:30:00.000Z",
                       "timezone_offset": tz, "nap": False, "score_state": "SCORED", "updated_at": f"{d}T12:00:00.000Z",
                       "score": {"stage_summary": {"total_in_bed_time_milli": 30_600_000, "total_awake_time_milli": 1_800_000,
                                                   "total_light_sleep_time_milli": 14_400_000, "total_slow_wave_sleep_time_milli": 5_400_000,
                                                   "total_rem_sleep_time_milli": 7_200_000, "disturbance_count": 7},
                                 "sleep_needed": {"baseline_milli": 27_000_000, "need_from_sleep_debt_milli": 1_800_000,
                                                  "need_from_recent_strain_milli": 600_000, "need_from_recent_nap_milli": -900_000},
                                 "respiratory_rate": 15.2, "sleep_performance_percentage": 88, "sleep_efficiency_percentage": 93.4,
                                 "sleep_consistency_percentage": 81}})
        sleeps.append({"id": f"{sid[:-1]}9", "cycle_id": 1000 + i, "start": f"{d}T19:00:00.000Z", "end": f"{d}T19:30:00.000Z",
                       "timezone_offset": tz, "nap": True, "score_state": "SCORED", "score": {"stage_summary": {}}})
        cycles.append({"id": 1000 + i, "start": f"{d}T11:30:00.000Z", "end": f"{d}T23:59:00.000Z" if i < len(days) - 1 else None,
                       "timezone_offset": tz, "score_state": "SCORED", "score": {"strain": 11.37, "kilojoule": 8000}, "step_count": 8234})
        recoveries.append({"cycle_id": 1000 + i, "sleep_id": sid, "score_state": "SCORED",
                           "score": {"recovery_score": 64, "resting_heart_rate": 54, "hrv_rmssd_milli": 61.234,
                                     "spo2_percentage": 96.5, "skin_temp_celsius": 33.71}})
    recoveries.append({"cycle_id": 9999, "sleep_id": "x", "score_state": "PENDING_SCORE"})
    # a run, scored, on the first day; something Whoop hasn't scored yet on the last
    workouts = [{"id": "00000000-0000-4000-9000-000000000001", "start": f"{days[0]}T12:00:00.250Z", "end": f"{days[0]}T12:42:30.000Z",
                 "timezone_offset": tz, "sport_name": "running", "score_state": "SCORED",
                 "score": {"strain": 9.14, "average_heart_rate": 142, "max_heart_rate": 171, "kilojoule": 1715.0, "percent_recorded": 100,
                           "distance_meter": 6012.4, "zone_durations": {"zone_zero_milli": 60_000, "zone_one_milli": 300_000,
                                                                        "zone_two_milli": 600_000, "zone_three_milli": 1_080_000,
                                                                        "zone_four_milli": 420_000, "zone_five_milli": 90_000}}},
                {"id": "00000000-0000-4000-9000-000000000002", "start": f"{days[-1]}T22:00:00.000Z", "end": f"{days[-1]}T22:30:00.000Z",
                 "timezone_offset": tz, "sport_name": "functional-fitness", "score_state": "PENDING_SCORE"}]
    return {"cycle": cycles, "activity/sleep": sleeps, "recovery": recoveries, "activity/workout": workouts}


class FakeWhoop:
    def __init__(self, first: str = "Alex", last: str = "Example", days: list[str] | None = None) -> None:
        self.first, self.last = first, last
        self.data = whoop_records(days or ["2026-10-01", "2026-10-02", "2026-10-03"])
        self.codes: dict[str, dict] = {}
        self.tokens: set[str] = set()
        self.refresh_tokens: set[str] = set()
        self.requests: list[httpx.Request] = []
        self.revoked = 0
        self.page_size = 2
        self.body = {"height_meter": 1.7832, "weight_kilogram": 81.6, "max_heart_rate": 188}
        self.refused: set[str] = set()  # paths this sign-in isn't allowed, as one from before TabberHealth asked for them

    def login(self, authorize_url: str) -> dict:
        q = {k: v[0] for k, v in parse_qs(urlsplit(authorize_url).query).items()}
        assert len(q["state"]) >= 8 and "offline" in q["scope"].split()
        self.asked = q["scope"].split()
        code = secrets.token_urlsafe(16)
        self.codes[code] = q
        return {"state": q["state"], "code": code}

    def handle(self, req: httpx.Request) -> httpx.Response:
        self.requests.append(req)
        if req.url.host != WHOOP_HOST:
            return httpx.Response(502)
        path = req.url.path
        if path == "/oauth/oauth2/token":
            form = {k: v[0] for k, v in parse_qs(req.content.decode()).items()}
            if form.get("client_secret") != "whoop-made-up-secret":
                return httpx.Response(401)
            if form["grant_type"] == "authorization_code":
                asked = self.codes.pop(form.get("code", ""), None)
                if not asked or _challenge(form.get("code_verifier", "")) != asked["code_challenge"]:
                    return httpx.Response(400)
            elif form["grant_type"] != "refresh_token" or form.get("refresh_token") not in self.refresh_tokens:
                return httpx.Response(400)
            access, refresh = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
            self.tokens.add(access)
            self.refresh_tokens = {refresh}  # each refresh hands out a new one; the old one stops working
            return httpx.Response(200, json={"access_token": access, "refresh_token": refresh, "expires_in": 3600, "scope": "offline"})
        if req.headers.get("authorization", "").removeprefix("Bearer ") not in self.tokens:
            return httpx.Response(401)
        if path == "/developer/v2/user/profile/basic":
            return httpx.Response(200, json={"user_id": 10129, "email": "made-up@example.com", "first_name": self.first, "last_name": self.last})
        if path.removeprefix("/developer/v2/") in self.refused:
            return httpx.Response(401, json={"error": "insufficient scope"})
        if path == "/developer/v2/user/measurement/body":
            return httpx.Response(200, json=self.body)
        if path == "/developer/v2/user/access" and req.method == "DELETE":
            self.revoked += 1
            self.tokens.clear()
            return httpx.Response(204)
        kind = path.removeprefix("/developer/v2/")
        rows = self.data.get(kind)
        if rows is None:
            return httpx.Response(404)
        q = {k: v[0] for k, v in parse_qs(req.url.query.decode()).items()}
        start = int(q.get("nextToken", "0"))
        page = rows[start:start + self.page_size]
        more = start + self.page_size < len(rows)
        return httpx.Response(200, json={"records": page, "next_token": str(start + self.page_size) if more else None})


class World:
    """Both stand-ins at once, in place of the internet."""

    def __init__(self, *fakes) -> None:
        self.fakes = {f.__class__.__name__: f for f in fakes}

    def handle(self, req: httpx.Request) -> httpx.Response:
        for f in self.fakes.values():
            if req.url.host == (SMART_HOST if isinstance(f, FakeSmart) else WHOOP_HOST):
                return f.handle(req)
        return httpx.Response(502)

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)


def bodies(requests: list[httpx.Request]) -> str:
    """Everything that was sent, as text, to look for what mustn't be there."""
    return "\n".join(f"{r.method} {r.url} {r.content.decode(errors='replace')}" for r in requests)


__all__ = ["ALL_MORE", "FakeSmart", "FakeWhoop", "World", "bodies", "json", "more_records", "newer_records", "note_pdf", "obs", "SMART_BASE", "SMART_HOST", "WHOOP_HOST"]


GMAIL_HOST = "gmail.example.test"
GOOGLE_HOST = "oauth.example.test"
MAILBOX = "household@example.com"
LABS = "household+labs@example.com"


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


class FakeGmail:
    """Google's sign-in and a Gmail mailbox, read-only. `mail` is the mailbox: each has the address it was delivered
    to, a sender, Gmail's check of the sender, and attachments (filename, mime, bytes)."""

    def __init__(self, account: str = MAILBOX) -> None:
        self.account = account
        self.mail: list[dict] = []
        self.codes: dict[str, dict] = {}
        self.tokens: set[str] = set()
        self.refresh_tokens: set[str] = set()
        self.requests: list[httpx.Request] = []
        self.revoked = 0
        self.scope = "https://www.googleapis.com/auth/gmail.readonly"

    def add(self, to: str, sender: str, files: list[tuple[str, str, bytes]], checked: bool = True) -> str:
        mid = f"m{len(self.mail) + 1:04d}"
        self.mail.append({"id": mid, "to": to, "from": sender, "checked": checked, "files": files})
        return mid

    def login(self, authorize_url: str) -> dict:
        q = {k: v[0] for k, v in parse_qs(urlsplit(authorize_url).query).items()}
        assert q["scope"] == "https://www.googleapis.com/auth/gmail.readonly" and q["access_type"] == "offline"
        code = secrets.token_urlsafe(16)
        self.codes[code] = q
        return {"state": q["state"], "code": code}

    def _message(self, m: dict) -> dict:
        domain = m["from"].rpartition("@")[2]
        auth = (f"mx.google.com; dkim=pass header.i=@{domain}; spf=pass; dmarc=pass header.from={domain}" if m["checked"]
                else "mx.google.com; dkim=none; spf=softfail; dmarc=fail")
        parts = [{"mimeType": "text/plain", "filename": "", "body": {"size": 5, "data": _b64(b"Hello")}}]
        for i, (name, mime, data) in enumerate(m["files"]):
            parts.append({"mimeType": mime, "filename": name, "body": {"size": len(data), "attachmentId": f"{m['id']}-a{i}"}})
        return {"id": m["id"], "payload": {"mimeType": "multipart/mixed", "headers": [
            {"name": "From", "value": f"Someone <{m['from']}>"}, {"name": "Delivered-To", "value": m["to"]},
            {"name": "Authentication-Results", "value": auth}], "parts": parts}}

    def handle(self, req: httpx.Request) -> httpx.Response:
        self.requests.append(req)
        if req.url.host == GOOGLE_HOST:
            form = {k: v[0] for k, v in parse_qs(req.content.decode()).items()}
            if req.url.path == "/revoke":
                self.revoked += 1
                self.refresh_tokens.discard(form.get("token", ""))
                return httpx.Response(200)
            if form.get("client_secret") != "google-made-up-secret":
                return httpx.Response(401)
            if form["grant_type"] == "authorization_code":
                asked = self.codes.pop(form.get("code", ""), None)
                if not asked or _challenge(form.get("code_verifier", "")) != asked["code_challenge"]:
                    return httpx.Response(400)
                refresh = secrets.token_urlsafe(24)
                self.refresh_tokens.add(refresh)
            elif form["grant_type"] != "refresh_token" or form.get("refresh_token") not in self.refresh_tokens:
                return httpx.Response(400, json={"error": "invalid_grant"})
            else:
                refresh = None
            access = secrets.token_urlsafe(24)
            self.tokens.add(access)
            return httpx.Response(200, json={"access_token": access, "expires_in": 3599, "scope": self.scope,
                                             **({"refresh_token": refresh} if refresh else {})})
        if req.url.host != GMAIL_HOST:
            return httpx.Response(502)
        if req.method != "GET":
            return httpx.Response(405)  # read-only: Google refuses anything else
        if req.headers.get("authorization", "").removeprefix("Bearer ") not in self.tokens:
            return httpx.Response(401)
        path = req.url.path.removeprefix("/gmail/v1/users/me")
        if path == "/profile":
            return httpx.Response(200, json={"emailAddress": self.account})
        if path == "/messages":
            q = {k: v[0] for k, v in parse_qs(req.url.query.decode()).items()}["q"]
            to = q.split("deliveredto:")[1].split()[0]
            found = [{"id": m["id"]} for m in reversed(self.mail) if m["to"] == to and m["files"] and "has:attachment" in q]
            return httpx.Response(200, json={"messages": found} if found else {})
        for m in self.mail:
            if path == f"/messages/{m['id']}":
                return httpx.Response(200, json=self._message(m))
            for i, (_, _, data) in enumerate(m["files"]):
                if path == f"/messages/{m['id']}/attachments/{m['id']}-a{i}":
                    return httpx.Response(200, json={"size": len(data), "data": _b64(data)})
        return httpx.Response(404)
