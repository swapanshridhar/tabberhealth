"""Whoop's data export: a ZIP of CSVs sent by email (physiological_cycles, sleeps, workouts, journal_entries).

Whoop publishes no column dictionary. What's here comes from third parties who've read real exports, so headers are matched
by what they say, a unit is taken from the header and never assumed, and a column not recognised is named in the note.
Sources, read and not copied: github.com/Stebandido77/whoop-lab/blob/main/docs/formato-export-whoop.md (the columns, a
Spanish account's headers, times as local wall clock); github.com/nousacademy/whoopsy (the zone column, written UTC-05:00);
developer.whoop.com/docs/developing/user-data/recovery/ (Whoop's HRV is RMSSD). Spanish headers are matched only as the
first source shows them: any other language comes out as unrecognised columns, not guesses.
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
import zipfile
from collections.abc import Iterable
from datetime import date, datetime, timedelta, timezone
from typing import IO

from .. import calc
from .structured import (
    MAX_ZIP_ENTRIES_LOOKED_AT,
    Structured,
    SVital,
    SWorkout,
    UnreadableFile,
    on_day,
)

SOURCE = "whoop"
MAX_CSV_BYTES = 50_000_000
JOURNAL_NOTE = "Your Whoop journal answers were left out, and aren’t kept: they’re private, and TabberHealth’s journal is for notes you write yourself."

# what a column means -> what its header says, with any (unit) and % already gone, lower case and without accents
COLUMNS = {
    "cycle_start": r"cycle start time|hora de inicio del ciclo",
    "zone": r"cycle timezone",
    "wake": r"wake onset|inicio de la vigilia",
    "nap": r"nap|siesta",
    "recovery": r"recovery score|recovery|puntuacion de recuperacion",
    "strain": r"day strain|esfuerzo del dia",
    "hrv": r"heart rate variability|hrv|variabilidad de la frecuencia cardiaca",
    "rhr": r"resting heart rate|rhr|frecuencia cardiaca en reposo",
    "resp": r"respiratory rate",
    "skin": r"skin temp|temp cutanea",
    "spo2": r"blood oxygen|oxigeno en sangre",
    "asleep": r"asleep duration|duracion del sueno",
    "efficiency": r"sleep efficiency",
    "performance": r"sleep performance",
    "deep": r"deep duration|deep sleep duration",
    "rem": r"rem duration|rem sleep duration",
    "light": r"light sleep duration",
    "awake": r"awake duration",
    "need": r"sleep need",
    "consistency": r"sleep consistency",
    "disturbances": r"disturbances",
    "energy": r"energy burned",
    "steps": r"steps|step count",
}
# Understood, and not something the app shows: not worth a word in the note.
KNOWN_UNUSED = re.compile(
    r"^(cycle end time|sleep onset|inicio del sueno|max hr|average hr|in bed duration|sleep debt)$")
WORKOUT_HEADERS = re.compile(r"^(workout start time|workout end time|activity name|activity strain|nombre de la actividad|esfuerzo de actividad)$")
JOURNAL_HEADERS = re.compile(r"^(question text|answered yes|texto de la pregunta)$")

# A workout's columns, the same way. Whoop's strain is its own score, kept beside the workout, never as how hard it felt.
WORKOUT_COLUMNS = {
    "start": r"workout start time",
    "end": r"workout end time",
    "duration": r"duration",
    "activity": r"activity name|nombre de la actividad",
    "distance": r"distance|distancia",
    "zone": r"cycle timezone",
    "strain": r"activity strain|esfuerzo de actividad",
    "avg_hr": r"average hr",
    "max_hr": r"max hr",
    "energy": r"energy burned",
    **{f"hr{n}": rf"hr zone {n}" for n in range(1, 6)},  # each a % of the workout
}
DISTANCE_UNITS = {"meters": ("km", 0.001), "m": ("km", 0.001), "metros": ("km", 0.001), "km": ("km", 1.0), "kilometers": ("km", 1.0),
                  "miles": ("mi", 1.0), "mi": ("mi", 1.0)}
# Whoop's activity names, in English and as a Spanish account shows them, to Exercise's kinds. Anything else is "other".
ACTIVITY_KINDS = [
    ("walk", r"walk|hik|ruck|camina|senderismo"),
    ("run", r"run|track|jog|corr"),
    ("cycle", r"cycl|bik|spin|ciclismo|bici"),
    ("swim", r"swim|natacion"),
    ("yoga", r"yoga"),
    ("strength", r"weight|strength|functional fitness|powerlifting|crossfit|pesas|musculacion|fuerza"),
    ("sport", r"tennis|tenis|soccer|football|futbol|basketball|baloncesto|baseball|golf|squash|pickleball|padel|cricket|"
              r"volleyball|voleibol|hockey|rugby|badminton|lacrosse|softball|table tennis|ping pong"),
]


def activity_kind(name: str | None) -> str:
    folded = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    return next((kind for kind, pattern in ACTIVITY_KINDS if re.search(pattern, folded)), "other")


def _workouts(rows: Iterable[list[str]], s: Structured) -> int:
    """Each workout, for Exercise. Returns how many rows had no start time or length to go on."""
    it = iter(rows)
    try:
        headers = next(it)
    except StopIteration:
        return 0
    cols: dict[str, tuple[int, str | None]] = {}
    for i, h in enumerate(headers):
        name, unit = _fold(h)
        for key, pattern in WORKOUT_COLUMNS.items():
            if re.fullmatch(pattern, name):
                cols.setdefault(key, (i, unit))

    def cell(row: list[str], key: str) -> str:
        return row[cols[key][0]].strip() if key in cols and cols[key][0] < len(row) else ""

    unreadable = 0
    for row in it:
        if not any(c.strip() for c in row):
            continue
        start, zone = cell(row, "start"), _offset(cell(row, "zone"))
        try:
            at = datetime.fromisoformat(start)
        except ValueError:
            unreadable += 1
            continue
        minutes = None
        if cell(row, "duration") and cols["duration"][1] in ("min", "mins", "minutes", "minutos"):  # never a guessed unit
            try:
                minutes = float(cell(row, "duration"))
            except ValueError:
                minutes = None
        if minutes is None:
            try:
                minutes = (datetime.fromisoformat(cell(row, "end")) - at).total_seconds() / 60
            except ValueError:
                minutes = None
        if not minutes or not 0 < minutes <= 24 * 60:
            unreadable += 1
            continue
        distance = unit = None
        if cell(row, "distance") and (cols["distance"][1] or "") in DISTANCE_UNITS:
            unit, factor = DISTANCE_UNITS[cols["distance"][1] or ""]
            try:
                distance = round(float(cell(row, "distance")) * factor, 2) or None
            except ValueError:
                distance = None
        if at.tzinfo is None and zone is not None:
            at = at.replace(tzinfo=zone)  # the times are the person's own wall clock
        shares = [number(cell(row, f"hr{n}")) for n in range(1, 6)]
        s.workouts.append(SWorkout(external_id=start, kind=activity_kind(cell(row, "activity")), day=_local_day(start, zone),
                                   minutes=round(minutes), distance=distance, distance_unit=unit if distance else None,
                                   started_at=at if at.tzinfo else None, activity=activity_name(cell(row, "activity")),
                                   strain=number(cell(row, "strain")), avg_hr=whole(cell(row, "avg_hr")), max_hr=whole(cell(row, "max_hr")),
                                   energy=whole(cell(row, "energy")) if (cols.get("energy", (0, None))[1] or "") in KCAL else None,
                                   zone_minutes=[round(p * minutes / 100) for p in shares] if all(p is not None for p in shares) else None))
    return unreadable


def number(text: str) -> float | None:
    try:
        v = float(text)
    except ValueError:
        return None
    return v if v == v else None  # not NaN


def whole(text: str) -> int | None:
    v = number(text)
    return round(v) if v is not None else None


def activity_name(name: str | None) -> str | None:
    """Whoop's name for it, as words: "functional-fitness" -> "Functional fitness"."""
    words = " ".join((name or "").replace("-", " ").replace("_", " ").split())[:60]
    return words[:1].upper() + words[1:] if words else None


# metric, unit, how many decimals, and for a measured column the units its header may give with what they multiply by
MINUTES = {"min": 1 / 60, "mins": 1 / 60, "minutes": 1 / 60, "h": 1.0, "hours": 1.0, "hrs": 1.0}
BPM = {"bpm": 1.0, "lpm": 1.0}
RPM = {"rpm": 1.0, "brpm": 1.0, "breaths/min": 1.0}
MS = {"ms": 1.0, "milliseconds": 1.0}
KCAL = {"cal": 1.0, "kcal": 1.0, "calories": 1.0}  # Whoop's "cal" are the food kind: kilocalories
SPEC = {
    "recovery": ("whoop_recovery", "%", 0, None),
    "strain": ("whoop_strain", "", 1, None),
    "hrv": ("hrv_rmssd", "ms", 1, MS),
    "rhr": ("heart_rate", "bpm", 0, BPM),
    "resp": ("respiratory_rate", "breaths/min", 1, RPM),
    "skin": ("skin_temp", "°C", 1, "temperature"),
    "spo2": ("spo2", "%", 1, None),
    "asleep": ("sleep", "h", 2, MINUTES),
    "efficiency": ("sleep_efficiency", "%", 0, None),
    "performance": ("sleep_performance", "%", 0, None),
    "deep": ("sleep_deep", "h", 2, MINUTES),
    "rem": ("sleep_rem", "h", 2, MINUTES),
    "light": ("sleep_light", "h", 2, MINUTES),
    "awake": ("sleep_awake", "h", 2, MINUTES),
    "need": ("sleep_need", "h", 2, MINUTES),
    "consistency": ("sleep_consistency", "%", 0, None),
    "disturbances": ("sleep_disturbances", "", 0, None),
    "energy": ("energy", "kcal", 0, KCAL),
    "steps": ("steps", "steps", 0, None),
}


def _fold(header: str) -> tuple[str, str | None]:
    """'Skin temp (celsius)' -> ('skin temp', 'celsius'); 'Oxígeno en sangre %' -> ('oxigeno en sangre', None)."""
    text = unicodedata.normalize("NFKD", header.replace("﻿", "")).encode("ascii", "ignore").decode().lower()
    units = re.findall(r"\(([^)]*)\)", text)
    name = re.sub(r"\([^)]*\)|%", " ", text)
    name = re.sub(r"[.\s]+", " ", name).strip()
    return name, units[-1].strip() if units else None


def _meaning(header: str) -> str | None:
    name, _ = _fold(header)
    for key, pattern in COLUMNS.items():
        if re.fullmatch(pattern, name):
            return key
    return None


def kind_of(headers: Iterable[str]) -> str | None:
    """Which of Whoop's files a CSV is, from its header line."""
    folded = [_fold(h)[0] for h in headers]
    means = {_meaning(h) for h in headers}
    if "cycle_start" in means and means & {"recovery", "strain"}:
        return "cycles"
    if any(JOURNAL_HEADERS.match(f) for f in folded):
        return "journal"
    if any(WORKOUT_HEADERS.match(f) for f in folded):
        return "workouts"
    if "wake" in means and ("nap" in means or "asleep" in means):
        return "sleeps"
    return None


def kind_of_bytes(head: bytes) -> str | None:
    """Good for the first few KB of a file, which is all a header needs."""
    line = head.decode("utf-8-sig", "replace").splitlines()[:1]
    if not line:
        return None
    try:
        return kind_of(next(csv.reader(line)))
    except (csv.Error, StopIteration):
        return None


def _offset(label: str | None) -> timezone | None:
    m = re.fullmatch(r"(?:UTC|GMT)?\s*([+-])(\d{1,2})(?::?(\d{2}))?", (label or "").strip())
    if not m or int(m.group(2)) > 18:
        return None
    sign = 1 if m.group(1) == "+" else -1
    return timezone(sign * timedelta(hours=int(m.group(2)), minutes=int(m.group(3) or 0)))


def _local_day(text: str | None, zone: timezone | None) -> date | None:
    """The person's date. Times in these files are already local: only one that says which zone it's in needs moving."""
    if not (text or "").strip():
        return None
    try:
        at = datetime.fromisoformat(text.strip())
    except ValueError:
        return None
    if at.tzinfo is not None and zone is not None:
        at = at.astimezone(zone)
    return at.date()


def _read(rows: Iterable[list[str]], kind: str, values: dict[tuple[str, date], tuple], s: Structured, unrecognised: set[str]) -> int:
    """One file's rows, into one figure per metric per day (the day of waking). Returns how many rows had no date to go on."""
    it = iter(rows)
    try:
        headers = next(it)
    except StopIteration:
        return 0
    columns: dict[str, tuple[int, str | None]] = {}
    for i, h in enumerate(headers):
        key = _meaning(h)
        name, unit = _fold(h)
        if key:
            columns.setdefault(key, (i, unit))
        elif name and not KNOWN_UNUSED.match(name):
            unrecognised.add(h.strip()[:60])
    used: list[tuple] = []
    for key, (metric, stored, digits, units) in SPEC.items():
        if key not in columns or (kind == "sleeps" and key != "asleep"):
            continue
        i, unit = columns[key]
        if units == "temperature":
            if (unit or "") in ("celsius", "c", "grados centigrados"):
                used.append((i, metric, stored, digits, None))
            elif (unit or "") in ("fahrenheit", "f"):
                used.append((i, metric, stored, digits, "f"))
            else:
                unrecognised.add(headers[i].strip()[:60])
            continue
        factor = 1.0 if units is None else units.get(unit or "")
        if factor is None:
            unrecognised.add(headers[i].strip()[:60])  # a unit that isn't known: not read as if it were the usual one
            continue
        used.append((i, metric, stored, digits, factor))

    def cell(row: list[str], key: str) -> str | None:
        if key not in columns or columns[key][0] >= len(row):
            return None
        return row[columns[key][0]]

    no_date = 0
    for row in it:
        if kind == "sleeps" and (cell(row, "nap") or "").strip().lower() in ("true", "yes", "1", "si", "sí"):
            continue  # a nap isn't the night's sleep the cycles file reports
        zone = _offset(cell(row, "zone"))
        day = _local_day(cell(row, "wake"), zone) or _local_day(cell(row, "cycle_start"), zone)
        if day is None:
            no_date += 1
            continue
        for i, metric, stored, digits, how in used:
            raw = row[i].strip() if i < len(row) else ""
            if not raw:
                continue
            try:
                v = float(raw)
            except ValueError:
                s.dropped[metric] += 1
                continue
            v = round((v - 32) * 5 / 9 if how == "f" else v * how if how else v, digits)
            if not calc.possible(metric, v):
                s.dropped[metric] += 1
                continue
            key = (metric, day)
            if kind == "sleeps" and key in values:
                continue  # the cycles file already said
            # Two cycles can end on one day when someone travels: keep the longer sleep, otherwise the later row
            if metric == "sleep" and key in values and values[key][0] >= v:
                continue
            values[key] = (v, stored)
    return no_date


def parse_files(files: list[tuple[str, IO[str]]]) -> Structured:
    """(kind, text stream) for each of Whoop's files that's in hand. Cycles come first: sleeps only fill gaps."""
    s = Structured(kind="phone", source=SOURCE)
    values: dict[tuple[str, date], tuple] = {}
    unrecognised: set[str] = set()
    no_date = no_start = 0
    has_journal = False
    try:
        for kind, stream in sorted(files, key=lambda f: ("cycles", "sleeps").index(f[0]) if f[0] in ("cycles", "sleeps") else 9):
            if kind == "journal":
                has_journal = True  # not read
            elif kind == "workouts":
                no_start += _workouts(csv.reader(stream), s)
            else:
                no_date += _read(csv.reader(stream), kind, values, s, unrecognised)
    except csv.Error as e:
        raise UnreadableFile("This Whoop file is damaged, so it couldn’t be read. Export it again and add the new file. Nothing was added.") from e
    for (metric, day), (v, unit) in values.items():
        s.vitals.append(SVital(metric, v, None, unit, on_day(day), summary=True))
    if unrecognised:
        names = sorted(unrecognised)
        s.notes.append(f"Columns TabberHealth didn’t recognise, so didn’t read: {', '.join(names[:12])}{' and more' if len(names) > 12 else ''}.")
    if no_date:
        s.notes.append(f"Left out {no_date} row{'' if no_date == 1 else 's'} with no date that could be read.")
    if no_start:
        s.notes.append(f"Left out {no_start} workout{'' if no_start == 1 else 's'} with no start time or length that could be read.")
    if has_journal:
        s.notes.append(JOURNAL_NOTE)
    return s


def parse_csv(data: bytes) -> Structured:
    kind = kind_of_bytes(data[:8192])
    return parse_files([(kind, io.StringIO(data.decode("utf-8-sig", "replace"), newline=""))] if kind else [])


def members(z: zipfile.ZipFile) -> list[tuple[str, zipfile.ZipInfo]]:
    """Whoop's files in a ZIP, by their headers (a Spanish account's are called sueño.csv and entrenamientos.csv)."""
    found = []
    for info in z.infolist()[:MAX_ZIP_ENTRIES_LOOKED_AT]:
        low = info.filename.lower()
        if info.is_dir() or not low.endswith(".csv") or "__macosx" in low or info.file_size > MAX_CSV_BYTES:
            continue
        with z.open(info) as f:
            kind = kind_of_bytes(f.read(8192))
        if kind:
            found.append((kind, info))
    return found


def parse_zip(z: zipfile.ZipFile, found: list[tuple[str, zipfile.ZipInfo]]) -> Structured:
    handles = []
    try:
        for kind, info in found:
            handles.append((kind, io.TextIOWrapper(z.open(info), encoding="utf-8-sig", errors="replace", newline="")))
        return parse_files(handles)
    finally:
        for _, h in handles:
            h.close()


def without_journal(z: zipfile.ZipFile, found: list[tuple[str, zipfile.ZipInfo]]) -> bytes | None:
    """The same ZIP with the journal answers gone, so they aren't kept on disk or in backups. None if there are none."""
    journal = {info.filename for kind, info in found if kind == "journal"}
    if not journal:
        return None
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as out:
        for info in z.infolist():
            if info.filename not in journal and not info.is_dir():
                with z.open(info) as src, out.open(info.filename, "w") as dst:
                    while chunk := src.read(1 << 20):
                        dst.write(chunk)
    return buf.getvalue()


def header_only(data: bytes) -> bytes:
    """What's kept of a journal file added on its own: its header line, which says what it was and nothing about anyone."""
    return data.split(b"\n", 1)[0] + b"\n"
