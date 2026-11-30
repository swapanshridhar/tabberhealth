"""A small client for any OpenAI-compatible endpoint (Ollama, LM Studio,
llama.cpp, vLLM, or a cloud provider's compatible API). TabberHealth never sends
anything anywhere else.

Providers differ in small ways: newer OpenAI models want
max_completion_tokens, some refuse a temperature, some have no JSON-schema
mode. When a request is refused for one of those, the client adjusts and
retries, and remembers the adjustment in `quirks`."""

from __future__ import annotations

import base64
import json
import re
import time
from dataclasses import dataclass, field
from typing import Any

import httpx
from sqlalchemy.orm import Session

from .. import house
from ..config import get_settings
from ..models import Setting
from ..sealed import seal, unseal
from . import providers

DEFAULTS = {
    "provider": "",  # an id from providers.PROVIDERS
    "base_url": "",  # e.g. http://ollama:11434/v1
    "api_key": "",
    "headers": {},  # extra request headers, kept secret like the key
    "model": "",
    "vision_model": "",  # empty: use `model` for images if it can read them
    "timeout": 180,
    "supports_tools": None,  # filled in by the capability check
    "supports_vision": None,
    "quirks": {},  # what the provider needed: see LLM.chat
    "check": {},  # the last "Check this model": verdict, when, each step's status
}


@dataclass
class LLMConfig:
    provider: str = ""
    base_url: str = ""
    api_key: str = ""
    headers: dict = field(default_factory=dict)
    model: str = ""
    vision_model: str = ""
    timeout: int = 180
    supports_tools: bool | None = None
    supports_vision: bool | None = None
    quirks: dict = field(default_factory=dict)
    check: dict = field(default_factory=dict)
    extra: dict = field(default_factory=dict)

    @property
    def enabled(self) -> bool:
        return bool(self.base_url and self.model)

    @property
    def reads_images(self) -> bool:
        """Send a scan's page image instead of its OCR text? OCR holds models back
        on layouts it wasn't tuned for, so yes when this model has shown it can
        read a page (the last "Check this model"), or, unchecked, when one was
        chosen for photos. Not every model that accepts images reads them well."""
        scan = (self.check or {}).get("steps", {}).get("scan")
        return scan == "good" if scan else bool(self.vision_model)


SLOTS = {"main": "llm", "helper": "llm_helper"}  # the household's AI, and an optional cloud AI for one-off questions


def load_config(db: Session, slot: str = "main") -> LLMConfig:
    s = db.get(Setting, SLOTS[slot])
    v = {**DEFAULTS, **(s.value if s and isinstance(s.value, dict) else {})}
    if not v["provider"]:
        v["provider"] = providers.guess(v["base_url"])
    v["api_key"] = unseal(v["api_key"])
    v["headers"] = {k: unseal(x) for k, x in (v["headers"] or {}).items()}
    local = providers.is_local_url(v["base_url"]) if v["base_url"] else True
    if v["base_url"] and local is not True and (get_settings().ai_local_only or v["base_url"].startswith("http://")):
        # Saved before TABBERHEALTH_AI_LOCAL_ONLY was turned on (it is by default), or over plain http to somewhere
        # outside. Saving checks the address; this keeps the one already saved from being used, by Ask, by report
        # reading or anything else.
        v["base_url"] = ""
    elif get_settings().ai_local_only and (providers.cloud_model(v["model"]) or providers.cloud_model(v["vision_model"])):
        v["base_url"] = ""  # an Ollama cloud model: asked here, run outside
    return LLMConfig(**{k: v[k] for k in DEFAULTS})


def save_config(db: Session, values: dict, slot: str = "main") -> LLMConfig:
    cur = load_config(db, slot).__dict__.copy()
    cur.pop("extra", None)
    cur.update({k: v for k, v in values.items() if k in DEFAULTS})
    cur["api_key"] = seal(cur["api_key"])
    cur["headers"] = {k: seal(x) for k, x in (cur["headers"] or {}).items()}
    row = db.get(Setting, SLOTS[slot]) or Setting(key=SLOTS[slot])
    row.value = cur
    db.merge(row)
    db.commit()
    return load_config(db, slot)


class LLMError(RuntimeError):
    pass


# Model ids a /models list returns that can't chat.
NOT_CHAT = re.compile(r"embed|tts|whisper|dall-e|davinci|babbage|moderation|transcribe|realtime|audio|image|rerank", re.I)


def _adapt(error: str, quirks: dict, has_schema: bool) -> dict | None:
    """What to change after the server refused a request, or None."""
    t = error.lower()
    if "max_completion_tokens" in t and quirks.get("tokens") != "max_completion_tokens":
        return {"tokens": "max_completion_tokens"}
    if "temperature" in t and quirks.get("temperature", True):
        return {"temperature": False}
    if "reasoning" in t and quirks.get("reasoning", True):
        return {"reasoning": False}
    if has_schema and any(w in t for w in ("response_format", "json_schema", "json schema", "structured output")):
        mode = quirks.get("json", "schema")
        if mode == "schema":
            return {"json": "object"}
        if mode == "object":
            return {"json": "prompt"}
    return None


def _schema_in_prompt(messages: list[dict], schema: dict) -> list[dict]:
    """For servers without a JSON-schema mode: describe the shape in words."""
    hint = "Answer with one JSON object only, no other text, matching this JSON Schema:\n" + json.dumps(schema)
    out = [dict(m) for m in messages]
    if out and out[0]["role"] == "system" and isinstance(out[0]["content"], str):
        out[0]["content"] += "\n\n" + hint
    else:
        out.insert(0, {"role": "system", "content": hint})
    return out


class AnswerCutOff(LLMError):
    """The model ran out of room partway through a JSON answer. `text` is what it wrote:
    it may hold health data, so it stays out of the message and the logs."""

    def __init__(self, text: str):
        super().__init__("The AI stopped before finishing its answer.")
        self.text = text


class LLM:
    def __init__(self, cfg: LLMConfig):
        self.cfg = cfg
        self.quirks = dict(cfg.quirks or {})
        headers = {"Content-Type": "application/json"}
        if cfg.api_key:
            headers["Authorization"] = f"Bearer {cfg.api_key}"
            p = providers.get(cfg.provider)
            if p and p.auth == "anthropic":
                headers["x-api-key"] = cfg.api_key
                headers["anthropic-version"] = "2023-06-01"
        headers.update({str(k): str(v) for k, v in (cfg.headers or {}).items()})
        # On this network only, unless TABBERHEALTH_AI_LOCAL_ONLY is off, and then outside only over https (house.py).
        self.http = httpx.Client(base_url=cfg.base_url.rstrip("/"), headers=headers, timeout=cfg.timeout, trust_env=False,
                                 transport=house.Transport(lambda h, p: not get_settings().ai_local_only))

    def chat(
        self,
        messages: list[dict],
        *,
        schema: dict | None = None,
        tools: list[dict] | None = None,
        temperature: float = 0.2,
        model: str | None = None,
        max_tokens: int = 2048,
    ) -> dict:
        for _ in range(4):
            body = self._body(messages, schema, tools, temperature, model, max_tokens)
            try:
                r = self.http.post("/chat/completions", json=body)
            except httpx.HTTPError as e:
                raise LLMError(f"Could not reach the AI at {self.cfg.base_url}: {e}") from e
            if r.status_code in (400, 422) and (fix := _adapt(r.text, self.quirks, schema is not None)):
                self.quirks.update(fix)
                continue
            break
        if r.status_code >= 400:
            raise LLMError(f"The AI returned {r.status_code}: {r.text[:300]}")
        data = r.json()
        try:
            choice = data["choices"][0]
            return {**choice["message"], "finish_reason": choice.get("finish_reason")}
        except (KeyError, IndexError) as e:
            raise LLMError(f"Unexpected reply from the AI: {str(data)[:300]}") from e

    def _body(self, messages, schema, tools, temperature, model, max_tokens) -> dict[str, Any]:
        q = self.quirks
        mode = q.get("json", "schema")
        body: dict[str, Any] = {
            "model": model or self.cfg.model,
            "messages": _schema_in_prompt(messages, schema) if schema and mode != "schema" else messages,
            "stream": False,
            q.get("tokens", "max_tokens"): max_tokens,
        }
        if q.get("temperature", True):
            body["temperature"] = temperature
        if self.cfg.provider == "ollama" and q.get("reasoning", True):
            # Models that think by default (qwen3, gemma4) otherwise spend the whole answer budget reasoning and
            # return nothing; Ollama has no per-model switch. Models that don't think ignore it.
            body["reasoning_effort"] = "none"
        if schema and mode == "schema":
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "out", "schema": schema, "strict": True}}
        elif schema and mode == "object":
            body["response_format"] = {"type": "json_object"}
        if tools:
            body["tools"] = tools
        return body

    def json(self, messages: list[dict], schema: dict, **kw) -> dict:
        for attempt in range(2):
            msg = self.chat(messages, schema=schema, temperature=0, **kw)
            text = (msg.get("content") or "").strip()
            if text.startswith("```"):
                text = text.strip("`").removeprefix("json").strip()
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                pass
            start, end = text.find("{"), text.rfind("}")
            if 0 <= start < end:
                try:
                    return json.loads(text[start:end + 1])
                except json.JSONDecodeError:
                    pass
            if msg.get("finish_reason") == "length":
                raise AnswerCutOff(text)
            if attempt or self.quirks.get("json") == "prompt":
                break
            self.quirks["json"] = "prompt"  # the server ignored the JSON mode: say it in words
        raise LLMError(f"The AI's answer was not valid JSON: {text[:200]}")

    def models(self) -> list[str]:
        try:
            r = self.http.get("/models")
            r.raise_for_status()
            ids = {str(m["id"]).removeprefix("models/") for m in r.json().get("data", [])}
            return sorted(i for i in ids if not NOT_CHAT.search(i))
        except (httpx.HTTPError, KeyError, ValueError):
            return []


def image_part(png: bytes) -> dict:
    return {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(png).decode()}}


def test_connection(cfg: LLMConfig) -> dict:
    """What the settings page shows: reachable, models, speed, tool calling,
    structured answers, and what the provider needed (quirks)."""
    out: dict[str, Any] = {"ok": False, "local": providers.is_local_url(cfg.base_url)}
    llm = LLM(cfg)
    out["models"] = llm.models()
    if not cfg.model:
        out["ok"] = bool(out["models"])
        out["message"] = "Connected. Pick a model." if out["models"] else "No models found at that address. Check the address and key."
        return out
    t0 = time.monotonic()
    try:
        msg = llm.chat([{"role": "user", "content": "Reply with the single word: ready"}], max_tokens=256, temperature=0)
    except LLMError as e:
        out["message"] = str(e)
        return out
    out["latency_s"] = round(time.monotonic() - t0, 2)
    out["reply"] = (msg.get("content") or "").strip()[:40]
    tool = {"type": "function", "function": {"name": "echo", "description": "Echo a number",
            "parameters": {"type": "object", "properties": {"n": {"type": "integer"}}, "required": ["n"]}}}
    try:
        m = llm.chat([{"role": "user", "content": "Call echo with n=7."}], tools=[tool], max_tokens=256, temperature=0)
        out["supports_tools"] = bool(m.get("tool_calls"))
    except LLMError:
        out["supports_tools"] = False
    shape = {"type": "object", "additionalProperties": False, "required": ["n"], "properties": {"n": {"type": "integer"}}}
    try:
        out["structured"] = llm.json([{"role": "user", "content": "The number seven, as JSON with the key n."}], shape,
                                     max_tokens=256).get("n") == 7
    except LLMError:
        out["structured"] = False
    out["quirks"] = llm.quirks
    out["ok"] = True
    out["message"] = f"{cfg.model} answered in {out['latency_s']} s."
    return out
