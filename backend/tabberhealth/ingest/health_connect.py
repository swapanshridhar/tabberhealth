"""Android Health Connect exports: a ZIP holding one unencrypted SQLite database.

Table and column names, units and the zone offset are from AOSP's HealthFitness module, read but not copied:
android.googlesource.com/platform/packages/modules/HealthFitness/+/refs/heads/main/service/java/com/android/server/healthconnect/storage/datatypehelpers/
(the *RecordHelper classes, InstantRecordHelper and IntervalRecordHelper for the time columns, ExportManager for the file
names), and framework/java/android/health/connect/internal/datatypes/ (the *RecordInternal classes, for units: weight in
grams, height in metres, glucose in mmol/L). What's in a real phone's file can differ by Android version, so nothing is
assumed: what exists is looked at first, and a table whose columns aren't as expected is skipped and named.

The file is untrusted. It's read from a private copy, read-only, with no extensions and only ever with queries written here.

Raw heart rate (heart_rate_record_series_table, millions of samples) is counted and left out, on purpose. The app's heart
rate is resting heart rate, and an average of a day's samples isn't that. It would be a number that looks like one thing and
is another, so resting heart rate comes only from what a device recorded as resting.
"""

from __future__ import annotations

import os
import re
import shutil
import sqlite3
import tempfile
import time
import zipfile
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path
from typing import IO
from urllib.parse import quote

from .. import calc
from ..config import get_settings
from .structured import (
    MAX_ZIP_ENTRIES_LOOKED_AT,
    SQLITE_MAGIC,
    Structured,
    SVital,
    UnreadableFile,
    on_day,
)

SOURCE = "health_connect"
MAX_DB_BYTES = 2_000_000_000  # about ten years of a busy watch; a limit so a small ZIP can't fill the disk
MAX_SECONDS = 30 * 60  # one query can't hold the worker for longer than this
TEMP_PREFIX = "import-"
MAX_SOURCES_A_DAY = 64
MAX_SLEEP_SESSIONS = 200_000
BATCH = 5000
DAY_MS = 86_400_000
EPOCH_ORDINAL = date(1970, 1, 1).toordinal()
EARLIEST_MS = 946_684_800_000  # 2000-01-01: before this a time is a broken one
MAX_OFFSET_S = 18 * 3600  # the most java.time.ZoneOffset allows
MMOL_TO_MGDL = 18.016  # glucose's molar mass, as labs convert it

ASLEEP_STAGES = {2, 4, 5, 6}  # SleepSessionRecord: sleeping, light, deep, REM. 1, 3 and 7 are awake; 0 unknown

BAD_FILE = ("This file couldn’t be read as a Health Connect export. It may be damaged or incomplete. "
            "Export it again from Health Connect and add the new file.")
NOT_HEALTH_CONNECT = ("Nothing here could be used: this is a database, but it has none of the tables a Health Connect export has. "
                      "Nothing was added.")


@dataclass(frozen=True)
class Instant:
    """A table with one reading per row at one moment."""
    table: str
    metric: str
    unit: str
    column: str
    scale: float = 1.0
    digits: int = 1
    column2: str | None = None
    # More than this many in a day is a sensor sampling all day, not someone taking a reading: one daily average instead
    dense_after: int | None = None


INSTANTS = (
    Instant("weight_record_table", "weight", "kg", "weight", scale=0.001, digits=2),
    Instant("height_record_table", "height", "cm", "height", scale=100.0),
    Instant("body_fat_record_table", "body_fat", "%", "percentage"),
    Instant("blood_pressure_record_table", "bp", "mmHg", "systolic", digits=0, column2="diastolic"),
    Instant("resting_heart_rate_record_table", "heart_rate", "bpm", "beats_per_minute", digits=0, dense_after=8),
    Instant("heart_rate_variability_rmssd_record_table", "hrv_rmssd", "ms", "heart_rate_variability_millis", dense_after=8),
    Instant("blood_glucose_record_table", "glucose_home", "mg/dL", "level", scale=MMOL_TO_MGDL, digits=0, dense_after=12),
    Instant("oxygen_saturation_record_table", "spo2", "%", "percentage", digits=0, dense_after=8),
)
STEPS_TABLE = "steps_record_table"
SLEEP_TABLE = "sleep_session_record_table"
STAGES_TABLE = "sleep_stages_table"
HEART_RATE_SAMPLES = "heart_rate_record_series_table"
RECOGNISED = {*(i.table for i in INSTANTS), STEPS_TABLE, SLEEP_TABLE, HEART_RATE_SAMPLES}
# Read for what's above, or Health Connect's own bookkeeping: not "other data".
OWN_TABLES = re.compile(r"^(heart_rate_record_table|sleep_stages_table|sqlite_.*|android_metadata|room_.*)$")
RECORD_TABLE = re.compile(r"^([a-z0-9_]{1,80})_record_table$")


# ---------------------------------------------------------------- the private copy


def sweep_leftovers() -> None:
    """A copy left by a worker that was killed partway is someone's health data: gone at the next start."""
    for p in get_settings().data_dir.glob(TEMP_PREFIX + "*"):
        if p.is_dir():
            shutil.rmtree(p, ignore_errors=True)


def _copy_limited(src: IO[bytes], dst: Path) -> None:
    """Counted as it's written, since a ZIP can say anything about how big its contents are."""
    written = 0
    with open(dst, "wb") as out:
        while chunk := src.read(1 << 20):
            written += len(chunk)
            if written > MAX_DB_BYTES:
                raise UnreadableFile(too_big())
            out.write(chunk)


def too_big() -> str:
    return f"This export is too large to read here: over {MAX_DB_BYTES // 1_000_000_000} GB once unpacked. Nothing was added."


@contextmanager
def _private_copy(src: IO[bytes], size: int) -> Iterator[Path]:
    if size > MAX_DB_BYTES:
        raise UnreadableFile(too_big())
    folder = get_settings().data_dir
    folder.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(folder).free < size * 1.1:
        raise UnreadableFile("There isn’t enough free disk space to read this export. Nothing was added.")
    work = Path(tempfile.mkdtemp(prefix=TEMP_PREFIX, dir=folder))  # 0700, and on the data disk: temp space can be small
    try:
        path = work / "export.db"
        fd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600)
        os.close(fd)
        _copy_limited(src, path)
        yield path
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _deny_all_but_reading(action: int, arg1, arg2, dbname, trigger) -> int:
    # Should a query ever be talked into anything else (a view can't be: only tables are read), it's refused.
    if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ) or (action == sqlite3.SQLITE_FUNCTION and arg2 == "count"):
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


@contextmanager
def _open_read_only(path: Path) -> Iterator[sqlite3.Connection]:
    # mode=ro: can't be changed. immutable=1: no journal or WAL file is looked for or made beside it, and no locks.
    conn = sqlite3.connect(f"file:{quote(str(path))}?mode=ro&immutable=1", uri=True, isolation_level=None)
    try:
        conn.enable_load_extension(False)
    except AttributeError:  # built without extension support, which is as good
        pass
    deadline = time.monotonic() + MAX_SECONDS
    conn.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 200_000)
    try:
        for pragma in ("trusted_schema=OFF", "query_only=ON", "cache_size=-16000", "mmap_size=0", "temp_store=FILE"):
            conn.execute(f"PRAGMA {pragma}")
        yield conn
    finally:
        conn.close()


def _tables_and_columns(conn: sqlite3.Connection) -> dict[str, set[str]]:
    """Ordinary tables only: a view or virtual table with a familiar name could run anything."""
    names = [n for n, sql in conn.execute("SELECT name, sql FROM sqlite_master WHERE type = 'table'").fetchall()
             if isinstance(sql, str) and not sql.lstrip().upper().startswith("CREATE VIRTUAL")]
    known = {}
    for name in names:
        if name in RECOGNISED or name == STAGES_TABLE or RECORD_TABLE.match(name):
            known[name] = {row[1] for row in conn.execute(f'PRAGMA table_info("{name}")')}
    return known


# ---------------------------------------------------------------- reading


class _Reader:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.out = Structured(kind="phone", source=SOURCE)
        self.latest_ms = int((datetime.now(UTC) + timedelta(days=2)).timestamp() * 1000)
        self.no_zone: set[str] = set()
        self.dense: dict[str, int] = defaultdict(int)

    def rows(self, table: str, columns: list[str]) -> Iterator[tuple]:
        """Row by row, never the whole table. Names here come from this file's constants, not the database."""
        cols = ", ".join(f'"{c}"' for c in columns)
        cur = self.conn.execute(f'SELECT {cols} FROM "{table}"')
        while batch := cur.fetchmany(BATCH):
            yield from batch

    def good_time(self, ms, offset) -> bool:
        return (isinstance(ms, int) and EARLIEST_MS <= ms <= self.latest_ms
                and (offset is None or (isinstance(offset, int) and abs(offset) <= MAX_OFFSET_S)))

    def instant(self, spec: Instant, columns: set[str]) -> None:
        wanted = [spec.column, "time"] + ([spec.column2] if spec.column2 else [])
        have_zone = "zone_offset" in columns
        if have_zone:
            wanted.append("zone_offset")
        else:
            self.no_zone.add(spec.table)
        # day -> [how many, sum of values, the readings while there are few]
        days: dict[int, list] = {}
        for row in self.rows(spec.table, wanted):
            v, ms = row[0], row[1]
            v2 = row[2] if spec.column2 else None
            offset = row[-1] if have_zone else None
            if offset is None and have_zone:
                self.no_zone.add(spec.table)
            if not self.good_time(ms, offset) or not isinstance(v, int | float) or (spec.column2 and not isinstance(v2, int | float)):
                self.out.dropped[spec.metric] += 1
                continue
            value = round(v * spec.scale, spec.digits)
            if not calc.possible(spec.metric, value, v2):
                self.out.dropped[spec.metric] += 1
                continue
            day = (ms + (offset or 0) * 1000) // DAY_MS
            d = days.setdefault(day, [0, 0.0, []])
            d[0] += 1
            d[1] += value
            if spec.dense_after is None or d[0] <= spec.dense_after:
                d[2].append((ms, offset or 0, value, v2))
            else:
                d[2] = []  # past the limit nothing is kept but the sum
        for day, (n, total, kept) in days.items():
            if spec.dense_after is not None and n > spec.dense_after:
                self.out.vitals.append(SVital(spec.metric, round(total / n, spec.digits), None, spec.unit, on_day(_day(day)), summary=True))
                self.dense[spec.metric] += 1
                continue
            for ms, offset, value, v2 in kept:
                at = datetime.fromtimestamp(ms / 1000, timezone(timedelta(seconds=offset)))
                self.out.vitals.append(SVital(spec.metric, value, round(v2) if v2 is not None else None, spec.unit, at))

    def steps(self, columns: set[str]) -> None:
        """Daily totals on the person's own day, from the start of each count. A phone and a watch can
        each write the same walk, so as with Apple's the day's total is the app that counted the most."""
        have_zone = "start_zone_offset" in columns
        if not have_zone:
            self.no_zone.add(STEPS_TABLE)
        have_app = "app_info_id" in columns
        wanted = ["count", "start_time"] + (["start_zone_offset"] if have_zone else []) + (["app_info_id"] if have_app else [])
        days: dict[int, dict] = defaultdict(lambda: defaultdict(int))
        for row in self.rows(STEPS_TABLE, wanted):
            n, ms = row[0], row[1]
            offset = row[2] if have_zone else None
            if offset is None and have_zone:
                self.no_zone.add(STEPS_TABLE)
            app = row[-1] if have_app else 0
            if not self.good_time(ms, offset) or not isinstance(n, int | float) or n < 0:
                self.out.dropped["steps"] += 1
                continue
            by_app = days[(ms + (offset or 0) * 1000) // DAY_MS]
            if app in by_app or len(by_app) < MAX_SOURCES_A_DAY:
                by_app[app] += n
        for day, by_app in days.items():
            total = round(max(by_app.values()))
            if total == 0:
                continue
            if calc.possible("steps", total):
                self.out.vitals.append(SVital("steps", total, None, "steps", on_day(_day(day)), summary=True))
            else:
                self.out.dropped["steps"] += 1

    def sleep(self, columns: set[str], stage_columns: set[str] | None) -> None:
        """One figure a day: hours asleep, on the day the person woke. Naps add to it. Stages say how much of
        a session was really asleep; without them it's the length of the session. Several apps: the one that saw most."""
        zone = next((c for c in ("end_zone_offset", "start_zone_offset") if c in columns), None)
        if not zone:
            self.no_zone.add(SLEEP_TABLE)
        have_app = "app_info_id" in columns
        wanted = ["row_id", "start_time", "end_time"] + ([zone] if zone else []) + (["app_info_id"] if have_app else [])
        sessions: dict[int, tuple] = {}
        for row in self.rows(SLEEP_TABLE, wanted):
            rid, start, end = row[0], row[1], row[2]
            offset = row[3] if zone else None
            app = row[-1] if have_app else 0
            if not self.good_time(start, offset) or not self.good_time(end, offset) or end <= start or end - start > DAY_MS:
                self.out.dropped["sleep"] += 1
                continue
            if len(sessions) < MAX_SLEEP_SESSIONS:
                sessions[rid] = (start, end, offset or 0, app)
        asleep: dict[int, int] = defaultdict(int)
        if sessions and stage_columns and {"parent_key", "stage_start_time", "stage_end_time", "stage_type"} <= stage_columns:
            for parent, start, end, kind in self.rows(STAGES_TABLE, ["parent_key", "stage_start_time", "stage_end_time", "stage_type"]):
                if parent in sessions and kind in ASLEEP_STAGES and isinstance(start, int) and isinstance(end, int) and end > start:
                    asleep[parent] += end - start
        days: dict[int, dict] = defaultdict(lambda: defaultdict(int))
        for rid, (start, end, offset, app) in sessions.items():
            by_app = days[(end + offset * 1000) // DAY_MS]
            if app in by_app or len(by_app) < MAX_SOURCES_A_DAY:
                by_app[app] += min(asleep.get(rid) or end - start, end - start)
        for day, by_app in days.items():
            hours = round(max(by_app.values()) / 3_600_000, 2)
            if calc.possible("sleep", hours):
                self.out.vitals.append(SVital("sleep", hours, None, "h", on_day(_day(day)), summary=True))
            else:
                self.out.dropped["sleep"] += 1


def _day(epoch_day: int) -> date:
    return date.fromordinal(EPOCH_ORDINAL + epoch_day)


def _other_data(conn: sqlite3.Connection, tables: dict[str, set[str]]) -> list[str]:
    """Other kinds of record in the file that have something in them, in words."""
    found = []
    for name in sorted(tables):
        m = RECORD_TABLE.match(name)
        if not m or name in RECOGNISED or OWN_TABLES.match(name):
            continue
        if conn.execute(f'SELECT 1 FROM "{name}" LIMIT 1').fetchone():  # the name passed RECORD_TABLE: safe to quote
            found.append(m.group(1).replace("_", " "))
    return found


def read_database(path: Path) -> Structured:
    """Everything the app can show, from a database already copied somewhere private."""
    with _open_read_only(path) as conn:
        tables = _tables_and_columns(conn)
        if not RECOGNISED & set(tables):
            raise UnreadableFile(NOT_HEALTH_CONNECT)
        other = _other_data(conn, tables)
        conn.set_authorizer(_deny_all_but_reading)
        reader = _Reader(conn)
        s = reader.out
        odd: list[str] = []
        for spec in INSTANTS:
            cols = tables.get(spec.table)
            if cols is None:
                continue
            if {spec.column, "time", *([spec.column2] if spec.column2 else [])} <= cols:
                reader.instant(spec, cols)
            else:
                odd.append(spec.table)
        if STEPS_TABLE in tables:
            if {"count", "start_time"} <= tables[STEPS_TABLE]:
                reader.steps(tables[STEPS_TABLE])
            else:
                odd.append(STEPS_TABLE)
        if SLEEP_TABLE in tables:
            if {"row_id", "start_time", "end_time"} <= tables[SLEEP_TABLE]:
                reader.sleep(tables[SLEEP_TABLE], tables.get(STAGES_TABLE))
            else:
                odd.append(SLEEP_TABLE)
        samples = 0
        if HEART_RATE_SAMPLES in tables:
            samples = conn.execute(f'SELECT count(*) FROM "{HEART_RATE_SAMPLES}"').fetchone()[0]
    if odd and len(odd) == len(RECOGNISED & set(tables)) - (HEART_RATE_SAMPLES in tables):
        raise UnreadableFile(f"Nothing could be read: these tables don’t have the columns TabberHealth expects: {', '.join(odd)}. Nothing was added.")
    if odd:
        s.notes.append(f"Skipped because its columns weren’t what TabberHealth expects: {', '.join(odd)}.")
    for metric, days in sorted(reader.dense.items()):
        s.notes.append(f"{_DENSE_WORDS[metric]} had many readings a day on {days} day{'' if days == 1 else 's'}, so those days show one daily average.")
    if reader.no_zone:
        s.notes.append(f"No time zone in the file for {', '.join(sorted(reader.no_zone))}, so its days are counted in UTC and may be off by one.")
    if samples:
        s.notes.append(f"Left out {samples:,} heart rate sample{'' if samples == 1 else 's'}. They’re taken all day, so they don’t show resting heart rate, "
                       "and an average of them would look as if it did.")
    if other:
        s.notes.append(f"Also in the file, but not something TabberHealth shows yet: {', '.join(other[:12])}{' and more' if len(other) > 12 else ''}.")
    return s


_DENSE_WORDS = {"heart_rate": "Resting heart rate", "hrv_rmssd": "Heart rate variability", "glucose_home": "Glucose", "spo2": "Oxygen"}


def parse_stream(src: IO[bytes], size: int) -> Structured:
    """Copy, open, read, remove. A database that breaks partway adds nothing: readings are filed once it's all been read."""
    with _private_copy(src, size) as path:
        try:
            return read_database(path)
        except sqlite3.Error as e:
            raise UnreadableFile(BAD_FILE) from e


def parse_file(path: Path) -> Structured:
    with open(path, "rb") as f:
        return parse_stream(f, path.stat().st_size)


def member(z: zipfile.ZipFile) -> zipfile.ZipInfo | None:
    """The database in a ZIP, by what it is rather than what it's called (Google says you can rename the export)."""
    for info in z.infolist()[:MAX_ZIP_ENTRIES_LOOKED_AT]:
        if not info.is_dir() and info.file_size >= len(SQLITE_MAGIC):
            with z.open(info) as f:
                if f.read(len(SQLITE_MAGIC)) == SQLITE_MAGIC:
                    return info
    return None
