"""Connections: a person's own records brought in from a health system (SMART on FHIR, Epic first) or from Whoop.

Three people decide. Whoever runs the server names the outside hosts it may
reach (TABBERHEALTH_CONNECT_HOSTS); with none, nothing here works and Settings
says so. A household admin turns each kind of connection on and enters the
app registration the household made with Epic or Whoop. Then someone who may
edit a person's record connects it, signing in at the source.

Records only come in. What leaves the server is the sign-in (OAuth, with
PKCE) and requests for the person's own records, by the id the source gave
them; net.py makes that the only thing that can leave. Tokens are kept
encrypted (SealedText) and never logged.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Setting
from ..sealed import seal, unseal
from . import net


@dataclass(frozen=True)
class Service:
    key: str
    name: str
    about: str
    needs_secret: bool
    kind: str  # records: a health system's records, which come when they come | device: readings expected every day


SERVICES = {
    "smart": Service("smart", "Hospital records",
                     "A health system’s patient portal, such as Epic MyChart, over SMART on FHIR: lab results, readings, "
                     "reports, allergies, problems, vaccinations, procedures, visit notes, referrals and medicines to check.",
                     needs_secret=False, kind="records"),
    "whoop": Service("whoop", "Whoop", "Recovery, sleep, strain and workouts from Whoop.", needs_secret=True, kind="device"),
    "wyze": Service("wyze", "Wyze scale", "Weight and body fat from a Wyze scale, signed in with each person’s own Wyze "
                    "account and developer key.", needs_secret=False, kind="device"),
}
EVERY_HOURS = (6, 12, 24)
DEFAULT_HOURS = 6  # a reading a day and a lab result the day it's out both show the same morning
DEVICE_TIMES = ["09:30", "21:30"]  # Whoop and Wyze: once the night's sleep is in, and again in the evening
MOST_TIMES = 4
KEY = "connections"


def _times(v) -> list[str] | None:
    """Clock times ("HH:MM", the server's own time zone) for the devices, in order; None if they aren't usable."""
    if not isinstance(v, list) or not 0 < len(v) <= MOST_TIMES:
        return None
    if not all(isinstance(t, str) and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t) for t in v):
        return None
    return sorted(set(v))


def load(db: Session) -> dict:
    """The household's choices: which connections are on, the app registrations, how often to check."""
    s = db.get(Setting, KEY)
    v = s.value if s and isinstance(s.value, dict) else {}
    out = {"every_hours": v["every_hours"] if v.get("every_hours") in EVERY_HOURS else DEFAULT_HOURS,
           "device_times": _times(v.get("device_times")) or list(DEVICE_TIMES)}
    for k in SERVICES:
        c = v.get(k) or {}
        out[k] = {"on": bool(c.get("on")), "wider": bool(c.get("wider")), "client_id": c.get("client_id") or "", "client_secret": unseal(c.get("client_secret")),
                  "secrets": {base: unseal(s) for base, s in (c.get("secrets") or {}).items()}}
    return out


def _store(db: Session, cur: dict) -> None:
    stored = {"every_hours": cur["every_hours"], "device_times": cur["device_times"],
              **{k: {**cur[k], "client_secret": seal(cur[k]["client_secret"]),
                     "secrets": {base: seal(s) for base, s in cur[k]["secrets"].items()}} for k in SERVICES}}
    db.merge(Setting(key=KEY, value=stored))
    db.commit()


def save(db: Session, values: dict) -> dict:
    cur = load(db)
    if values.get("every_hours") in EVERY_HOURS:
        cur["every_hours"] = values["every_hours"]
    if times := _times(values.get("device_times")):
        cur["device_times"] = times
    for k in SERVICES:
        if k in values:
            cur[k].update({x: y for x, y in values[k].items() if x in ("on", "wider", "client_id", "client_secret") and y is not None})
    _store(db, cur)
    return load(db)


def next_check(conf: dict, service: str, now: datetime) -> datetime:
    """When a connection is next checked: a hospital every so many hours, a device at the household's clock times, in
    the server's own time zone (TZ), as medicine reminders are."""
    if SERVICES[service].kind != "device":
        return now + timedelta(hours=conf["every_hours"])
    day = now.astimezone().replace(tzinfo=None)
    for days in (0, 1):
        for t in conf["device_times"]:
            h, m = map(int, t.split(":"))
            at = (day + timedelta(days=days)).replace(hour=h, minute=m, second=0, microsecond=0).astimezone()
            if at > now:
                return at.astimezone(UTC)
    raise AssertionError("a device always has a time within a day")


def gap_hours(conf: dict, service: str) -> float:
    """The longest a connection waits between checks, for saying when it has gone quiet for too long."""
    if SERVICES[service].kind != "device":
        return conf["every_hours"]
    mins = [int(t[:2]) * 60 + int(t[3:]) for t in conf["device_times"]]
    return max((b - a) % 1440 or 1440 for a, b in zip(mins, mins[1:] + mins[:1], strict=True)) / 60


def save_secret(db: Session, base_url: str, secret: str) -> None:
    """One hospital's client secret. Epic has a separate one for each organisation; empty forgets it."""
    cur = load(db)
    if secret:
        cur["smart"]["secrets"][base_url] = secret
    else:
        cur["smart"]["secrets"].pop(base_url, None)
    _store(db, cur)


def secret_for(conf: dict, base_url: str | None) -> str:
    """The client secret for this source: its own if it has one, otherwise the household's."""
    return conf["secrets"].get(base_url or "") or conf["client_secret"]


def redirect_uri() -> str:
    return get_settings().public_url.rstrip("/") + "/api/connect/callback"


def whoop_url() -> str:
    return get_settings().whoop_url.rstrip("/")


def server_why() -> str | None:
    """Why no connection can work on this server, in plain words, or None if they can."""
    if not net.available():
        return ("This server isn’t set up to reach services outside your home, so this isn’t available. "
                "Whoever runs the server decides that.")
    public = get_settings().public_url
    if not public or urlsplit(public).scheme not in ("http", "https"):
        return ("This server needs its own address set (TABBERHEALTH_PUBLIC_URL), so that signing in somewhere "
                "else can come back here. Whoever runs the server can set it.")
    return None


def why_not(db: Session, service: str, conf: dict | None = None) -> str | None:
    """Why this kind of connection can't be used now, or None when it can."""
    if service not in SERVICES:
        return "TabberHealth doesn’t know that service."
    if why := server_why():
        return why
    if service == "whoop":
        try:
            net.check_url(whoop_url())
        except net.Refused:
            return "This server isn’t allowed to reach Whoop. Whoever runs it can add Whoop’s address to the allowed hosts."
    if service == "wyze":
        from . import wyze

        try:
            for b in wyze.bases():
                net.check_url(b)
        except net.Refused:
            return ("This server isn’t allowed to reach Wyze. Whoever runs it can add " +
                    ", ".join(sorted({b.split("//")[1] for b in wyze.bases()})) + " to the allowed hosts.")
    c = (conf or load(db))[service]
    if not c["on"]:
        return "A household admin hasn’t turned this on."
    if service == "wyze":
        return None  # no household registration: each person signs in with their own Wyze key
    if not c["client_id"] or (SERVICES[service].needs_secret and not c["client_secret"]):
        return "A household admin needs to enter the household’s app registration first."
    return None


class NotAvailable(Exception):
    pass


def require(db: Session, service: str) -> dict:
    """The service's settings, if a connection may be used now; NotAvailable says why not."""
    conf = load(db)
    if why := why_not(db, service, conf):
        raise NotAvailable(why)
    return conf[service]
