"""Check this model: scoring, and each step against fake models that are
good, sloppy or blind. Nothing leaves the machine (httpx.MockTransport)."""

from __future__ import annotations

import json
from datetime import date

import httpx
import pytest
from conftest import PASSWORD

from tabberhealth.ai import check as ck
from tabberhealth.ai import llm as llm_mod
from tabberhealth.ai.llm import LLMConfig

CFG = LLMConfig(provider="server", base_url="http://ai.local/v1", model="m", supports_tools=True)


class Model:
    """Copies the made-up reports it is shown, well or badly, and answers Ask."""

    def __init__(self, quality="good", blind=False, ask="good"):
        self.quality, self.blind, self.ask = quality, blind, ask
        self.pages: list[list[dict]] = []  # the expected rows of each page generated, in order

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.url.host == "ai.local"
        body = json.loads(request.content)
        msgs = body["messages"]
        if body.get("response_format"):
            rows = self.pages.pop(0)
            image = isinstance(msgs[-1]["content"], list)
            if image and self.blind:
                results = []
            else:
                results = [{"test": e["printed_name"], "value": e["printed_value"], "unit": e["unit"], "range": e["ref"],
                            "flag": e["flag"] or None} for e in rows]
                if self.quality == "sloppy":
                    results = results[: len(results) // 2] + [{"test": "Glucose", "value": "999", "unit": None, "range": None,
                                                                "flag": None}]
            out = {"report": {"patient_name": "PLACEHOLDER, SAM", "birth_date": "1979-05-23", "collected_on": "2026-03-09",
                              "lab_name": None, "ordering_doctor": None, "fasting": None, "kind": "lab"}, "results": results}
            msg = {"role": "assistant", "content": json.dumps(out)}
        elif body.get("tools") and not any(m["role"] == "tool" for m in msgs):
            msg = {"role": "assistant", "content": "", "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "lab_series", "arguments": '{"analyte": "ldl"}'}}]}
        else:
            text = {"good": "Your LDL went from 166 mg/dL on 2023-04-02 to 88 mg/dL on October 28, 2026.",
                    "invents": "Your LDL went from 166 mg/dL to 88 mg/dL, about 123 on average.",
                    "wrong_date": "Your LDL went from 166 mg/dL on 2023-04-02 to 88 mg/dL on 2026-11-04."}[self.ask]
            msg = {"role": "assistant", "content": text}
        return httpx.Response(200, json={"choices": [{"message": msg}]})


@pytest.fixture
def model(monkeypatch):
    holder = {"m": Model()}
    real = httpx.Client
    monkeypatch.setattr(llm_mod.httpx, "Client",
                        lambda *a, **kw: real(*a, **{**kw, "transport": httpx.MockTransport(lambda r: holder["m"](r))}))
    layouts = dict(ck.LAYOUTS)

    def recording(name):
        def gen(*a, **kw):
            data, expected = layouts[name](*a, **kw)
            holder["m"].pages.append(expected)
            return data, expected
        return gen

    monkeypatch.setattr(ck, "LAYOUTS", {k: recording(k) for k in layouts})
    return holder


def test_score():
    expected = [{"printed_name": "LDL Cholesterol", "printed_value": "120"},
                {"printed_name": "Hemoglobin A1c", "printed_value": "5.9"},
                {"printed_name": "TSH", "printed_value": "<0.01"}]
    out = {"results": [{"test": "LDL-Cholesterol", "value": "120.0"}, {"test": "TSH", "value": "< 0.01"},
                       {"test": "Glucose", "value": "999"}]}
    s = ck.score(out, expected)
    assert s["right"] == 2 and s["missed"] == ["Hemoglobin A1c 5.9"] and s["invented"] == ["Glucose 999"]
    assert ck.score({"results": [{"test": "TSH", "value": ">0.01"}]}, expected[2:])["right"] == 0  # the sign matters


def test_good_model(model):
    r = ck.run_step(CFG, "report")
    assert r["status"] == "good" and r["right"] == r["expected"] > 10 and not r["invented"], r
    assert ck.run_step(CFG, "scan")["status"] == "good"
    a = ck.run_step(CFG, "ask")
    assert a["status"] == "good" and "166" in a["answer"]


def test_sloppy_and_blind_model(model):
    model["m"] = Model(quality="sloppy", blind=True, ask="invents")
    r = ck.run_step(CFG, "report")
    assert r["status"] == "poor" and r["invented"] and "weren’t printed" in r["summary"]
    s = ck.run_step(CFG, "scan")
    assert s["status"] == "skipped" and "OCR" in s["summary"]
    a = ck.run_step(CFG, "ask")
    assert a["status"] == "limited" and a["unverified"] == ["123"]


def test_unreachable_model_is_reported(monkeypatch):
    real = httpx.Client
    monkeypatch.setattr(llm_mod.httpx, "Client", lambda *a, **kw: real(
        *a, **{**kw, "transport": httpx.MockTransport(lambda r: httpx.Response(500, text="model not loaded"))}))
    r = ck.run_step(CFG, "ask")
    assert r["status"] == "poor" and "500" in r["summary"]


def test_check_api(client, db, model, monkeypatch):
    client.post("/api/setup", json={"setup_code": "TEST-CODE", "email": "sam@example.com", "name": "Sam", "password": PASSWORD,
                                    "full_name": "Sam Placeholder", "birth_date": "1979-05-23", "sex": "male"})
    body = {"provider": "server", "base_url": "http://ai.local/v1", "model": "m", "supports_tools": True}
    assert client.post("/api/settings/llm/check", json={**body, "step": "nope"}).status_code == 400
    assert client.post("/api/settings/llm/check", json={**body, "model": "", "step": "ask"}).status_code == 400
    r = client.post("/api/settings/llm/check", json={**body, "step": "ask"})
    assert r.status_code == 200 and r.json()["status"] == "good" and r.json()["step"] == "ask"


def test_check_result_is_saved(client, db):
    client.post("/api/setup", json={"setup_code": "TEST-CODE", "email": "sam@example.com", "name": "Sam", "password": PASSWORD,
                                    "full_name": "Sam Placeholder", "birth_date": "1979-05-23", "sex": "male"})
    saved = {"verdict": "ready", "at": "2026-11-04T10:00:00Z", "steps": {"report": "good", "scan": "skipped", "ask": "good"},
             "junk": 1}
    r = client.put("/api/settings/llm", json={"provider": "server", "base_url": "http://ai.local/v1", "model": "m", "check": saved})
    assert r.json()["check"] == {k: saved[k] for k in ("verdict", "at", "steps")}
    r = client.put("/api/settings/llm", json={"provider": "server", "base_url": "http://ai.local/v1", "model": "other"})
    assert r.json()["check"] is None  # a different model was never checked


def test_ask_catches_a_wrong_date(model):
    model["m"] = Model(ask="wrong_date")
    a = ck.run_step(CFG, "ask")
    assert a["status"] == "limited" and a["wrong_dates"] == ["2026-11-04"]


def test_dates_in():
    assert ck.dates_in("on 2026-10-28, Oct 28, 2026, 28th of October 2026 and 2 April 2023") == {
        date(2026, 10, 28), date(2023, 4, 2)}
