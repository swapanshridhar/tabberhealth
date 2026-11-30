"""Scan files (DICOM): imported from a CD or a folder, filed on the right person, opened one picture at a time.

Every file here is made up by tabberhealth.demo.scans: made-up people, drawn shapes. Pixels and scan files go
to no AI, and only words a person has confirmed on a scan's record reach Ask."""

from __future__ import annotations

import io
import json
import re
import struct
import tarfile
import uuid
import zipfile
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
from sqlalchemy import func, select
from test_api import PASSWORD, run_jobs, setup_alex

from tabberhealth.ai.tools import Tools
from tabberhealth.config import get_settings
from tabberhealth.demo import scans as S
from tabberhealth.ingest import dicom, scan_render, storage
from tabberhealth.models import (
    Account,
    DicomImage,
    DicomSeries,
    DicomStudy,
    Document,
    ImagingStudy,
    Person,
    ScanImport,
)

ON = date(2026, 3, 12)


def b(ds) -> bytes:
    return S._bytes(ds)


def import_files(client, pid: str, files: list[bytes], chunk: int = 40_000) -> dict:
    """As the browser sends them: each file in pieces, then finish, then the worker reads them."""
    r = client.post(f"/api/people/{pid}/scan-imports")
    assert r.status_code == 200, r.text
    iid = r.json()["id"]
    for n, data in enumerate(files):
        for off in range(0, len(data), chunk):
            r = client.put(f"/api/people/{pid}/scan-imports/{iid}/files/{n}?offset={off}", content=data[off:off + chunk])
            assert r.status_code == 200, r.text
    assert client.post(f"/api/people/{pid}/scan-imports/{iid}/finish").status_code == 200
    run_jobs()
    return next(i for i in client.get(f"/api/people/{pid}/scans").json()["imports"] if i["id"] == iid)


def frame(client, pid: str, image_id: str, n: int = 0, max_edge: int = 2048) -> tuple[dict, np.ndarray]:
    r = client.get(f"/api/people/{pid}/scan-images/{image_id}/frames/{n}?max={max_edge}")
    assert r.status_code == 200, r.text
    assert r.headers["content-encoding"] == "gzip" and "private" in r.headers["cache-control"]
    body = r.content  # the client unzips it, as a browser does
    size = struct.unpack("<I", body[:4])[0]
    assert (8 + size) % 8 == 0
    meta = json.loads(body[8:8 + size])
    dtype = {"int16": "<i2", "uint16": "<u2", "uint8": "u1", "rgb8": "u1"}[meta["kind"]]
    arr = np.frombuffer(body[8 + size:], dtype)
    shape = (meta["rows"], meta["cols"], 3) if meta["kind"] == "rgb8" else (meta["rows"], meta["cols"])
    return meta, arr.reshape(shape)


def images_of(client, pid: str, study_id: str) -> list[dict]:
    st = client.get(f"/api/people/{pid}/scans/{study_id}").json()
    return [im for se in st["series"] for im in client.get(f"/api/people/{pid}/scans/{study_id}/series/{se['id']}").json()["images"]]


def add_mom(client) -> str:
    r = client.post("/api/people", json={"name": "Mom", "full_name": "Pat Example", "birth_date": "1955-01-01", "sex": "female", "my_role": "caregiver"})
    return r.json()["id"]


def viewer(client, new_client, pid: str, role: str = "viewer"):
    acc = client.post("/api/accounts", json={"email": "jamie@example.com", "name": "Jamie", "password": PASSWORD}).json()["id"]
    if role:
        assert client.put(f"/api/people/{pid}/access", json={"account_id": acc, "role": role}).status_code == 200
    c = new_client()
    assert c.post("/api/login", json={"email": "jamie@example.com", "password": PASSWORD}).status_code == 200
    return c


# ---------------------------------------------------------------- a CD


def test_a_cd_with_a_dicomdir_and_no_extensions_becomes_one_scan(client, db):
    pid = setup_alex(client)
    ct = S.ct_series(slices=8)
    cd = S.cd(ct + [S.structured_report(study_uid=ct[0].StudyInstanceUID)], {"AUTORUN.INF": b"[autorun]\r\n" * 20, "REPORT.PDF": b"%PDF-1.4 made up" * 20})
    names = zipfile.ZipFile(io.BytesIO(cd)).namelist()
    assert "DICOMDIR" in names and not any(n.endswith(".dcm") for n in names)
    imp = import_files(client, pid, [cd])
    assert imp["status"] == "done" and imp["images_added"] == 8
    [st] = imp["studies"]
    assert (st["modality_name"], st["body_part"], st["studied_on"], st["series"], st["images"], st["held"]) == ("CT scan", "chest", "2026-03-12", 1, 8, False)
    notes = " ".join(imp["notes"])
    assert "no pictures" in notes and "PDF" in notes and "viewer program" in notes  # the SR, the report, autorun

    [row] = client.get(f"/api/people/{pid}/imaging").json()["studies"]
    assert (row["modality"], row["body_part"], row["studied_on"], row["facility"], row["status"]) == ("ct", "chest", "2026-03-12", "Example Imaging Centre", "pending")
    assert row["ordered_by"] == "DEMO, MORGAN DR" and row["findings"] is None
    assert row["pictures"] == [{"id": row["pictures"][0]["id"], "series": 1, "images": 8, "frames": 8}]
    study = client.get(f"/api/people/{pid}/scans/{row['pictures'][0]['id']}").json()
    assert study["ct"] and study["series"][0]["description"] == "AXIAL 5MM"
    ims = images_of(client, pid, study["id"])
    assert len(ims) == 8
    # In order: the number drawn on slice 3 is lit where a 3 is.
    _, a = frame(client, pid, ims[2]["id"])
    assert a[S._digit_mask(3, 64, 64)].min() == 1000 + 1024

    # The same CD again doubles nothing.
    again = import_files(client, pid, [cd])
    assert again["images_added"] == 0 and again["images_known"] == 8 and again["studies"][0]["added"] == 0
    assert db.scalar(select(func.count()).select_from(DicomImage)) == 8
    assert db.scalar(select(func.count()).select_from(DicomStudy)) == 1
    assert len(client.get(f"/api/people/{pid}/imaging").json()["studies"]) == 1
    # Nothing left behind on its way in.
    assert not any(get_settings().incoming_dir.glob("*/*"))


def test_files_one_by_one_join_the_scan_already_there_and_a_missing_one_fills_in(client, db):
    pid = setup_alex(client)
    ct = S.ct_series(slices=6)
    import_files(client, pid, [b(x) for x in ct[:4]])
    imp = import_files(client, pid, [b(x) for x in ct])  # the rest, with the first four again
    assert (imp["images_added"], imp["images_known"]) == (2, 4)
    assert db.scalar(select(func.count()).select_from(DicomImage)) == 6
    assert db.scalar(select(func.count()).select_from(ImagingStudy)) == 1


# ---------------------------------------------------------------- filing on the right scan


def test_pictures_join_the_scan_on_file_when_date_and_type_clearly_match(client, db):
    pid = setup_alex(client)
    typed = client.post(f"/api/people/{pid}/imaging", json={"modality": "ct", "body_part": "Chest and abdomen", "studied_on": ON.isoformat(),
                                                             "facility": None, "ordered_by": None, "findings": None, "impression": "Clear.", "follow_up": None}).json()["study"]
    imp = import_files(client, pid, [b(x) for x in S.ct_series(slices=2)])
    assert imp["studies"][0]["attached"] and imp["studies"][0]["imaging_id"] == typed["id"]
    [row] = client.get(f"/api/people/{pid}/imaging").json()["studies"]
    assert row["id"] == typed["id"] and row["pictures"][0]["images"] == 2
    assert (row["status"], row["impression"], row["body_part"], row["facility"]) == ("confirmed", "Clear.", "Chest and abdomen", None)  # what someone confirmed isn't touched


@pytest.mark.parametrize("on_file", [
    [("ct", "knee", ON)],  # another part of the body
    [("ct", "chest", ON), ("ct", "chest", ON)],  # two of them: which?
    [("mri", "chest", ON)],  # another type
    [("ct", "chest", ON + timedelta(days=1))],  # another day
])
def test_anything_less_clear_gets_its_own_record(client, db, on_file):
    pid = setup_alex(client)
    for modality, part, on in on_file:
        client.post(f"/api/people/{pid}/imaging", json={"modality": modality, "body_part": part, "studied_on": on.isoformat(), "facility": None,
                                                         "ordered_by": None, "findings": None, "impression": None, "follow_up": None})
    imp = import_files(client, pid, [b(S.ct_series(slices=1)[0])])
    assert not imp["studies"][0]["attached"]
    assert len(client.get(f"/api/people/{pid}/imaging").json()["studies"]) == len(on_file) + 1


def test_a_report_after_its_pictures_makes_one_record(client, db):
    from test_imaging import _pdf

    pid = setup_alex(client)
    import_files(client, pid, [b(x) for x in S.ct_series(slices=2)])
    text = "Example Imaging Centre\nPatient: EXAMPLE, ALEX   DOB: 14/02/1981\nDate of study: 12/03/2026\nCT CHEST\n\nFINDINGS:\nMade-up findings.\n\nIMPRESSION:\nMade-up impression.\n"
    client.post(f"/api/people/{pid}/documents", files=[("files", ("ct.pdf", _pdf(text), "application/pdf"))])
    run_jobs()
    [row] = client.get(f"/api/people/{pid}/imaging").json()["studies"]
    assert row["document_id"] and row["impression"] == "Made-up impression." and row["pictures"][0]["images"] == 2
    # Deleting that report keeps the pictures, on a record of their own.
    client.delete(f"/api/documents/{row['document_id']}")
    [left] = client.get(f"/api/people/{pid}/imaging").json()["studies"]
    assert left["document_id"] is None and left["pictures"][0]["images"] == 2


# ---------------------------------------------------------------- whose it is


def test_someone_elses_name_waits_and_cant_be_opened_until_someone_chooses(client, db, new_client):
    pid = setup_alex(client)
    mom = add_mom(client)
    imp = import_files(client, pid, [b(x) for x in S.ct_series(S.PAT, slices=2)])
    assert imp["studies"][0]["held"]
    assert client.get(f"/api/people/{pid}/imaging").json()["studies"] == []  # on nobody's record yet
    [held] = client.get(f"/api/people/{pid}/scans").json()["held"]
    assert held["printed_name"] == "EXAMPLE, PAT" and held["person_check"] == "mismatch" and held["person_hint"]["suggest"] == [mom]
    assert client.get(f"/api/people/{pid}/scans/{held['id']}").status_code == 409
    image = db.scalar(select(DicomImage.id))
    assert client.get(f"/api/people/{pid}/scan-images/{image}/frames/0").status_code == 409
    assert client.get(f"/api/people/{pid}/today").json()["needs_review"]["scans_whose"] == [{"id": held["id"], "printed_name": "EXAMPLE, PAT"}]
    assert [s["id"] for s in client.get("/api/review").json()["scans"]] == [held["id"]]
    # A viewer of Alex's record isn't shown it at all.
    jamie = viewer(client, new_client, pid)
    assert jamie.get(f"/api/people/{pid}/scans").json()["held"] == []
    assert jamie.get(f"/api/people/{pid}/today").json()["needs_review"]["scans_whose"] == []
    assert jamie.post(f"/api/people/{pid}/scans/{held['id']}/place", json={"person_id": pid}).status_code == 404

    r = client.post(f"/api/people/{pid}/scans/{held['id']}/place", json={"person_id": mom})
    assert r.status_code == 200 and r.json()["person_id"] == mom
    [row] = client.get(f"/api/people/{mom}/imaging").json()["studies"]
    assert row["pictures"][0]["images"] == 2
    frame(client, mom, str(image))
    assert client.get(f"/api/people/{pid}/scan-images/{image}/frames/0").status_code == 404  # not Alex's


def test_the_same_study_again_goes_where_it_was_filed(client, db):
    pid = setup_alex(client)
    mom = add_mom(client)
    files = [b(x) for x in S.ct_series(S.PAT, slices=2)]
    import_files(client, pid, files)
    held = client.get(f"/api/people/{pid}/scans").json()["held"]
    client.post(f"/api/people/{pid}/scans/{held[0]['id']}/place", json={"person_id": mom})
    again = import_files(client, pid, files)
    assert again["images_known"] == 2 and again["studies"][0]["elsewhere"] == "Mom" and not again["studies"][0]["held"]
    assert db.scalar(select(func.count()).select_from(DicomImage)) == 2


def test_a_held_scan_is_filed_when_the_persons_names_change(client, db):
    pid = setup_alex(client)
    import_files(client, pid, [b(S.ct_series(("EXAMPLE^ALEXANDER", "19810214"), slices=1)[0])])
    assert client.get(f"/api/people/{pid}/scans").json()["held"]
    client.patch(f"/api/people/{pid}", json={"other_names": ["Alexander Example"]})
    assert client.get(f"/api/people/{pid}/scans").json()["held"] == []
    assert client.get(f"/api/people/{pid}/imaging").json()["studies"][0]["pictures"]


def test_an_image_with_another_name_doesnt_join_a_study(client, db):
    pid = setup_alex(client)
    ct = S.ct_series(slices=2)
    odd = S.ct_series(S.PAT, slices=1)[0]
    odd.StudyInstanceUID, odd.SeriesInstanceUID = ct[0].StudyInstanceUID, ct[0].SeriesInstanceUID
    imp = import_files(client, pid, [b(x) for x in ct] + [b(odd)])
    assert imp["images_added"] == 2 and "different name" in " ".join(imp["notes"])


# ---------------------------------------------------------------- pixels


def test_signed_ct_with_rescale_and_its_own_window(client, db):
    pid = setup_alex(client)
    import_files(client, pid, [b(S.ct_series(slices=1)[0])])
    [im] = images_of(client, pid, str(db.scalar(select(DicomStudy.id))))
    meta, a = frame(client, pid, im["id"])
    assert (meta["kind"], meta["slope"], meta["intercept"], meta["windows"], meta["invert"]) == ("int16", 1.0, -1024.0, [[40.0, 400.0]], False)
    hu = a.astype(int) * meta["slope"] + meta["intercept"]
    assert hu[32, 32] == 40 and hu[0, 0] == -2000 - 1024  # outside the circle stays below zero: read as signed
    assert hu[32, int(32 + 64 * 0.32)] == 700  # the ring of bone
    assert meta["aspect"] == 1.0


def test_mri_ignores_bits_above_bits_stored(client, db):
    pid = setup_alex(client)
    import_files(client, pid, [b(S.mr_series(images=1)[0])])
    [im] = images_of(client, pid, str(db.scalar(select(DicomStudy.id))))
    meta, a = frame(client, pid, im["id"])
    assert meta["kind"] == "uint16" and a.max() <= 4095 and a.max() == 4000


def test_an_rgb_ultrasound_clip_opens_frame_by_frame(client, db):
    pid = setup_alex(client)
    imp = import_files(client, pid, [b(S.us_clip(frames=6))])
    assert imp["studies"][0]["modality_name"] == "Ultrasound"
    [im] = images_of(client, pid, imp["studies"][0]["study_id"])
    assert im["frames"] == 6
    meta, a = frame(client, pid, im["id"], 3)
    assert meta["kind"] == "rgb8" and a.shape == (48, 64, 3) and meta["frame_ms"] == 40
    assert tuple(a[18, 24 + 2]) == (240, 200, 0)  # the moving block is where frame 4 put it
    assert client.get(f"/api/people/{pid}/scan-images/{im['id']}/frames/6").status_code == 404


@pytest.mark.parametrize("make,exact", [(S.ct_lossless, True), (S.ct_rle, True), (S.xray_jpeg, False)])
def test_compressed_files(client, db, make, exact):
    pid = setup_alex(client)
    ds = make()
    import_files(client, pid, [b(ds)])
    [im] = images_of(client, pid, str(db.scalar(select(DicomStudy.id))))
    meta, a = frame(client, pid, im["id"])
    if make is S.xray_jpeg:
        assert meta["kind"] == "uint8" and abs(int(a[40, 16]) - 150) <= 4 and abs(int(a[40, 31]) - 30) <= 4  # lossy, so close
    else:
        want = S.ct_series(slices=1)[0]
        hu = np.frombuffer(want.PixelData, np.int16).reshape(64, 64).astype(int)
        got = a.astype(int)
        assert exact and (got == (np.clip(hu, 0, 4095) if make is S.ct_lossless else hu)).all()


def test_a_big_image_is_sent_smaller_for_a_small_screen(client, db):
    pid = setup_alex(client)
    import_files(client, pid, [b(S.ct_series(slices=1, size=256)[0])])
    [im] = images_of(client, pid, str(db.scalar(select(DicomStudy.id))))
    meta, a = frame(client, pid, im["id"], max_edge=100)
    assert a.shape == (85, 85) and meta["shrunk"] and (meta["orig_rows"], meta["orig_cols"]) == (256, 256)


def test_a_file_that_cant_be_decoded_says_so_and_the_rest_still_open(client, db):
    pid = setup_alex(client)
    ct = S.ct_series(slices=3)
    whole = b(ct[1])
    cut = whole[: len(whole) - 3000]  # the pixels end early
    imp = import_files(client, pid, [b(ct[0]), cut, b(ct[2])])
    assert imp["images_added"] == 3
    ims = images_of(client, pid, imp["studies"][0]["study_id"])
    r = client.get(f"/api/people/{pid}/scan-images/{ims[1]['id']}/frames/0")
    assert r.status_code == 422 and "other images still can" in r.json()["detail"]
    frame(client, pid, ims[0]["id"])
    frame(client, pid, ims[2]["id"])


def test_a_helper_that_hangs_or_dies_costs_one_picture(client, db, monkeypatch):
    pid = setup_alex(client)
    import_files(client, pid, [b(S.ct_series(slices=1)[0])])
    [im] = images_of(client, pid, str(db.scalar(select(DicomStudy.id))))
    monkeypatch.setattr(scan_render, "TIMEOUT_SECONDS", 0.0001)
    assert client.get(f"/api/people/{pid}/scan-images/{im['id']}/frames/0").status_code == 422
    monkeypatch.setattr(scan_render, "TIMEOUT_SECONDS", 45.0)
    frame(client, pid, im["id"])
    with scan_render._idle_lock:
        for h in scan_render._idle:
            h.proc.kill()  # as if it crashed while idle
    frame(client, pid, im["id"])


# ---------------------------------------------------------------- bad input


def _nested(depth: int) -> bytes:
    """A file of sequences inside sequences, thousands deep."""
    meta = S._bytes(S.structured_report())[:132]
    body = b""
    for _ in range(depth):
        body += struct.pack("<HH2sHI", 0x0040, 0xA730, b"SQ", 0, 0xFFFFFFFF) + struct.pack("<HHI", 0xFFFE, 0xE000, 0xFFFFFFFF)
    return meta + body


@pytest.mark.parametrize("data", [S.malformed(), S._bytes(S.ct_series(slices=1)[0])[:300], b"\0" * 128 + b"DICM", _nested(5000)],
                         ids=["nonsense", "cut short", "marker only", "deep"])
def test_malformed_files_are_left_out_with_a_note(client, db, data):
    pid = setup_alex(client)
    imp = import_files(client, pid, [data, b(S.ct_series(slices=1)[0])])
    assert imp["status"] == "done" and imp["images_added"] == 1
    assert "left out" in " ".join(imp["notes"])


def test_a_deflated_file_isnt_unpacked(client, db):
    ds = S.ct_series(slices=1)[0]
    ds.file_meta.TransferSyntaxUID = "1.2.840.10008.1.2.1.99"
    raw = b"\0" * 128 + b"DICM" + S._bytes(ds)[132:]
    pid = setup_alex(client)
    imp = import_files(client, pid, [raw])
    assert imp["images_added"] == 0 and "couldn’t be read" in " ".join(imp["notes"])


def test_a_zip_bomb_and_a_zip_with_too_many_members(client, db, monkeypatch):
    pid = setup_alex(client)
    one = b(S.ct_series(slices=1)[0])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("IM1", one)
        z.writestr("IM2", one[:132] + b"\0" * 20_000_000)  # 20 MB that zips to almost nothing
    monkeypatch.setattr(dicom, "ZIP_ALLOWANCE", 0)
    imp = import_files(client, pid, [buf.getvalue()])
    assert "unpacks to far more" in " ".join(imp["notes"])
    assert db.scalar(select(func.count()).select_from(DicomImage)) == 0  # declared sizes are over the limit: none of it read

    monkeypatch.setattr(dicom, "MAX_ZIP_MEMBERS", 1)
    monkeypatch.setattr(dicom, "ZIP_ALLOWANCE", 1_000_000_000)
    imp = import_files(client, pid, [buf.getvalue()])
    assert "unpacks to far more" in " ".join(imp["notes"]) and imp["images_added"] == 0


def test_a_zip_that_lies_about_a_size_costs_that_file(client, db):
    """Sizes in a ZIP are only what it says: one that says less than it holds gives that much, fails its check, and is left out."""
    pid = setup_alex(client)
    one = b(S.ct_series(slices=1)[0])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        z.writestr("IM1", one)
        z.writestr("IM2", b(S.ct_series(slices=1)[0]))
    data = bytearray(buf.getvalue())
    for sig, at in ((b"PK\x03\x04", 22), (b"PK\x01\x02", 24)):  # the first member's size, in its local header and in the directory
        i = data.find(sig)
        data[i + at:i + at + 4] = struct.pack("<I", 1000)
    imp = import_files(client, pid, [bytes(data)])
    assert imp["status"] == "done" and imp["images_added"] == 1 and "couldn’t be read" in " ".join(imp["notes"])


def test_names_in_a_zip_are_never_paths(client, db):
    pid = setup_alex(client)
    one = b(S.ct_series(slices=1)[0])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("../../../../outside.dcm", one)
        z.writestr("/etc/also-outside", one[:0] + b(S.ct_series(slices=1)[0]))
    data_dir = get_settings().data_dir
    before = set(data_dir.parent.rglob("*outside*"))
    imp = import_files(client, pid, [buf.getvalue()])
    assert imp["images_added"] == 2
    assert set(data_dir.parent.rglob("*outside*")) == before and not Path("/etc/also-outside").exists()
    for sha in db.scalars(select(DicomImage.sha256)):
        assert storage.path_for(sha).exists()


def test_a_broken_zip_and_a_file_that_isnt_a_scan(client, db):
    pid = setup_alex(client)
    imp = import_files(client, pid, [b"PK\x03\x04" + b"\0" * 400, b"just some words, not a scan" * 10])
    assert imp["status"] == "done" and imp["images_added"] == 0
    notes = " ".join(imp["notes"])
    assert "No scan images were found" in notes and "couldn’t be opened" in notes and "wasn’t a scan" in notes


# ---------------------------------------------------------------- receiving


def test_receiving_in_pieces_carries_on_after_a_dropped_connection(client, db):
    pid = setup_alex(client)
    iid = client.post(f"/api/people/{pid}/scan-imports").json()["id"]
    data = b(S.ct_series(slices=1)[0])
    url = f"/api/people/{pid}/scan-imports/{iid}/files/0"
    assert client.put(f"{url}?offset=0", content=data[:1000]).json() == {"offset": 1000}
    r = client.put(f"{url}?offset=0", content=data[:1000])  # the phone didn't hear back and sends it again
    assert r.status_code == 409 and r.json()["offset"] == 1000
    assert client.put(f"{url}?offset=1000", content=data[1000:]).status_code == 200
    assert db.get(ScanImport, uuid.UUID(iid)).bytes_in == len(data)
    assert client.post(f"/api/people/{pid}/scan-imports/{iid}/finish").json()["status"] == "queued"
    assert client.put(f"{url}?offset={len(data)}", content=b"more").status_code == 409  # it's started: no more pieces
    run_jobs()
    assert db.scalar(select(func.count()).select_from(DicomImage)) == 1


def test_the_size_limits(client, db, monkeypatch):
    pid = setup_alex(client)
    iid = client.post(f"/api/people/{pid}/scan-imports").json()["id"]
    monkeypatch.setattr(get_settings(), "scan_import_max_bytes", 5000)
    r = client.put(f"/api/people/{pid}/scan-imports/{iid}/files/0?offset=0", content=b"x" * 6000)
    assert r.status_code == 413 and "up to 5e-06 GB" in r.json()["detail"]
    monkeypatch.setattr(dicom, "CHUNK_MAX", 100)
    assert client.put(f"/api/people/{pid}/scan-imports/{iid}/files/1?offset=0", content=b"x" * 200).status_code == 413
    assert client.post(f"/api/people/{pid}/scan-imports/{iid}/finish").status_code == 422  # nothing in it
    assert client.put(f"/api/people/{pid}/scan-imports/{iid}/files/{dicom.MAX_FILES}?offset=0", content=b"x").status_code == 422


def test_a_full_disk_stops_an_upload_and_an_import_plainly(client, db, monkeypatch):
    pid = setup_alex(client)
    iid = client.post(f"/api/people/{pid}/scan-imports").json()["id"]
    real = dicom.MIN_FREE_BYTES
    monkeypatch.setattr(dicom, "MIN_FREE_BYTES", 10**18)
    r = client.put(f"/api/people/{pid}/scan-imports/{iid}/files/0?offset=0", content=b"x" * 100)
    assert r.status_code == 507 and "disk is nearly full" in r.json()["detail"]
    monkeypatch.setattr(dicom, "MIN_FREE_BYTES", real)
    client.put(f"/api/people/{pid}/scan-imports/{iid}/files/0?offset=0", content=b(S.ct_series(slices=1)[0]))
    client.post(f"/api/people/{pid}/scan-imports/{iid}/finish")
    monkeypatch.setattr(dicom, "MIN_FREE_BYTES", 10**18)
    run_jobs()
    imp = client.get(f"/api/people/{pid}/scans").json()["imports"][0]
    assert imp["status"] == "failed" and "disk is nearly full" in imp["error"]


def test_a_dicom_file_through_the_ordinary_upload_is_never_a_document(client, db):
    pid = setup_alex(client)
    one = b(S.ct_series(slices=1)[0])
    disguised = one[:0] + b"%PDF-1.4" + one[8:]  # the preamble can hold anything, even the start of a PDF
    cd = S.cd(S.ct_series(slices=2))
    r = client.post(f"/api/people/{pid}/documents", files=[("files", ("scan.pdf", disguised, "application/pdf")), ("files", ("disc.zip", cd, "application/zip"))])
    assert r.json()["added"] == [] and all("Scans page" in s["reason"] for s in r.json()["skipped"])
    run_jobs()
    assert db.scalar(select(func.count()).select_from(Document)) == 0
    assert db.scalar(select(func.count()).select_from(DicomImage)) == 3


def test_the_watched_folder_imports_scan_files_as_scans(client, db, monkeypatch, tmp_path):
    import os
    import time

    from tabberhealth import worker

    pid = setup_alex(client)
    folder = tmp_path / "Alex"
    folder.mkdir()
    f = folder / "IM0001"
    f.write_bytes(b(S.ct_series(slices=1)[0]))
    os.utime(f, (time.time() - 60, time.time() - 60))
    monkeypatch.setattr(get_settings(), "watch_dir", tmp_path)
    worker.scan_watch_folder(db)
    run_jobs()
    assert db.scalar(select(func.count()).select_from(Document)) == 0
    assert db.scalar(select(func.count()).select_from(DicomImage)) == 1
    assert client.get(f"/api/people/{pid}/imaging").json()["studies"][0]["pictures"]


def test_an_upload_left_unfinished_is_cleared_after_a_day(client, db):
    pid = setup_alex(client)
    iid = client.post(f"/api/people/{pid}/scan-imports").json()["id"]
    client.put(f"/api/people/{pid}/scan-imports/{iid}/files/0?offset=0", content=b"partial")
    imp = db.get(ScanImport, uuid.UUID(iid))
    imp.created_at = datetime.now(UTC) - timedelta(days=2)
    db.commit()
    dicom.clean_stale(db)
    assert db.get(ScanImport, imp.id) is None and not dicom.folder_of(imp.id).exists()


# ---------------------------------------------------------------- who may do what


def test_viewers_look_and_nothing_else(client, db, new_client):
    pid = setup_alex(client)
    imp = import_files(client, pid, [b(x) for x in S.ct_series(slices=2)])
    sid = imp["studies"][0]["study_id"]
    started = client.post(f"/api/people/{pid}/scan-imports").json()["id"]
    jamie = viewer(client, new_client, pid)
    ims = images_of(jamie, pid, sid)
    frame(jamie, pid, ims[0]["id"])
    assert jamie.get(f"/api/people/{pid}/scans").json()["imports"] == []
    for method, url, body in [("post", f"/api/people/{pid}/scan-imports", None), ("put", f"/api/people/{pid}/scan-imports/{started}/files/0?offset=0", b"x"),
                              ("post", f"/api/people/{pid}/scan-imports/{started}/finish", None), ("delete", f"/api/people/{pid}/scan-imports/{imp['id']}", None),
                              ("post", f"/api/people/{pid}/scans/{sid}/place", {"person_id": pid}), ("delete", f"/api/people/{pid}/scans/{sid}", None),
                              ("delete", f"/api/people/{pid}/imaging/{imp['studies'][0]['imaging_id']}", None)]:
        kw = {"content": body} if isinstance(body, bytes) else {"json": body} if body else {}
        assert getattr(jamie, method)(url, **kw).status_code == 404, url
    assert len(images_of(client, pid, sid)) == 2


def test_no_grant_no_pictures(client, db, new_client):
    pid = setup_alex(client)
    imp = import_files(client, pid, [b(S.ct_series(slices=1)[0])])
    sid = imp["studies"][0]["study_id"]
    [im] = images_of(client, pid, sid)
    stranger = viewer(client, new_client, pid, role="")
    for url in (f"/api/people/{pid}/scans", f"/api/people/{pid}/scans/{sid}", f"/api/people/{pid}/scan-images/{im['id']}/frames/0"):
        assert stranger.get(url).status_code == 404, url
    # Someone who can see another person can't reach Alex's pictures through that person's address.
    mom = add_mom(client)
    jamie_acc = db.scalar(select(Account.id).where(Account.email == "jamie@example.com"))
    client.put(f"/api/people/{mom}/access", json={"account_id": str(jamie_acc), "role": "viewer"})
    assert stranger.get(f"/api/people/{mom}/scan-images/{im['id']}/frames/0").status_code == 404
    assert stranger.get(f"/api/people/{mom}/scans/{sid}").status_code == 404
    assert client.get("/api/people/00000000-0000-0000-0000-000000000000/scan-images/" + im["id"] + "/frames/0").status_code == 404


# ---------------------------------------------------------------- deleting, and backups


def test_deleting_the_pictures_deletes_their_files(client, db):
    pid = setup_alex(client)
    imp = import_files(client, pid, [b(x) for x in S.ct_series(slices=2)])
    shas = list(db.scalars(select(DicomImage.sha256)))
    assert all(storage.path_for(s).exists() for s in shas)
    assert client.delete(f"/api/people/{pid}/scans/{imp['studies'][0]['study_id']}").status_code == 200
    assert not any(storage.path_for(s).exists() for s in shas)
    assert client.get(f"/api/people/{pid}/imaging").json()["studies"] == []  # the record they made had nothing else on it


def test_deleting_a_scan_deletes_its_pictures_but_not_a_file_something_else_uses(client, db):
    pid = setup_alex(client)
    one = b(S.ct_series(slices=1)[0])
    imp = import_files(client, pid, [one])
    sha = db.scalar(select(DicomImage.sha256))
    db.add(Document(person_id=uuid.UUID(pid), sha256=sha, filename="kept.bin", mime="application/octet-stream", size=1, status="done"))
    db.commit()
    assert client.delete(f"/api/people/{pid}/imaging/{imp['studies'][0]['imaging_id']}").status_code == 200
    assert db.scalar(select(func.count()).select_from(DicomImage)) == 0 and storage.path_for(sha).exists()


def test_deleting_a_person_deletes_their_scans_and_anything_on_its_way_in(client, db):
    pid = setup_alex(client)
    mom = add_mom(client)
    import_files(client, mom, [b(x) for x in S.ct_series(S.PAT, slices=2)])
    shas = list(db.scalars(select(DicomImage.sha256)))
    iid = client.post(f"/api/people/{mom}/scan-imports").json()["id"]
    client.put(f"/api/people/{mom}/scan-imports/{iid}/files/0?offset=0", content=b"on its way")
    assert client.delete(f"/api/people/{mom}").status_code == 200
    assert not any(storage.path_for(s).exists() for s in shas)
    assert not dicom.folder_of(uuid.UUID(iid)).exists()
    assert db.scalar(select(func.count()).select_from(DicomStudy)) == 0 and db.scalar(select(func.count()).select_from(DicomSeries)) == 0
    assert client.get(f"/api/people/{pid}/imaging").status_code == 200


def test_scan_files_are_in_the_backup(client, db, tmp_path, monkeypatch):
    import pyrage
    from test_worker import _fake_pg_dump

    from tabberhealth.backup import run_backup, save_backup_settings

    _fake_pg_dump(monkeypatch)
    pid = setup_alex(client)
    import_files(client, pid, [b(S.ct_series(slices=1)[0])])
    sha = db.scalar(select(DicomImage.sha256))
    ident = pyrage.x25519.Identity.generate()
    save_backup_settings(db, {"recipient": str(ident.to_public())})
    out = run_backup(db)
    assert out["ok"], out
    tar = tmp_path / "b.tar"
    pyrage.decrypt_file(str(get_settings().backup_dir / out["name"]), str(tar), [ident])
    with tarfile.open(tar) as t:
        names = t.getnames()
    assert f"files/{sha[:2]}/{sha}" in names and not any(n.startswith("incoming") for n in names)


def test_a_passphrase_backup_too_big_for_memory_is_said_at_import(client, db, monkeypatch):
    from tabberhealth import backup

    pid = setup_alex(client)
    backup.save_backup_settings(db, {"passphrase": "a made-up passphrase"})
    monkeypatch.setattr(backup, "PASSPHRASE_MAX", 10)
    imp = import_files(client, pid, [b(S.ct_series(slices=1)[0])])
    assert "age key" in " ".join(imp["notes"])


# ---------------------------------------------------------------- never to an AI


def test_scan_files_and_pixels_go_to_no_ai(client, db, monkeypatch):
    """With an AI set up, importing, choosing whose, looking, and the ordinary upload of a scan file never use it;
    and Ask sees a scan's words only once a person has confirmed its record, never the name in the file."""
    from tabberhealth.ai import llm as L
    from tabberhealth.ai.llm import save_config
    from tabberhealth.ingest import extract, pipeline

    pid = setup_alex(client)
    save_config(db, {"base_url": "http://fake-ai.local/v1", "model": "fake-7b", "supports_vision": True})
    db.commit()

    def refuse(*a, **k):
        raise AssertionError("an AI was used")

    for target, name in [(L.LLM, "__init__"), (L.LLM, "chat"), (L.LLM, "json"), (extract, "extract_image"), (extract, "extract_text"), (pipeline, "_process_report")]:
        monkeypatch.setattr(target, name, refuse)
    ct = S.ct_series(("EXAMPLE^ALEX", "19810214"), slices=2)
    ct[0].StudyDescription = ct[1].StudyDescription = "ZEBRA-WORD"
    for x in ct:
        del x.BodyPartExamined
    import_files(client, pid, [b(x) for x in ct] + [S.cd([S.us_clip()])])
    import_files(client, pid, [b(S.ct_series(S.PAT, slices=1)[0])])
    client.post(f"/api/people/{pid}/documents", files=[("files", ("x.pdf", b(S.mr_series(images=1)[0]), "application/pdf"))])
    run_jobs()
    [held] = client.get(f"/api/people/{pid}/scans").json()["held"]
    client.post(f"/api/people/{pid}/scans/{held['id']}/place", json={"person_id": pid})
    rows = client.get(f"/api/people/{pid}/imaging").json()["studies"]
    for row in rows:
        for p in row["pictures"]:
            for im in images_of(client, pid, p["id"]):
                frame(client, pid, im["id"])

    person = db.get(Person, uuid.UUID(pid))
    tools = Tools(db, person, sensitive=True)
    assert tools.run("imaging", {})["studies"] == [] and tools.scans_on_file() == []  # nothing confirmed yet
    ct_row = next(r for r in rows if r["body_part"] == "ZEBRA-WORD")
    client.post(f"/api/people/{pid}/imaging/{ct_row['id']}/confirm")
    said = json.dumps(tools.run("imaging", {})) + json.dumps(tools.scans_on_file()) + json.dumps(tools.run("search_documents", {"query": "example pat"}))
    assert "ZEBRA-WORD" in said  # the words someone confirmed
    for never in ("EXAMPLE, PAT", "EXAMPLE^", "PLACEHOLDER", "1981-02-14", "19810214", "MADE-UP-0001", "DICM", "pixel", ct[0].SOPInstanceUID):
        assert never not in said, never


def test_the_scan_code_imports_nothing_from_the_ai():
    root = Path(__file__).parent.parent / "tabberhealth"
    for f in ("ingest/dicom.py", "ingest/scan_render.py", "api/scans.py", "demo/scans.py"):
        src = (root / f).read_text()
        assert not re.search(r"^\s*(from|import)\s+\S*\bai\b", src, re.M) and not re.search(r"\bllm\b", src, re.I), f
    for f in (root / "ai").glob("*.py"):
        src = f.read_text()
        assert not any(w in src for w in ("Dicom", "dicom", "scan_render", "scan_import")), f


def test_an_imports_summary_follows_what_happened_since(client, db):
    pid = setup_alex(client)
    mom = add_mom(client)
    import_files(client, pid, [b(S.ct_series(S.PAT, slices=1)[0])])
    [held] = client.get(f"/api/people/{pid}/scans").json()["held"]
    client.post(f"/api/people/{pid}/scans/{held['id']}/place", json={"person_id": mom})
    [st] = client.get(f"/api/people/{pid}/scans").json()["imports"][0]["studies"]
    assert not st["held"] and st["elsewhere"] == "Mom"
    client.delete(f"/api/people/{mom}/scans/{held['id']}")
    assert client.get(f"/api/people/{pid}/scans").json()["imports"][0]["studies"] == []


# ---------------------------------------------------------------- memory: a long clip on a small server


def _long_clip(path: Path, frames: int = 300, h: int = 600, w: int = 800, jpeg: bool = False) -> None:
    """A made-up clip, 300 frames of 600 x 800 colour: 432 MB uncompressed. Written frame by frame, so the
    test itself never holds it. Frame 150 is the only red one."""
    from pydicom.encaps import itemize_frame
    from pydicom.uid import JPEGBaseline8Bit

    ds = S.us_clip(frames=1, h=h, w=w)
    ds.NumberOfFrames = frames
    del ds.PixelData
    if jpeg:
        from PIL import Image

        ds.file_meta.TransferSyntaxUID = JPEGBaseline8Bit
        ds.PhotometricInterpretation = "YBR_FULL_422"

        def enc(rgb):
            buf = io.BytesIO()
            Image.fromarray(np.full((h, w, 3), rgb, np.uint8)).save(buf, "JPEG", quality=90)
            return buf.getvalue()

        grey, red = enc((60, 60, 60)), enc((220, 20, 20))
    with open(path, "wb") as f:
        f.write(S._bytes(ds))
        if jpeg:  # no offset table, one fragment per frame: found by its place among the fragments
            f.write(struct.pack("<HH2sHI", 0x7FE0, 0x0010, b"OB", 0, 0xFFFFFFFF) + struct.pack("<HHI", 0xFFFE, 0xE000, 0))
            for n in range(frames):
                f.write(b"".join(itemize_frame(red if n == 150 else grey)))
            f.write(struct.pack("<HHI", 0xFFFE, 0xE0DD, 0))
        else:
            f.write(struct.pack("<HH2sHI", 0x7FE0, 0x0010, b"OB", 0, frames * h * w * 3))
            grey_frame = np.full((h, w, 3), 60, np.uint8).tobytes()
            for n in range(frames):
                f.write(np.full((h, w, 3), (220, 20, 20), np.uint8).tobytes() if n == 150 else grey_frame)


def _peak_mb(path: Path, index: int) -> tuple[float, tuple]:
    """Render one frame in a fresh process, as the helper does, and report that process's peak memory."""
    import subprocess
    import sys

    code = ("import resource, sys, gzip, json, struct\n"
            "from tabberhealth.ingest.scan_render import _render\n"
            f"body = gzip.decompress(_render({str(path)!r}, {index}, 2048, 1 << 30))\n"
            "n = struct.unpack('<I', body[:4])[0]; meta = json.loads(body[8:8 + n]); px = body[8 + n:8 + n + 3]\n"
            "peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss\n"
            "print(peak / (1 << 20) if sys.platform == 'darwin' else peak / 1024, meta['rows'], meta['cols'], *px)\n")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.split()
    return float(out[0]), (int(out[1]), int(out[2]), tuple(int(x) for x in out[3:]))


@pytest.mark.parametrize("jpeg", [False, True], ids=["uncompressed", "jpeg"])
def test_a_frame_of_a_long_clip_is_read_alone_and_stays_well_under_the_cap(tmp_path, jpeg):
    small = tmp_path / "small"
    small.write_bytes(b(S.us_clip(frames=2, h=8, w=8)))
    clip = tmp_path / "clip"
    _long_clip(clip, jpeg=jpeg)
    base, _ = _peak_mb(small, 1)
    peak, (rows, cols, first) = _peak_mb(clip, 150)
    print(f"\npeak memory for frame 150 of a 432 MB clip ({'JPEG' if jpeg else 'uncompressed'}): {peak:.0f} MB, against {base:.0f} MB for an 8x8 image")
    assert (rows, cols) == (600, 800)
    assert first[0] > 200 and first[1] < 60  # the red frame, so the right one
    # One frame is 1.4 MB: what it adds must be nowhere near the clip's 432 MB. The libraries alone take 50 MB on a Mac
    # and nearly 300 on CI's Linux, so the whole process is held only to half the decoder's 1 GB cap.
    assert peak - base < 60 and peak < 1024 / 2


def test_a_clip_stored_as_one_block_is_refused_plainly(tmp_path):
    from PIL import Image
    from pydicom.encaps import encapsulate
    from pydicom.uid import JPEGBaseline8Bit

    ds = S.us_clip(frames=3)
    parts = []
    for v in (10, 120, 240):
        buf = io.BytesIO()
        Image.fromarray(np.full((48, 64, 3), v, np.uint8)).save(buf, "JPEG")
        parts.append(buf.getvalue())
    ds.file_meta.TransferSyntaxUID, ds.PhotometricInterpretation = JPEGBaseline8Bit, "YBR_FULL_422"
    ds.PixelData = encapsulate([b"".join(parts)], has_bot=False)
    ds["PixelData"].VR = "OB"
    p = tmp_path / "one-block"
    p.write_bytes(b(ds))
    with pytest.raises(scan_render.CantOpen) as e:
        scan_render.frame(p, 1, 2048)
    assert e.value.code == "clip" and str(e.value) == "This clip is too large to show here. The other images still open."
    for kind in ({}, {"fragments_per_frame": 2}):  # with frames findable, it opens
        ds.PixelData = encapsulate(parts, has_bot=False, **kind)
        p.write_bytes(b(ds))
        assert scan_render.frame(p, 1, 2048)


def test_one_decoder_with_a_1_gb_ceiling_by_default(monkeypatch):
    s = get_settings()
    assert (s.scan_decoders, s.scan_decoder_memory_mb) == (1, 1024)
    assert scan_render.memory_bytes() == 1 << 30
    h = scan_render._Helper()
    try:
        assert h.proc.args[-1] == str(1 << 30)
    finally:
        h.kill()


def test_a_scan_file_shared_or_sent_from_a_phone_is_never_a_document(client, new_client, db, monkeypatch):
    """Phone capture (/api/reports, the share target and camera) and a phone's key (/api/phone/reports) take a scan's
    own files the way the upload sheet does: to Scans, checked by the name in them, and never to the report reader."""
    from tabberhealth.ingest import extract, pipeline

    def refuse(*a, **k):
        raise AssertionError("a scan file reached the report reader")

    for target, name in [(extract, "extract_image"), (extract, "extract_text"), (pipeline, "_process_report")]:
        monkeypatch.setattr(target, name, refuse)
    pid = setup_alex(client)
    one, cd = b(S.ct_series(slices=1)[0]), S.cd(S.ct_series(slices=2))
    r = client.post("/api/reports", files=[("files", ("photo.jpg", one, "image/jpeg")), ("files", ("disc.zip", cd, "application/zip"))], data={"source": "share"})
    assert r.status_code == 200, r.text
    assert all("being added to Alex’s scans" in s["reason"] for s in r.json()["skipped"])
    token = client.post("/api/phone-keys", json={"name": "made-up phone"}).json()["token"]
    r = new_client().post("/api/phone/reports", headers={"Authorization": f"Bearer {token}"}, files=[("files", ("IM0001", b(S.mr_series(images=1)[0]), "application/octet-stream"))])
    assert r.status_code == 200 and r.text == "TabberHealth has it. Today will show anything to check."
    run_jobs()
    assert db.scalar(select(func.count()).select_from(Document)) == 0
    assert db.scalar(select(func.count()).select_from(DicomImage)) == 4
    assert {s["modality"] for s in client.get(f"/api/people/{pid}/imaging").json()["studies"]} == {"ct", "mri"}
    # Someone else's scan from a phone waits, like any other.
    client.post("/api/reports", files=[("files", ("x", b(S.ct_series(S.PAT, slices=1)[0]), "application/octet-stream"))], data={"source": "camera"})
    run_jobs()
    assert client.get(f"/api/people/{pid}/scans").json()["held"]
