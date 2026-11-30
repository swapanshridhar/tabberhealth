"""Where each reading came from, by name: the connection ("Example Health", "Wyze scale"), the export file, or who
typed it in; and readings filed before that was kept, named once from what the server still has."""

from __future__ import annotations

import json
import uuid

from sqlalchemy import select
from test_api import setup_alex

from fake_sources import obs
from tabberhealth.ingest import pipeline, storage
from tabberhealth.models import Connection, Document, Setting, Vital


def test_typed_in_says_who(client):
    pid = setup_alex(client)
    v = client.post(f"/api/people/{pid}/vitals", json={"metric": "weight", "value": 80, "unit": "kg"}).json()
    assert v["source"] == "manual" and v["origin"] == "Alex"


def test_a_hospital_download_is_named_for_its_hospital():
    assert pipeline.origin_of(Document(source="smart", filename="Example Health 2026-01-15 0930.json")) == "Example Health"
    assert pipeline.origin_of(Document(source="smart", filename="Example General Hospital 2026-01-14.json")) == "Example General Hospital"
    assert pipeline.origin_of(Document(source="upload", filename="export.zip")) == "export.zip"


def test_earlier_readings_are_named_once_from_what_the_server_kept(client, db):
    pid = uuid.UUID(setup_alex(client))
    bundle = {"resourceType": "Bundle", "type": "collection", "entry": [
        {"resource": obs("w1", "29463-7", "Body weight", 81.5, "kg", "2026-03-04T12:05:00Z", category="vital-signs")}]}
    data = json.dumps(bundle).encode()
    sha = storage.store(data)
    db.add(Document(person_id=pid, sha256=sha, filename="Example Health 2026-01-15 0930.json", mime="application/fhir+json",
                    size=len(data), source="smart", kind="record", status="done"))
    from datetime import UTC, datetime

    hospital = Vital(person_id=pid, metric="weight", value=81.5, unit="kg", at=datetime(2026, 3, 4, 12, 5, tzinfo=UTC), source="smart")
    scale = Vital(person_id=pid, metric="weight", value=80.9, unit="kg", at=datetime(2026, 4, 12, 17, 0, tzinfo=UTC), source="wyze")
    typed = Vital(person_id=pid, metric="weight", value=80.0, unit="kg", at=datetime(2026, 5, 1, 8, 0, tzinfo=UTC), source="manual")
    db.add_all([hospital, scale, typed,
                Connection(person_id=pid, service="wyze", base_url="https://wyze.example.com", name="Wyze scale", status="on")])
    db.commit()

    assert pipeline.name_vital_origins(db) == 2
    db.expire_all()
    assert (hospital.origin, scale.origin, typed.origin) == ("Example Health", "Wyze scale", None)
    assert db.get(Setting, pipeline.ORIGINS_KEY).value["done"]
    assert pipeline.name_vital_origins(db) == 0  # once
    assert len(db.scalars(select(Vital)).all()) == 3
