"""The AI services TabberHealth knows how to connect to, and whether an address
is on the household's own network.

Every provider here speaks the OpenAI chat API, natively or through a
compatibility endpoint. The settings page reads this list, so adding a
provider is one entry.
"""

from __future__ import annotations

import ipaddress
import socket
import time
from dataclasses import asdict, dataclass
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Provider:
    id: str
    name: str
    where: str  # "local": runs on your network; "cloud": a company's servers; "other": unknown
    base_url: str = ""
    key: str = "required"  # "none", "optional" or "required"
    auth: str = "bearer"  # "anthropic" also sends x-api-key and anthropic-version
    key_url: str = ""
    note: str = ""
    headers: bool = False  # offers extra request headers
    experimental: bool = False


PROVIDERS: list[Provider] = [
    Provider("ollama", "Ollama", "local", key="none",
             note="Runs models on your own computer or server. TabberHealth looks for it on the usual addresses."),
    Provider("server", "Your own server", "local", key="optional", headers=True,
             note="LM Studio, llama.cpp, vLLM, LiteLLM, or a gateway in front of Ollama: anything with an OpenAI-style /v1 address."),
    Provider("openai", "OpenAI", "cloud", "https://api.openai.com/v1",
             key_url="https://platform.openai.com/api-keys"),
    Provider("anthropic", "Anthropic (Claude)", "cloud", "https://api.anthropic.com/v1", auth="anthropic",
             key_url="https://console.anthropic.com/settings/keys",
             note="Uses Anthropic's OpenAI-compatible endpoint, which Anthropic describes as meant for trying models out."),
    Provider("gemini", "Google Gemini", "cloud", "https://generativelanguage.googleapis.com/v1beta/openai",
             key_url="https://aistudio.google.com/apikey"),
    Provider("kimi", "Kimi (Moonshot AI)", "cloud", "https://api.moonshot.ai/v1",
             key_url="https://platform.moonshot.ai/console/api-keys",
             note="Accounts made in mainland China use https://api.moonshot.cn/v1 instead."),
    Provider("deepseek", "DeepSeek", "cloud", "https://api.deepseek.com/v1",
             key_url="https://platform.deepseek.com/api_keys"),
    Provider("mistral", "Mistral", "cloud", "https://api.mistral.ai/v1",
             key_url="https://console.mistral.ai/api-keys"),
    Provider("groq", "Groq", "cloud", "https://api.groq.com/openai/v1",
             key_url="https://console.groq.com/keys"),
    Provider("openrouter", "OpenRouter", "cloud", "https://openrouter.ai/api/v1",
             key_url="https://openrouter.ai/settings/keys", note="One key for models from many companies."),
    Provider("xai", "xAI (Grok)", "cloud", "https://api.x.ai/v1", key_url="https://console.x.ai"),
    Provider("other", "Other service", "other", key="optional", headers=True, experimental=True,
             note="Any service with an OpenAI-compatible /chat/completions endpoint."),
]

BY_ID = {p.id: p for p in PROVIDERS}


def get(provider_id: str) -> Provider | None:
    return BY_ID.get(provider_id)


def public() -> list[dict]:
    return [asdict(p) for p in PROVIDERS]


def guess(base_url: str) -> str:
    """The provider of a setting saved before providers existed."""
    url = base_url.rstrip("/")
    for p in PROVIDERS:
        if p.base_url and url == p.base_url:
            return p.id
    if ":11434" in url:
        return "ollama"
    return "server" if url else ""


_seen: dict[str, tuple[float, bool | None]] = {}
LOCAL_SUFFIXES = (".local", ".lan", ".internal", ".home.arpa", ".localhost")


def cloud_model(name: str | None) -> bool:
    """A model Ollama runs on its own cloud, though it's asked on this network: "gpt-oss:120b-cloud", "glm-4.6:cloud".
    What it's sent leaves the house."""
    n = (name or "").strip().lower()
    return n.endswith("-cloud") or n.endswith(":cloud")


def is_local_url(url: str) -> bool | None:
    """True when every address the host resolves to is private (LAN, Docker,
    Tailscale, this machine); False when any is public; None when it can't be
    told. A name like llm.example.com that resolves to the LAN counts as local."""
    try:
        host = urlsplit(url).hostname
    except ValueError:
        return None
    if not host:
        return None
    hit = _seen.get(host)
    if hit and time.monotonic() - hit[0] < 600:
        return hit[1]
    try:
        addrs = {ipaddress.ip_address(host)}
    except ValueError:
        try:
            addrs = {ipaddress.ip_address(a[4][0].split("%")[0]) for a in socket.getaddrinfo(host, None)}
        except (OSError, ValueError):
            # Names that can only exist on a home network: an mDNS .local, a .lan, a Docker service name.
            return True if "." not in host or host.endswith(LOCAL_SUFFIXES) else None
    out = not any(a.is_global for a in addrs) if addrs else None
    _seen[host] = (time.monotonic(), out)
    return out
