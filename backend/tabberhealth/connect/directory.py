"""Finding a hospital by name, from a list the household's own server keeps.

Most people know the hospital, not the software behind its portal, so Settings offers a search by name. Epic publishes
every hospital's address as a FHIR Bundle of Endpoints. Its terms let you keep a copy for yourself and share it only by
linking to it, so TabberHealth ships no copy: whoever runs a server may download one and name it in
TABBERHEALTH_CONNECT_DIRECTORY. Without one, Settings asks for the address instead. The list only says what exists;
what this server may reach is still TABBERHEALTH_CONNECT_HOSTS.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from urllib.parse import urlsplit

from ..config import get_settings

log = logging.getLogger(__name__)
MAX_BYTES = 10_000_000
_cache: tuple[tuple[str, float], list[dict]] | None = None


def _read(raw: dict) -> list[dict]:
    seen: dict[tuple[str, str], dict] = {}
    for e in raw.get("entry") or []:
        r = e.get("resource") or {}
        name, address = str(r.get("name") or "").strip(), str(r.get("address") or "").strip()
        if r.get("resourceType") != "Endpoint" or r.get("status") != "active" or not name or urlsplit(address).scheme != "https":
            continue
        seen[(name.lower(), address.lower())] = {"name": name[:120], "address": address, "host": urlsplit(address).netloc.lower()}
    return sorted(seen.values(), key=lambda h: h["name"].lower())


def load() -> tuple[list[dict], str | None]:
    """The hospitals in the server's list, and when that list was saved. Empty when there is no list or it can't be read."""
    global _cache
    path = get_settings().connect_directory
    if not path:
        return [], None
    try:
        st = path.stat()
        if st.st_size > MAX_BYTES:
            raise ValueError("too large")
        key = (str(path), st.st_mtime)
        if not _cache or _cache[0] != key:
            _cache = (key, _read(json.loads(path.read_text(encoding="utf-8"))))
    except (OSError, ValueError):
        log.warning("the list of hospitals couldn't be read")
        return [], None
    return _cache[1], datetime.fromtimestamp(st.st_mtime, UTC).isoformat()
