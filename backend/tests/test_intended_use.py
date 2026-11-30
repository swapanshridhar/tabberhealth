"""What TabberHealth is and isn't: everyone confirms it once, the words keep the
essentials, the AI keeps its limits, the support note keeps its numbers, and
nothing phones home. These fail if a change quietly removes a safeguard."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

from test_api import setup_alex

from tabberhealth import notice
from tabberhealth.ai.chat import RULES
from tabberhealth.config import get_settings

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "web" / "src"


def _text(p: Path) -> str:
    return re.sub(r"\s+", " ", p.read_text().replace("’", "'"))


def test_everyone_confirms_it_once(client):
    setup_alex(client)
    assert client.get("/api/me").json()["understood"] is False
    assert client.patch("/api/me", json={"understood": True}).status_code == 200
    assert client.get("/api/me").json()["understood"] is True


def test_a_new_version_is_read_again(client, monkeypatch):
    setup_alex(client)
    client.patch("/api/me", json={"understood": True})
    monkeypatch.setattr(notice, "VERSION", "2")
    assert client.get("/api/me").json()["understood"] is False


def test_the_source_is_offered(client, monkeypatch):
    assert client.get("/api/state").json()["source_url"] == "https://github.com/swapanshridhar/tabberhealth"  # AGPL-3.0 section 13
    # an image built from a commit links that commit: the source of this version, not whatever is newest
    monkeypatch.setattr(get_settings(), "commit", "f58b0635c0ffee")
    assert client.get("/api/state").json()["source_url"] == "https://github.com/swapanshridhar/tabberhealth/tree/f58b0635c0ffee"
    monkeypatch.setattr(get_settings(), "source_url", "https://code.example.org/me/tabberhealth")  # elsewhere: as set
    assert client.get("/api/state").json()["source_url"] == "https://code.example.org/me/tabberhealth"
    monkeypatch.setattr(get_settings(), "source_url", "https://github.com/swapanshridhar/tabberhealth")
    monkeypatch.setattr(get_settings(), "commit", "../../evil")  # only a commit id is ever put in the link
    assert client.get("/api/state").json()["source_url"] == "https://github.com/swapanshridhar/tabberhealth"


ESSENTIALS = ["not a medical device", "diagnose", "start, stop or change a medicine", "emergency", "no warranty", "can be wrong"]


def test_the_words_keep_the_essentials():
    for path in (WEB / "components" / "Notice.tsx", ROOT / "docs" / "intended-use.md"):
        t = _text(path).lower()
        missing = [e for e in ESSENTIALS if e not in t and e.replace("can be wrong", "not always right") not in t]
        assert not missing, f"{path.name} no longer says: {missing}"
    assert "## Not a medical device" in (ROOT / "README.md").read_text()
    assert "not a diagnosis" in _text(WEB / "pages" / "VisitPrep.tsx")


def test_the_ai_keeps_its_limits():
    r = re.sub(r"\s+", " ", RULES)
    assert "Never diagnose" in r and "start, stop or change a medicine or dose" in r
    assert "Don't say which explanation is likely or what the person has" in r
    assert "question for their doctor" in r and "contact their doctor today" in r
    assert "local emergency number now" in r
    for number in ("988", "14416", "116 123", "findahelpline.com"):  # the same lines as the support note
        assert number in r
    assert "Never give amounts or methods" in r


def test_the_support_note_keeps_its_numbers_and_promises_nothing():
    t = _text(WEB / "components" / "wellbeing" / "Support.tsx")
    for number in ("988", "14416", "116 123", "findahelpline.com", "local emergency number"):
        assert number in t
    assert "isn't an emergency service" in t and "send alerts" in t
    shown = re.sub(r"/\*.*?\*/", "", t)  # what people read, not the comments about it
    assert not re.search(r"\b(we|TabberHealth) (detected|noticed|is watching|will alert)", shown)


def test_an_ask_that_fails_still_points_to_help():
    assert "call your local emergency number" in _text(WEB / "components" / "ask" / "Conversation.tsx")


# Addresses the server may contact, and why. Everything else is up to the household's settings.
SERVER_HOSTS = {
    "ollama": "the default AI address, on the household's own network",
    "host.docker.internal": "looking for an AI on the same machine",
    "172.17.0.1": "looking for an AI on the same machine",
    "github.com": "shown as where the source code is; never fetched",
    "api.prod.whoop.com": "Whoop, only if the server's operator allows it (TABBERHEALTH_CONNECT_HOSTS) and someone connects Whoop",
    **{h: "a Wyze scale, only if the server's operator allows it (TABBERHEALTH_CONNECT_HOSTS) and someone connects Wyze"
       for h in ("auth-prod.api.wyze.com", "api.wyzecam.com", "wyze-scale-service.wyzecam.com", "wyze-pluto-service.wyzecam.com")},
    **{h: "lab reports by email, read-only, only if the operator allows it (TABBERHEALTH_CONNECT_HOSTS) and an admin links a mailbox"
       for h in ("gmail.googleapis.com", "oauth2.googleapis.com")},
}
NOT_CONTACTED = {"www.w3.org", "loinc.org", "terminology.hl7.org", "unitsofmeasure.org",  # names inside documents
                 "open.epic.com",  # Epic's list of health systems' FHIR addresses: a link people open themselves
                 "accounts.google.com",  # Google's sign-in page, which the admin's browser opens to link a mailbox
                 "www.googleapis.com"}  # the name of Gmail's read-only scope


def test_nothing_phones_home():
    for path in (ROOT / "backend" / "tabberhealth").rglob("*.py"):
        rel = path.relative_to(ROOT).as_posix()
        if rel == "backend/tabberhealth/ai/providers.py":
            continue  # cloud AI addresses, used only when the household chooses that provider and adds a key
        for host in re.findall(r"https?://([a-zA-Z0-9.-]+)", path.read_text()):
            host = host.rstrip(".")
            if host and host not in ("localhost", "127.0.0.1") and not host.endswith("example.com"):
                assert host in SERVER_HOSTS or host in NOT_CONTACTED, f"{rel} has a new address: {host}"


TELEMETRY = re.compile(r"sentry|posthog|segment|mixpanel|amplitude|datadog|newrelic|bugsnag|rollbar|logrocket|"
                       r"google-analytics|gtag|plausible|opentelemetry-(sdk|exporter)", re.I)


def test_no_telemetry_libraries():
    py = tomllib.loads((ROOT / "backend" / "pyproject.toml").read_text())["project"]["dependencies"]
    lock = (ROOT / "backend" / "uv.lock").read_text()
    web = (ROOT / "web" / "package.json").read_text()
    assert not [d for d in py if TELEMETRY.search(d)]
    assert not TELEMETRY.search(" ".join(re.findall(r'^name = "([^"]+)"', lock, re.M)))
    assert not TELEMETRY.search(web)
    for path in WEB.rglob("*.ts*"):
        for host in re.findall(r"https?://([a-zA-Z0-9.-]*[a-zA-Z0-9])", path.read_text()):
            # the support lines, the page where a Wyze key is made (opened by people), and examples shown in empty fields
            assert host in ("findahelpline.com", "hc-ping.com", "192.168.1.20", "developer-api-console.wyze.com") or host.endswith("example.com"), \
                f"{path.name} has a new address: {host}"


def test_hindi_keeps_every_help_number_and_safety_line():
    """A safety line missing from the Hindi would fall back to English for someone who can't read it."""
    hi = _text(WEB / "lib" / "hi.ts")
    support = _text(WEB / "components" / "wellbeing" / "Support.tsx")
    for text in re.findall(r"t\(\s*'([^']+)'", support):
        assert f"'{text}'" in hi or f"{text}:" in hi, text
    for text in ("Call your doctor today", "Labs treat this value as urgent", "Before food", "After food", "On an empty stomach"):
        assert text in hi
