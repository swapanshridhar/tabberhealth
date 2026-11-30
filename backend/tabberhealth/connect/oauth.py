"""OAuth 2.0 authorization code with PKCE (S256): starting a sign-in, checking what comes back, keeping tokens fresh.

The state is random, kept only as a hash, tied to the account that started
the sign-in, and good for ten minutes, once. Tokens are kept with SealedText
and never logged or shown."""

from __future__ import annotations

import base64
import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Connection
from . import net, redirect_uri

STATE_MINUTES = 10


def _digest(v: str) -> str:
    return hashlib.sha256(v.encode()).hexdigest()


def pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def start(conn: Connection, client_id: str, scope: str, extra: dict | None = None) -> str:
    """Where to send the person to sign in. `extra` holds what a service adds, such as SMART's `aud`."""
    state = secrets.token_urlsafe(32)
    verifier, challenge = pkce()
    conn.oauth_state = _digest(state)
    conn.oauth_verifier = verifier
    conn.oauth_started_at = datetime.now(UTC)
    url = conn.endpoints["authorize"]
    net.check_url(url)
    q = {"response_type": "code", "client_id": client_id, "redirect_uri": redirect_uri(), "scope": scope, "state": state,
         "code_challenge": challenge, "code_challenge_method": "S256", **(extra or {})}
    return url + ("&" if "?" in url else "?") + urlencode(q)


def take_state(db: Session, state: str, account_id) -> Connection | None:
    """The connection this sign-in was for, if the state is one we gave this account in the last ten minutes. Used once."""
    if not state or len(state) > 200:
        return None
    conn = db.scalar(select(Connection).where(Connection.oauth_state == _digest(state)))
    if not conn:
        return None
    fresh = conn.oauth_started_at and datetime.now(UTC) - conn.oauth_started_at < timedelta(minutes=STATE_MINUTES)
    conn.oauth_state = None  # once only, whatever happens next
    if not fresh or conn.started_by != account_id:
        conn.oauth_verifier = None
        return None
    return conn


def _client_auth(conn: Connection, client_id: str, secret: str, form: dict) -> tuple[str, str] | None:
    """A secret goes as HTTP Basic where the server takes that, in the form otherwise. Without one, the id goes in the form."""
    if not secret:
        form["client_id"] = client_id
        return None
    if "client_secret_basic" in (conn.endpoints.get("auth_methods") or ["client_secret_basic"]):
        return client_id, secret
    form.update(client_id=client_id, client_secret=secret)
    return None


def _keep(conn: Connection, tok: dict) -> dict:
    access = tok.get("access_token")
    if not access or not isinstance(access, str):
        raise net.Failed("The sign-in didn’t give TabberHealth access.")
    conn.access_token = access
    if isinstance(tok.get("scope"), str):
        conn.granted_scope = tok["scope"][:4000]  # what this sign-in may read, as the source says: not what was asked for
    if tok.get("refresh_token"):
        conn.refresh_token = tok["refresh_token"]  # Whoop and others hand out a new one each time
    try:
        conn.expires_at = datetime.now(UTC) + timedelta(seconds=max(60, int(tok.get("expires_in") or 3600)))
    except (TypeError, ValueError):
        conn.expires_at = datetime.now(UTC) + timedelta(hours=1)
    return tok


def exchange(conn: Connection, code: str, client_id: str, secret: str) -> dict:
    verifier = conn.oauth_verifier
    conn.oauth_verifier = None
    if not verifier or not code:
        raise net.Failed("The sign-in didn’t finish.")
    form = {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri(), "code_verifier": verifier}
    basic = _client_auth(conn, client_id, secret, form)
    return _keep(conn, net.post_form(conn.endpoints["token"], form, basic=basic))


class SignInAgain(Exception):
    """The access has run out and can't be renewed here: someone has to sign in at the source again."""


def fresh_token(conn: Connection, client_id: str, secret: str) -> str:
    """An access token that works for the next few minutes, renewing it if it can."""
    if conn.access_token and conn.expires_at and conn.expires_at > datetime.now(UTC) + timedelta(minutes=2):
        return conn.access_token
    if not conn.refresh_token:
        raise SignInAgain()
    form = {"grant_type": "refresh_token", "refresh_token": conn.refresh_token}
    if conn.service == "whoop":
        form["scope"] = "offline"  # Whoop asks for it on each refresh
    basic = _client_auth(conn, client_id, secret, form)
    try:
        _keep(conn, net.post_form(conn.endpoints["token"], form, basic=basic))
    except net.Failed as e:
        if e.status in (400, 401, 403):  # the source no longer accepts it: revoked, or run out
            conn.refresh_token = None
            raise SignInAgain() from e
        raise
    return conn.access_token


def revoke(conn: Connection, client_id: str, secret: str) -> bool:
    """Tell the source to forget TabberHealth's access, where it can be told. True if it was."""
    url = conn.endpoints.get("revoke")
    if not url:
        return False
    ok = False
    for kind, tok in (("refresh_token", conn.refresh_token), ("access_token", conn.access_token)):
        if not tok:
            continue
        form = {"token": tok, "token_type_hint": kind}
        basic = _client_auth(conn, client_id, secret, form)
        try:
            net.post_form(url, form, basic=basic)
            ok = True
        except (net.Failed, net.Refused):
            pass
    return ok


def forget(conn: Connection) -> None:
    conn.access_token = conn.refresh_token = conn.oauth_verifier = conn.oauth_state = None
    conn.expires_at = None
