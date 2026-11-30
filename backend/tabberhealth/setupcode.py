"""The one-time setup code.

Until the first account exists, whoever reaches TabberHealth could make
themselves its admin. The setup wizard therefore asks for a code that only
whoever runs the server can see: it is printed in the log when TabberHealth
starts, and `tabberhealth setup-code` shows it. A deployer can choose it in
advance with TABBERHEALTH_SETUP_CODE. It is deleted once setup is done.
"""

from __future__ import annotations

import hmac
import secrets
import sys

from .config import get_settings

ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I to misread


def _norm(code: str) -> str:
    return "".join(c for c in code.upper() if c.isalnum())


def current() -> str:
    s = get_settings()
    if s.setup_code:
        return s.setup_code.strip()
    f = s.data_dir / "setup-code"
    if f.exists():
        return f.read_text().strip()
    code = "-".join("".join(secrets.choice(ALPHABET) for _ in range(4)) for _ in range(2))
    s.data_dir.mkdir(parents=True, exist_ok=True)
    f.write_text(code)
    f.chmod(0o600)
    return code


def check(given: str | None) -> bool:
    return bool(given) and hmac.compare_digest(_norm(given), _norm(current()))


def done() -> None:
    (get_settings().data_dir / "setup-code").unlink(missing_ok=True)


def announce() -> None:
    """One plain line in the log, easy to find: docker logs tabberhealth | grep "Setup code"."""
    s = get_settings()
    base = s.public_url.rstrip("/") or f"http://<this server>:{s.port}"
    code = current()
    print(f"Setup code {code}: open {base}/?setup={code}", file=sys.stderr, flush=True)
