"""Nothing about the household leaves the house unless whoever runs the server allowed it: notifications and the AI go
only to this network, or to an allowed outside host over https; the address is checked when the connection is made
and the connection goes to it; speech to text stays on this network; the page loads and sends only to this server;
and a failed query doesn't put its values in the log. Names are looked up in a made-up DNS here, and nothing really
connects: the last step, opening the socket, is recorded instead."""

from __future__ import annotations

import socket

import httpcore
import httpx
import pytest
from sqlalchemy import select
from test_api import setup_alex

from tabberhealth import house, notify, visit_audio
from tabberhealth.ai import llm as llm_mod
from tabberhealth.ai import privacy, providers
from tabberhealth.ai.llm import LLM, LLMConfig
from tabberhealth.config import get_settings
from tabberhealth.db import engine
from tabberhealth.models import Setting

OUTSIDE, HOME = "93.184.216.34", "192.168.1.20"


@pytest.fixture
def dns(monkeypatch):
    """host -> address, or a function giving the next one. Anything else can't be found."""
    table: dict = {}

    def getaddrinfo(host, port, *a, **kw):
        ip = table.get(host)
        if ip is None:
            raise socket.gaierror(f"{host} not found")
        ip = ip() if callable(ip) else ip
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port or 0))]

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    providers._seen.clear()
    yield table
    providers._seen.clear()


@pytest.fixture
def opened(monkeypatch):
    """Where a connection would have been opened, instead of opening it."""
    out: list[tuple[str, int]] = []

    def connect_tcp(self, host, port, **kw):
        out.append((host, port))
        raise httpcore.ConnectError("not really connecting")

    monkeypatch.setattr(httpcore.SyncBackend, "connect_tcp", connect_tcp)
    return out


def _general(db, **v):
    db.merge(Setting(key="general", value=v))
    db.commit()


def test_an_outside_notification_address_isnt_saved(client, dns):
    setup_alex(client)
    dns["push.example.org"] = OUTSIDE
    dns["ntfy.home.lan"] = HOME
    r = client.put("/api/settings/general", json={"ntfy_url": "https://push.example.org/family"})
    assert r.status_code == 400 and "isn’t on your network" in r.json()["detail"] and "TABBERHEALTH_OUTSIDE_HOSTS" in r.json()["detail"]
    r = client.put("/api/settings/general", json={"ha_webhook": "https://push.example.org/api/webhook/x"})
    assert r.status_code == 400
    assert client.put("/api/settings/general", json={"ntfy_url": "http://ntfy.home.lan/family"}).status_code == 200


def test_one_saved_before_is_said_and_never_sent_to(client, db, dns, opened):
    setup_alex(client)
    dns["push.example.org"] = OUTSIDE
    _general(db, ntfy_url="https://push.example.org/family", ha_webhook="https://push.example.org/api/webhook/x")
    refused = client.get("/api/settings").json()["general_refused"]
    assert set(refused) == {"ntfy_url", "ha_webhook"} and "isn’t on your network" in refused["ntfy_url"]
    assert notify.send(db, "TabberHealth", "Alex: Metformin 500 mg", person="Alex") is False
    # and a login's own topic, on the same server
    assert notify.post_topic(notify.login_url(db, "alex-phone"), "TabberHealth", "Metformin 500 mg", "pill") is False
    assert opened == []


def test_an_allowed_outside_host_only_over_https_and_to_the_address_checked(client, db, dns, opened, monkeypatch):
    setup_alex(client)
    monkeypatch.setattr(get_settings(), "outside_hosts", "push.example.org")
    dns["push.example.org"] = OUTSIDE
    assert client.put("/api/settings/general", json={"ntfy_url": "https://push.example.org/family"}).status_code == 200
    assert client.get("/api/settings").json()["general_refused"] == {}
    notify.send(db, "TabberHealth", "a reminder")
    assert opened == [(OUTSIDE, 443)]  # the address, not the name, so it can't be looked up again to elsewhere

    opened.clear()
    r = client.put("/api/settings/general", json={"ntfy_url": "http://push.example.org/family"})
    assert r.status_code == 400 and "only sends to it over https" in r.json()["detail"]
    _general(db, ntfy_url="http://push.example.org/family")
    assert notify.send(db, "TabberHealth", "a reminder") is False and opened == []


def test_a_name_that_moves_outside_after_the_check_is_refused(db, dns, opened):
    answers = iter([HOME, OUTSIDE])
    dns["ntfy.home.lan"] = lambda: next(answers)
    assert notify.refusal("http://ntfy.home.lan/family") is None  # looked up once: on the network
    _general(db, ntfy_url="http://ntfy.home.lan/family")
    assert notify.send(db, "TabberHealth", "a reminder") is False  # looked up again to connect: outside now
    assert opened == []


def test_on_the_network_goes_to_the_address_looked_up(db, dns, opened):
    dns["ntfy.home.lan"] = HOME
    _general(db, ntfy_url="http://ntfy.home.lan/family")
    notify.send(db, "TabberHealth", "a reminder")
    assert opened == [(HOME, 80)]


def test_no_proxy_from_the_environment(db, dns, opened, monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example.org:3128")
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.example.org:3128")
    dns["ntfy.home.lan"] = HOME
    _general(db, ntfy_url="http://ntfy.home.lan/family")
    notify.send(db, "TabberHealth", "a reminder")
    assert opened == [(HOME, 80)]


def test_the_ai_stays_on_the_network_by_default(client, dns, opened):
    setup_alex(client)
    assert get_settings().ai_local_only is True
    dns["api.example.org"] = OUTSIDE
    r = client.put("/api/settings/llm", json={"provider": "server", "base_url": "https://api.example.org/v1", "model": "m"})
    assert r.status_code == 400 and "own network" in r.json()["detail"]
    # Ollama on the network, but a model it runs on its own cloud
    r = client.put("/api/settings/llm", json={"provider": "ollama", "base_url": "http://192.168.1.50:11434/v1", "model": "gpt-oss:120b-cloud"})
    assert r.status_code == 400 and "Ollama’s cloud" in r.json()["detail"]
    with pytest.raises(llm_mod.LLMError):
        LLM(LLMConfig(base_url="https://api.example.org/v1", model="m")).chat([{"role": "user", "content": "Alex's LDL?"}])
    assert opened == []


def test_with_local_only_off_an_outside_ai_still_needs_https(client, dns, opened, monkeypatch):
    setup_alex(client)
    monkeypatch.setattr(get_settings(), "ai_local_only", False)
    dns["api.example.org"] = OUTSIDE
    r = client.put("/api/settings/llm", json={"provider": "server", "base_url": "http://api.example.org/v1", "model": "m"})
    assert r.status_code == 400 and "https" in r.json()["detail"]
    with pytest.raises(llm_mod.LLMError):
        LLM(LLMConfig(base_url="http://api.example.org/v1", model="m")).chat([{"role": "user", "content": "hello"}])
    assert opened == []
    with pytest.raises(llm_mod.LLMError):
        LLM(LLMConfig(base_url="https://api.example.org/v1", model="m")).chat([{"role": "user", "content": "hello"}])
    assert opened == [(OUTSIDE, 443)]


def test_a_cloud_model_counts_as_outside():
    local = dict(provider="ollama", base_url="http://192.168.1.50:11434/v1")
    assert privacy.outside(LLMConfig(**local, model="glm-4.6:cloud"))
    assert privacy.outside(LLMConfig(**local, model="llama3.1", vision_model="qwen3-vl:235b-cloud"))
    assert not providers.cloud_model("llama3.1:8b") and not providers.cloud_model("")


def test_a_cloud_model_saved_before_isnt_used(db):
    db.merge(Setting(key="llm", value={"provider": "ollama", "base_url": "http://192.168.1.50:11434/v1", "model": "gpt-oss:120b-cloud"}))
    db.commit()
    assert not llm_mod.load_config(db).enabled


def test_speech_to_text_stays_on_the_network(dns, monkeypatch):
    monkeypatch.setattr(get_settings(), "stt_url", "tcp://whisper.example.org:10300")
    state = visit_audio.stt_state()
    assert not state["ready"] and "couldn't be found" in state["note"]
    dns["whisper.example.org"] = OUTSIDE
    providers._seen.clear()
    assert not visit_audio.stt_state()["ready"]
    with pytest.raises(house.Refused):
        house.pinned("whisper.example.org", 10300, house.never)
    dns["whisper.home.lan"] = HOME
    assert house.pinned("whisper.home.lan", 10300, house.never) == [HOME]


def test_the_page_loads_and_sends_only_to_this_server(client):
    for path in ("/", "/api/state"):
        csp = client.get(path).headers["content-security-policy"]
        assert "default-src 'self'" in csp and "connect-src 'self'" in csp and "script-src 'self';" in csp
        assert "http" not in csp  # no outside origin anywhere in it
    assert client.get("/api/docs").status_code == 404  # Swagger comes from a CDN


def test_a_failed_query_keeps_its_values_out_of_the_log():
    assert engine().hide_parameters


def test_settings_say_what_leaves_the_server(client, db, monkeypatch):
    setup_alex(client)
    monkeypatch.setattr(get_settings(), "heartbeat_url", "http://kuma.home.lan/api/push/x")
    out = client.get("/api/health").json()["outbound"]
    assert "check-in" in out and "nothing about anyone" in out
    assert not db.scalar(select(Setting).where(Setting.key == "general"))  # (nothing else configured here)


def test_refused_is_an_http_error_so_senders_already_handle_it():
    assert issubclass(house.Refused, httpx.HTTPError)
