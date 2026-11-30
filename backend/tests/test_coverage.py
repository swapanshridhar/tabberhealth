"""Coverage and care, on a person's Profile and always on: insurance cards read on this server from their pictures (by
rules, never an AI) and kept as a history, several in force at once; a primary care doctor and the others they see,
also a history; their own contact details and pharmacy; and all of it where it's needed (the emergency card, a visit's
prep sheet, the Summary)."""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select
from test_api import setup_alex
from test_paperwork import add, day, on, png, read_all

from tabberhealth.ingest import card, pdf
from tabberhealth.models import Paper

FRONT = """UnitedHealthcare
Choice Plus
Subscriber: ALEX EXAMPLE
Member ID: 912345678
Group Number: 704512
Payer ID 87726
RxBIN: 610279  RxPCN: 9999  Rx Grp: UHEALTH
PCP $25  Specialist $50
Urgent Care $75  ER $250
Effective Date: 01/01/2026"""
BACK = """Member Services: 1-866-555-0100
For Providers: (877) 555-0199"""


def test_reading_a_card_by_its_labels():
    got = card.read([FRONT, BACK])
    assert got == {"insurer": "UnitedHealthcare", "plan": "Choice Plus", "subscriber_name": "ALEX EXAMPLE", "member_id": "912345678",
                   "group_number": "704512", "payer_id": "87726", "rx_bin": "610279", "rx_pcn": "9999", "rx_group": "UHEALTH",
                   "copay_pcp": "$25", "copay_specialist": "$50", "copay_urgent": "$75", "copay_er": "$250",
                   "phone": "866-555-0100", "provider_phone": "877-555-0199", "coverage": "medical", "effective": "2026-01-01"}
    assert card.read(["Delta Dental PPO", "Member ID 123456789"])["coverage"] == "dental"
    assert "member_id" not in card.read(["Member ID: see back"])  # a label and a word isn't an id
    assert card.read(["9123 4567 8901 2345"]) == {"coverage": "medical"}  # a number with no label isn't guessed at


def _cards(monkeypatch, texts: list[str]):
    it = iter(texts)
    monkeypatch.setattr(pdf, "tesseract_available", lambda: True)
    monkeypatch.setattr(pdf, "ocr_image", lambda _png: next(it))


def test_a_card_is_read_kept_as_a_history_and_reachable_with_paperwork_off(client, db, monkeypatch):
    pid = setup_alex(client)
    assert client.get("/api/me").json()["sections"] == []  # Paperwork is off
    _cards(monkeypatch, [FRONT, BACK])
    r = add(client, pid, files=[("front.png", png(1)), ("back.png", png(2))], title="Insurance card", dated_on=date.today().isoformat(), coverage="medical")
    assert r.status_code == 200, r.text
    assert r.json()["reading"] is True
    read_all(db)
    got = client.get(f"/api/people/{pid}/paperwork?kind=insurance").json()["papers"][0]
    assert got["member_id"] == "912345678" and got["rx_bin"] == "610279" and got["copay_er"] == "$250"
    assert got["title"] == "UnitedHealthcare medical card" and got["dated_on"] == "2026-01-01"  # the card's own effective date
    assert got["details_to_check"] is True and "member_id" in got["read_fields"] and "dated_on" in got["read_fields"]
    assert client.get(f"/api/people/{pid}/paperwork/{got['id']}/files/1/preview.png").status_code == 200
    assert client.get(f"/api/people/{pid}/paperwork").status_code == 403  # the rest of Paperwork is still off

    fixed = client.patch(f"/api/people/{pid}/paperwork/{got['id']}", json={"group_number": "704513"}).json()
    assert fixed["group_number"] == "704513" and fixed["details_to_check"] is False  # corrected by hand is checked

    # A second plan alongside, then a new medical card that replaces the first: the old one stays, ended.
    _cards(monkeypatch, ["Delta Dental PPO\nMember ID 555000111"])
    dental = add(client, pid, title="Insurance card", dated_on="2025-06-01", coverage="dental").json()
    read_all(db)
    _cards(monkeypatch, ["Aetna Open Access\nMember ID W998877665"])
    new = add(client, pid, files=[("aetna.png", png(3))], title="Insurance card", dated_on=day(0), coverage="medical", replaces=got["id"]).json()
    read_all(db)
    cards = {c["title"]: c for c in client.get(f"/api/people/{pid}/paperwork?kind=insurance").json()["papers"]}
    assert cards["UnitedHealthcare medical card"]["expires_on"] == day(-1) and cards["UnitedHealthcare medical card"]["standing"] == "expired"
    assert cards["Aetna medical card"]["standing"] == "active" and cards["Delta Dental dental card"]["standing"] == "active"
    assert new["id"] in {c["id"] for c in cards.values()} and dental["id"] in {c["id"] for c in cards.values()}

    summary = client.get(f"/api/people/{pid}/summary").json()["glance"]
    assert [c["insurer"] for c in summary["insurance"]] == ["Aetna", "Delta Dental"]  # in force today, medical first
    db.expire_all()
    assert len(db.scalars(select(Paper)).all()) == 3


def test_typed_details_are_never_replaced_by_what_was_read(client, db, monkeypatch):
    pid = setup_alex(client)
    _cards(monkeypatch, [FRONT])
    made = add(client, pid, title="My card", member_id="TYPED-1", dated_on="2025-03-01").json()
    read_all(db)
    got = client.get(f"/api/people/{pid}/paperwork?kind=insurance").json()["papers"][0]
    assert got["member_id"] == "TYPED-1" and "member_id" not in got["read_fields"]
    assert got["dated_on"] == "2025-03-01" and got["title"] == "My card"  # a date and title someone chose stay
    assert client.patch(f"/api/people/{pid}/paperwork/{made['id']}", json={"checked": True}).json()["details_to_check"] is False


def test_a_primary_care_doctor_and_the_others_are_a_history(client, db):
    pid = setup_alex(client)
    P = f"/api/people/{pid}/care"
    first = client.post(P, json={"role": "primary_care", "name": "Dr Morgan Demo", "practice": "Example Family Medicine",
                                 "phone": "555-0100", "since": "2020-05-01"}).json()
    assert first["ended"] is None
    client.post(P, json={"role": "dentist", "name": "Dr Riley Demo", "since": "2019-01-01"})
    second = client.post(P, json={"role": "primary_care", "name": "Dr Casey Demo", "since": "2026-02-01"}).json()
    assert second["ended"]["name"] == "Dr Morgan Demo" and second["ended"]["until"] == "2026-01-31"
    got = client.get(P).json()
    assert [(c["name"], c["current"]) for c in got["providers"]] == [("Dr Casey Demo", True), ("Dr Riley Demo", True), ("Dr Morgan Demo", False)]
    assert got["roles"]["primary_care"] == "Primary care doctor"
    assert client.post(P, json={"role": "eye", "name": "Dr X", "since": "2026-01-02", "until": "2026-01-01"}).status_code == 422

    contact = client.put(f"{P}/contact", json={"home_address": "1 Made-up Road", "pharmacy_name": "Example Pharmacy", "pharmacy_phone": "555-0111"}).json()
    assert contact["home_address"] == "1 Made-up Road" and contact["phone"] is None
    assert client.put(f"{P}/contact", json={"home_address": ""}).json()["home_address"] is None  # an empty value clears it

    e = client.get(f"/api/people/{pid}/emergency").json()
    assert e["primary_care"]["name"] == "Dr Casey Demo" and e["pharmacy"]["name"] == "Example Pharmacy"
    v = client.post(f"/api/people/{pid}/visits", json={"at": f"{date.today() + timedelta(days=3)}T10:00:00+00:00", "provider": "Dr Casey Demo"}).json()
    prep = client.get(f"/api/people/{pid}/visits/{v['id']}/prep").json()
    assert prep["coverage"]["primary_care"]["name"] == "Dr Casey Demo" and prep["coverage"]["pharmacy"]["phone"] == "555-0111"
    assert client.get(f"/api/people/{pid}/summary").json()["glance"]["primary_care"]["name"] == "Dr Casey Demo"

    assert client.delete(f"{P}/{first['provider']['id']}").json()["ok"]
    assert len(client.get(P).json()["providers"]) == 2


def test_on_the_emergency_card_with_paperwork_off(client, db, monkeypatch):
    pid = setup_alex(client)
    _cards(monkeypatch, [FRONT])
    add(client, pid, on_emergency_card=True, dated_on="2025-01-01")
    read_all(db)
    assert len(client.get(f"/api/people/{pid}/emergency").json()["insurance"]) == 1
    on(client, paperwork=True)
    assert len(client.get(f"/api/people/{pid}/emergency").json()["insurance"]) == 1


def test_pictures_of_a_pdf_drawn_at_once_dont_bring_the_server_down():
    """pdfium isn't thread-safe; a card's front and back previews are asked for together. Unlocked, this crashes."""
    from concurrent.futures import ThreadPoolExecutor

    from tabberhealth.demo import reports as R

    data = R.indian_report(R.ALEX, date(2026, 1, 1), {"ldl": 120})[0]
    with ThreadPoolExecutor(8) as ex:
        pngs = list(ex.map(lambda _: pdf.render_page(data, 0, scale=0.5), range(32)))
    assert len(set(pngs)) == 1 and pngs[0][:4] == b"\x89PNG"
