"""Made-up files in the shape of Health Connect, Whoop and ABHA exports, made by the tests that use them.

Nothing here is anyone's data. The Health Connect tables follow the column names AOSP's HealthFitness module uses (see
tabberhealth/ingest/health_connect.py); only the columns TabberHealth reads, plus a few of the others, so that unknown
columns are seen to be ignored.
"""

from __future__ import annotations

import base64
import io
import json
import random
import sqlite3
import uuid
import zipfile
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path

COMMON = "row_id INTEGER PRIMARY KEY AUTOINCREMENT, uuid BLOB UNIQUE, last_modified_time INTEGER, client_record_id TEXT, " \
         "client_record_version TEXT, device_info_id INTEGER, app_info_id INTEGER, recording_method INTEGER, dedupe_hash BLOB"
INSTANT = f"{COMMON}, time INTEGER NOT NULL, zone_offset INTEGER, local_date INTEGER"
INTERVAL = f"{COMMON}, start_time INTEGER NOT NULL, start_zone_offset INTEGER, end_time INTEGER NOT NULL, end_zone_offset INTEGER, local_date INTEGER"

SCHEMA = {
    "application_info_table": "row_id INTEGER PRIMARY KEY AUTOINCREMENT, package_name TEXT, app_name TEXT, app_icon BLOB, record_types_used TEXT",
    "weight_record_table": f"{INSTANT}, weight REAL NOT NULL",
    "height_record_table": f"{INSTANT}, height REAL NOT NULL",
    "body_fat_record_table": f"{INSTANT}, percentage REAL NOT NULL",
    "blood_pressure_record_table": f"{INSTANT}, measurement_location INTEGER, systolic REAL NOT NULL, diastolic REAL NOT NULL, body_position INTEGER",
    "resting_heart_rate_record_table": f"{INSTANT}, beats_per_minute INTEGER NOT NULL",
    "heart_rate_variability_rmssd_record_table": f"{INSTANT}, heart_rate_variability_millis REAL NOT NULL",
    "blood_glucose_record_table": f"{INSTANT}, specimen_source INTEGER, level REAL NOT NULL, relation_to_meal INTEGER, meal_type INTEGER",
    "oxygen_saturation_record_table": f"{INSTANT}, percentage REAL NOT NULL",
    "steps_record_table": f"{INTERVAL}, count INTEGER NOT NULL",
    "sleep_session_record_table": f"{INTERVAL}, notes TEXT, title TEXT",
    "sleep_stages_table": "row_id INTEGER PRIMARY KEY AUTOINCREMENT, parent_key INTEGER, stage_start_time INTEGER, stage_end_time INTEGER, stage_type INTEGER",
    "heart_rate_record_table": INTERVAL,
    "heart_rate_record_series_table": "row_id INTEGER PRIMARY KEY AUTOINCREMENT, parent_key INTEGER, beats_per_minute INTEGER, epoch_millis INTEGER",
    "exercise_session_record_table": f"{INTERVAL}, exercise_type INTEGER, title TEXT",
    "distance_record_table": f"{INTERVAL}, distance REAL",  # left empty, as most of the 73 are
}


def ms(at: datetime) -> int:
    return int(at.timestamp() * 1000)


class HealthConnectDB:
    """A database being filled. `at` is always the person's local time, with the zone offset it had then."""

    def __init__(self, path: Path, schema: dict[str, str] | None = None) -> None:
        self.path = path
        self.conn = sqlite3.connect(path)
        for name, cols in (schema or SCHEMA).items():
            self.conn.execute(f"CREATE TABLE {name} ({cols})")
        self.conn.execute("INSERT INTO application_info_table (package_name, app_name) VALUES ('com.example.phone', 'Phone'), ('com.example.watch', 'Watch')")

    def instant(self, table: str, at: datetime, app: int = 1, **values) -> None:
        off = int(at.utcoffset().total_seconds())
        cols = ["uuid", "app_info_id", "time", "zone_offset", "local_date", *values]
        row = [uuid.uuid4().bytes, app, ms(at), off, at.date().toordinal() - date(1970, 1, 1).toordinal(), *values.values()]
        self.conn.execute(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(row))})", row)

    def interval(self, table: str, start: datetime, end: datetime, app: int = 1, **values) -> int:
        cols = ["uuid", "app_info_id", "start_time", "start_zone_offset", "end_time", "end_zone_offset", *values]
        row = [uuid.uuid4().bytes, app, ms(start), int(start.utcoffset().total_seconds()), ms(end), int(end.utcoffset().total_seconds()), *values.values()]
        return self.conn.execute(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(row))})", row).lastrowid

    def sleep(self, start: datetime, end: datetime, stages: list[tuple[datetime, datetime, int]] = (), app: int = 1) -> None:
        rid = self.interval("sleep_session_record_table", start, end, app=app)
        for a, b, kind in stages:
            self.conn.execute("INSERT INTO sleep_stages_table (parent_key, stage_start_time, stage_end_time, stage_type) VALUES (?, ?, ?, ?)",
                              (rid, ms(a), ms(b), kind))

    def heart_samples(self, start: datetime, n: int, every_s: int = 60) -> None:
        rid = self.interval("heart_rate_record_table", start, start + timedelta(seconds=n * every_s))
        t = ms(start)
        self.conn.executemany("INSERT INTO heart_rate_record_series_table (parent_key, beats_per_minute, epoch_millis) VALUES (?, ?, ?)",
                              ((rid, 60 + i % 40, t + i * every_s * 1000) for i in range(n)))

    def done(self) -> bytes:
        self.conn.commit()
        self.conn.close()
        return self.path.read_bytes()


def zipped(members: dict[str, bytes]) -> bytes:
    """The same members always make the same bytes: a ZIP stamps each member with the time, to 2 seconds, so the
    "same file again" made a moment later could otherwise be a different file."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in members.items():
            z.writestr(zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0)), data, zipfile.ZIP_DEFLATED)
    return buf.getvalue()


IST = timezone(timedelta(hours=5, minutes=30))
EDT, EST = timezone(timedelta(hours=-4)), timezone(timedelta(hours=-5))


def small_export(tmp: Path) -> bytes:
    """A few days of everything, in India; one day across midnight; one impossible reading of each kind."""
    h = HealthConnectDB(tmp / "health_connect_export.db")
    h.instant("weight_record_table", datetime(2026, 10, 1, 7, 30, tzinfo=IST), weight=78_400.0)  # grams
    h.instant("weight_record_table", datetime(2026, 10, 8, 7, 30, tzinfo=IST), weight=78_100.0)
    h.instant("weight_record_table", datetime(2026, 10, 9, 7, 30, tzinfo=IST), weight=0.0)  # can't be right
    h.instant("height_record_table", datetime(2026, 10, 1, 7, 31, tzinfo=IST), height=1.75)  # metres
    h.instant("body_fat_record_table", datetime(2026, 10, 1, 7, 32, tzinfo=IST), percentage=22.5)
    h.instant("blood_pressure_record_table", datetime(2026, 10, 2, 7, 45, tzinfo=IST), systolic=128.0, diastolic=82.0)
    h.instant("resting_heart_rate_record_table", datetime(2026, 10, 2, 6, 0, tzinfo=IST), beats_per_minute=61)
    h.instant("resting_heart_rate_record_table", datetime(2026, 10, 3, 6, 0, tzinfo=IST), beats_per_minute=900)  # can't be right
    h.instant("heart_rate_variability_rmssd_record_table", datetime(2026, 10, 2, 6, 0, tzinfo=IST), heart_rate_variability_millis=42.0)
    h.instant("blood_glucose_record_table", datetime(2026, 10, 2, 8, 0, tzinfo=IST), level=5.5)  # mmol/L
    h.instant("oxygen_saturation_record_table", datetime(2026, 10, 2, 3, 0, tzinfo=IST), percentage=97.0)
    # Steps: the phone and the watch both count the same walk; 00:10 local on the 3rd is the 3rd though it's the 2nd in UTC
    for app in (1, 2):
        h.interval("steps_record_table", datetime(2026, 10, 2, 8, 0, tzinfo=IST), datetime(2026, 10, 2, 8, 30, tzinfo=IST), app=app, count=3000)
    h.interval("steps_record_table", datetime(2026, 10, 2, 18, 0, tzinfo=IST), datetime(2026, 10, 2, 18, 40, tzinfo=IST), app=1, count=4500)
    h.interval("steps_record_table", datetime(2026, 10, 3, 0, 10, tzinfo=IST), datetime(2026, 10, 3, 0, 20, tzinfo=IST), app=1, count=800)
    # A night: 23:00 to 06:30, half an hour of it awake
    night = datetime(2026, 10, 2, 23, 0, tzinfo=IST)
    h.sleep(night, night + timedelta(hours=7, minutes=30), [
        (night, night + timedelta(hours=3), 4), (night + timedelta(hours=3), night + timedelta(hours=3, minutes=30), 1),
        (night + timedelta(hours=3, minutes=30), night + timedelta(hours=7, minutes=30), 6)])
    h.heart_samples(datetime(2026, 10, 2, 9, 0, tzinfo=IST), 500)
    h.interval("exercise_session_record_table", datetime(2026, 10, 2, 8, 0, tzinfo=IST), datetime(2026, 10, 2, 8, 30, tzinfo=IST), exercise_type=79)
    return h.done()


def big_export(path: Path, days: int = 730, hr_every_s: int = 10, seed: int = 7) -> None:
    """Two years of a busy watch: a heart rate sample every few seconds, minute-by-minute steps, nightly sleep with
    stages, CGM-like glucose every 5 minutes, overnight oxygen, a daily weight. A few hundred MB."""
    rng = random.Random(seed)
    h = HealthConnectDB(path)
    start = datetime(2024, 11, 1, tzinfo=EDT)
    for d in range(days):
        day = start + timedelta(days=d)
        tz = EDT if 3 <= day.month <= 10 else EST
        day = datetime(day.year, day.month, day.day, tzinfo=tz)
        h.instant("weight_record_table", day + timedelta(hours=7), weight=rng.gauss(78_000, 400))
        h.instant("resting_heart_rate_record_table", day + timedelta(hours=6), beats_per_minute=rng.randint(55, 70))
        h.instant("heart_rate_variability_rmssd_record_table", day + timedelta(hours=6), heart_rate_variability_millis=rng.gauss(45, 8))
        for k in range(288):
            h.instant("blood_glucose_record_table", day + timedelta(minutes=5 * k), level=rng.gauss(5.6, 0.6))
        for k in range(0, 360, 2):
            h.instant("oxygen_saturation_record_table", day + timedelta(minutes=k), percentage=float(rng.randint(93, 99)))
        h.conn.executemany(
            "INSERT INTO steps_record_table (uuid, app_info_id, start_time, start_zone_offset, end_time, end_zone_offset, count) VALUES (?, 1, ?, ?, ?, ?, ?)",
            ((uuid.uuid4().bytes, ms(day + timedelta(minutes=m)), int(tz.utcoffset(None).total_seconds()),
              ms(day + timedelta(minutes=m + 1)), int(tz.utcoffset(None).total_seconds()), rng.randint(0, 120)) for m in range(420, 1320)))
        night = day + timedelta(hours=23)
        h.sleep(night, night + timedelta(hours=7), [(night + timedelta(minutes=30 * i), night + timedelta(minutes=30 * (i + 1)), rng.choice((1, 4, 5, 6)))
                                                    for i in range(14)])
        h.heart_samples(day, 86_400 // hr_every_s, every_s=hr_every_s)
        if d % 30 == 0:
            h.conn.commit()
    h.done()


# ---------------------------------------------------------------- Whoop

CYCLE_HEADER = ("Cycle start time,Cycle end time,Cycle timezone,Recovery score %,Resting heart rate (bpm),Heart rate variability (ms),"
                "Skin temp (celsius),Blood oxygen %,Day Strain,Energy burned (cal),Max HR (bpm),Average HR (bpm),Sleep onset,Wake onset,"
                "Sleep performance %,Respiratory rate (rpm),Asleep duration (min),In bed duration (min),Light sleep duration (min),"
                "Deep (SWS) duration (min),REM duration (min),Awake duration (min),Sleep need (min),Sleep debt (min),Sleep efficiency %,"
                "Sleep consistency %,Mood today")


def cycle_row(start: str, zone: str, wake: str, recovery="64", rhr="58", hrv="71.5", skin="33.4", spo2="95.8", strain="11.2",
              performance="88", resp="15.2", asleep="452", efficiency="91") -> str:
    return ",".join([start, "", zone, recovery, rhr, hrv, skin, spo2, strain, "2100", "151", "71", start, wake, performance, resp, asleep,
                     "495", "220", "95", "120", "43", "510", "12", efficiency, "80", "good"])


def whoop_cycles(rows: list[str], header: str = CYCLE_HEADER) -> bytes:
    return ("﻿" + header + "\n" + "\n".join(rows) + "\n").encode()


SLEEPS = (b"Cycle start time,Cycle end time,Cycle timezone,Sleep onset,Wake onset,Sleep performance %,Respiratory rate (rpm),Asleep duration (min),"
          b"In bed duration (min),Nap\n"
          b"2026-09-01 23:10:00,,UTC+05:30,2026-09-01 23:10:00,2026-09-02 06:40:00,80,15,400,450,false\n"
          b"2026-09-02 14:00:00,,UTC+05:30,2026-09-02 14:00:00,2026-09-02 14:40:00,,,35,40,true\n")
WORKOUTS = (b"Cycle start time,Cycle end time,Cycle timezone,Workout start time,Workout end time,Duration (min),Activity name,Activity Strain\n"
            b"2026-10-01 22:50:00,,UTC+05:30,2026-10-02 07:00:00,2026-10-02 07:40:00,40,Running,9.1\n")
JOURNAL = (b"Cycle start time,Cycle end time,Cycle timezone,Question text,Answered yes,Notes\n"
           b"2026-10-01 22:50:00,,UTC+05:30,Had any caffeine?,true,MADE-UP PRIVATE NOTE\n")


def whoop_zip(cycles: bytes, *, sleeps: bool = True, extra: dict[str, bytes] | None = None) -> bytes:
    files = {"my_whoop_data/physiological_cycles.csv": cycles, "my_whoop_data/workouts.csv": WORKOUTS, "my_whoop_data/journal_entries.csv": JOURNAL}
    if sleeps:
        files["my_whoop_data/sleeps.csv"] = SLEEPS
    return zipped({**files, **(extra or {})})


# ---------------------------------------------------------------- ABHA (NRCES-shaped FHIR document bundles)


def nrces_bundle(*, name: str = "Alex Example", birth: str = "1981-02-14", pdf: bytes | None = None, ldl: float = 101,
                 weight_lbs: float = 176.4, ident: str | None = None, on: str = "2026-04-08", extra_obs: list[dict] | None = None) -> bytes:
    """Composition first, then Patient, Organization, DiagnosticReport with coded results, wellness vitals, a prescription,
    an immunization, and the report's PDF both in a DocumentReference and as a Binary, as NRCES's examples carry it."""
    pid, org, dr, doc = (f"urn:uuid:{uuid.uuid4()}" for _ in range(4))
    obs_ids = [f"urn:uuid:{uuid.uuid4()}" for _ in range(9)]
    loinc = "http://loinc.org"
    snomed = "http://snomed.info/sct"

    def obs(i: int, code: str, system: str, display: str, value: float | None = None, unit: str | None = None, **more) -> dict:
        r = {"resourceType": "Observation", "id": obs_ids[i].split(":")[-1], "status": "final",
             "code": {"coding": [{"system": system, "code": code, "display": display}]}, "subject": {"reference": pid},
             "effectiveDateTime": on, "performer": [{"reference": org, "display": "Organization"}]}
        if value is not None:
            r["valueQuantity"] = {"value": value, "unit": unit, "system": snomed, "code": "258797006"}  # a SNOMED code where a unit belongs, as in NRCES's
        r.update(more)
        return {"fullUrl": obs_ids[i], "resource": r}

    b64 = base64.b64encode(pdf).decode() if pdf else None
    entries = [
        {"fullUrl": f"urn:uuid:{uuid.uuid4()}", "resource": {
            "resourceType": "Composition", "id": str(uuid.uuid4()), "status": "final",
            "identifier": {"system": "https://ndhm.in/phr", "value": ident or str(uuid.uuid4())},
            "type": {"coding": [{"system": snomed, "code": "721981007", "display": "Diagnostic studies report"}]},
            "subject": {"reference": pid}, "date": f"{on}T11:46:09+05:30", "title": "Diagnostic Report- Lab",
            "section": [{"title": "Hematology report", "entry": [{"reference": dr, "type": "DiagnosticReport"}, {"reference": doc, "type": "DocumentReference"}]}],
        }},
        {"fullUrl": pid, "resource": {"resourceType": "Patient", "id": pid.split(":")[-1], "name": [{"text": name}], "gender": "male", "birthDate": birth,
                                      "identifier": [{"system": "https://healthid.ndhm.gov.in", "value": "00-0000-0000-0000"}]}},
        {"fullUrl": org, "resource": {"resourceType": "Organization", "id": org.split(":")[-1], "name": "Made-up Diagnostics (example)"}},
        {"fullUrl": dr, "resource": {"resourceType": "DiagnosticReport", "id": dr.split(":")[-1], "status": "final",
                                     "code": {"coding": [{"system": loinc, "code": "24331-1", "display": "Lipid 1996 panel - Serum or Plasma"}]},
                                     "subject": {"reference": pid}, "issued": f"{on}T11:45:33+05:30", "performer": [{"reference": org, "display": "Organization"}],
                                     "result": [{"reference": obs_ids[0]}, {"reference": obs_ids[1]}, {"reference": obs_ids[2]}],
                                     **({"presentedForm": [{"contentType": "application/pdf", "data": b64, "title": "Lab report"}]} if b64 else {})}},
        obs(0, "13457-7", loinc, "Cholesterol in LDL [Mass/volume] in Serum or Plasma by calculation", ldl, "mg/dL",
            referenceRange=[{"high": {"value": 99, "unit": "mg/dL"}}]),
        obs(1, "2085-9", loinc, "Cholesterol in HDL [Mass/volume] in Serum or Plasma", 45, "mg/dL", referenceRange=[{"low": {"value": 40, "unit": "mg/dL"}}]),
        obs(2, "0000-0", loinc, "Lipoprotein little-a, made-up panel line", None, None, valueString="Not detected"),
        obs(3, "29463-7", loinc, "Body weight", weight_lbs, "lbs"),
        obs(4, "27113001", snomed, "Body weight", 0, "kg"),  # can't be right
        obs(5, "364075005", snomed, "Heart rate", 72, "beats/minute"),
        obs(6, "41981-2", loinc, "Calories burned", 800, "kcal"),
        {"fullUrl": obs_ids[7], "resource": {"resourceType": "Observation", "id": obs_ids[7].split(":")[-1], "status": "final",
                                             "code": {"coding": [{"system": loinc, "code": "85354-9", "display": "Blood pressure panel"}]},
                                             "subject": {"reference": pid}, "effectiveDateTime": on,
                                             "component": [{"code": {"coding": [{"system": snomed, "code": "271649006"}]}, "valueQuantity": {"value": 124, "unit": "mmHg"}},
                                                           {"code": {"coding": [{"system": loinc, "code": "8462-4"}]}, "valueQuantity": {"value": 80, "unit": "mmHg"}}]}},
        {"fullUrl": f"urn:uuid:{uuid.uuid4()}", "resource": {
            "resourceType": "MedicationRequest", "id": str(uuid.uuid4()), "status": "active", "intent": "order",
            "medicationCodeableConcept": {"coding": [{"system": snomed, "code": "1145423002", "display": "Azithromycin 250 mg oral tablet"}]},
            "subject": {"reference": pid}, "authoredOn": on}},
        {"fullUrl": f"urn:uuid:{uuid.uuid4()}", "resource": {
            "resourceType": "Immunization", "id": str(uuid.uuid4()), "status": "completed",
            "vaccineCode": {"coding": [{"system": snomed, "code": "1119305005", "display": "COVID-19 antigen vaccine"}]},
            "patient": {"reference": pid}, "occurrenceDateTime": "2021-02-21", "lotNumber": "MADEUP1"}},
        *(extra_obs or []),
    ]
    if b64:
        entries.append({"fullUrl": doc, "resource": {"resourceType": "DocumentReference", "id": doc.split(":")[-1], "status": "current",
                                                     "subject": {"reference": pid},
                                                     "content": [{"attachment": {"contentType": "application/pdf", "data": b64, "title": "Lab report"}}]}})
        entries.append({"fullUrl": f"urn:uuid:{uuid.uuid4()}", "resource": {"resourceType": "Binary", "id": str(uuid.uuid4()), "contentType": "application/pdf", "data": b64}})
    bundle = {"resourceType": "Bundle", "id": str(uuid.uuid4()), "meta": {"profile": ["https://nrces.in/ndhm/fhir/r4/StructureDefinition/DocumentBundle"]},
              "identifier": {"system": "http://hip.in", "value": str(uuid.uuid4())}, "type": "document",
              "timestamp": datetime.now(UTC).isoformat(), "entry": entries}
    return json.dumps(bundle, indent=1).encode()
