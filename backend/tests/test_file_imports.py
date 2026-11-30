"""Health Connect, Whoop and ABHA files: from upload to readings, without AI, never twice."""

from __future__ import annotations

import hashlib
import io
import sqlite3
import zipfile
from datetime import UTC, date, datetime, timedelta

import pytest
from conftest import PASSWORD, make_person
from importfiles import (
    EDT,
    EST,
    IST,
    JOURNAL,
    SLEEPS,
    HealthConnectDB,
    cycle_row,
    nrces_bundle,
    small_export,
    whoop_cycles,
    whoop_zip,
    zipped,
)
from sqlalchemy import select

from tabberhealth.config import get_settings
from tabberhealth.demo.reports import ALEX, indian_report
from tabberhealth.ingest import health_connect, pipeline, storage, whoop
from tabberhealth.ingest.pipeline import process_document
from tabberhealth.ingest.uploads import add_document
from tabberhealth.models import Document, LabResult, ProfileItem, Vital

REAL_REPORT_READER = pipeline._process_report

@pytest.fixture(autouse=True)
def no_ai(monkeypatch):
    """None of these files is ever a report for an AI to read."""
    def refuse(*a, **k):
        raise AssertionError("sent to the report reader")
    monkeypatch.setattr(pipeline, "_process_report", refuse)


def _process(db, person, data: bytes, filename: str) -> Document:
    doc = add_document(db, person.id, data, filename)
    db.commit()
    process_document(db, doc.id)
    db.refresh(doc)
    return doc


def _vitals(db, person, source: str | None = None) -> dict[str, list[Vital]]:
    out: dict[str, list[Vital]] = {}
    q = select(Vital).where(Vital.person_id == person.id).order_by(Vital.at)
    for v in db.scalars(q):
        if source is None or v.source == source:
            out.setdefault(v.metric, []).append(v)
    return out


def _leftovers() -> list:
    return list(get_settings().data_dir.glob(health_connect.TEMP_PREFIX + "*"))


# ---------------------------------------------------------------- Health Connect


def test_health_connect_reads_what_the_app_shows(tmp_path):
    s = health_connect.parse_file(_write(tmp_path, small_export(tmp_path)))
    by: dict[str, list] = {}
    for v in s.vitals:
        by.setdefault(v.metric, []).append(v)
    assert sorted(v.value for v in by["weight"]) == [78.1, 78.4]  # grams to kg; the 0 is gone
    assert by["height"][0].value == 175.0 and by["body_fat"][0].value == 22.5
    assert (by["bp"][0].value, by["bp"][0].value2) == (128, 82)
    assert [v.value for v in by["heart_rate"]] == [61]  # the 900 is gone
    assert by["hrv_rmssd"][0].value == 42.0 and "hrv" not in by  # RMSSD, not Apple's SDNN
    assert by["glucose_home"][0].value == 99 and by["glucose_home"][0].unit == "mg/dL"  # 5.5 mmol/L
    assert by["spo2"][0].value == 97
    # the reading keeps its moment and its zone
    assert by["bp"][0].at == datetime(2026, 10, 2, 7, 45, tzinfo=IST) and by["bp"][0].at.utcoffset() == timedelta(hours=5, minutes=30)
    # steps: phone and watch counted one walk; 00:10 local on the 3rd is the 3rd
    steps = {v.at.date(): v.value for v in by["steps"]}
    assert steps == {date(2026, 10, 2): 7500, date(2026, 10, 3): 800}
    # sleep: 7.5 h in bed, half an hour awake, on the morning of waking
    assert [(v.at.date(), v.value) for v in by["sleep"]] == [(date(2026, 10, 3), 7.0)]
    assert s.dropped == {"weight": 1, "heart_rate": 1}
    note = " ".join(s.notes)
    assert "500 heart rate samples" in note and "resting" in note
    assert "exercise session" in note  # in the file, named, not brought in
    assert "distance" not in note  # empty tables aren't mentioned


def test_health_connect_days_follow_the_zone_across_daylight_saving(tmp_path):
    h = HealthConnectDB(tmp_path / "x.db")
    # US clocks went back on 1 Nov 2026. 23:30 on 31 Oct (EDT) and 23:30 on 1 Nov (EST) are each their own day, though
    # in UTC both are the next morning; 00:30 on 1 Nov is 1 Nov.
    for at, n in ((datetime(2026, 10, 31, 23, 30, tzinfo=EDT), 100), (datetime(2026, 11, 1, 0, 30, tzinfo=EDT), 200),
                  (datetime(2026, 11, 1, 23, 30, tzinfo=EST), 400)):
        h.interval("steps_record_table", at, at + timedelta(minutes=10), count=n)
    h.instant("weight_record_table", datetime(2026, 11, 1, 1, 30, tzinfo=EST), weight=70_000.0)
    s = health_connect.parse_file(_write(tmp_path, h.done()))
    steps = {v.at: v.value for v in s.vitals if v.metric == "steps"}
    assert steps == {datetime(2026, 10, 31, 12, tzinfo=UTC): 100, datetime(2026, 11, 1, 12, tzinfo=UTC): 600}
    w = next(v for v in s.vitals if v.metric == "weight")
    assert w.at.utcoffset() == timedelta(hours=-5) and w.at.astimezone(UTC) == datetime(2026, 11, 1, 6, 30, tzinfo=UTC)


def test_health_connect_dense_readings_become_a_daily_average(tmp_path):
    h = HealthConnectDB(tmp_path / "x.db")
    day = datetime(2026, 10, 2, tzinfo=IST)
    for k in range(48):  # a sensor every half hour
        h.instant("blood_glucose_record_table", day + timedelta(minutes=30 * k), level=5.0 if k % 2 else 6.0)
    h.instant("blood_glucose_record_table", day + timedelta(days=1, hours=8), level=5.5)  # a finger prick the next day
    s = health_connect.parse_file(_write(tmp_path, h.done()))
    g = sorted((v.at, v.value, v.summary) for v in s.vitals)
    assert g[0] == (datetime(2026, 10, 2, 12, tzinfo=UTC), 99, True)  # 5.5 mmol/L on average
    assert g[1][1:] == (99, False) and len(g) == 2
    assert any("daily average" in n for n in s.notes)


def test_health_connect_odd_columns_skip_that_table_and_say_so(tmp_path):
    schema = {"weight_record_table": "row_id INTEGER PRIMARY KEY, time INTEGER, zone_offset INTEGER, mass_kg REAL",
              "blood_pressure_record_table": "row_id INTEGER PRIMARY KEY, time INTEGER, zone_offset INTEGER, systolic REAL, diastolic REAL",
              "application_info_table": "row_id INTEGER PRIMARY KEY, package_name TEXT, app_name TEXT"}
    h = HealthConnectDB(tmp_path / "x.db", schema)
    h.conn.execute("INSERT INTO weight_record_table (time, zone_offset, mass_kg) VALUES (?, 0, 80)", (1_790_000_000_000,))
    h.conn.execute("INSERT INTO blood_pressure_record_table (time, systolic, diastolic) VALUES (?, 120, 80)", (1_790_000_000_000,))
    s = health_connect.parse_file(_write(tmp_path, h.done()))
    assert [v.metric for v in s.vitals] == ["bp"]
    assert any("weight_record_table" in n and "columns" in n for n in s.notes)
    assert any("No time zone" in n for n in s.notes)  # zone_offset is null: counted in UTC, and said


def test_health_connect_file_with_nothing_recognised(db, tmp_path):
    conn = sqlite3.connect(tmp_path / "notes.db")
    conn.execute("CREATE TABLE notes (id INTEGER, text TEXT)")
    conn.commit()
    conn.close()
    alex = make_person(db)
    doc = _process(db, alex, (tmp_path / "notes.db").read_bytes(), "notes.db")
    assert doc.status == "failed" and "none of the tables a Health Connect export has" in doc.error
    assert not _leftovers()


def test_health_connect_database_is_opened_so_nothing_can_change_it(tmp_path):
    path = _write(tmp_path, small_export(tmp_path))
    before = path.read_bytes()
    with health_connect._open_read_only(path) as conn:
        conn.execute("PRAGMA query_only=OFF")  # even past the first guard, the file itself can't be written
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            conn.execute("CREATE TABLE planted (x)")
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("SELECT load_extension('anything')")
    assert path.read_bytes() == before and sorted(p.name for p in tmp_path.iterdir()) == ["copy-in.db", "health_connect_export.db"]


def test_health_connect_view_with_a_known_name_is_not_read(tmp_path):
    conn = sqlite3.connect(tmp_path / "x.db")
    conn.execute("CREATE TABLE t (time INTEGER, zone_offset INTEGER, weight REAL)")
    conn.execute("CREATE VIEW weight_record_table AS SELECT * FROM t")
    conn.commit()
    conn.close()
    with pytest.raises(health_connect.UnreadableFile, match="none of the tables"):
        health_connect.parse_file(tmp_path / "x.db")


def test_health_connect_broken_file_gets_a_plain_message_and_leaves_no_copy(db, tmp_path):
    alex = make_person(db)
    good = small_export(tmp_path)
    broken = good[:100] + b"\x00garbage" * 2000  # the header's right, the rest isn't
    doc = _process(db, alex, broken, "Health Connect.db")
    assert doc.status == "failed" and doc.error.startswith("This file couldn’t be read as a Health Connect export")
    assert not _leftovers()
    assert not db.scalars(select(Vital)).all()


def test_health_connect_copy_is_removed_when_reading_fails(monkeypatch, tmp_path):
    seen = []

    def boom(path):
        seen.append(path.exists())
        raise RuntimeError("worker fell over")
    monkeypatch.setattr(health_connect, "read_database", boom)
    with pytest.raises(RuntimeError):
        health_connect.parse_file(_write(tmp_path, small_export(tmp_path)))
    assert seen == [True] and not _leftovers()


def test_health_connect_too_big_once_unpacked(db, monkeypatch, tmp_path):
    monkeypatch.setattr(health_connect, "MAX_DB_BYTES", 10_000)
    alex = make_person(db)
    doc = _process(db, alex, zipped({"health_connect_export.db": small_export(tmp_path)}), "Health Connect.zip")
    assert doc.status == "failed" and "too large" in doc.error and not _leftovers()


def test_health_connect_zip_import_and_reimport(db, tmp_path):
    alex = make_person(db)
    data = small_export(tmp_path)
    doc = _process(db, alex, zipped({"renamed by me.db": data}), "Health Connect.zip")  # found by content, not name
    assert doc.status == "done" and doc.method == "structured" and doc.title.startswith("Health Connect export")
    assert "Apple" not in doc.title
    v = _vitals(db, alex, "health_connect")
    assert {m: len(x) for m, x in v.items()} == {"weight": 2, "height": 1, "body_fat": 1, "bp": 1, "heart_rate": 1, "hrv_rmssd": 1,
                                                 "glucose_home": 1, "spo2": 1, "steps": 2, "sleep": 1}
    lines = doc.import_report["lines"]
    assert lines[0].startswith("Added 2 weight readings, 1 blood pressure reading, 1 resting heart rate reading")
    assert "2 days of steps" in lines[0] and "1 day of sleep" in lines[0]
    assert lines[1] == "From 1 Oct 2026 to 8 Oct 2026."
    assert any("Left out 2 readings that can’t be right" in ln for ln in lines)
    assert not db.scalars(select(LabResult)).all()
    total = len(db.scalars(select(Vital)).all())

    # the same file again: refused at the door
    assert add_document(db, alex.id, zipped({"renamed by me.db": data}), "Health Connect.zip") is None
    # the database itself, unzipped: nothing new
    again = _process(db, alex, data, "health_connect_export.db")
    assert again.status == "done" and len(db.scalars(select(Vital)).all()) == total
    assert again.import_report["lines"][:3] == ["Nothing new: everything in it was already here.", "From 1 Oct 2026 to 8 Oct 2026.",
                                                "Already on file, so not added again: 12 readings."]


def test_health_connect_later_export_corrects_a_partial_day(db, tmp_path):
    alex = make_person(db)
    h = HealthConnectDB(tmp_path / "a.db")
    at = datetime(2026, 10, 2, 9, tzinfo=IST)
    h.interval("steps_record_table", at, at + timedelta(minutes=30), count=2000)
    _process(db, alex, h.done(), "a.db")
    h = HealthConnectDB(tmp_path / "b.db")  # the day, finished, and the next
    h.interval("steps_record_table", at, at + timedelta(minutes=30), count=2000)
    h.interval("steps_record_table", at + timedelta(hours=8), at + timedelta(hours=9), count=3000)
    h.interval("steps_record_table", at + timedelta(days=1), at + timedelta(days=1, minutes=5), count=10)
    _process(db, alex, h.done(), "b.db")
    steps = [(v.at.date(), v.value) for v in _vitals(db, alex)["steps"]]
    assert steps == [(date(2026, 10, 2), 5000), (date(2026, 10, 3), 10)]


# ---------------------------------------------------------------- Whoop


def test_whoop_cycles_parse_with_units_from_headers():
    s = whoop.parse_csv(whoop_cycles([
        cycle_row("2026-10-01 22:50:00", "UTC+05:30", "2026-10-02 06:40:00"),
        cycle_row("2026-10-02 23:30:00", "UTC+05:30", "2026-10-03 07:00:00", recovery="", hrv="abc"),
        cycle_row("2026-10-03 23:00:00", "UTC+05:30", "2026-10-04 06:00:00", rhr="900"),
    ]))
    by: dict[tuple, float] = {(v.metric, v.at.date()): v.value for v in s.vitals}
    oct2 = date(2026, 10, 2)
    assert by[("whoop_recovery", oct2)] == 64 and by[("whoop_strain", oct2)] == 11.2
    assert by[("hrv_rmssd", oct2)] == 71.5 and by[("heart_rate", oct2)] == 58
    assert by[("respiratory_rate", oct2)] == 15.2 and by[("skin_temp", oct2)] == 33.4 and by[("spo2", oct2)] == 95.8
    assert by[("sleep", oct2)] == 7.53 and by[("sleep_performance", oct2)] == 88 and by[("sleep_efficiency", oct2)] == 91
    assert ("whoop_recovery", date(2026, 10, 3)) not in by  # blank is blank, not 0
    assert ("heart_rate", date(2026, 10, 4)) not in by
    assert s.dropped == {"hrv_rmssd": 1, "heart_rate": 1}
    assert any("Mood today" in n for n in s.notes)  # not recognised: named, not guessed at
    assert not any("Energy burned" in n for n in s.notes)  # understood, just not shown


def test_whoop_unit_not_known_is_not_read_as_the_usual_one():
    header = "Cycle start time,Cycle timezone,Wake onset,Recovery score %,Skin temp (kelvin),Asleep duration (seconds)"
    s = whoop.parse_csv(whoop_cycles(["2026-10-01 22:50:00,UTC+05:30,2026-10-02 06:40:00,64,306.5,27000"], header))
    assert {v.metric: v.value for v in s.vitals} == {"whoop_recovery": 64}  # kelvin and seconds left alone
    assert any("Skin temp (kelvin)" in n and "Asleep duration (seconds)" in n for n in s.notes)
    header = "Cycle start time,Cycle timezone,Wake onset,Recovery score %,Skin temp (fahrenheit)"
    s = whoop.parse_csv(whoop_cycles(["2026-10-01 22:50:00,UTC+05:30,2026-10-02 06:40:00,64,92.1"], header))
    assert {v.metric: v.value for v in s.vitals} == {"whoop_recovery": 64, "skin_temp": 33.4}


def test_whoop_days_are_the_local_wake_day_across_daylight_saving():
    s = whoop.parse_csv(whoop_cycles([
        cycle_row("2026-10-31 23:40:00", "UTC-04:00", "2026-11-01 00:30:00"),  # woke just after midnight, before the clocks went back
        cycle_row("2026-11-01 22:10:00", "UTC-05:00", "2026-11-02 06:15:00"),
        cycle_row("2026-11-02T03:00:00+00:00", "UTC-05:00", "2026-11-03T04:30:00+00:00"),  # a time that says its zone: 23:30 on the 2nd
    ]))
    days = sorted({v.at.date() for v in s.vitals})
    assert days == [date(2026, 11, 1), date(2026, 11, 2)]  # the third row's wake is 2 Nov local
    assert all(v.at.hour == 12 and v.summary for v in s.vitals)


def test_whoop_spanish_account():
    header = ("Hora de inicio del ciclo,Puntuación de recuperación (%),Frecuencia cardíaca en reposo (lpm),"
              "Variabilidad de la frecuencia cardíaca (ms),Temp. cutánea (grados centígrados),Oxígeno en sangre %,Esfuerzo del día,"
              "Inicio del sueño,Inicio de la vigilia,Duración del sueño (min)")
    s = whoop.parse_csv(whoop_cycles(["2026-10-01 22:50:00,64,58,71.5,33.4,95.8,11.2,2026-10-01 22:50:00,2026-10-02 06:40:00,452"], header))
    assert {v.metric for v in s.vitals} == {"whoop_recovery", "heart_rate", "hrv_rmssd", "skin_temp", "spo2", "whoop_strain", "sleep"}
    assert not s.notes


def test_whoop_zip_import_leaves_out_and_drops_the_journal(db):
    alex = make_person(db)
    data = whoop_zip(whoop_cycles([cycle_row("2026-10-01 22:50:00", "UTC+05:30", "2026-10-02 06:40:00")]))
    doc = _process(db, alex, data, "my_whoop_data.zip")
    assert doc.status == "done" and doc.title.startswith("Whoop export")
    v = _vitals(db, alex, "whoop")
    assert set(v) == {"whoop_recovery", "whoop_strain", "hrv_rmssd", "heart_rate", "respiratory_rate", "skin_temp", "spo2", "sleep",
                      "sleep_performance", "sleep_efficiency", "energy", "sleep_light", "sleep_deep", "sleep_rem", "sleep_awake",
                      "sleep_need", "sleep_consistency"}
    # as the live connection gives them: hours, kcal, %
    assert {m: v[m][0].value for m in ("energy", "sleep_light", "sleep_deep", "sleep_rem", "sleep_awake", "sleep_need", "sleep_consistency")} == {
        "energy": 2100, "sleep_light": 3.67, "sleep_deep": 1.58, "sleep_rem": 2.0, "sleep_awake": 0.72, "sleep_need": 8.5, "sleep_consistency": 80}
    assert [x.value for x in v["sleep"]] == [6.67, 7.53]  # 2 Sep only in sleeps.csv, its nap not counted; 2 Oct from cycles
    lines = doc.import_report["lines"]
    assert "workout" in " ".join(lines) and whoop.JOURNAL_NOTE in lines
    assert any(ln.startswith("Added 2 days of sleep") or "Whoop recovery score" in ln for ln in lines)
    # the journal answers aren't kept, on disk or in what can be downloaded
    kept = zipfile.ZipFile(io.BytesIO(storage.read(doc.sha256)))
    assert not any("journal" in n for n in kept.namelist()) and b"MADE-UP PRIVATE NOTE" not in storage.read(doc.sha256)
    assert not storage.path_for(hashlib.sha256(data).hexdigest()).exists()  # the upload as it came is gone

    # the same export again, and one that overlaps with a changed score: nothing twice, the score corrected
    n = len(db.scalars(select(Vital)).all())
    again = _process(db, alex, data, "my_whoop_data.zip")
    assert again.status == "done" and len(db.scalars(select(Vital)).all()) == n
    later = whoop_zip(whoop_cycles([cycle_row("2026-10-01 22:50:00", "UTC+05:30", "2026-10-02 06:40:00", recovery="70"),
                                    cycle_row("2026-10-02 22:50:00", "UTC+05:30", "2026-10-03 06:40:00")]))
    _process(db, alex, later, "my_whoop_data (1).zip")
    rec = [(x.at.date(), x.value) for x in _vitals(db, alex)["whoop_recovery"]]
    assert rec == [(date(2026, 10, 2), 70), (date(2026, 10, 3), 64)]


def test_whoop_single_files_and_lab_csvs_still_go_their_own_ways(db):
    alex = make_person(db)
    doc = _process(db, alex, whoop_cycles([cycle_row("2026-10-01 22:50:00", "UTC+05:30", "2026-10-02 06:40:00")]), "physiological_cycles.csv")
    assert doc.title.startswith("Whoop export") and _vitals(db, alex, "whoop")["whoop_recovery"][0].value == 64
    journal = _process(db, alex, JOURNAL, "journal_entries.csv")
    assert journal.status == "done" and b"PRIVATE" not in storage.read(journal.sha256) and whoop.JOURNAL_NOTE in journal.import_report["lines"]
    sleeps = _process(db, alex, SLEEPS, "sleeps.csv")
    assert sleeps.status == "done" and [v.value for v in _vitals(db, alex, "whoop")["sleep"]] == [6.67, 7.53]
    lab = _process(db, alex, b"date,test,value,unit\n2026-01-05,LDL,99,mg/dL\n", "labs.csv")
    assert lab.method == "csv" and db.scalar(select(LabResult).where(LabResult.document_id == lab.id)).value == 99


def test_whoop_scores_never_judged_by_ask(db):
    from tabberhealth.ai.tools import Tools

    alex = make_person(db)
    _process(db, alex, whoop_cycles([cycle_row(f"2026-10-{d:02d} 22:50:00", "UTC+05:30", f"2026-10-{d + 1:02d} 06:40:00", recovery="12")
                                     for d in range(1, 9)]), "physiological_cycles.csv")
    out = Tools(db, alex, sensitive=False).run("vitals_summary", {"metric": "whoop_recovery", "days": 3650})
    assert out["count"] == 8 and "no normal range" in out["about"] and "Never call it high, low" in out["about"]
    assert "flag" not in out and "band" not in out


# ---------------------------------------------------------------- ABHA


def test_abha_bundle_parses_in_nrces_shape():
    import json

    from tabberhealth.ingest import structured

    s = structured.parse_fhir(nrces_bundle())
    assert s.document_bundle and s.source == "abha" and s.patient_name == "Alex Example"
    plain = json.loads(nrces_bundle())
    for e in plain["entry"]:
        e["resource"].pop("identifier", None)
    assert structured.parse_fhir(json.dumps(plain).encode()).source == "abha"  # NRCES's profile on the bundle is enough
    del plain["meta"]
    assert structured.parse_fhir(json.dumps(plain).encode()).source is None  # a FHIR document, not ABHA's
    assert {r.printed_name: (r.value, r.value_text) for r in s.results} == {
        "Cholesterol in LDL [Mass/volume] in Serum or Plasma by calculation": (101, None),
        "Cholesterol in HDL [Mass/volume] in Serum or Plasma": (45, None),
        "Lipoprotein little-a, made-up panel line": (None, "Not detected")}
    ldl = s.results[0]
    assert ldl.unit == "mg/dL" and ldl.lab == "Made-up Diagnostics (example)" and ldl.ref_high == 99 and ldl.on == date(2026, 4, 8)
    vit = {v.metric: v for v in s.vitals}
    assert vit["weight"].value == 176.4 and vit["weight"].unit == "lbs" and vit["weight"].date_only
    assert vit["heart_rate"].value == 72 and vit["heart_rate"].unit == "bpm"
    assert (vit["bp"].value, vit["bp"].value2) == (124, 80)
    assert vit["weight"].at == datetime(2026, 4, 8, 12, tzinfo=UTC)
    assert s.dropped == {"weight": 1}
    assert s.medicines == ["Azithromycin 250 mg oral tablet"] and s.vaccinations == [("COVID-19 antigen vaccine", date(2021, 2, 21), "MADEUP1")]
    assert any("Calories burned" in n for n in s.notes)


def test_abha_import_files_labs_vitals_vaccination_and_the_pdf_once(db):
    alex = make_person(db)
    pdf, _ = indian_report(ALEX, date(2026, 4, 8), {"ldl": 101})
    doc = _process(db, alex, nrces_bundle(pdf=pdf), "record.json")
    assert doc.person_check == "match" and doc.title == "ABHA record · Diagnostic Report- Lab" and doc.method == "structured"
    res = {r.analyte: r for r in db.scalars(select(LabResult).where(LabResult.document_id == doc.id))}
    assert res["ldl"].status == "auto" and res["ldl"].value_std == 101 and res["hdl"].value_std == 45
    v = _vitals(db, alex, "abha")
    assert set(v) == {"weight", "heart_rate", "bp"}
    assert db.scalar(select(ProfileItem).where(ProfileItem.kind == "vaccination")).name == "COVID-19 antigen vaccine"
    # the same PDF was in the report, a DocumentReference and a Binary: one document to read
    children = db.scalars(select(Document).where(Document.source == "abha")).all()
    assert len(children) == 1 and children[0].filename == "Lab report.pdf" and children[0].collected_on == date(2026, 4, 8)
    lines = " ".join(doc.import_report["lines"])
    assert "Azithromycin 250 mg oral tablet" in lines and "Medicines page" in lines
    assert "1 file inside it went to be read" in lines and "Added 1 vaccination" in lines and "can’t be right" in lines
    assert not db.scalar(select(LabResult).where(LabResult.document_id == children[0].id))


def test_abha_pdf_values_already_coded_are_not_read_twice(db, monkeypatch):
    alex = make_person(db)
    pdf, _ = indian_report(ALEX, date(2026, 4, 8), {"ldl": 101, "hba1c": 5.9})
    doc = _process(db, alex, nrces_bundle(pdf=pdf), "record.json")
    child = db.scalar(select(Document).where(Document.source == "abha"))
    monkeypatch.setattr(pipeline, "_process_report", REAL_REPORT_READER)  # the PDF is a report like any other
    process_document(db, child.id)
    db.refresh(child)
    got = {r.analyte for r in db.scalars(select(LabResult).where(LabResult.document_id == child.id))}
    assert "hba1c" in got and "ldl" not in got  # what only the PDF has is read; what was coded isn't asked about twice
    assert len(db.scalars(select(LabResult).where(LabResult.analyte == "ldl")).all()) == 1
    assert doc.id != child.id


def test_abha_overlapping_bundle_adds_nothing_twice(db):
    alex = make_person(db)
    _process(db, alex, nrces_bundle(), "a.json")
    counts = (len(db.scalars(select(LabResult)).all()), len(db.scalars(select(Vital)).all()), len(db.scalars(select(ProfileItem)).all()))
    again = _process(db, alex, nrces_bundle(), "b.json")  # the same record, shared again with new ids
    assert (len(db.scalars(select(LabResult)).all()), len(db.scalars(select(Vital)).all()), len(db.scalars(select(ProfileItem)).all())) == counts
    assert any("Already on file" in ln for ln in again.import_report["lines"])


def test_abha_for_someone_else_waits_then_files_on_who_is_chosen(client, db):
    from test_api import setup_alex, upload

    pid = setup_alex(client)
    did = upload(client, pid, nrces_bundle(name="Robin Sample", birth="1990-01-01"), "record.json").json()["added"][0]["id"]
    process_document(db, did)
    doc = client.get(f"/api/documents/{did}").json()["document"]
    assert doc["status"] == "review" and doc["person_check"] == "mismatch"
    assert any(ln.startswith(pipeline.HOLDING) for ln in doc["import_note"])
    assert client.get(f"/api/people/{pid}/vitals").json()["vitals"] == []  # not on anyone yet

    # a viewer can't place it
    client.post("/api/accounts", json={"email": "jamie@example.com", "name": "Jamie", "password": PASSWORD})
    from fastapi.testclient import TestClient

    from tabberhealth.main import app

    jamie = TestClient(app)
    acc = next(a for a in client.get("/api/accounts").json()["accounts"] if a["email"] == "jamie@example.com")
    client.put(f"/api/people/{pid}/access", json={"account_id": acc["id"], "role": "viewer"})
    jamie.post("/api/login", json={"email": "jamie@example.com", "password": PASSWORD})
    assert jamie.patch(f"/api/documents/{did}", json={"person_id": pid}).status_code in (403, 404)
    assert jamie.get(f"/api/people/{pid}/vitals").json()["vitals"] == []
    jamie.close()

    r = client.patch(f"/api/documents/{did}", json={"person_id": pid})
    assert r.status_code == 200
    metrics = sorted(v["metric"] for v in client.get(f"/api/people/{pid}/vitals").json()["vitals"])
    assert metrics == ["bp", "heart_rate", "weight"]
    assert all(v["source"] == "abha" for v in client.get(f"/api/people/{pid}/vitals").json()["vitals"])
    note = client.get(f"/api/documents/{did}").json()["document"]["import_note"]
    assert not any(ln.startswith(pipeline.HOLDING) for ln in note) and any(ln.startswith("Added") for ln in note)


def test_abha_damaged_or_odd_files_get_plain_messages(db, monkeypatch):
    alex = make_person(db)
    bad = _process(db, alex, b'{"resourceType": "Bundle", "type": "document", "entry": [', "broken.json")
    assert bad.status == "failed" and "damaged" in bad.error
    monkeypatch.setattr(pipeline, "MAX_ATTACHMENT", 10)
    pdf, _ = indian_report(ALEX, date(2026, 4, 8), {"ldl": 101})
    big = _process(db, alex, nrces_bundle(pdf=pdf, on="2026-05-01"), "big.json")
    assert any("over 50 MB" in ln for ln in big.import_report["lines"])
    assert not db.scalars(select(Document).where(Document.source == "abha")).all()


def test_plain_fhir_bundles_are_read_as_before(db):
    from tabberhealth.demo.ccda import make_fhir_bundle

    alex = make_person(db)
    data, _ = make_fhir_bundle()
    doc = _process(db, alex, data, "bundle.json")
    assert doc.import_report is None and doc.title is None
    assert {v.source for v in db.scalars(select(Vital))} == {"record"}


def test_zip_with_nothing_readable_says_so(db):
    alex = make_person(db)
    doc = _process(db, alex, zipped({"readme.txt": b"hello"}), "empty.zip")
    assert doc.status == "failed" and "Nothing in this ZIP" in doc.error
    bad = _process(db, alex, b"PK\x03\x04 not really a zip", "cut.zip")
    assert bad.status == "failed" and "damaged" in bad.error


def _write(tmp_path, data: bytes):
    p = tmp_path / "copy-in.db"
    p.write_bytes(data)
    return p


def test_the_same_members_make_the_same_zip(monkeypatch):
    import time

    first = zipped({"a.db": b"x"})
    monkeypatch.setattr(time, "time", lambda: 2_000_000_000.0)  # far later than now
    monkeypatch.setattr(time, "localtime", lambda *a: time.gmtime(2_000_000_000))
    assert zipped({"a.db": b"x"}) == first


def test_a_zip_of_files_says_which_were_already_here(db):
    """A portal's summary downloaded again is a different ZIP around the same files: it said "0 files"."""
    alex = make_person(db)
    a, b, c = (f'{{"made up": {n}}}'.encode() for n in range(3))
    assert _process(db, alex, zipped({"a.json": a, "b.json": b}), "Summary.zip").title == "Summary.zip · 2 files"
    assert _process(db, alex, zipped({"c.json": c, "a.json": a, "b.json": b}), "Summary (1).zip").title == \
        "Summary (1).zip · 1 new file, 2 already in this record"
    again = _process(db, alex, zipped({"b.json": b, "a.json": a}), "Summary (2).zip")
    assert again.title == "Summary (2).zip · already in this record" and again.status == "done"
