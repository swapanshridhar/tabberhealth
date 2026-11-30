"""Sign-in, sessions and per-person access checks."""

from __future__ import annotations

import hashlib
import secrets
import time
import uuid
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import get_db
from .models import Account, AuditEvent, Grant, LoginSession, Person, Role

COOKIE = "tabberhealth_session"
SESSION_DAYS = 30
_ph = PasswordHasher()

EDIT_ROLES = {Role.self_, Role.caregiver}
READ_ROLES = {Role.self_, Role.caregiver, Role.viewer}


def hash_password(pw: str) -> str:
    return _ph.hash(pw)


_DUMMY = _ph.hash("not a real password")


def verify_password(pw: str, h: str | None) -> bool:
    """Always does the full argon2 work, so how long it takes doesn't tell
    whether an account exists."""
    try:
        return _ph.verify(h or _DUMMY, pw) and bool(h)
    except VerifyMismatchError:
        return False


class LoginLimiter:
    """At most `limit` failed sign-ins per email and per address in `window`
    seconds: enough for typos, too few to guess a password."""

    def __init__(self, limit: int = 8, window: int = 900) -> None:
        self.limit, self.window = limit, window
        self.fails: dict[str, list[float]] = {}

    def _recent(self, key: str) -> list[float]:
        now = time.monotonic()
        recent = [t for t in self.fails.get(key, []) if now - t < self.window]
        self.fails[key] = recent
        return recent

    def blocked(self, *keys: str) -> bool:
        return any(len(self._recent(k)) >= self.limit for k in keys)

    def failed(self, *keys: str) -> None:
        for k in keys:
            self._recent(k).append(time.monotonic())

    def clear(self, *keys: str) -> None:
        for k in keys:
            self.fails.pop(k, None)


login_limiter = LoginLimiter()


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def start_session(db: Session, account: Account, response: Response, secure: bool) -> None:
    token = secrets.token_urlsafe(32)
    db.add(LoginSession(token_hash=_digest(token), account_id=account.id,
                        expires_at=datetime.now(UTC) + timedelta(days=SESSION_DAYS)))
    db.commit()
    response.set_cookie(COOKIE, token, max_age=SESSION_DAYS * 86400, httponly=True,
                        samesite="lax", secure=secure, path="/")


def end_other_sessions(db: Session, account: Account, request: Request) -> None:
    """Sign out everywhere else, for example after a password change."""
    keep = _digest(request.cookies.get(COOKIE, ""))
    db.query(LoginSession).filter(LoginSession.account_id == account.id, LoginSession.token_hash != keep).delete()


def end_session(db: Session, request: Request, response: Response) -> None:
    token = request.cookies.get(COOKIE)
    if token:
        db.query(LoginSession).filter_by(token_hash=_digest(token)).delete()
        db.commit()
    response.delete_cookie(COOKIE, path="/")


def optional_account(request: Request, db: Session = Depends(get_db)) -> Account | None:
    token = request.cookies.get(COOKIE)
    if not token:
        return None
    s = db.get(LoginSession, _digest(token))
    if not s or s.expires_at < datetime.now(UTC):
        return None
    return db.get(Account, s.account_id)


def current_account(account: Account | None = Depends(optional_account)) -> Account:
    if not account:
        raise HTTPException(401, "Sign in first")
    return account


def admin_account(account: Account = Depends(current_account)) -> Account:
    if not account.is_admin:
        raise HTTPException(403, "Only a household admin can do that")
    return account


def role_for(db: Session, account: Account, person_id: uuid.UUID) -> Role | None:
    g = db.get(Grant, (account.id, person_id))
    return g.role if g else None


def require_person(db: Session, account: Account, person_id: uuid.UUID, edit: bool = False) -> Person:
    """The person, if this account may read (or edit) their record."""
    person = db.get(Person, person_id)
    role = role_for(db, account, person_id)
    allowed = EDIT_ROLES if edit else READ_ROLES
    if not person or role not in allowed:
        # same answer for "missing" and "not yours": never confirm a record exists
        raise HTTPException(404, "No such person")
    note_view(account.id, person_id)
    return person


_viewed: set[tuple] = set()


def note_view(account_id: uuid.UUID, person_id: uuid.UUID, action: str = "record.view") -> None:
    """Put "looked at the record" in the person's Activity, once a day per account:
    who has seen a record matters as much as who changed it. Written in its own
    transaction, so a read-only request still records it."""
    day = datetime.now(UTC).date()
    key = (account_id, person_id, action, day)
    if key in _viewed:
        return
    _viewed.add(key)
    from .db import session_factory

    with session_factory()() as s:
        start = datetime.combine(day, datetime.min.time(), tzinfo=UTC)
        seen = s.scalar(select(AuditEvent.id).where(AuditEvent.account_id == account_id, AuditEvent.person_id == person_id,
                                                    AuditEvent.action == action, AuditEvent.at >= start).limit(1))
        if not seen:
            s.add(AuditEvent(account_id=account_id, person_id=person_id, action=action, detail={}))
            s.commit()


def accessible_people(db: Session, account: Account) -> list[tuple[Person, Role]]:
    rows = db.execute(
        select(Person, Grant.role).join(Grant, Grant.person_id == Person.id)
        # By name when added at the same moment (the demo family, or one import): otherwise the order changes between loads.
        .where(Grant.account_id == account.id).order_by(Person.created_at, Person.name, Person.id)
    ).all()
    return [(p, r) for p, r in rows]


def audit(db: Session, account: Account | None, person_id: uuid.UUID | None, action: str, **detail) -> None:
    db.add(AuditEvent(account_id=account.id if account else None, person_id=person_id,
                      action=action, detail={k: str(v) for k, v in detail.items()}))
