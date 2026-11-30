"""Wyze scale, connected: sign in with the person's own account and developer key (with or without a code), weigh-ins
arrive as weight and body fat once each, access is renewed when it runs out, and a sign-in is asked for when it can't be.
Wyze is made up here: its sign-in, renewing, and both of its scale services, the way the wyze-sdk describes them."""

from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from datetime import UTC, date, datetime, timedelta
from urllib.parse import parse_qs

import httpx
import pytest
from sqlalchemy import select
from test_api import run_jobs, setup_alex

from tabberhealth.config import get_settings
from tabberhealth.connect import net, wyze
from tabberhealth.models import Connection, Vital

HOST = "wyze.example.test"
EMAIL, PASSWORD, KEY_ID, API_KEY = "sam@example.com", "made-up-wyze-password", "made-up-key-id", "made-up-api-key"


def _md5(s: str) -> str:
    return hashlib.md5(s.encode()).hexdigest()  # noqa: S324


class FakeWyze:
    def __init__(self) -> None:
        self.user_id = "wyze-user-1"
        self.mfa: str | None = None  # "totp" | "sms"
        self.tokens = {"access-1"}
        self.refresh = {"refresh-1"}
        self.issued = 1
        self.refresh_works = True
        self.service = "pluto"  # a Scale X answers at the pluto service
        now = datetime.now(UTC)
        self.records = [
            {"data_id": 11, "family_member_id": self.user_id, "measure_ts": int((now - timedelta(days=3)).timestamp() * 1000),
             "weight": 82.4, "body_fat": 24.1, "bmi": 26.0},
            {"data_id": 12, "family_member_id": self.user_id, "measure_ts": int((now - timedelta(days=1)).timestamp()),
             "weight": "82.1", "body_fat": 0},  # seconds, a string, and no body fat measured (barefoot off)
            {"data_id": 13, "family_member_id": "someone-else", "measure_ts": int(now.timestamp() * 1000), "weight": 61.0, "body_fat": 30.0},
        ]
        self.requests: list[httpx.Request] = []

    def _token(self) -> tuple[str, str]:
        self.issued += 1
        a, r = f"access-{self.issued}", f"refresh-{self.issued}"
        self.tokens.add(a)
        self.refresh.add(r)
        return a, r

    def handle(self, req: httpx.Request) -> httpx.Response:
        self.requests.append(req)
        if req.url.host != HOST:
            return httpx.Response(502)
        path = req.url.path
        body = json.loads(req.content or b"{}") if req.method == "POST" else {}
        if path in ("/api/user/login", "/user/login", "/user/login/sendSmsCode"):
            assert req.headers["keyid"] == KEY_ID and req.headers["apikey"] == API_KEY and req.headers["x-api-key"]
            expect = hmac.new(_md5("NoneNone").encode(), req.content, hashlib.md5).hexdigest()
            assert req.headers["signature2"] == expect, "signed as the app signs it"
        if path == "/api/user/login":
            if body.get("email") != EMAIL or body.get("password") != _md5(_md5(_md5(PASSWORD))):
                return httpx.Response(400, json={"errorCode": 1000, "description": "Invalid credentials"})
            if self.mfa == "totp":
                return httpx.Response(200, json={"access_token": "", "user_id": self.user_id, "mfa_options": ["TotpVerificationCode"],
                                                 "mfa_details": {"totp_apps": [{"app_id": "totp-app-1"}]}})
            if self.mfa == "sms":
                return httpx.Response(200, json={"access_token": "", "user_id": self.user_id, "mfa_options": ["PrimaryPhone"],
                                                 "sms_session_id": "sms-session-1"})
            a, r = self._token()
            return httpx.Response(200, json={"access_token": a, "refresh_token": r, "user_id": self.user_id})
        if path == "/user/login/sendSmsCode":
            assert req.url.params["sessionId"] == "sms-session-1" and req.url.params["userId"] == self.user_id
            return httpx.Response(200, json={"session_id": "sms-verification-1"})
        if path == "/user/login":
            want = ("TotpVerificationCode", "totp-app-1") if self.mfa == "totp" else ("PrimaryPhone", "sms-verification-1")
            if (body.get("mfa_type"), body.get("verification_id")) != want or body.get("verification_code") != "123456":
                return httpx.Response(400, json={"description": "Wrong code"})
            a, r = self._token()
            return httpx.Response(200, json={"access_token": a, "refresh_token": r, "user_id": self.user_id})
        if path == "/app/user/refresh_token":
            if not self.refresh_works or body.get("refresh_token") not in self.refresh:
                return httpx.Response(200, json={"code": "2001", "msg": "refresh token is error", "data": {}})
            self.refresh.discard(body["refresh_token"])
            a, r = self._token()
            return httpx.Response(200, json={"code": "1", "data": {"access_token": a, "refresh_token": r}})
        for service in ("scale", "pluto"):
            if path == f"/plugin/{service}/get_record_range":
                token = req.headers.get("access_token")
                if token not in self.tokens:
                    return httpx.Response(200, json={"code": 2001, "message": "access token is error"})
                q = dict(req.url.params)
                signed = "&".join(f"{k}={v}" for k, v in sorted(q.items()))
                assert req.headers["signature2"] == hmac.new(_md5(token + "wyze_app_secret_key_132").encode(), signed.encode(), hashlib.md5).hexdigest()
                if service != self.service:
                    return httpx.Response(400, json={"code": 3001, "message": "no such device"})
                lo, hi = int(q["start_time"]), int(q["end_time"])
                ms = lambda r: int(r["measure_ts"]) * (1 if int(r["measure_ts"]) > 1e11 else 1000)  # noqa: E731
                return httpx.Response(200, json={"code": 1, "data": [r for r in self.records if lo <= ms(r) < hi]})
        return httpx.Response(404)


@pytest.fixture
def fake(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "connect_hosts", HOST)
    monkeypatch.setattr(s, "public_url", "https://tabberhealth.example.test")
    monkeypatch.setattr(s, "wyze_url", f"https://{HOST}")
    f = FakeWyze()
    monkeypatch.setattr(net, "transport", lambda: httpx.MockTransport(f.handle))
    return f


def _turn_on(client):
    r = client.put("/api/settings/connections", json={"wyze": {"on": True}})
    assert r.status_code == 200, r.text


def _sign_in(client, pid, **change):
    return client.post(f"/api/people/{pid}/connections/wyze",
                       json={"email": EMAIL, "password": PASSWORD, "key_id": KEY_ID, "api_key": API_KEY, **change})


def _vitals(db, pid):
    db.expire_all()
    return sorted((v.metric, v.value, v.source) for v in db.scalars(select(Vital).where(Vital.person_id == uuid.UUID(pid))))


def test_weigh_ins_come_in_once_as_weight_and_body_fat(client, db, fake):
    pid = setup_alex(client)
    assert _sign_in(client, pid).status_code == 409  # not turned on yet
    _turn_on(client)
    wrong = _sign_in(client, pid, password="not it")
    assert wrong.status_code == 400 and "didn’t accept that email, password or key" in wrong.json()["detail"]

    r = _sign_in(client, pid)
    assert r.status_code == 200 and r.json()["connected"], r.text
    run_jobs()
    # someone else weighed on the same scale stays out; no body fat measured isn't a 0
    assert _vitals(db, pid) == [("body_fat", 24.1, "wyze"), ("weight", 82.1, "wyze"), ("weight", 82.4, "wyze")]
    row = client.get("/api/connections").json()["people"][0]["connections"][0]
    assert row["service"] == "wyze" and row["kind"] == "device" and row["state"] == "connected" and row["last_reading_at"]
    assert row["summary"].startswith("3 readings")

    assert client.post(f"/api/connections/{row['id']}/check").status_code == 200
    run_jobs()
    assert len(_vitals(db, pid)) == 3  # never twice

    sent = "\n".join(f"{q.url} {q.content.decode()}" for q in fake.requests)
    assert PASSWORD not in sent and "Alex" not in sent and "1981" not in sent  # the password's hash, and nothing from the record
    conn = db.scalar(select(Connection).where(Connection.service == "wyze"))
    assert conn.oauth_verifier is None and conn.source_ref == fake.user_id
    assert _sign_in(client, pid).status_code == 409  # one Wyze account per person


@pytest.mark.parametrize("how", ["totp", "sms"])
def test_a_code_finishes_a_two_step_sign_in(client, db, fake, how):
    pid = setup_alex(client)
    _turn_on(client)
    fake.mfa = how
    r = _sign_in(client, pid)
    assert r.status_code == 200 and r.json()["needs_code"] == how
    cid = r.json()["id"]
    assert client.get("/api/connections").json()["people"][0]["connections"] == []  # not until it's finished
    bad = client.post(f"/api/connections/{cid}/wyze-code", json={"code": "000000"})
    assert bad.status_code == 400 and "code" in bad.json()["detail"]
    ok = client.post(f"/api/connections/{cid}/wyze-code", json={"code": "123456"})
    assert ok.status_code == 200 and ok.json()["connected"], ok.text
    db.expire_all()
    assert db.get(Connection, uuid.UUID(cid)).oauth_verifier is None  # the hash and key are gone once signed in
    run_jobs()
    assert len(_vitals(db, pid)) == 3


def test_access_is_renewed_and_a_sign_in_asked_for_when_it_cant_be(client, db, fake):
    pid = setup_alex(client)
    _turn_on(client)
    fake.service = "scale"  # the older scale, at the other service
    assert _sign_in(client, pid).json()["connected"]
    run_jobs()
    assert len(_vitals(db, pid)) == 3

    fake.tokens.clear()  # access ran out
    now = datetime.now(UTC)
    fake.records.append({"data_id": 14, "family_member_id": fake.user_id, "measure_ts": int(now.timestamp() * 1000), "weight": 81.9, "body_fat": 23.8})
    cid = client.get("/api/connections").json()["people"][0]["connections"][0]["id"]
    client.post(f"/api/connections/{cid}/check")
    run_jobs()
    assert ("weight", 81.9, "wyze") in _vitals(db, pid)
    assert client.get(f"/api/people/{pid}/today").json()["connections"] == []

    fake.tokens.clear()
    fake.refresh_works = False
    client.post(f"/api/connections/{cid}/check")
    run_jobs()
    row = client.get("/api/connections").json()["people"][0]["connections"][0]
    assert row["state"] == "disconnected" and "Wyze stopped accepting" in row["error"]
    assert [c["why"] for c in client.get(f"/api/people/{pid}/today").json()["connections"]] == ["sign_in"]

    assert _sign_in(client, pid).json()["connected"]  # signing in again picks up where it was
    assert len(db.scalars(select(Connection).where(Connection.service == "wyze")).all()) == 1


def test_wyze_says_which_hosts_the_server_must_allow(client, fake, monkeypatch):
    setup_alex(client)
    _turn_on(client)
    monkeypatch.setattr(get_settings(), "wyze_url", "")
    monkeypatch.setattr(get_settings(), "connect_hosts", "auth-prod.api.wyze.com")
    why = next(s["why"] for s in client.get("/api/connections").json()["services"] if s["key"] == "wyze")
    assert "api.wyzecam.com" in why and "wyze-pluto-service.wyzecam.com" in why


def test_only_wyzes_own_sign_in_fields_can_be_sent(fake):
    with pytest.raises(net.Refused):
        net.post_json(f"https://{HOST}/api/user/login", {"email": EMAIL, "name": "Alex"})
    with pytest.raises(net.Refused):
        net.get_signed(f"https://{HOST}/plugin/scale/get_record_range", params={"weight": "82"}, headers={})
    with pytest.raises(net.Refused):
        net.get_signed(f"https://{HOST}/plugin/scale/get_record_range", params={}, headers={"X-Name": "Alex"})


def test_readings_by_hand():
    vitals, refs = wyze.readings([{"data_id": 1, "measure_ts": 1_700_000_000_000, "weight": 700, "body_fat": 22}], None)
    assert [(v.metric, v.value) for v in vitals] == [("body_fat", 22.0)] and refs == ["record/1"]  # 700 kg isn't a person
    assert wyze.summarise(0, None) == "Nothing new."
    assert parse_qs("a=1")  # (keeps the import honest for the fake's query parsing)


def test_the_rest_of_a_weigh_in_comes_in_too():
    vitals, _ = wyze.readings([{"data_id": 1, "measure_ts": 1_700_000_000_000, "weight": 82.4, "body_fat": 24.1, "muscle": 58.73,
                                "body_water": 55.2, "bone_mineral": 3.112, "protein": 17.9, "body_vfr": 9, "bmr": 1712.4,
                                "metabolic_age": 41, "bmi": 26.0, "impedance1": 512}], None)
    assert [(v.metric, v.value, v.unit) for v in vitals] == [
        ("weight", 82.4, "kg"), ("body_fat", 24.1, "%"), ("muscle_mass", 58.7, "kg"), ("body_water", 55.2, "%"), ("bone_mass", 3.11, "kg"),
        ("protein", 17.9, "%"), ("visceral_fat", 9.0, ""), ("bmr", 1712.0, "kcal"), ("metabolic_age", 41.0, "years")]
    # muscle that can't be kg (more than the whole weight) isn't kept; nor is a mass with no weight to check it against
    vitals, _ = wyze.readings([{"data_id": 2, "measure_ts": 1_700_000_000_000, "weight": 50, "muscle": 75, "bone_mineral": 2.5},
                               {"data_id": 3, "measure_ts": 1_700_000_000_000, "muscle": 40, "body_water": 50}], None)
    assert [(v.metric, v.value) for v in vitals] == [("weight", 50.0), ("bone_mass", 2.5), ("body_water", 50.0)]
    assert wyze.summarise(9, date(2026, 11, 1), 1) == "9 readings from 1 weigh-in, the newest 1 Nov 2026."
