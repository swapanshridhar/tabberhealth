"""Content-addressed file storage under data_dir/files."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

from ..config import get_settings


def path_for(sha: str) -> Path:
    return get_settings().files_dir / sha[:2] / sha


def store(data: bytes) -> str:
    sha = hashlib.sha256(data).hexdigest()
    p = path_for(sha)
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_bytes(data)
        tmp.rename(p)
    return sha


def store_file(src: Path) -> tuple[str, int]:
    """A file already on this disk joins the store without being read into memory or copied: scan
    files can be gigabytes. The caller still has `src` afterwards, and removes it."""
    h = hashlib.sha256()
    size = 0
    with open(src, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
            size += len(chunk)
    sha = h.hexdigest()
    p = path_for(sha)
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.link(src, p)
        except FileExistsError:
            pass  # stored by someone else in the meantime
    return sha, size


def read(sha: str) -> bytes:
    return path_for(sha).read_bytes()


def _kept(db, shas: list[str]) -> set[str]:
    """Which of these files a report, a paper, a scan image or someone's photo still uses."""
    from sqlalchemy import select

    from ..models import DicomImage, Document, PaperFile, Person

    return (set(db.scalars(select(Document.sha256).where(Document.sha256.in_(shas))))
            | set(db.scalars(select(DicomImage.sha256).where(DicomImage.sha256.in_(shas))))
            | set(db.scalars(select(PaperFile.sha256).where(PaperFile.sha256.in_(shas))))
            | set(db.scalars(select(Person.photo_sha256).where(Person.photo_sha256.in_(shas)))))


def in_use(db, sha: str) -> bool:
    return sha in _kept(db, [sha])


def forget(db, shas) -> None:
    """Delete stored files nothing refers to any more (a report, a paper, a scan image, a photo), so a deleted one
    is really gone (and out of later backups). Call after the delete is flushed."""
    wanted = sorted({s for s in shas if s})
    for i in range(0, len(wanted), 1000):  # a CD can be tens of thousands of files
        part = wanted[i:i + 1000]
        kept = _kept(db, part)
        for sha in part:
            if sha not in kept:
                path_for(sha).unlink(missing_ok=True)


def is_dicom(head: bytes) -> bool:
    """A DICOM file says so at byte 128, whatever it's called."""
    return head[128:132] == b"DICM"


SQLITE = "application/x-sqlite3"


def sniff_mime(data: bytes, filename: str) -> str:
    if is_dicom(data):  # first: the 128 bytes before the marker can hold anything, even the start of a PDF
        return "application/dicom"
    head = data[:16]
    name = filename.lower()
    if head.startswith(b"%PDF"):
        return "application/pdf"
    if head == b"SQLite format 3\x00":
        return SQLITE
    if head.startswith(b"PK\x03\x04"):
        return "application/zip"
    if head.startswith(b"\x89PNG"):
        return "image/png"
    if head[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head[:4] in (b"II*\x00", b"MM\x00*"):
        return "image/tiff"
    if head[4:8] == b"ftyp" and head[8:12] in (b"heic", b"heix", b"hevc", b"heim", b"heis", b"mif1", b"msf1"):
        return "image/heic"
    if name.endswith((".heic", ".heif")):
        return "image/heic"
    if name.endswith(".csv"):
        return "text/csv"
    stripped = data[:200].removeprefix(b"\xef\xbb\xbf").lstrip()
    if stripped.startswith(b"<"):
        return "application/xml"
    if stripped.startswith((b"{", b"[")):
        return "application/json"
    return "application/octet-stream"
