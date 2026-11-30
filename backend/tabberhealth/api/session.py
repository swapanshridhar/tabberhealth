"""Sign in with a password or with the household's single sign-on."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime
from typing import Literal

from authlib.integrations.httpx_client import AsyncOAuth2Client
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import notice, problems, sections
from ..auth import (
    accessible_people,
    audit,
    current_account,
    end_other_sessions,
    end_session,
    hash_password,
    login_limiter,
    start_session,
    verify_password,
)
from ..config import get_settings
from ..db import get_db
from ..models import Account, Person
from ..serialize import person

router = APIRouter(prefix="/api")


class LoginIn(BaseModel):
    email: str
    password: str


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    email = body.email.lower().strip()
    keys = ("email:" + email, "ip:" + (request.client.host if request.client else "?"))
    if login_limiter.blocked(*keys):
        raise HTTPException(429, "Too many tries. Wait 15 minutes and try again.")
    acc = db.scalar(select(Account).where(Account.email == email))
    if not verify_password(body.password, acc.password_hash if acc else None):
        login_limiter.failed(*keys)
        raise HTTPException(401, "That email and password don't match.")
    login_limiter.clear(keys[0])
    start_session(db, acc, response, secure=request.url.scheme == "https")
    return {"ok": True}


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    end_session(db, request, response)
    return {"ok": True}


@router.get("/me")
def me(db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    return {
        "id": str(acc.id), "email": acc.email, "name": acc.display_name, "is_admin": acc.is_admin,
        "simple_mode": acc.simple_mode, "language": acc.language, "has_password": bool(acc.password_hash),
        "understood": acc.understood_version == notice.VERSION,
        "problems": problems.open_count(db) if acc.is_admin else 0,
        "sections": sorted(sections.enabled(db)),  # the optional ones the household has switched on
        "people": [person(p, r.value) for p, r in accessible_people(db, acc)],
        "handovers": [{"person_id": str(p.id), "name": p.name, "from": (db.get(Account, p.handover_from).display_name if p.handover_from else None)}
                      for p in db.scalars(select(Person).where(Person.handover_to == acc.id))],
    }


class PrefsIn(BaseModel):
    simple_mode: bool | None = None
    language: Literal["en", "hi"] | None = None
    name: str | None = None
    password: str | None = None
    current_password: str | None = None  # needed to change a password that is already set
    understood: bool | None = None  # read "what TabberHealth is and isn't"


@router.patch("/me")
def update_me(body: PrefsIn, request: Request, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    if body.simple_mode is not None:
        acc.simple_mode = body.simple_mode
    if body.language:
        acc.language = body.language
    if body.name:
        acc.display_name = body.name
    if body.understood:
        acc.understood_version, acc.understood_at = notice.VERSION, datetime.now(UTC)
    if body.password:
        if len(body.password) < 10:
            raise HTTPException(422, "Use at least 10 characters.")
        if acc.password_hash and not verify_password(body.current_password or "", acc.password_hash):
            raise HTTPException(403, "Your current password isn't right.")
        acc.password_hash = hash_password(body.password)
        end_other_sessions(db, acc, request)  # a stolen session must not outlive the change
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- OIDC


async def _discovery() -> dict:
    import httpx

    s = get_settings()
    async with httpx.AsyncClient(timeout=10) as c:
        r = await c.get(s.oidc_issuer.rstrip("/") + "/.well-known/openid-configuration")
        r.raise_for_status()
        return r.json()


def _redirect_uri(request: Request) -> str:
    base = get_settings().public_url.rstrip("/") or str(request.base_url).rstrip("/")
    return base + "/api/oidc/callback"


@router.get("/oidc/login")
async def oidc_login(request: Request) -> RedirectResponse:
    s = get_settings()
    if not s.oidc_issuer:
        raise HTTPException(404, "Single sign-on is not set up")
    meta = await _discovery()
    state = secrets.token_urlsafe(24)
    client = AsyncOAuth2Client(s.oidc_client_id, s.oidc_client_secret, scope="openid email profile",
                               redirect_uri=_redirect_uri(request), code_challenge_method="S256")
    verifier = secrets.token_urlsafe(48)
    url, _ = client.create_authorization_url(meta["authorization_endpoint"], state=state, code_verifier=verifier)
    resp = RedirectResponse(url)
    resp.set_cookie("kc_oidc", f"{state}.{verifier}", max_age=600, httponly=True, samesite="lax",
                    secure=request.url.scheme == "https")
    return resp


class SignOnRefused(HTTPException):
    """A single sign-on turned away. The callback sends the browser back to the sign-in page with `code`,
    which says why in words (Login.tsx), rather than leaving it on the server's raw answer."""

    def __init__(self, code: str, detail: str, status: int = 403):
        super().__init__(status, detail)
        self.code = code


def link_sso_account(db: Session, sub: str, email: str, verified: bool) -> Account:
    """The account a single sign-on identity signs in to. The first time, it is
    found by email, but only if the provider vouches for the email, or the admin
    says users can't change it there (TABBERHEALTH_OIDC_TRUST_EMAIL): otherwise
    anyone who can edit their email at the provider could sign in as someone
    else. An account linked to one identity never moves to another."""
    acc = db.scalar(select(Account).where(Account.oidc_sub == sub))
    if acc:
        return acc
    acc = db.scalar(select(Account).where(Account.email == email))
    if not acc:
        # Only people an admin has added (by email) can sign in: no self sign-up.
        raise SignOnRefused("not-added", "Ask your household admin to add you to TabberHealth first.")
    if acc.oidc_sub:
        raise SignOnRefused("linked-elsewhere", "That TabberHealth account is linked to a different sign-in. Ask your household admin.")
    if not (verified or get_settings().oidc_trust_email):
        raise SignOnRefused("unverified", "Your sign-in provider hasn't confirmed this email address, so TabberHealth can't "
                                          "link it. Ask your household admin (see TABBERHEALTH_OIDC_TRUST_EMAIL).")
    return acc


def follow_admin_group(db: Session, acc: Account, groups: list[str] | None) -> None:
    """With TABBERHEALTH_OIDC_ADMIN_GROUP set, being admin follows that group at every single sign-on: joining it
    makes someone an admin, and leaving it stops them being one, wherever the admin came from. A provider that
    sends no groups at all changes nothing, since that says nothing about the group, and the last admin stays
    one, so the household is never left without anyone who can manage it."""
    group = get_settings().oidc_admin_group
    if not group or groups is None:
        return
    member = group in groups
    if member == acc.is_admin:
        return
    if not member and not db.scalar(select(Account.id).where(Account.is_admin.is_(True), Account.id != acc.id).limit(1)):
        return
    acc.is_admin = member
    audit(db, acc, None, "account.admin" if member else "account.not_admin", group=group)


@router.get("/oidc/callback")
async def oidc_callback(request: Request, db: Session = Depends(get_db)) -> RedirectResponse:
    try:
        acc, groups = await _signed_on(request, db)
    except SignOnRefused as e:
        resp = RedirectResponse(f"/?signin={e.code}")
        resp.delete_cookie("kc_oidc")
        return resp
    follow_admin_group(db, acc, groups)
    db.commit()
    resp = RedirectResponse("/")
    resp.delete_cookie("kc_oidc")
    start_session(db, acc, resp, secure=request.url.scheme == "https")
    return resp


async def _signed_on(request: Request, db: Session) -> tuple[Account, list[str] | None]:
    """The account the provider's answer signs in to, and the person's groups there (None if it sent none)."""
    s = get_settings()
    cookie = request.cookies.get("kc_oidc", "")
    state, _, verifier = cookie.partition(".")
    if not state or request.query_params.get("state") != state:
        raise SignOnRefused("expired", "Sign-in expired. Try again.", 400)
    if request.query_params.get("error"):  # turned down at the provider, such as Cancel on its sign-in page
        raise SignOnRefused("cancelled", "Sign-in was cancelled.", 400)
    meta = await _discovery()
    client = AsyncOAuth2Client(s.oidc_client_id, s.oidc_client_secret, redirect_uri=_redirect_uri(request))
    await client.fetch_token(meta["token_endpoint"], code=request.query_params.get("code"), code_verifier=verifier)
    info = (await client.get(meta["userinfo_endpoint"])).json()
    sub, email = info.get("sub"), (info.get("email") or "").lower()
    if not sub or not email:
        raise SignOnRefused("no-email", "The sign-in provider didn't share an email address.", 400)
    acc = link_sso_account(db, sub, email, info.get("email_verified") is True)
    acc.oidc_sub = sub
    groups = info.get("groups")
    return acc, [str(g) for g in groups] if isinstance(groups, list) else None
