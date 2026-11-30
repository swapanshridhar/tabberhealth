"""Scan files (DICOM): from a CD's worth of files to studies, series and images on the right person.

Only the headers are read here, in the worker, by pydicom's own Python. Pixels are never touched: they're
kept as they came, and only ever decoded for someone looking at them (scan_render.py). Files are recognised
by the DICM marker inside them, as a CD's are often called IM000123 or nothing at all. Names and sizes in a
ZIP are a stranger's words: a member's name is never used as a path, and what's unpacked is counted as it
comes out.

The name in the file is checked against the person as on a report (pipeline.identify), and a study
that doesn't fit waits, unopenable, for someone to say whose it is. No AI is involved at any step:
nothing here reaches one, and only words a person has confirmed on the scan's record reach Ask.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import struct
import tempfile
import time
import uuid
import zipfile
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from io import BytesIO
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import (
    DicomImage,
    DicomSeries,
    DicomStudy,
    Document,
    ImagingStudy,
    Person,
    ScanImport,
    Setting,
)
from . import storage
from .imaging import MODALITIES
from .rules import name_parts

log = logging.getLogger("tabberhealth.ingest.dicom")

CHUNK_MAX = 64_000_000  # one request while receiving a file: small enough for proxies and to retry on a phone
MAX_FILES = 200_000  # in one import
MAX_ZIP_MEMBERS = 200_000  # read from the ZIP's last bytes, before anything else about it is believed
ZIP_RATIO = 30  # scans compress 2 to 5 times. Unpacked bytes allowed per byte of ZIP, plus ZIP_ALLOWANCE
ZIP_ALLOWANCE = 1_000_000_000
MIN_FREE_BYTES = 1_000_000_000  # never fill the disk the database lives on
COMMIT_EVERY = 50

_MODALITY = {"CT": "ct", "MR": "mri", "US": "ultrasound", "MG": "mammogram", "PT": "pet", "CR": "xray", "DX": "xray", "RG": "xray", "RF": "xray", "XA": "xray",
             "IO": "xray", "PX": "xray", "BMD": "dexa", "IVUS": "ultrasound"}
_RANK = ("pet", "mammogram", "mri", "ct", "ultrasound", "xray", "dexa")  # a PET-CT's CT part doesn't make it a CT
_DIRECTORY = "1.2.840.10008.1.3.10"  # DICOMDIR: a list of what's on the CD. The files themselves say all it would
_DEFLATED = "1.2.840.10008.1.2.1.99"  # the whole file is one zip: unpacked in memory by the reader, so a bomb. Almost never seen
_UID = re.compile(r"^[0-9.]{1,64}$")
_TAGS = ["SpecificCharacterSet", "SOPClassUID", "SOPInstanceUID", "StudyInstanceUID", "SeriesInstanceUID", "StudyDate", "SeriesDate", "AcquisitionDate", "ContentDate",
         "Modality", "BodyPartExamined", "StudyDescription", "SeriesDescription", "SeriesNumber", "InstanceNumber", "PatientName", "PatientBirthDate", "PatientAge",
         "InstitutionName", "ReferringPhysicianName", "Rows", "Columns", "NumberOfFrames", "PixelData"]


class DiskFull(Exception):
    pass


class _Unreadable(Exception):
    pass


@dataclass
class Header:
    has_pixels: bool
    directory: bool
    modality: str | None
    study_uid: str
    series_uid: str
    sop_uid: str | None
    series_number: int | None
    series_description: str | None
    instance: int | None
    frames: int
    studied_on: date | None
    body_part: str | None
    facility: str | None
    ordered_by: str | None
    name: str | None
    birth: date | None
    age: int | None


def _text(v, limit: int = 200) -> str | None:
    s = " ".join("".join(c if c.isprintable() else " " for c in str(v if v is not None else "")).split())
    return s[:limit] or None


def _int(v) -> int | None:
    try:
        n = int(str(v).strip())
    except (TypeError, ValueError):
        return None
    return n if abs(n) < 2**31 else None


def _date(v) -> date | None:
    s = str(v or "").strip()
    if not re.fullmatch(r"\d{8}", s):
        return None
    try:
        return date(int(s[:4]), int(s[4:6]), int(s[6:8]))
    except ValueError:
        return None


def _age(v) -> int | None:
    m = re.fullmatch(r"(\d{1,3})Y", str(v or "").strip().upper())  # months and days are too rough to compare, as on a report
    return int(m.group(1)) if m and 0 < int(m.group(1)) < 130 else None


def _person_name(v) -> str | None:
    """DOE^JANE^M is printed as DOE, JANE M: how a report would, for pipeline.identify to compare."""
    if v is None:
        return None
    parts = [p.strip() for p in str(v).split("=")[0].split("^")]
    family, rest = (parts[0], " ".join(p for p in parts[1:] if p)) if parts else ("", "")
    return _text(f"{family}, {rest}" if family and rest else family or rest)


def _uid(v, *fallback) -> str:
    """A UID as it should be, or a stable stand-in for one that's missing or odd, so a repeat still finds it."""
    s = str(v or "").strip()
    if _UID.fullmatch(s):
        return s
    import hashlib

    return "x" + hashlib.sha256("\0".join(str(p) for p in (s, *fallback)).encode(errors="replace")).hexdigest()[:40]


def read_header(path: Path) -> Header:
    """What the file says about itself, without its pixels. Raises _Unreadable for anything malformed."""
    import pydicom
    from pydicom.filereader import read_file_meta_info

    pydicom.config.settings.reading_validation_mode = pydicom.config.IGNORE
    try:
        meta = read_file_meta_info(path)
        if str(meta.get("TransferSyntaxUID", "")) == _DEFLATED:
            raise _Unreadable
        ds = pydicom.dcmread(path, defer_size=1024, specific_tags=_TAGS)
        name = _person_name(ds.get("PatientName"))
        birth = _date(ds.get("PatientBirthDate"))
        on = next((d for d in map(_date, (ds.get("StudyDate"), ds.get("SeriesDate"), ds.get("AcquisitionDate"), ds.get("ContentDate"))) if d), None)
        modality = _text(ds.get("Modality"), 16)
        study = _uid(ds.get("StudyInstanceUID"), name, birth, on)
        number = _int(ds.get("SeriesNumber"))
        rows, cols = _int(ds.get("Rows")), _int(ds.get("Columns"))
        has_pixels = "PixelData" in ds
        if has_pixels and not (rows and cols and rows > 0 and cols > 0):
            raise _Unreadable
        sop_class = str(ds.get("SOPClassUID") or meta.get("MediaStorageSOPClassUID") or "")
        if sop_class != _DIRECTORY and not (ds.get("SOPClassUID") or ds.get("StudyInstanceUID")):
            raise _Unreadable  # the marker, then nothing a scan file has
        return Header(
            has_pixels=has_pixels, directory=sop_class == _DIRECTORY, modality=modality.upper() if modality else None, study_uid=study,
            series_uid=_uid(ds.get("SeriesInstanceUID"), study, number, modality),
            sop_uid=(s if _UID.fullmatch(s := str(ds.get("SOPInstanceUID") or "").strip()) else None),
            series_number=number, series_description=_text(ds.get("SeriesDescription")), instance=_int(ds.get("InstanceNumber")),
            frames=max(1, min(_int(ds.get("NumberOfFrames")) or 1, 1_000_000)), studied_on=on,
            body_part=(_text(ds.get("BodyPartExamined")) or "").lower() or _text(ds.get("StudyDescription")),
            facility=_text(ds.get("InstitutionName")), ordered_by=_person_name(ds.get("ReferringPhysicianName")),
            name=name, birth=birth, age=_age(ds.get("PatientAge")),
        )
    except _Unreadable:
        raise
    except Exception as e:  # noqa: BLE001 - a stranger's file can fail any way at all; it costs this one file
        raise _Unreadable from e


def _modality_of(series_modalities) -> str:
    found = {_MODALITY.get((m or "").upper()) for m in series_modalities}
    return next((m for m in _RANK if m in found), "other")


def _same_who(a_name: str | None, a_birth: date | None, b_name: str | None, b_birth: date | None) -> bool:
    if a_birth and b_birth and a_birth != b_birth:
        return False
    a, b = set(name_parts(a_name)), set(name_parts(b_name))
    return a <= b or b <= a if a and b else not a and not b


# ---------------------------------------------------------------- filing


def _words(s: str | None) -> set[str]:
    return {w for w in re.findall(r"[^\W\d_]{3,}", (s or "").lower())}


def _matching_scan(db: Session, s: DicomStudy) -> ImagingStudy | None:
    """The scan already on this person's record that these pictures are of, if that's clear: the same day
    and type, only one such, not already showing other pictures, and not named as another part of the body.
    Anything less clear gets its own record: two records can be merged by eye, wrong pictures on a report can't."""
    if not s.studied_on:
        return None
    rows = list(db.scalars(select(ImagingStudy).where(ImagingStudy.person_id == s.person_id, ImagingStudy.studied_on == s.studied_on,
                                                      ImagingStudy.modality == s.modality)))
    if len(rows) != 1:
        return None
    row = rows[0]
    if db.scalar(select(DicomStudy.id).where(DicomStudy.imaging_study_id == row.id, DicomStudy.id != s.id).limit(1)):
        return None
    doc = db.get(Document, row.document_id) if row.document_id else None
    if doc and doc.person_check in ("mismatch", "unknown"):
        return None  # that report is itself waiting to be placed
    a, b = _words(row.body_part), _words(s.body_part)
    return None if a and b and not a & b else row


def _new_record(db: Session, s: DicomStudy) -> ImagingStudy:
    """A record for a person to check. It only says what's printed in the file, and until it's confirmed Ask doesn't know of it."""
    row = ImagingStudy(person_id=s.person_id, modality=s.modality, body_part=s.body_part, studied_on=s.studied_on, facility=s.facility,
                       ordered_by=s.ordered_by, status="pending", not_on_page=[])
    db.add(row)
    db.flush()
    return row


def file_study(db: Session, s: DicomStudy) -> bool:
    """Put pictures that are clearly this person's under a scan on their record. True if it was one already there."""
    row = _matching_scan(db, s)
    attached = row is not None
    if row and row.status == "pending":  # never into words someone has already confirmed
        row.body_part = row.body_part or s.body_part
        row.facility = row.facility or s.facility
        row.ordered_by = row.ordered_by or s.ordered_by
    s.imaging_study_id = (row or _new_record(db, s)).id
    return attached


def recheck_held(db: Session) -> None:
    """Someone's names or birth date changed, or a person was added: a held study may now fit."""
    from .pipeline import identify

    for s in db.scalars(select(DicomStudy).where(DicomStudy.imaging_study_id.is_(None))):
        identify(db, s, db.get(Person, s.person_id))
        if s.person_check == "match":
            file_study(db, s)


def place(db: Session, s: DicomStudy, person: Person) -> DicomStudy:
    """Someone said whose these are. Returns the study they're now in: if that person already has this one, the two
    become one. Files that end up unneeded are the caller's to forget."""
    from .pipeline import learn_name

    same = db.scalar(select(DicomStudy).where(DicomStudy.person_id == person.id, DicomStudy.study_uid == s.study_uid, DicomStudy.id != s.id))
    name = s.printed_name
    if same:
        _merge(db, s, same)
        s = same
    else:
        s.person_id = person.id
    s.person_check, s.person_hint = "match", None
    learn_name(person, name)
    if not s.imaging_study_id:
        file_study(db, s)
    return s


def _merge(db: Session, src: DicomStudy, into: DicomStudy) -> None:
    mine = {x.series_uid: x for x in db.scalars(select(DicomSeries).where(DicomSeries.study_id == into.id))}
    for series in list(db.scalars(select(DicomSeries).where(DicomSeries.study_id == src.id))):
        keep = mine.get(series.series_uid)
        if not keep:
            series.study_id = into.id
            continue
        have = set(db.scalars(select(DicomImage.sop_uid).where(DicomImage.series_id == keep.id)))
        for im in db.scalars(select(DicomImage).where(DicomImage.series_id == series.id)):
            if im.sop_uid not in have:
                im.series_id = keep.id
    db.flush()
    db.delete(src)
    db.flush()


def image_shas(db: Session, *, person_id: uuid.UUID | None = None, study_id: uuid.UUID | None = None) -> list[str]:
    q = select(DicomImage.sha256).join(DicomSeries, DicomSeries.id == DicomImage.series_id).join(DicomStudy, DicomStudy.id == DicomSeries.study_id)
    q = q.where(DicomStudy.person_id == person_id) if person_id else q.where(DicomStudy.id == study_id)
    return list(db.scalars(q))


def remove_study(db: Session, s: DicomStudy) -> None:
    """The study and, once nothing else uses them, its files. So they're out of later backups too."""
    shas = image_shas(db, study_id=s.id)
    db.delete(s)
    db.flush()
    storage.forget(db, shas)


def keep_pictures(db: Session, imaging_ids: list[uuid.UUID]) -> None:
    """A report is going, and the record it made with it. The pictures shown under that record weren't what was deleted."""
    if not imaging_ids:
        return
    for s in db.scalars(select(DicomStudy).where(DicomStudy.imaging_study_id.in_(imaging_ids))):
        s.imaging_study_id = _new_record(db, s).id
    db.flush()


def adopt_pictures(db: Session, report: ImagingStudy) -> None:
    """A scan's report has arrived after its pictures: one scan, so one record."""
    if not report.studied_on:
        return
    db.flush()
    bare = [r for r in db.scalars(select(ImagingStudy).where(ImagingStudy.person_id == report.person_id, ImagingStudy.studied_on == report.studied_on,
                                                             ImagingStudy.modality == report.modality, ImagingStudy.id != report.id,
                                                             ImagingStudy.document_id.is_(None)))
            if not (r.findings or r.impression or r.follow_up or r.my_understanding or r.doctor_said)]
    if len(bare) != 1:
        return
    held = list(db.scalars(select(DicomStudy).where(DicomStudy.imaging_study_id == bare[0].id)))
    if len(held) == 1:
        held[0].imaging_study_id = report.id
        db.flush()
        db.delete(bare[0])


def pictures_by_record(db: Session, person_id: uuid.UUID) -> dict[uuid.UUID, list[dict]]:
    """What's under each scan on a person's record, for its row on the Scans page."""
    rows = db.execute(select(DicomStudy.id, DicomStudy.imaging_study_id, func.count(DicomSeries.id.distinct()), func.count(DicomImage.id), func.coalesce(func.sum(DicomImage.frames), 0))
                      .join(DicomSeries, DicomSeries.study_id == DicomStudy.id).join(DicomImage, DicomImage.series_id == DicomSeries.id)
                      .where(DicomStudy.person_id == person_id, DicomStudy.imaging_study_id.is_not(None)).group_by(DicomStudy.id))
    out: dict[uuid.UUID, list[dict]] = {}
    for sid, imaging, series, images, frames in rows:
        out.setdefault(imaging, []).append({"id": str(sid), "series": series, "images": images, "frames": int(frames)})
    return out


def study_counts(db: Session, study_id: uuid.UUID) -> tuple[int, int]:
    series = db.scalar(select(func.count()).select_from(DicomSeries).where(DicomSeries.study_id == study_id)) or 0
    images = db.scalar(select(func.count()).select_from(DicomImage).join(DicomSeries, DicomSeries.id == DicomImage.series_id).where(DicomSeries.study_id == study_id)) or 0
    return series, images


def held_view(db: Session, s: DicomStudy) -> dict:
    series, images = study_counts(db, s.id)
    return {"id": str(s.id), "person_id": str(s.person_id), "modality_name": MODALITIES.get(s.modality, "Scan"), "body_part": s.body_part,
            "studied_on": s.studied_on.isoformat() if s.studied_on else None, "printed_name": s.printed_name,
            "printed_birth_date": s.printed_birth_date.isoformat() if s.printed_birth_date else None, "printed_age": s.printed_age,
            "person_check": s.person_check, "person_hint": s.person_hint, "series": series, "images": images}


# ---------------------------------------------------------------- reading an import


def folder_of(import_id: uuid.UUID) -> Path:
    return get_settings().incoming_dir / str(import_id)


def _check_disk(need: int = 0) -> None:
    if shutil.disk_usage(get_settings().data_dir).free < need + MIN_FREE_BYTES:
        raise DiskFull


class _Run:
    def __init__(self, db: Session, imp: ScanImport, person: Person):
        from .pipeline import _family

        self.db, self.imp, self.person = db, imp, person
        self.others = [p.id for p in _family(db, imp) if p.id != person.id]
        self.studies: dict[str, DicomStudy] = {}
        self.series: dict[tuple[uuid.UUID, str], DicomSeries] = {}
        self.sops: dict[uuid.UUID, set[str]] = {}
        self.touched: dict[uuid.UUID, Counter] = {}
        self.new: set[uuid.UUID] = set()
        self.counts: Counter = Counter()
        self.shas: set[str] = set()
        self.since_commit = 0

    def _study(self, h: Header) -> DicomStudy:
        from .pipeline import identify

        s = self.studies.get(h.study_uid)
        if s:
            return s
        s = self.db.scalar(select(DicomStudy).where(DicomStudy.person_id == self.person.id, DicomStudy.study_uid == h.study_uid))
        if not s and self.others:  # already said to be someone else's in this family: it goes on growing there
            s = self.db.scalar(select(DicomStudy).where(DicomStudy.person_id.in_(self.others), DicomStudy.study_uid == h.study_uid).limit(1))
        if not s:
            s = DicomStudy(person_id=self.person.id, study_uid=h.study_uid, uploaded_by=self.imp.uploaded_by, modality=_modality_of([h.modality]), body_part=h.body_part,
                           studied_on=h.studied_on, facility=h.facility, ordered_by=h.ordered_by, printed_name=h.name, printed_birth_date=h.birth, printed_age=h.age)
            identify(self.db, s, self.person)
            self.db.add(s)
            self.db.flush()
            self.new.add(s.id)
        self.studies[h.study_uid] = s
        return s

    def _series(self, s: DicomStudy, h: Header) -> DicomSeries:
        key = (s.id, h.series_uid)
        row = self.series.get(key)
        if not row:
            row = self.db.scalar(select(DicomSeries).where(DicomSeries.study_id == s.id, DicomSeries.series_uid == h.series_uid))
            if not row:
                row = DicomSeries(study_id=s.id, series_uid=h.series_uid, number=h.series_number, modality=h.modality, description=h.series_description)
                self.db.add(row)
                self.db.flush()
            self.series[key] = row
            self.sops[row.id] = set(self.db.scalars(select(DicomImage.sop_uid).where(DicomImage.series_id == row.id)))
        return row

    def read_file(self, path: Path) -> None:
        """One file that has the DICM marker."""
        try:
            h = read_header(path)
        except _Unreadable:
            self.counts["malformed"] += 1
            return
        if h.directory:
            return  # the CD's table of contents: not worth a note
        if not h.has_pixels:
            self.counts["no_pixels"] += 1
            return
        s = self._study(h)
        if not _same_who(s.printed_name, s.printed_birth_date, h.name, h.birth):
            self.counts["other_name"] += 1  # the same scan by its number, with someone else's name: it doesn't join them
            return
        series = self._series(s, h)
        known = self.sops[series.id]
        sha = None
        sop = h.sop_uid
        if not sop:  # no number of its own: its contents will do
            sha, size = storage.store_file(path)
            self.shas.add(sha)
            sop = "x" + sha[:40]
        tally = self.touched.setdefault(s.id, Counter())
        if sop in known:
            tally["known"] += 1
            self.imp.images_known += 1
            return
        if not sha:
            sha, size = storage.store_file(path)
            self.shas.add(sha)
        self.db.add(DicomImage(series_id=series.id, sop_uid=sop, sha256=sha, size=size, instance=h.instance, frames=h.frames))
        known.add(sop)
        tally["added"] += 1
        self.imp.images_added += 1
        self._maybe_commit()

    def _maybe_commit(self) -> None:
        self.since_commit += 1
        if self.since_commit >= COMMIT_EVERY:
            self.since_commit = 0
            self.db.commit()  # so the page shows it moving, and a restart picks up from here


def _zip_entries(path: Path) -> int | None:
    """How many members a ZIP says it has, from its last bytes. zipfile builds a list of all of them in memory on opening,
    and a few gigabytes of ZIP could hold a hundred million. None if it isn't readable as a ZIP."""
    size = path.stat().st_size
    with open(path, "rb") as f:
        f.seek(max(0, size - 66_000))
        tail = f.read()
        at = tail.rfind(b"PK\x05\x06")
        if at < 0 or len(tail) < at + 22:
            return None
        count = struct.unpack("<H", tail[at + 10:at + 12])[0]
        if count != 0xFFFF:
            return count
        z64 = tail.rfind(b"PK\x06\x06")
        if z64 < 0 or len(tail) < z64 + 40:
            return None  # far too many for a table of contents this far from the end to be anything we'd read
        return struct.unpack("<Q", tail[z64 + 32:z64 + 40])[0]


def _unzip_limit(zip_bytes: int) -> int:
    return min(zip_bytes * ZIP_RATIO + ZIP_ALLOWANCE, 4 * get_settings().scan_import_max_bytes)


def _read_zip(run: _Run, path: Path, work: Path) -> None:
    entries = _zip_entries(path)
    if entries is None:
        run.counts["bad_zip"] += 1
        return
    if entries > MAX_ZIP_MEMBERS:
        run.counts["huge_zip"] += 1
        return
    zip_bytes = path.stat().st_size
    limit = _unzip_limit(zip_bytes)
    try:
        z = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError, ValueError, NotImplementedError):
        run.counts["bad_zip"] += 1
        return
    with z:
        infos = z.infolist()
        if sum(i.file_size for i in infos) > limit:
            run.counts["huge_zip"] += 1
            return
        unpacked = 0
        tmp = work / "unpacking"
        for info in infos:
            run.imp.bytes_read += info.compress_size
            hidden = "__MACOSX" in info.filename or Path(info.filename).name.startswith(".")
            if info.is_dir() or hidden:
                continue
            if info.file_size < 132 or info.filename.lower().endswith(".pdf"):
                run.counts["pdf" if info.filename.lower().endswith(".pdf") else "other"] += 1
                continue
            if info.flag_bits & 0x1:
                run.counts["locked"] += 1
                continue
            try:
                _check_disk(info.file_size)
                with z.open(info) as src, open(tmp, "wb") as out:  # never at a path taken from the ZIP
                    head = src.read(132)
                    if not storage.is_dicom(head):
                        run.counts["pdf" if head[:4] == b"%PDF" else "other"] += 1
                        continue
                    out.write(head)
                    unpacked += len(head)
                    while chunk := src.read(1 << 20):
                        unpacked += len(chunk)
                        if unpacked > limit:
                            run.counts["huge_zip"] += 1
                            return
                        out.write(chunk)
            except (zipfile.BadZipFile, EOFError, OSError, RuntimeError, ValueError, NotImplementedError, zipfile.LargeZipFile) as e:
                if isinstance(e, OSError) and e.errno == 28:  # no space left
                    raise DiskFull from e
                run.counts["malformed"] += 1
                continue
            run.read_file(tmp)
            tmp.unlink(missing_ok=True)
        tmp.unlink(missing_ok=True)


NOTE_TEXT = {
    "no_pixels": ("{n} file had no pictures in it, such as a written report saved as a scan file, so it was left out.",
                  "{n} files had no pictures in them, such as a written report saved as a scan file, so they were left out."),
    "malformed": ("{n} file looked like a scan but couldn’t be read, so it was left out. The rest are fine.",
                  "{n} files looked like scans but couldn’t be read, so they were left out. The rest are fine."),
    "other_name": ("{n} image carried a different name from the rest of its scan, so it was left out.",
                   "{n} images carried a different name from the rest of their scan, so they were left out."),
    "pdf": ("There’s also a PDF on this disc. If it’s the report, upload it here too and its words are copied for you to check.",
            "There are also {n} PDFs on this disc. If one is the report, upload it here too and its words are copied for you to check."),
    "other": ("{n} other file wasn’t a scan, such as the viewer program on a CD. It was ignored.",
              "{n} other files weren’t scans, such as the viewer program on a CD. They were ignored."),
    "locked": ("{n} file in the ZIP has a password, so it couldn’t be read.", "{n} files in the ZIP have a password, so they couldn’t be read."),
    "bad_zip": ("A ZIP couldn’t be opened. It may be damaged, or still downloading when it was added.",) * 2,
    "huge_zip": ("A ZIP was left out, or only partly read, because it unpacks to far more than a scan CD holds.",) * 2,
}


def _notes(counts: Counter) -> list[str]:
    out = []
    for key, (one, many) in NOTE_TEXT.items():
        if n := counts.get(key):
            out.append((one if n == 1 else many).format(n=n))
    return out


def _backup_note(db: Session) -> str | None:
    """Scans make a backup big fast, and a passphrase backup has to fit in memory. Better to hear it now than from a failed backup."""
    from ..backup import PASSPHRASE_MAX

    conf = db.get(Setting, "backup")
    conf = conf.value if conf and isinstance(conf.value, dict) else {}
    if not conf.get("passphrase") or conf.get("recipient"):
        return None
    total = sum(f.stat().st_size for f in get_settings().files_dir.rglob("*") if f.is_file())
    if total <= PASSPHRASE_MAX:
        return None
    return "Your files are now too large to back up with a passphrase. Switch to an age key in Settings → Backups, or backups will stop."


def _finish(run: _Run) -> None:
    db, imp = run.db, run.imp
    db.flush()
    summary = []
    for sid, tally in run.touched.items():
        s = db.get(DicomStudy, sid)
        modalities = db.scalars(select(DicomSeries.modality).where(DicomSeries.study_id == sid))
        attached = False
        if sid in run.new:
            s.modality = _modality_of(modalities)
            if s.person_check == "match":
                attached = file_study(db, s)
        series, images = study_counts(db, sid)
        held = s.imaging_study_id is None
        elsewhere = db.get(Person, s.person_id).name if s.person_id != run.person.id else None
        summary.append({"study_id": str(sid), "imaging_id": str(s.imaging_study_id) if s.imaging_study_id else None, "modality_name": MODALITIES.get(s.modality, "Scan"), "body_part": s.body_part,
                        "studied_on": s.studied_on.isoformat() if s.studied_on else None, "series": series, "images": images, "added": tally["added"], "known": tally["known"],
                        "held": held, "attached": attached, "elsewhere": elsewhere})
    imp.studies = summary
    notes = _notes(run.counts)
    if not summary:
        notes.insert(0, "No scan images were found in these files.")
    if note := _backup_note(db):
        notes.append(note)
    imp.notes = notes


def run_import(db: Session, import_id: uuid.UUID) -> None:
    """The job. Reading again after a restart repeats nothing: what's filed is recognised by its numbers."""
    imp = db.get(ScanImport, import_id)
    folder = folder_of(import_id)
    if not imp or imp.status not in ("queued", "reading"):
        shutil.rmtree(folder, ignore_errors=True)
        return
    imp.status, imp.error, imp.bytes_read, imp.images_added, imp.images_known = "reading", None, 0, 0, 0
    db.commit()
    run = _Run(db, imp, db.get(Person, imp.person_id))
    work = Path(tempfile.mkdtemp(prefix="unpack-", dir=get_settings().incoming_dir))
    try:
        files = sorted(p for p in folder.iterdir() if p.is_file()) if folder.exists() else []
        for f in files:
            with open(f, "rb") as fh:
                head = fh.read(132)
            size = f.stat().st_size
            if head[:4] == b"PK\x03\x04" or head[:4] == b"PK\x05\x06":
                _read_zip(run, f, work)
            elif storage.is_dicom(head):
                _check_disk(size)
                run.read_file(f)
                imp.bytes_read += size
            else:
                run.counts["pdf" if head[:4] == b"%PDF" else "other"] += 1
                imp.bytes_read += size
            db.commit()
        _finish(run)
        imp.status = "done"
        db.commit()
    except DiskFull:
        _stopped(db, import_id, run, "The server’s disk is nearly full, so this import stopped. What was read so far is kept. Free some space and import again.")
    except Exception:
        log.exception("reading an import of scans failed")  # the exception text can hold what a file says: only the trace goes to the log
        _stopped(db, import_id, run, "Something went wrong while reading these files. What was read so far is kept. You can import them again: nothing is doubled.")
    finally:
        shutil.rmtree(work, ignore_errors=True)
        shutil.rmtree(folder, ignore_errors=True)


def _stopped(db: Session, import_id: uuid.UUID, run: _Run, message: str) -> None:
    db.rollback()
    imp = db.get(ScanImport, import_id)
    if not imp:  # the person was deleted while it read
        storage.forget(db, run.shas)
        db.commit()
        return
    try:
        _finish(run)
    except Exception:  # noqa: BLE001 - the words below matter more than the summary
        log.exception("summing up an import failed")
        db.rollback()
        imp = db.get(ScanImport, import_id)
    imp.status, imp.error = "failed", message
    db.commit()
    storage.forget(db, run.shas)  # any file stored just before the stop, that no image row got to refer to
    db.commit()


def give_up(db: Session, import_id: uuid.UUID) -> None:
    """It stopped the worker each time it ran."""
    imp = db.get(ScanImport, import_id)
    if imp:
        imp.status, imp.error = "failed", "Reading these files stopped TabberHealth’s background worker each time, so it was left unfinished."
    shutil.rmtree(folder_of(import_id), ignore_errors=True)


# ---------------------------------------------------------------- starting one, and tidying up


def zip_has_scans(data: bytes) -> bool:
    """Is this ZIP a scan disc? A look at the start of its first files is enough: a hospital's "download my
    record" ZIP is documents all through, and a disc is scans all through, around a program or two."""
    try:
        with zipfile.ZipFile(BytesIO(data)) as z:
            seen = 0
            for info in z.infolist():
                if info.is_dir() or info.file_size < 132 or info.flag_bits & 0x1:
                    continue
                seen += 1
                if seen > 300:
                    return False
                with z.open(info) as f:
                    if storage.is_dicom(f.read(132)):
                        return True
    except (zipfile.BadZipFile, OSError, ValueError, NotImplementedError, RuntimeError, EOFError):
        pass
    return False


def looks_like_scans(data: bytes) -> bool:
    return storage.is_dicom(data) or (data[:4] == b"PK\x03\x04" and zip_has_scans(data))


def import_bytes(db: Session, person_id: uuid.UUID, data: bytes, uploaded_by: uuid.UUID | None = None) -> ScanImport:
    """For scan files that arrived another way, such as the ordinary upload or the watched folder: they never become documents."""
    from ..jobs import enqueue

    imp = ScanImport(person_id=person_id, uploaded_by=uploaded_by, status="queued", bytes_in=len(data), studies=[], notes=[], bytes_read=0, images_added=0, images_known=0)
    db.add(imp)
    db.flush()
    folder = folder_of(imp.id)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "000000").write_bytes(data)
    enqueue(db, "import_scans", {"import_id": str(imp.id)})
    return imp


def clean_stale(db: Session) -> None:
    """Uploads someone walked away from, and what's left of an import whose person has gone."""
    root = get_settings().incoming_dir
    if not root.exists():
        return
    day_ago = datetime.now(UTC) - timedelta(days=1)
    for imp in db.scalars(select(ScanImport).where(ScanImport.status == "receiving", ScanImport.created_at < day_ago)):
        shutil.rmtree(folder_of(imp.id), ignore_errors=True)
        db.delete(imp)
    month_ago = datetime.now(UTC) - timedelta(days=30)
    for imp in db.scalars(select(ScanImport).where(ScanImport.status.in_(["done", "failed"]), ScanImport.created_at < month_ago)):
        db.delete(imp)
    db.commit()
    known = {str(i) for i in db.scalars(select(ScanImport.id))}
    for d in root.iterdir():
        if d.name not in known and time.time() - d.stat().st_mtime > 3600:
            shutil.rmtree(d, ignore_errors=True)
    os.makedirs(root, exist_ok=True)
