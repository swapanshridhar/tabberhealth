"""Made-up scan files, for the tests and for trying the viewer: never a real person's, never downloaded.

Each is drawn here with simple shapes and a number in the corner that changes from image to image, so
it's easy to see which one is on screen and that they're in order. The people are the made-up ones the
tests use.

    python -m tabberhealth.demo.scans DIR        # writes the set into DIR
    python -m tabberhealth.demo.scans --check    # makes the set and opens every image, as the viewer would
"""

from __future__ import annotations

import io
import struct
import sys
import zipfile
from datetime import date
from pathlib import Path

import numpy as np
from pydicom.dataset import Dataset, FileMetaDataset
from pydicom.encaps import encapsulate
from pydicom.uid import (
    UID,
    ExplicitVRLittleEndian,
    JPEGBaseline8Bit,
    JPEGLosslessSV1,
    RLELossless,
    generate_uid,
)

CT_IMAGE = UID("1.2.840.10008.5.1.4.1.1.2")
MR_IMAGE = UID("1.2.840.10008.5.1.4.1.1.4")
US_MULTIFRAME = UID("1.2.840.10008.5.1.4.1.1.3.1")
CR_IMAGE = UID("1.2.840.10008.5.1.4.1.1.1")
BASIC_TEXT_SR = UID("1.2.840.10008.5.1.4.1.1.88.11")

ALEX = ("EXAMPLE^ALEX", "19810214")
SAM = ("PLACEHOLDER^SAM", "19790523")
PAT = ("EXAMPLE^PAT", "19550101")  # someone else's name, for "whose scan is this?"


def _base(sop_class: UID, modality: str, who: tuple[str, str], on: date, study_uid: str, series_uid: str, number: int, instance: int,
          syntax: UID = ExplicitVRLittleEndian) -> Dataset:
    ds = Dataset()
    ds.file_meta = FileMetaDataset()
    ds.file_meta.MediaStorageSOPClassUID = sop_class
    ds.file_meta.MediaStorageSOPInstanceUID = generate_uid()
    ds.file_meta.TransferSyntaxUID = syntax
    ds.SOPClassUID = sop_class
    ds.SOPInstanceUID = ds.file_meta.MediaStorageSOPInstanceUID
    ds.StudyInstanceUID, ds.SeriesInstanceUID = study_uid, series_uid
    ds.Modality = modality
    ds.PatientName, ds.PatientBirthDate = who
    ds.PatientID = "MADE-UP-0001"
    ds.StudyTime, ds.StudyID, ds.AccessionNumber = "093000", "1", ""
    ds.StudyDate = ds.SeriesDate = on.strftime("%Y%m%d")
    ds.InstitutionName = "Example Imaging Centre"
    ds.ReferringPhysicianName = "DEMO^MORGAN^^DR"
    ds.SeriesNumber, ds.InstanceNumber = number, instance
    return ds


def _digit_mask(n: int, h: int, w: int) -> np.ndarray:
    """A crude number in the top left, from 3x5 blocks: it says which image this is."""
    glyphs = {"0": "111101101101111", "1": "010110010010111", "2": "111001111100111", "3": "111001111001111", "4": "101101111001001",
              "5": "111100111001111", "6": "111100111101111", "7": "111001001001001", "8": "111101111101111", "9": "111101111001111"}
    out = np.zeros((h, w), bool)
    s = max(1, h // 40)
    for k, ch in enumerate(str(n)):
        g = np.array([int(c) for c in glyphs[ch]], bool).reshape(5, 3)
        cell = np.kron(g, np.ones((s, s), bool))
        y, x = 2 * s, 2 * s + k * 4 * s
        out[y:y + cell.shape[0], x:x + cell.shape[1]] |= cell[: h - y, : w - x]
    return out


def _bytes(ds: Dataset) -> bytes:
    buf = io.BytesIO()
    ds.save_as(buf, enforce_file_format=True)
    return buf.getvalue()


def ct_series(who=ALEX, on=date(2026, 3, 12), slices: int = 8, size: int = 64, study_uid: str | None = None) -> list[Dataset]:
    """A CT of the chest in made-up Hounsfield units: signed 16-bit, stored = HU + 1024, outside the circle -2000."""
    study_uid = study_uid or generate_uid()
    series_uid = generate_uid()
    yy, xx = np.mgrid[:size, :size]
    r = np.hypot(yy - size / 2, xx - size / 2)
    out = []
    for i in range(slices):
        hu = np.full((size, size), -1000, np.int32)  # air
        hu[r < size * 0.42] = 40  # soft tissue
        hu[(r > size * 0.30) & (r < size * 0.34)] = 700  # a ring of bone
        hu[(r < size * 0.20) & (xx < size / 2)] = -800  # a lung
        stored = (hu + 1024).astype(np.int16)
        stored[r > size * 0.48] = -2000  # outside the scanner's circle: below zero, so it only reads right if signed
        stored[_digit_mask(i + 1, size, size)] = 1000 + 1024
        ds = _base(CT_IMAGE, "CT", who, on, study_uid, series_uid, 2, i + 1)
        ds.BodyPartExamined, ds.StudyDescription, ds.SeriesDescription = "CHEST", "CT CHEST WITHOUT CONTRAST", "AXIAL 5MM"
        ds.ImagePositionPatient = [0, 0, -5.0 * i]
        ds.ImageOrientationPatient = [1, 0, 0, 0, 1, 0]
        ds.PixelSpacing = [0.7, 0.7]
        ds.SamplesPerPixel, ds.PhotometricInterpretation = 1, "MONOCHROME2"
        ds.Rows = ds.Columns = size
        ds.BitsAllocated, ds.BitsStored, ds.HighBit, ds.PixelRepresentation = 16, 16, 15, 1
        ds.RescaleIntercept, ds.RescaleSlope, ds.RescaleType = -1024, 1, "HU"
        ds.WindowCenter, ds.WindowWidth = 40, 400
        ds.PixelData = stored.tobytes()
        out.append(ds)
    return out


def mr_series(who=ALEX, on=date(2026, 3, 12), images: int = 4, size: int = 48) -> list[Dataset]:
    """An MRI of a knee: unsigned, 12 of 16 bits used, and junk in the top bits that a viewer must ignore."""
    study_uid, series_uid = generate_uid(), generate_uid()
    yy, xx = np.mgrid[:size, :size]
    out = []
    for i in range(images):
        v = (np.hypot(yy - size / 2, xx - size / 3) < size / 4) * 2400 + 300
        v[_digit_mask(i + 1, size, size)] = 4000
        v = v.astype(np.uint16) | 0xF000 * (xx % 7 == 0)  # high bits set: an overlay left in by an old scanner
        ds = _base(MR_IMAGE, "MR", who, on, study_uid, series_uid, 1, i + 1)
        ds.BodyPartExamined, ds.SeriesDescription = "KNEE", "SAG PD"
        ds.SamplesPerPixel, ds.PhotometricInterpretation = 1, "MONOCHROME2"
        ds.Rows = ds.Columns = size
        ds.BitsAllocated, ds.BitsStored, ds.HighBit, ds.PixelRepresentation = 16, 12, 11, 0
        ds.WindowCenter, ds.WindowWidth = 1500, 3000
        ds.PixelData = v.astype(np.uint16).tobytes()
        out.append(ds)
    return out


def us_clip(who=ALEX, on=date(2026, 3, 12), frames: int = 6, h: int = 48, w: int = 64) -> Dataset:
    """An ultrasound clip: colour, 8 bits, many frames in one file."""
    ds = _base(US_MULTIFRAME, "US", who, on, generate_uid(), generate_uid(), 1, 1)
    ds.BodyPartExamined = "ABDOMEN"
    data = np.zeros((frames, h, w, 3), np.uint8)
    for f in range(frames):
        data[f, ..., 0] = 40
        data[f, h // 4: h // 2, (f * 8) % w: (f * 8) % w + 10] = (240, 200, 0)  # a block that moves across
        data[f][_digit_mask(f + 1, h, w)] = (255, 255, 255)
    ds.SamplesPerPixel, ds.PhotometricInterpretation, ds.PlanarConfiguration = 3, "RGB", 0
    ds.NumberOfFrames, ds.FrameTime, ds.FrameIncrementPointer = frames, 40, (0x0018, 0x1063)
    ds.Rows, ds.Columns = h, w
    ds.BitsAllocated, ds.BitsStored, ds.HighBit, ds.PixelRepresentation = 8, 8, 7, 0
    ds.PixelData = data.tobytes()
    return ds


def xray_jpeg(who=ALEX, on=date(2026, 1, 5), h: int = 80, w: int = 64) -> Dataset:
    """A chest X-ray stored as ordinary (lossy) JPEG, as many CDs do."""
    from PIL import Image

    img = np.full((h, w), 30, np.uint8)
    img[10:70, 8:28] = img[10:70, 36:56] = 150  # two lungs' worth of grey
    img[_digit_mask(7, h, w)] = 255
    buf = io.BytesIO()
    Image.fromarray(img).save(buf, format="JPEG", quality=95)
    ds = _base(CR_IMAGE, "CR", who, on, generate_uid(), generate_uid(), 1, 1, JPEGBaseline8Bit)
    ds.BodyPartExamined = "CHEST"
    ds.SamplesPerPixel, ds.PhotometricInterpretation = 1, "MONOCHROME2"
    ds.Rows, ds.Columns = h, w
    ds.BitsAllocated, ds.BitsStored, ds.HighBit, ds.PixelRepresentation = 8, 8, 7, 0
    ds.PixelData = encapsulate([buf.getvalue()])
    ds["PixelData"].VR = "OB"
    return ds


def lossless_jpeg(img: np.ndarray, bits: int) -> bytes:
    """JPEG lossless, first-order prediction (process 14, selection value 1): what most CT CDs use. Pillow can't
    write it, so this does, plainly; the viewer's decoder reading it back is the test."""
    h, w = img.shape
    x = img.astype(np.int64)
    pred = np.empty_like(x)
    pred[0, 0] = 1 << (bits - 1)
    pred[0, 1:] = x[0, :-1]
    pred[1:, 0] = x[:-1, 0]
    pred[1:, 1:] = x[1:, :-1]
    diff = ((x - pred + 32768) % 65536) - 32768
    codes = {ssss: (ssss, 5) for ssss in range(17)}  # every difference size gets a 5-bit code: 0..16
    bitbuf, nbits, out = 0, 0, bytearray()

    def put(value: int, n: int) -> None:
        nonlocal bitbuf, nbits
        bitbuf, nbits = (bitbuf << n) | (value & ((1 << n) - 1)), nbits + n
        while nbits >= 8:
            byte = (bitbuf >> (nbits - 8)) & 0xFF
            out.append(byte)
            if byte == 0xFF:
                out.append(0)
            nbits -= 8

    for d in diff.ravel().tolist():
        ssss = 0 if d == 0 else (16 if d == -32768 else abs(d).bit_length())
        code, n = codes[ssss]
        put(code, n)
        if 0 < ssss < 16:
            put(d if d > 0 else d - 1, ssss)
    if nbits:
        put((1 << (8 - nbits)) - 1, 8 - nbits)
    seg = lambda marker, body: struct.pack(">HH", marker, len(body) + 2) + body  # noqa: E731
    sof = seg(0xFFC3, struct.pack(">BHHB", bits, h, w, 1) + bytes([1, 0x11, 0]))
    counts = [0] * 16
    counts[4] = 17
    dht = seg(0xFFC4, bytes([0x00]) + bytes(counts) + bytes(range(17)))
    sos = seg(0xFFDA, bytes([1, 1, 0x00, 1, 0, 0]))
    return b"\xff\xd8" + sof + dht + sos + bytes(out) + b"\xff\xd9"


def ct_lossless(who=ALEX, on=date(2026, 3, 12), size: int = 64) -> Dataset:
    """One CT image compressed losslessly, 12 bits, with rescale: it must come out exactly as the uncompressed one would."""
    ds = ct_series(who, on, slices=1, size=size)[0]
    hu = np.frombuffer(ds.PixelData, np.int16).reshape(size, size).astype(np.int32)
    stored = np.clip(hu, 0, 4095).astype(np.uint16)  # unsigned 12-bit this time
    ds.file_meta.TransferSyntaxUID = JPEGLosslessSV1
    ds.BitsStored, ds.HighBit, ds.PixelRepresentation = 12, 11, 0
    ds.PixelData = encapsulate([lossless_jpeg(stored, 12)])
    ds["PixelData"].VR = "OB"
    ds.SeriesDescription = "LOSSLESS"
    return ds


def ct_rle(who=ALEX, on=date(2026, 3, 12)) -> Dataset:
    ds = ct_series(who, on, slices=1)[0]
    ds.compress(RLELossless)
    return ds


def structured_report(who=ALEX, on=date(2026, 3, 12), study_uid: str | None = None) -> Dataset:
    """A written report saved as a scan file: words only, no pixels."""
    ds = _base(BASIC_TEXT_SR, "SR", who, on, study_uid or generate_uid(), generate_uid(), 99, 1)
    ds.ContentDate, ds.ContentTime = on.strftime("%Y%m%d"), "100000"
    ds.ConceptNameCodeSequence = [Dataset()]
    ds.ConceptNameCodeSequence[0].CodeValue, ds.ConceptNameCodeSequence[0].CodingSchemeDesignator = "18748-4", "LN"
    ds.ConceptNameCodeSequence[0].CodeMeaning = "Diagnostic imaging report"
    ds.ValueType, ds.CompletionFlag, ds.VerificationFlag = "CONTAINER", "COMPLETE", "UNVERIFIED"
    item = Dataset()
    item.RelationshipType, item.ValueType, item.TextValue = "CONTAINS", "TEXT", "Made-up words: no findings."
    ds.ContentSequence = [item]
    return ds


def malformed() -> bytes:
    """The DICM marker, then nonsense: it must be left out with a note, and nothing else harmed."""
    return b"\0" * 128 + b"DICM" + b"\x02\x00\x10\x00UI\xff\x7f" + bytes(range(256)) * 4


def truncated(ds: Dataset) -> bytes:
    return _bytes(ds)[:300]


def cd(datasets: list[Dataset], extra: dict[str, bytes] | None = None) -> bytes:
    """A ZIP of a CD as a hospital burns it: a DICOMDIR, and the files in folders with no extensions."""
    from pydicom.fileset import FileSet

    fs = FileSet()
    for ds in datasets:
        fs.add(ds)
    with __import__("tempfile").TemporaryDirectory() as tmp:
        fs.write(tmp)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for p in sorted(Path(tmp).rglob("*")):
                if p.is_file():
                    z.write(p, str(p.relative_to(tmp)))
            for name, data in (extra or {}).items():
                z.writestr(name, data)
    return buf.getvalue()


def demo_set(who=ALEX) -> dict[str, bytes]:
    """Everything above, as files: what the browser tests import and --check opens."""
    ct = ct_series(who)
    study = ct[0].StudyInstanceUID
    return {
        "cd.zip": cd(ct + [structured_report(who, study_uid=study)], {"AUTORUN.INF": b"[autorun]\r\nopen=viewer.exe\r\n", "REPORT.PDF": b"%PDF-1.4 made up\n"}),
        "IM000001": _bytes(mr_series(who)[0]),
        "us-clip.dcm": _bytes(us_clip(who)),
        "xray-jpeg": _bytes(xray_jpeg(who)),
        "ct-lossless": _bytes(ct_lossless(who)),
        "ct-rle": _bytes(ct_rle(who)),
        "broken.dcm": malformed(),
        "someone-else.dcm": _bytes(ct_series(PAT, slices=1)[0]),
    }


def _check() -> int:
    """Open every image of the set the way the viewer does, in this install. For checking a built image."""
    import gzip
    import json
    import tempfile

    from ..ingest import dicom, scan_render

    bad = 0
    with tempfile.TemporaryDirectory() as tmp:
        files = []
        for name, data in demo_set().items():
            if name.endswith(".zip"):
                with zipfile.ZipFile(io.BytesIO(data)) as z:
                    for i, info in enumerate(z.infolist()):
                        p = Path(tmp) / f"{name}-{i}"
                        p.write_bytes(z.read(info))
                        files.append((f"{name}:{info.filename}", p))
            else:
                p = Path(tmp) / name
                p.write_bytes(data)
                files.append((name, p))
        for label, p in files:
            if not p.read_bytes()[128:132] == b"DICM":
                continue
            try:
                h = dicom.read_header(p)
            except Exception:  # noqa: BLE001
                print(f"{label}: not readable (expected only for broken.dcm)")
                bad += label != "broken.dcm"
                continue
            if not h.has_pixels:
                print(f"{label}: no pixels, left out")
                continue
            for f in range(h.frames):
                try:
                    body = gzip.decompress(scan_render.frame(p, f, 2048))
                    n = struct.unpack("<I", body[:4])[0]
                    meta = json.loads(body[8:8 + n])
                    print(f"{label} frame {f}: {meta['kind']} {meta['cols']}x{meta['rows']} slope {meta['slope']} intercept {meta['intercept']}")
                except scan_render.CantOpen as e:
                    print(f"{label} frame {f}: CAN'T OPEN: {e}")
                    bad += 1
    print("all opened" if not bad else f"{bad} problem(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        sys.exit(_check())
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for name, data in demo_set().items():
        (out / name).write_bytes(data)
    print(f"wrote {len(demo_set())} made-up scan files to {out}")
