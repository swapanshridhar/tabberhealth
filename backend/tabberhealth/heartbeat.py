"""The heartbeat: TabberHealth checks in with a monitor the household already
runs (an Uptime Kuma push monitor, Healthchecks.io, or anything that alerts
when check-ins stop). If TabberHealth, its container or its server goes down,
the check-ins stop and that monitor says so: the one thing TabberHealth can't
report about itself.

A check-in carries nothing about anyone: at most how many problems Settings
-> Health lists, so the monitor can turn red for those too.
"""

from __future__ import annotations

import logging
import time
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx
from sqlalchemy.orm import Session

from . import problems
from .config import get_settings
from .models import Setting

log = logging.getLogger("tabberhealth.heartbeat")
EVERY_S = 300
_last = 0.0


def address(db: Session) -> tuple[str, bool]:
    """The check-in address and whether to report problems; the environment wins."""
    s = db.get(Setting, "general")
    g = s.value if s and isinstance(s.value, dict) else {}
    return (get_settings().heartbeat_url or g.get("heartbeat_url") or "").strip(), g.get("heartbeat_problems", True) is not False


def with_status(url: str, open_problems: int) -> str:
    """The URL to call: up, or down with how many problems, in the monitor's own terms."""
    parts = urlsplit(url)
    if "/api/push/" in parts.path:  # Uptime Kuma push monitor
        q = dict(parse_qsl(parts.query, keep_blank_values=True))
        q["status"] = "down" if open_problems else "up"
        q["msg"] = f"{open_problems} problem{'s' if open_problems != 1 else ''} in TabberHealth" if open_problems else "OK"
        return urlunsplit(parts._replace(query=urlencode(q)))
    if parts.netloc.endswith("hc-ping.com") and open_problems:  # Healthchecks.io: /fail marks it failing
        return urlunsplit(parts._replace(path=parts.path.rstrip("/") + "/fail"))
    return url


def beat(db: Session, force: bool = False) -> bool | None:
    """Check in if it's time. None: nothing configured or not due; else whether it got through."""
    global _last
    url, report = address(db)
    if not url or (not force and time.monotonic() - _last < EVERY_S):
        return None
    _last = time.monotonic()
    target = with_status(url, problems.open_count(db) if report else 0)
    try:
        ok = httpx.get(target, timeout=10).status_code < 400
    except httpx.HTTPError as e:
        log.warning("heartbeat didn't get through: %s", type(e).__name__)
        ok = False
    return ok
