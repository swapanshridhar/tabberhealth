"""Two readings against each other: paired by day (a lab test with the nearest reading a few days either side), a
pattern told only with enough pairs, and always the caution."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

from test_api import setup_alex

from tabberhealth import correlate
from tabberhealth.models import LabResult, Vital


def _vitals(db, pid, metric, values, unit, start=date(2026, 9, 1), value2=None):
    for i, v in enumerate(values):
        db.add(Vital(person_id=uuid.UUID(pid), metric=metric, value=v, value2=value2[i] if value2 else None, unit=unit,
                     at=datetime.combine(start + timedelta(days=i), datetime.min.time(), UTC) + timedelta(hours=14)))
    db.commit()


def test_two_body_readings_by_day_with_the_pattern_in_words(client, db):
    pid = setup_alex(client)
    _vitals(db, pid, "weight", [80, 81, 82, 83, 84, 85, 86, 87], "kg")
    _vitals(db, pid, "bp", [120, 122, 124, 126, 128, 130, 132, 134], "mmHg", value2=[90, 89, 88, 87, 86, 85, 84, 83])
    opts = {o["key"]: o for o in client.get(f"/api/people/{pid}/correlate/options").json()["options"]}
    assert {"vital:weight", "vital:bp", "vital:bp_low"} <= set(opts)
    out = client.get(f"/api/people/{pid}/correlate", params={"x": "vital:weight", "y": "vital:bp"}).json()
    assert out["n"] == 8 and out["rho"] == 1.0 and out["pattern"] == "up_strong" and out["near_days"] == 0
    assert out["words"] == "When one was higher, the other was mostly higher too."
    assert "don’t show that one causes the other" in out["caution"]
    low = client.get(f"/api/people/{pid}/correlate", params={"x": "vital:weight", "y": "vital:bp_low"}).json()
    assert low["pattern"] == "down_strong" and low["pairs"][0] == {"date": "2026-09-01", "other_date": "2026-09-01", "x": 80, "y": 90}


def test_a_lab_test_pairs_with_the_nearest_reading_and_too_few_says_so(client, db):
    pid = setup_alex(client)
    _vitals(db, pid, "weight", [176.4, 178.6], "lb", start=date(2026, 9, 1))  # in pounds: kept in kg for the plot
    _vitals(db, pid, "weight", [81.0], "kg", start=date(2026, 9, 20))
    for on, v in ((date(2026, 9, 3), 130), (date(2026, 9, 10), 140), (date(2026, 9, 21), 150)):
        db.add(LabResult(person_id=uuid.UUID(pid), analyte="ldl", printed_name="LDL", value=v, unit="mg/dL", value_std=v,
                         unit_std="mg/dL", collected_on=on, status="confirmed"))
    db.commit()
    out = client.get(f"/api/people/{pid}/correlate", params={"x": "lab:ldl", "y": "vital:weight"}).json()
    # 3 Sept with the weighing two days before; 10 Sept has nothing near enough; 21 Sept with the day before
    assert [(p["date"], p["other_date"], p["x"], p["y"]) for p in out["pairs"]] == [
        ("2026-09-03", "2026-09-02", 130, 81.01), ("2026-09-21", "2026-09-20", 150, 81.0)]
    assert out["near_days"] == correlate.NEAR_DAYS and out["rho"] is None and out["pattern"] == "few"
    assert out["words"] == "Only 2 pairs: too few to say whether these move together."


def test_nothing_to_plot_and_who_may_see(client, new_client, db):
    pid = setup_alex(client)
    assert client.get(f"/api/people/{pid}/correlate", params={"x": "vital:weight", "y": "vital:bp"}).status_code == 404
    assert client.get(f"/api/people/{pid}/correlate", params={"x": "vital:password", "y": "lab:../x"}).status_code == 404
    assert new_client().get(f"/api/people/{pid}/correlate/options").status_code in (401, 403)
