"""Quick entry: a typed sentence read into readings, a note and a dose taken, for someone to tick. Nothing is saved
until they do, and nothing is sent to an AI outside the network."""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import func, select
from test_api import setup_alex

from tabberhealth import quick
from tabberhealth.ai import llm as llm_mod
from tabberhealth.ai.llm import save_config
from tabberhealth.config import get_settings
from tabberhealth.models import JournalEntry, Vital


def _quick(client, pid, text):
    r = client.post(f"/api/people/{pid}/quick", json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()


def _med(client, pid, name, times):
    return client.post(f"/api/people/{pid}/medications", json={"name": name, "kind": "otc", "times": times, "schedule": None}).json()["id"]


def test_without_an_ai_readings_in_the_usual_shapes_are_still_found(client, db):
    pid = setup_alex(client)
    out = _quick(client, pid, "BP 128/82 sitting this morning")
    assert out["source"] == "rules" and out["note"] is None
    [bp] = out["items"]
    assert (bp["kind"], bp["metric"], bp["value"], bp["value2"], bp["unit"], bp["context"]) == ("reading", "bp", 128, 82, "mmHg", {"position": "sitting"})
    assert datetime.fromisoformat(bp["at"]).astimezone().hour in (8, datetime.now().hour)  # this morning, unless it's earlier than 8 now
    # read, not saved: nothing is in the record until it's ticked and added the usual way
    assert db.scalar(select(func.count()).select_from(Vital)) == 0
    sugar = _quick(client, pid, "sugar 6.1 fasting")["items"]
    assert [(i["metric"], i["value"], i["unit"], i["context"]) for i in sugar] == [("glucose_home", 110, "mg/dL", {"timing": "fasting"})]
    fever = _quick(client, pid, "temp 101.2 F")["items"]
    assert [(i["metric"], i["value"], i["unit"]) for i in fever] == [("temperature", 38.4, "°C")]
    assert _quick(client, pid, "BP 300/400")["items"] == []  # not a blood pressure a body has
    assert _quick(client, pid, "BP 300/400")["note"] == "Nothing to add was found in that."


def test_a_symptom_and_one_of_their_medicines(client):
    pid = setup_alex(client)
    mid = _med(client, pid, "Paracetamol", [])
    items = _quick(client, pid, "headache since lunch, took paracetamol")["items"]
    assert [i["kind"] for i in items] == ["dose", "note"]
    assert items[0]["medication_id"] == mid and items[0]["slot"] == "any"  # as needed
    assert items[1]["text"] == "headache since lunch, took paracetamol"


def test_the_household_ai_reads_it_and_only_sensible_entries_come_back(client, db, monkeypatch):
    pid = setup_alex(client)
    mid = _med(client, pid, "Metformin", ["08:00", "20:00"])
    save_config(db, {"provider": "server", "base_url": "http://127.0.0.1:9/v1", "model": "local-1"})
    asked = []
    now = datetime.now().replace(second=0, microsecond=0)
    early = (now - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")
    answer = {"items": [
        {"kind": "reading", "metric": "weight", "value": 172, "value2": None, "unit": "lbs", "medicine": None, "text": None, "severity": None, "when": early},
        {"kind": "reading", "metric": "weight", "value": 172, "value2": None, "unit": "lbs", "medicine": None, "text": None, "severity": None, "when": early},
        {"kind": "reading", "metric": "bp", "value": 128, "value2": None, "unit": None, "medicine": None, "text": None, "severity": None, "when": None},
        {"kind": "reading", "metric": "cholesterol", "value": 5, "value2": None, "unit": None, "medicine": None, "text": None, "severity": None, "when": None},
        {"kind": "dose", "metric": None, "value": None, "value2": None, "unit": None, "medicine": "metformin", "text": None, "severity": None, "when": None},
        {"kind": "dose", "metric": None, "value": None, "value2": None, "unit": None, "medicine": "ibuprofen", "text": None, "severity": None, "when": None},
        {"kind": "note", "metric": None, "value": None, "value2": None, "unit": None, "medicine": None, "text": "Dizzy after walking", "severity": 4, "when": "2001-01-01T00:00"},
    ]}

    def json_(self, messages, schema, **kw):
        asked.append(messages)
        return answer

    monkeypatch.setattr(llm_mod.LLM, "json", json_)
    out = _quick(client, pid, "weighed 172 lbs, took metformin and ibuprofen, dizzy after walking 4/10")
    assert out["source"] == "ai"
    got = [(i["kind"], i.get("metric") or i.get("name") or i.get("text")) for i in out["items"]]
    # twice is once; a bp without its lower number, and a kind of reading there isn't, are left out; a medicine not
    # on their list stays as a note in their words
    assert got == [("reading", "weight"), ("dose", "Metformin"), ("note", "Took ibuprofen"), ("note", "Dizzy after walking")]
    weight, dose, _, dizzy = out["items"]
    assert weight["unit"] == "lb" and weight["at"].startswith(early)
    assert dose["medication_id"] == mid
    assert dizzy["severity"] == 4 and datetime.fromisoformat(dizzy["at"]).year == now.year  # a time that can't be right is now
    sent = asked[0][1]["content"]
    assert "Metformin" in sent and "weighed 172 lbs" in sent


def test_an_ai_outside_the_network_is_never_sent_what_was_typed(client, db, monkeypatch):
    pid = setup_alex(client)
    save_config(db, {"provider": "openai", "base_url": "https://api.openai.com/v1", "model": "gpt-4o-mini", "api_key": "made-up"})
    monkeypatch.setattr(llm_mod.LLM, "json", lambda *a, **k: (_ for _ in ()).throw(AssertionError("sent outside")))
    out = _quick(client, pid, "pulse 72, feeling tired")
    assert out["source"] == "rules" and out["note"] is None  # local only, as by default: it isn't even loaded
    monkeypatch.setattr(get_settings(), "ai_local_only", False)  # allowed, but still not sent what's typed here
    out = _quick(client, pid, "pulse 72, feeling tired")
    assert out["source"] == "rules" and "outside your network" in (out["note"] or "")
    assert [(i["kind"], i.get("metric") or i.get("text")) for i in out["items"]] == [("reading", "heart_rate"), ("note", "pulse 72, feeling tired")]


def test_only_someone_who_may_edit_the_record_and_never_too_much(client, new_client):
    pid = setup_alex(client)
    assert client.post(f"/api/people/{pid}/quick", json={"text": "x" * (quick.MOST + 1)}).status_code == 422
    assert client.post(f"/api/people/{pid}/quick", json={"text": ""}).status_code == 422
    assert new_client().post(f"/api/people/{pid}/quick", json={"text": "BP 120/80"}).status_code in (401, 403)


def test_ticked_entries_go_in_the_usual_way(client, db):
    pid = setup_alex(client)
    [bp] = _quick(client, pid, "BP 128/82")["items"]
    assert client.post(f"/api/people/{pid}/vitals", json={k: bp[k] for k in ("metric", "value", "value2", "unit", "at", "context")}).status_code == 200
    [note] = _quick(client, pid, "a sore throat")["items"]
    assert client.post(f"/api/people/{pid}/journal", json={"text": note["text"], "at": note["at"], "severity": None}).status_code == 200
    assert db.scalar(select(func.count()).select_from(Vital)) == 1 and db.scalar(select(func.count()).select_from(JournalEntry)) == 1
