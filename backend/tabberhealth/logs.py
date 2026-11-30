"""How the web app and the worker log: plain lines, and never an address with a secret in it."""

from __future__ import annotations

import logging


def setup() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # httpx logs every request's full address at INFO, and ours carry secrets: the heartbeat's push token, a login's
    # ntfy topic (anyone who knows it can read it), a health system's address with a patient in it. Only its
    # warnings are kept; the app says in its own words what it sent where.
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)
