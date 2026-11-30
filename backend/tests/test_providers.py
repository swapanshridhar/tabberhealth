"""Choosing an AI provider: presets, keys that never cross providers, extra
headers, the local-only switch, and adapting to what each server accepts.
Every server here is fake (httpx.MockTransport); nothing leaves the machine."""

from __future__ import annotations

import json

import httpx
import pytest
from conftest import PASSWORD

from tabberhealth.ai import llm as llm_mod
from tabberhealth.ai import providers
from tabberhealth.ai.llm import LLM, LLMConfig, load_config
from tabberhealth.config import get_settings


class Server:
    """An OpenAI-style server with the habits of a particular provider."""

    def __init__(self, *, wants_completion_tokens=False, no_temperature=False, schema_mode="schema", ignores_format=False,
                 no_reasoning=False):
        self.wants_completion_tokens = wants_completion_tokens
        self.no_temperature = no_temperature
        self.no_reasoning = no_reasoning
        self.schema_mode = schema_mode  # "schema", "object" or "none": the best response_format it takes
        self.ignores_format = ignores_format
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.url.host.endswith(".local"), "nothing may leave for any other host"
        self.requests.append(request)
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "models/chat-1"}, {"id": "text-embedding-3"}, {"id": "chat-2"}]})
        body = json.loads(request.content)
        if self.wants_completion_tokens and "max_tokens" in body:
            return httpx.Response(400, json={"error": {"message": "Unsupported parameter: 'max_tokens'. Use 'max_completion_tokens' instead."}})
        if self.no_reasoning and "reasoning_effort" in body:
            return httpx.Response(400, json={"error": {"message": "Unrecognized request argument: reasoning_effort"}})
        if self.no_temperature and "temperature" in body:
            return httpx.Response(400, json={"error": {"message": "Unsupported value: 'temperature' does not support 0."}})
        rf = (body.get("response_format") or {}).get("type")
        allowed = {"schema": {None, "json_schema", "json_object"}, "object": {None, "json_object"}, "none": {None}}[self.schema_mode]
        if rf not in allowed:
            return httpx.Response(400, json={"error": {"message": f"response_format type {rf} is unavailable"}})
        last = body["messages"][-1]["content"]
        if body.get("tools"):
            msg = {"role": "assistant", "content": "", "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "echo", "arguments": '{"n": 7}'}}]}
        elif "JSON" in last or rf or "JSON Schema" in json.dumps(body["messages"]):
            text = '{"n": 7}'
            if self.ignores_format and not any("JSON Schema" in str(m["content"]) for m in body["messages"]):
                text = "The number is seven."
            msg = {"role": "assistant", "content": text}
        else:
            msg = {"role": "assistant", "content": "ready"}
        return httpx.Response(200, json={"choices": [{"message": msg}]})


@pytest.fixture
def server(monkeypatch):
    holder = {"s": Server()}
    real = httpx.Client

    def client(*args, **kw):
        kw["transport"] = httpx.MockTransport(lambda r: holder["s"](r))
        return real(*args, **kw)

    monkeypatch.setattr(llm_mod.httpx, "Client", client)
    real_lookup = providers.socket.getaddrinfo

    def lookup(host, *a, **kw):
        if host.endswith(".local"):
            raise OSError("no such host")
        return real_lookup(host, *a, **kw)

    monkeypatch.setattr(providers.socket, "getaddrinfo", lookup)
    return holder


def _cfg(**kw):
    return LLMConfig(**{"provider": "server", "base_url": "http://ai.local/v1", "model": "chat-1", **kw})


def test_presets_and_guessing():
    ids = [p["id"] for p in providers.public()]
    assert ids[:2] == ["ollama", "server"] and ids[-1] == "other"
    assert {"openai", "anthropic", "gemini", "kimi", "deepseek", "mistral", "groq", "openrouter", "xai"} <= set(ids)
    assert all(p["base_url"].startswith("https://") for p in providers.public() if p["where"] == "cloud")
    assert providers.get("other").experimental
    assert providers.guess("https://api.openai.com/v1/") == "openai"
    assert providers.guess("http://192.168.1.50:11434/v1") == "ollama"
    assert providers.guess("https://llm.example.lan/v1") == "server"


def test_is_local_url():
    assert providers.is_local_url("http://192.168.1.50/v1") is True
    assert providers.is_local_url("http://100.101.102.103:11434/v1") is True  # Tailscale
    assert providers.is_local_url("http://localhost:11434/v1") is True
    assert providers.is_local_url("https://8.8.8.8/v1") is False
    assert providers.is_local_url("not a url") is None
    assert providers.is_local_url("http://no-such-host.example.invalid/v1") is None  # can't tell: treated as outside


def test_models_drop_non_chat_and_prefixes(server):
    assert LLM(_cfg()).models() == ["chat-1", "chat-2"]


def test_anthropic_gets_its_own_headers(server):
    LLM(_cfg(provider="anthropic", api_key="k-1")).models()
    LLM(_cfg(provider="openai", api_key="k-2", headers={"X-Org": "a"})).models()
    a, o = server["s"].requests
    assert a.headers["authorization"] == "Bearer k-1" and a.headers["x-api-key"] == "k-1" and a.headers["anthropic-version"]
    assert "x-api-key" not in o.headers and o.headers["x-org"] == "a"


def test_adapts_to_reasoning_models(server):
    server["s"] = Server(wants_completion_tokens=True, no_temperature=True)
    ai = LLM(_cfg())
    assert ai.chat([{"role": "user", "content": "hi"}], max_tokens=50, temperature=0)["content"] == "ready"
    assert ai.quirks == {"tokens": "max_completion_tokens", "temperature": False}
    last = json.loads(server["s"].requests[-1].content)
    assert last["max_completion_tokens"] == 50 and "temperature" not in last and "max_tokens" not in last


def test_ollama_is_asked_not_to_think(server):
    LLM(_cfg(provider="ollama")).chat([{"role": "user", "content": "hi"}])
    LLM(_cfg()).chat([{"role": "user", "content": "hi"}])
    ollama, other = (json.loads(r.content) for r in server["s"].requests)
    assert ollama["reasoning_effort"] == "none" and "reasoning_effort" not in other
    server["s"] = Server(no_reasoning=True)  # an older Ollama that doesn't know the setting
    ai = LLM(_cfg(provider="ollama"))
    assert ai.chat([{"role": "user", "content": "hi"}])["content"] == "ready" and ai.quirks == {"reasoning": False}


@pytest.mark.parametrize("mode,expect", [("schema", None), ("object", "object"), ("none", "prompt")])
def test_falls_back_through_json_modes(server, mode, expect):
    server["s"] = Server(schema_mode=mode)
    ai = LLM(_cfg())
    assert ai.json([{"role": "user", "content": "seven"}], {"type": "object"}) == {"n": 7}
    assert ai.quirks.get("json") == expect


def test_server_that_ignores_json_mode_is_told_in_words(server):
    server["s"] = Server(ignores_format=True)
    ai = LLM(_cfg())
    assert ai.json([{"role": "user", "content": "seven"}], {"type": "object"}) == {"n": 7}
    assert ai.quirks["json"] == "prompt"


def _admin(client):
    client.post("/api/setup", json={"setup_code": "TEST-CODE", "email": "alex@example.com", "name": "Alex", "password": PASSWORD,
                                    "full_name": "Alex Example", "birth_date": "1981-02-14", "sex": "male"})


def test_test_save_and_turn_off(client, db, server):
    _admin(client)
    r = client.post("/api/settings/llm/test", json={"provider": "server", "base_url": "http://ai.local/v1", "model": "chat-1"})
    out = r.json()
    assert out["ok"] and out["reply"] == "ready" and out["supports_tools"] and out["structured"]
    assert out["models"] == ["chat-1", "chat-2"] and out["local"] is True  # a .local name is on the home network
    r = client.put("/api/settings/llm", json={"provider": "server", "base_url": "http://ai.local/v1/", "api_key": "k-1",
                                              "headers": {"X-Gate": "secret"}, "model": "chat-1",
                                              "supports_tools": True, "quirks": {"json": "object"}})
    pub = r.json()
    assert pub["enabled"] and pub["has_key"] and pub["header_names"] == ["X-Gate"] and "secret" not in json.dumps(pub)
    cfg = load_config(db)
    assert cfg.base_url == "http://ai.local/v1" and cfg.quirks == {"json": "object"} and cfg.supports_tools
    # same provider and address: the stored key and headers are kept
    client.put("/api/settings/llm", json={"provider": "server", "base_url": "http://ai.local/v1", "model": "chat-2"})
    db.expire_all()
    assert load_config(db).api_key == "k-1" and load_config(db).headers == {"X-Gate": "secret"}
    # another provider never inherits them
    client.put("/api/settings/llm", json={"provider": "other", "base_url": "http://other.local/v1", "model": "m"})
    db.expire_all()
    assert load_config(db).api_key == "" and load_config(db).headers == {}
    assert client.get("/api/settings").json()["llm"]["provider_name"] == "Other service"
    r = client.delete("/api/settings/llm")
    assert r.json()["enabled"] is False and r.json()["has_key"] is False


def test_bad_input_is_refused(client, db):
    _admin(client)
    assert client.put("/api/settings/llm", json={"provider": "nope", "base_url": "http://ai.local/v1"}).status_code == 400
    assert client.put("/api/settings/llm", json={"provider": "server", "base_url": "ai.local"}).status_code == 400
    r = client.put("/api/settings/llm", json={"provider": "other", "base_url": "http://ai.local/v1", "headers": {"Bad Name": "x"}})
    assert r.status_code == 400
    assert client.post("/api/settings/llm/test", json={"provider": "server"}).status_code == 400
    assert client.get("/api/settings/llm/providers").json()["local_only"] is True  # the default


def test_local_only(client, db, monkeypatch):
    _admin(client)
    monkeypatch.setattr(get_settings(), "ai_local_only", True)
    r = client.put("/api/settings/llm", json={"provider": "openai", "base_url": "https://8.8.8.8/v1", "api_key": "k", "model": "m"})
    assert r.status_code == 400 and "own network" in r.json()["detail"]
    r = client.put("/api/settings/llm", json={"provider": "ollama", "base_url": "http://192.168.1.50:11434/v1", "model": "m"})
    assert r.status_code == 200 and r.json()["local"] is True and r.json()["local_only"] is True
    assert client.get("/api/settings/llm/providers").json()["local_only"] is True


def test_local_only_stops_an_ai_saved_before_it(client, db, monkeypatch):
    """A cloud AI saved while the setting was off isn't used once it's on: not by Ask, not by anything."""
    _admin(client)
    monkeypatch.setattr(get_settings(), "ai_local_only", False)
    r = client.put("/api/settings/llm", json={"provider": "openai", "base_url": "https://8.8.8.8/v1", "api_key": "k", "model": "m"})
    assert r.status_code == 200 and r.json()["enabled"] is True
    monkeypatch.setattr(get_settings(), "ai_local_only", True)
    assert client.get("/api/settings").json()["llm"]["enabled"] is False
    pid = client.get("/api/me").json()["people"][0]["id"]
    r = client.post(f"/api/people/{pid}/chats", json={"question": "How is my LDL?", "confirmed": True})
    assert r.status_code == 409  # "Connect an AI in Settings first": nothing was sent anywhere
    # A local one can be saved and is used, as before.
    r = client.put("/api/settings/llm", json={"provider": "ollama", "base_url": "http://192.168.1.50:11434/v1", "model": "m"})
    assert r.json()["enabled"] is True
