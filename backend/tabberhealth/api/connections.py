"""Connections that bring a person's records in from a health system or Whoop. See connect/."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal
from urllib.parse import quote, urlsplit

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import connect
from ..auth import (
    EDIT_ROLES,
    accessible_people,
    admin_account,
    audit,
    current_account,
    require_person,
)
from ..connect import directory, net, oauth, smart, sync, whoop, wyze
from ..db import get_db
from ..ingest.pipeline import learn_name
from ..models import (
    Account,
    Connection,
    ConnectionItem,
    Document,
    Medication,
    Paper,
    Person,
    Visit,
    Vital,
)
from ..sealed import unseal

router = APIRouter(prefix="/api")
Service = Literal["smart", "whoop"]
EPIC_ENDPOINTS = "https://open.epic.com/MyApps/Endpoints"


def _iso(d: datetime | None) -> str | None:
    return d.isoformat() if d else None


def _waiting(db: Session, conn: Connection) -> int:
    """Records from this connection held until someone says whose they are."""
    if conn.service != "smart":
        return 0
    ids = select(ConnectionItem.document_id).where(ConnectionItem.person_id == conn.person_id,
                                                   ConnectionItem.source == smart.source_key(conn))
    return db.scalar(select(func.count()).select_from(Document).where(
        Document.id.in_(ids), Document.status == "review", Document.person_check.in_(["mismatch", "unknown"]))) or 0


def _unread(db: Session, conn: Connection) -> int:
    """Records this connection fetched that couldn't be read. The connection works, so nothing else would say."""
    if conn.service != "smart":
        return 0
    ids = select(ConnectionItem.document_id).where(ConnectionItem.person_id == conn.person_id,
                                                   ConnectionItem.source == smart.source_key(conn))
    return db.scalar(select(func.count()).select_from(Document).where(Document.id.in_(ids), Document.status == "failed")) or 0


def _state(conn: Connection, every_hours: float) -> str:
    """How the connection is doing, for people: connected | stale | disconnected | held. Stale is still connected but not
    bringing anything in: the last check failed, or no check has worked for two rounds, as when the worker has stopped."""
    if conn.status == "sign_in_again":
        return "disconnected"
    if conn.status == "held":
        return "held"
    last = conn.last_ok_at or conn.created_at
    return "stale" if conn.error or (last and datetime.now(UTC) - last > timedelta(hours=2 * every_hours + 1)) else "connected"


QUIET = timedelta(days=2)  # a device that gives a reading a day, quiet this long, is worth asking about
ENDING = timedelta(days=30)  # said on Today this long before a hospital sign-in's access runs out
LASTS = {"1d": (0, 1), "1w": (0, 7), "1m": (1, 0), "3m": (3, 0), "6m": (6, 0), "1y": (12, 0)}  # (months, days)


def _after(d: date, months: int, days: int) -> date:
    """d moved on by whole months (the 31st becomes the month's last day), then days."""
    y, m = divmod(d.month - 1 + months, 12)
    y, m = d.year + y, m + 1
    last = (date(y + m // 12, m % 12 + 1, 1) - timedelta(days=1)).day
    return date(y, m, min(d.day, last)) + timedelta(days=days)


def _ending(conn: Connection, state: str) -> bool:
    """A hospital sign-in that's working, and whose access ends within ENDING."""
    return bool(conn.access_until) and state == "connected" and conn.access_until - datetime.now(UTC).date() <= ENDING


def _last_reading(db: Session, conn: Connection) -> datetime | None:
    """A device's newest reading. A health system's records come when they come, so it has none to watch."""
    source = {"whoop": whoop.SOURCE, "wyze": wyze.SOURCE}.get(conn.service)
    if connect.SERVICES[conn.service].kind != "device" or not source:
        return None
    return db.scalar(select(func.max(Vital.at)).where(Vital.person_id == conn.person_id, Vital.source == source))


def _quiet(conn: Connection, state: str, last_reading: datetime | None) -> bool:
    """Connected and checking fine, but no new reading for days: usually the device not worn or its app not synced."""
    if connect.SERVICES[conn.service].kind != "device" or state != "connected":
        return False
    since = last_reading or conn.created_at
    return bool(since) and datetime.now(UTC) - since > QUIET


def _public(db: Session, conn: Connection, conf: dict | None = None) -> dict:
    state = _state(conn, connect.gap_hours(conf or connect.load(db), conn.service))
    last_reading = _last_reading(db, conn)
    return {"id": str(conn.id), "person_id": str(conn.person_id), "service": conn.service, "name": conn.name,
            "kind": connect.SERVICES[conn.service].kind, "last_reading_at": _iso(last_reading), "quiet": _quiet(conn, state, last_reading),
            "address": urlsplit(conn.base_url).netloc, "base_url": conn.base_url if conn.service == "smart" else None, "status": conn.status, "state": state, "summary": conn.summary, "error": conn.error,
            "printed_name": conn.printed_name if conn.status == "held" else None,
            "last_ok_at": _iso(conn.last_ok_at), "last_tried_at": _iso(conn.last_tried_at), "next_at": _iso(conn.next_at),
            "checking": sync.queued(db, conn.id), "waiting": _waiting(db, conn), "unread": _unread(db, conn), "connected_at": _iso(conn.created_at),
            "signed_in_at": _iso(conn.signed_in_at), "access_lasts": conn.access_lasts,
            "access_until": conn.access_until.isoformat() if conn.access_until else None, "ending": _ending(conn, state),
            **_lacks(conn)}


def _lacks(conn: Connection) -> dict:
    """What a hospital connection could bring and doesn't: kinds of record not given, and whether it's from before
    TabberHealth asked for them. For Whoop, what its last check couldn't read because of an older sign-in."""
    out = smart.lacks(conn)
    return {"lacks": [{"type": k, "what": smart.MORE_WORDS[k]} for k in out["lacks"]], "older": out["older"],
            "whoop_lacks": whoop.lacks(conn)}


def _household_lacks(db: Session) -> dict:
    """Kinds of record any hospital connection here wasn't given (the household's registration, made at fhir.epic.com,
    doesn't have them yet), and how many connections are from before TabberHealth asked for them."""
    each = [smart.lacks(c) for c in db.scalars(select(Connection).where(Connection.service == "smart"))]
    kinds = {k for x in each for k in x["lacks"]}
    return {"smart_lacks": [{"type": k, "what": smart.MORE_WORDS[k]} for k in smart.MORE if k in kinds],
            "smart_older": sum(x["older"] for x in each)}


def alerts(db: Session, person_id: uuid.UUID) -> list[dict]:
    """A person's connections that need someone, for Today: not bringing anything in, signed out, waiting to be told
    whose the account is, a device with nothing new for days, or a hospital sign-in that runs out soon."""
    conf = connect.load(db)
    out = []
    for conn in db.scalars(select(Connection).where(Connection.person_id == person_id, Connection.status != "signing_in").order_by(Connection.created_at)):
        c = _public(db, conn, conf)
        why = ({"disconnected": "sign_in", "held": "whose", "stale": "failing"}.get(c["state"]) or ("quiet" if c["quiet"] else None)
               or ("ending" if c["ending"] else None))
        if why:
            out.append({k: c[k] for k in ("id", "service", "name", "kind", "last_ok_at", "last_reading_at", "access_until")} | {"why": why})
    return out


@router.get("/connections")
def list_connections(db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """What can be connected on this server, and each person's connections (for the people this account can see)."""
    conf = connect.load(db)
    why = connect.server_why()
    people = []
    for p, role in accessible_people(db, acc):
        if role.value == "emergency":
            continue
        conns = db.scalars(select(Connection).where(Connection.person_id == p.id).order_by(Connection.created_at))
        people.append({"id": str(p.id), "name": p.name, "can_edit": role in EDIT_ROLES,
                       "connections": [_public(db, c, conf) for c in conns if c.status != "signing_in"]})
    return {
        "available": why is None, "why": why, "every_hours": conf["every_hours"], "device_times": conf["device_times"], "endpoint_list": EPIC_ENDPOINTS,
        "services": [{"key": s.key, "name": s.name, "about": s.about, "on": conf[s.key]["on"],
                      "why": connect.why_not(db, s.key, conf)} for s in connect.SERVICES.values()],
        "people": people,
    }


@router.get("/connections/hospitals")
def hospitals(db: Session = Depends(get_db), _: Account = Depends(current_account)) -> dict:
    """The server's list of hospitals to find one by name, and which of them this server may reach."""
    if connect.why_not(db, "smart"):
        return {"hospitals": [], "updated": None}
    allowed = net.allowed_hosts()
    rows, updated = directory.load()
    c = connect.load(db)["smart"]
    return {"hospitals": [{**h, "allowed": h["host"] in allowed, "has_secret": h["address"].rstrip("/") in c["secrets"]} for h in rows],
            "updated": updated, "shared_secret": bool(c["client_secret"]), "uses_secrets": bool(c["client_secret"] or c["secrets"])}


# ---------------------------------------------------------------- the household's settings (admin)


def _hospital_secrets(conf: dict) -> list[dict]:
    """Which hospitals have a secret of their own, and never the secret."""
    names = {h["address"].rstrip("/"): h["name"] for h in directory.load()[0]}
    return [{"address": base, "name": names.get(base) or urlsplit(base).hostname} for base in sorted(conf["smart"]["secrets"])]


@router.get("/settings/connections")
def get_connection_settings(db: Session = Depends(get_db), _: Account = Depends(admin_account)) -> dict:
    conf = connect.load(db)
    return {"available": connect.server_why() is None, "why": connect.server_why(), "every_hours": conf["every_hours"],
            "device_times": conf["device_times"],
            "hosts": sorted(net.allowed_hosts()), "redirect_uri": connect.redirect_uri() if connect.server_why() is None else None,
            "hospital_secrets": _hospital_secrets(conf), **_household_lacks(db),
            **{k: {"on": conf[k]["on"], "wider": conf[k]["wider"], "client_id": conf[k]["client_id"], "has_secret": bool(conf[k]["client_secret"])}
               for k in connect.SERVICES}}


class ServiceIn(BaseModel):
    on: bool | None = None
    wider: bool | None = None  # hospitals only: also ask who cared for them
    client_id: str | None = Field(default=None, max_length=300)
    client_secret: str | None = Field(default=None, max_length=500)  # None keeps the stored one, "" forgets it


class HospitalSecretIn(BaseModel):
    address: str = Field(max_length=500)
    client_secret: str = Field(default="", max_length=500)  # "" forgets it


class ConnectionSettingsIn(BaseModel):
    every_hours: Literal[6, 12, 24] | None = None
    device_times: list[Annotated[str, StringConstraints(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]] | None = Field(
        default=None, min_length=1, max_length=connect.MOST_TIMES)  # Whoop and Wyze, "HH:MM" on the server's clock
    hospital_secret: HospitalSecretIn | None = None
    smart: ServiceIn | None = None
    whoop: ServiceIn | None = None
    wyze: ServiceIn | None = None


@router.put("/settings/connections")
def put_connection_settings(body: ConnectionSettingsIn, db: Session = Depends(get_db), acc: Account = Depends(admin_account)) -> dict:
    if why := connect.server_why():
        raise HTTPException(409, why)
    values: dict = {"every_hours": body.every_hours, "device_times": body.device_times}
    for k in connect.SERVICES:
        s = getattr(body, k)
        if s:
            values[k] = {x: (y.strip() if isinstance(y, str) else y) for x, y in s.model_dump().items()}
    conf = connect.save(db, values)
    if body.device_times:  # the devices move to the new times now, not after their next check
        now = datetime.now(UTC)
        for conn in db.scalars(select(Connection).where(Connection.status == "on", Connection.next_at.is_not(None),
                                                        Connection.service.in_([k for k, v in connect.SERVICES.items() if v.kind == "device"]))):
            if not sync.queued(db, conn.id):
                conn.next_at = connect.next_check(conf, conn.service, now)
    if body.hospital_secret:
        try:
            connect.save_secret(db, smart.normalise_base(body.hospital_secret.address), body.hospital_secret.client_secret.strip())
        except net.Refused as e:
            raise _refuse(e) from e
    audit(db, acc, None, "connections.settings", **{k: values[k].get("on") for k in connect.SERVICES if k in values})
    db.commit()
    return get_connection_settings(db, acc)


# ---------------------------------------------------------------- connecting a person


class ConnectIn(BaseModel):
    service: Service
    address: str = Field(default="", max_length=500)  # a health system's FHIR address; not for Whoop
    name: str = Field(default="", max_length=120)  # what to call it, if not its address
    client_secret: str = Field(default="", max_length=500)  # this hospital's own, from an admin connecting it the first time


def _refuse(e: Exception) -> HTTPException:
    return HTTPException(409 if isinstance(e, connect.NotAvailable) else 400, str(e))


@router.post("/people/{pid}/connections")
def start_connection(pid: uuid.UUID, body: ConnectIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """Begin signing in at the source. Returns the address to send the browser to."""
    require_person(db, acc, pid, edit=True)
    try:
        conf = connect.require(db, body.service)
        if body.service == "smart":
            base = smart.normalise_base(body.address)
            endpoints = smart.discover(base)
            if body.client_secret.strip():
                if not acc.is_admin:
                    raise HTTPException(403, "Only a household admin can add a hospital’s secret.")
                connect.save_secret(db, base, body.client_secret.strip())
        else:
            base, endpoints = connect.whoop_url(), whoop.endpoints()
            net.check_url(endpoints["token"])
    except (connect.NotAvailable, net.Refused, net.Failed) as e:
        raise _refuse(e) from e
    conn = db.scalar(select(Connection).where(Connection.person_id == pid, Connection.service == body.service,
                                              Connection.base_url == base))
    if not conn:
        conn = Connection(person_id=pid, service=body.service, base_url=base, status="signing_in", cursor={},
                          name=(body.name.strip() or (urlsplit(base).hostname if body.service == "smart" else "Whoop"))[:200])
        db.add(conn)
    elif body.name.strip():
        conn.name = body.name.strip()[:200]
    old = conn.endpoints or {}
    conn.endpoints = {**endpoints, "had_refresh": old.get("had_refresh", False), "asked": old.get("asked"),
                      "asking": smart.kinds(conf["wider"]) if body.service == "smart" else None}  # "asked" once signed in
    conn.started_by = acc.id
    scope = smart.scope(endpoints, wider=conf["wider"]) if body.service == "smart" else whoop.SCOPE
    try:
        url = oauth.start(conn, conf["client_id"], scope, smart.authorize_extra(conn) if body.service == "smart" else None)
    except net.Refused as e:
        raise _refuse(e) from e
    audit(db, acc, pid, "connection.start", service=body.service)
    db.commit()
    return {"id": str(conn.id), "authorize_url": url}


def _back(**q: str) -> RedirectResponse:
    return RedirectResponse("/settings/connections?" + "&".join(f"{k}={quote(v)}" for k, v in q.items()), status_code=303)


@router.get("/connect/callback")
def callback(state: str = "", code: str = "", error: str = "", db: Session = Depends(get_db),
             acc: Account = Depends(current_account)):
    """Where the source sends the browser back after signing in. The state must be the one given to this account."""
    conn = oauth.take_state(db, state, acc.id)
    if not conn:
        db.commit()
        return _back(problem="That sign-in had expired or wasn’t started here. Try connecting again.")
    require_person(db, acc, conn.person_id, edit=True)
    if error or not code:
        conn.oauth_verifier = conn.oauth_state = None  # changing their mind about signing in again costs no access it still has
        if conn.status == "signing_in":
            db.delete(conn)
        db.commit()
        return _back(problem="The sign-in was cancelled or refused, so nothing was connected.")
    try:
        conf = connect.require(db, conn.service)
        tok = oauth.exchange(conn, code, conf["client_id"], connect.secret_for(conf, conn.base_url))
        if conn.service == "smart":
            smart.finish(conn, tok)
            conn.status = "on"
        else:
            name = whoop.profile_name(conn, conn.access_token)
            conn.printed_name = name
            conn.status = "on" if whoop.fits(db.get(Person, conn.person_id), name) else "held"
    except (connect.NotAvailable, net.Refused, net.Failed) as e:
        db.rollback()
        conn = db.get(Connection, conn.id)
        if conn:
            conn.oauth_verifier = conn.oauth_state = None
            if conn.status == "signing_in":
                db.delete(conn)
        db.commit()
        return _back(problem=str(e)[:300])
    conn.endpoints = {**conn.endpoints, "had_refresh": bool(conn.refresh_token)}
    # A new sign-in: how long it was allowed is asked again, since the hospital's page asked again
    conn.signed_in_at, conn.access_lasts, conn.access_until = datetime.now(UTC), None, None
    conn.error = None
    conn.next_at = datetime.now(UTC)
    if conn.status == "on":
        sync.check_soon(db, conn)
    audit(db, acc, conn.person_id, "connection.connect", service=conn.service)
    db.commit()
    return _back(connected=str(conn.id))


# ---------------------------------------------------------------- Wyze: signed in here, not on Wyze's page


class WyzeIn(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=1, max_length=200)
    key_id: str = Field(min_length=1, max_length=200)
    api_key: str = Field(min_length=1, max_length=300)


class WyzeCodeIn(BaseModel):
    code: str = Field(min_length=4, max_length=12)


def _wyze_connected(db: Session, acc: Account, conn: Connection, access: dict) -> dict:
    conn.access_token, conn.refresh_token = access["access_token"], access["refresh_token"] or None
    conn.source_ref = access["user_id"][:200] or None
    conn.oauth_verifier = None  # the password's hash and the key go with the sign-in that needed them
    conn.oauth_started_at = None
    conn.endpoints = {"phone_id": conn.endpoints.get("phone_id"), "had_refresh": bool(access["refresh_token"])}
    conn.status, conn.error, conn.next_at, conn.started_by = "on", None, datetime.now(UTC), acc.id
    sync.check_soon(db, conn)
    audit(db, acc, conn.person_id, "connection.connect", service="wyze")
    db.commit()
    return {"connected": True, "connection": _public(db, conn)}


@router.post("/people/{pid}/connections/wyze")
def connect_wyze(pid: uuid.UUID, body: WyzeIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """Sign in to Wyze with the person's own account and developer key. Either connected, or Wyze wants a code
    (from an authenticator app, or sent by text message) and the answer says which."""
    require_person(db, acc, pid, edit=True)
    try:
        connect.require(db, "wyze")
    except connect.NotAvailable as e:
        raise _refuse(e) from e
    conn = db.scalar(select(Connection).where(Connection.person_id == pid, Connection.service == "wyze"))
    if conn and conn.status in ("on", "held"):
        raise HTTPException(409, "Wyze is already connected for this person. Disconnect it first to use another account.")
    if not conn:
        conn = Connection(person_id=pid, service="wyze", base_url=wyze.base("auth"), name="Wyze scale", status="signing_in",
                          cursor={}, endpoints={})
        db.add(conn)
    conn.endpoints = {**(conn.endpoints or {}), "phone_id": (conn.endpoints or {}).get("phone_id") or wyze.new_phone_id()}
    hashed = wyze.hash_password(body.password)
    try:
        out = wyze.sign_in(body.email.strip(), hashed, body.key_id.strip(), body.api_key.strip(), conn.endpoints["phone_id"])
    except wyze.WrongDetails as e:
        db.rollback()
        raise HTTPException(400, str(e)) from e
    except (net.Refused, net.Failed) as e:
        db.rollback()
        raise _refuse(e) from e
    if "needs_code" not in out:
        return _wyze_connected(db, acc, conn, out)
    # Two-step sign-in: what the second step needs waits, sealed, for a few minutes.
    import json

    conn.oauth_verifier = json.dumps({"email": body.email.strip(), "password": hashed, "key_id": body.key_id.strip(),
                                      "api_key": body.api_key.strip(), **{k: out[k] for k in ("mfa_type", "verification_id", "user_id")}})
    conn.oauth_started_at = datetime.now(UTC)
    db.commit()
    return {"connected": False, "id": str(conn.id), "needs_code": out["needs_code"]}


@router.post("/connections/{cid}/wyze-code")
def wyze_code(cid: uuid.UUID, body: WyzeCodeIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    conn = _conn(db, acc, cid)
    import json

    pending = json.loads(conn.oauth_verifier) if conn.service == "wyze" and conn.oauth_verifier else None
    if not pending or not conn.oauth_started_at or datetime.now(UTC) - conn.oauth_started_at > wyze.PENDING:
        conn.oauth_verifier = conn.oauth_started_at = None
        db.commit()
        raise HTTPException(409, "That sign-in waited too long. Start again.")
    try:
        connect.require(db, "wyze")
        access = wyze.finish_sign_in(pending["email"], pending["password"], pending["key_id"], pending["api_key"],
                                     conn.endpoints.get("phone_id") or "", pending, body.code)
    except wyze.WrongDetails as e:
        raise HTTPException(400, str(e)) from e
    except (connect.NotAvailable, net.Refused, net.Failed) as e:
        raise _refuse(e) from e
    access["user_id"] = access["user_id"] or pending.get("user_id") or ""
    return _wyze_connected(db, acc, conn, access)


def _conn(db: Session, acc: Account, cid: uuid.UUID, edit: bool = True) -> Connection:
    conn = db.get(Connection, cid)
    if not conn:
        raise HTTPException(404, "No such connection")
    require_person(db, acc, conn.person_id, edit=edit)
    return conn


@router.post("/connections/{cid}/check")
def check_now(cid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    conn = _conn(db, acc, cid)
    if why := connect.why_not(db, conn.service):
        raise HTTPException(409, why)
    if conn.status != "on":
        raise HTTPException(409, "Sign in again first." if conn.status == "sign_in_again" else "Say whose this account is first.")
    sync.check_soon(db, conn)
    db.commit()
    return _public(db, conn)


class AccessIn(BaseModel):
    lasts: Literal["forever", "1y", "6m", "3m", "1m", "1w", "1d", "date"] | None = None  # None: not said
    until: date | None = None  # with "date": the day the hospital's page said


@router.put("/connections/{cid}/access")
def set_access(cid: uuid.UUID, body: AccessIn, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """How long the person allowed at the hospital's page, which the hospital doesn't tell TabberHealth: so Today can say
    before it runs out. Counted from the last sign-in."""
    conn = _conn(db, acc, cid)
    if conn.service != "smart":
        raise HTTPException(400, "Only a hospital’s sign-in asks how long it may last.")
    if body.lasts == "date" and not body.until:
        raise HTTPException(400, "Say the day it ends.")
    start = (conn.signed_in_at or conn.created_at or datetime.now(UTC)).date()
    conn.access_lasts = body.lasts
    conn.access_until = (body.until if body.lasts == "date" else
                         _after(start, *LASTS[body.lasts]) if body.lasts in LASTS else None)
    db.commit()
    return _public(db, conn)


@router.post("/connections/{cid}/theirs")
def confirm_theirs(cid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """The name at the source didn't fit, and someone says the account is the person's after all."""
    conn = _conn(db, acc, cid)
    if conn.status != "held":
        raise HTTPException(409, "This connection isn’t waiting for that.")
    if why := connect.why_not(db, conn.service):
        raise HTTPException(409, why)
    learn_name(db.get(Person, conn.person_id), conn.printed_name)
    conn.status = "on"
    conn.next_at = datetime.now(UTC)
    sync.check_soon(db, conn)
    audit(db, acc, conn.person_id, "connection.theirs", service=conn.service)
    db.commit()
    return _public(db, conn)


@router.delete("/connections/{cid}")
def disconnect(cid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """Tell the source to let go of TabberHealth's access where it can be told, and always forget it here.
    What it brought in stays in the record."""
    conn = _conn(db, acc, cid)
    told = False
    if net.available():  # without allowed hosts nothing goes out, not even this
        conf = connect.load(db)[conn.service]
        try:
            if conn.service == "wyze":
                told = False  # Wyze has no way to be told; forgetting its access here is all there is
            elif conn.service == "whoop":
                told = whoop.revoke(conn, conn.access_token)
            else:
                told = oauth.revoke(conn, conf["client_id"], connect.secret_for(conf, conn.base_url))
        except (net.Failed, net.Refused):
            told = False
    oauth.forget(conn)
    audit(db, acc, conn.person_id, "connection.remove", service=conn.service, revoked=told)
    db.delete(conn)
    db.commit()
    return {"ok": True, "revoked": told}


# ---------------------------------------------------------------- what a hospital sent that has no page of its own


def _from_hospitals(db: Session, pid: uuid.UUID) -> list[ConnectionItem]:
    return list(db.scalars(select(ConnectionItem).where(ConnectionItem.person_id == pid, ConnectionItem.source.startswith("smart "),
                                                        (ConnectionItem.offer.is_not(None)) | (ConnectionItem.people.is_not(None)))
                           .order_by(ConnectionItem.at)))


def _unanswered(items: list[ConnectionItem], kind: str) -> list[ConnectionItem]:
    """Offers of this kind no one has answered yet. A medicine offered before offers had kinds is a medicine."""
    return [i for i in items if i.offer and i.offer.get("answer") is None and i.offer.get("kind", "medicine") == kind]


def _card_ids(db: Session, pid: uuid.UUID) -> set[str]:
    return {f"{(c.insurer or '').lower()}|{c.member_id or ''}" for c in db.scalars(select(Paper).where(Paper.person_id == pid, Paper.kind == "insurance"))}


@router.get("/people/{pid}/from-hospitals")
def from_hospitals(pid: uuid.UUID, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """Referrals a hospital sent and the appointments it has booked, for Visits; the medicines on its list still waiting
    for someone to say whether the person takes them, for Medicines; and the insurance it has on file, for the Profile."""
    require_person(db, acc, pid)
    items = _from_hospitals(db, pid)
    have = {m.lower() for m in db.scalars(select(Medication.name).where(Medication.person_id == pid, Medication.stopped_on.is_(None)))}
    referrals = [{"ref": i.ref, **{k: i.people.get(k) for k in ("what", "on", "did", "ordered", "org", "to", "from")}}
                 for i in items if (i.people or {}).get("kind") == "referral"]
    medicines = [{"ref": i.ref, **{k: v for k, v in i.offer.items() if k != "kind"}, "have": i.offer["name"].lower() in have}
                 for i in _unanswered(items, "medicine")]
    now = datetime.now(UTC)
    visits = [v.at for v in db.scalars(select(Visit).where(Visit.person_id == pid, Visit.at >= now - timedelta(days=1)))]
    appointments = []
    for i in _unanswered(items, "appointment"):
        at = datetime.fromisoformat(i.offer["at"])
        if at >= now - timedelta(hours=6) and not any(abs(v - at) <= timedelta(hours=1) for v in visits):  # not one already in Visits
            appointments.append({"ref": i.ref, **{k: i.offer.get(k) for k in ("what", "at", "doctor", "place", "reason", "instructions", "from")}})
    cards = _card_ids(db, pid)
    insurance = [{"ref": i.ref, **{k: i.offer.get(k) for k in ("insurer", "plan", "relation", "starts", "ends", "from")},
                  "member_id": unseal(i.offer.get("member_id")) or None, "group_number": unseal(i.offer.get("group_number")) or None,
                  "have": smart._plan_key(i.offer) in cards}
                 for i in _unanswered(items, "insurance")]
    return {"referrals": sorted(referrals, key=lambda r: r["on"] or "", reverse=True), "medicines": medicines,
            "appointments": sorted(appointments, key=lambda a: a["at"]), "insurance": insurance}


class OfferAnswer(BaseModel):
    ref: str = Field(max_length=200)
    answer: Literal["add", "no"]


def _offer(db: Session, pid: uuid.UUID, ref: str, kind: str, gone: str) -> ConnectionItem:
    item = db.scalar(select(ConnectionItem).where(ConnectionItem.person_id == pid, ConnectionItem.ref == ref,
                                                  ConnectionItem.offer.is_not(None)).limit(1))
    if not item or item.offer.get("kind", "medicine") != kind or item.offer.get("answer") is not None:
        raise HTTPException(409, gone)
    return item


@router.post("/people/{pid}/from-hospitals/appointments")
def answer_appointment(pid: uuid.UUID, body: OfferAnswer, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """Add puts a hospital's appointment in Visits, with its prep sheet; if the hospital moves it, the visit moves with
    it until someone changes its time here. No keeps it from being offered again."""
    require_person(db, acc, pid, edit=True)
    item = _offer(db, pid, body.ref, "appointment", "That appointment has already been answered.")
    o, v = item.offer, None
    if body.answer == "add":
        v = Visit(person_id=pid, at=datetime.fromisoformat(o["at"]), provider=(o.get("doctor") or o.get("place") or o.get("from") or "Appointment")[:200],
                  reason=(o.get("reason") or o.get("what") or "")[:300] or None, followups=[],
                  notes="\n".join(filter(None, [o.get("place") and o.get("doctor") and f"At {o['place']}", o.get("instructions")])) or None)
        db.add(v)
        db.flush()
    item.offer = {**o, "answer": "added" if v else "no", **({"visit_id": str(v.id)} if v else {})}
    audit(db, acc, pid, "connection.appointment", answer=body.answer)
    db.commit()
    return {"ok": True, "visit_id": str(v.id) if v else None}


@router.post("/people/{pid}/from-hospitals/insurance")
def answer_insurance(pid: uuid.UUID, body: OfferAnswer, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """Add makes the insurance a hospital has on file one of the person's cards, with no pictures, its details to check
    like a card's read off its pictures. No keeps it from being offered again."""
    require_person(db, acc, pid, edit=True)
    item = _offer(db, pid, body.ref, "insurance", "That insurance has already been answered.")
    o, card = item.offer, None
    if body.answer == "add":
        day = lambda v: date.fromisoformat(v) if v else None  # noqa: E731
        fields = {"insurer": o.get("insurer"), "plan": o.get("plan"), "member_id": unseal(o.get("member_id")) or None,
                  "group_number": unseal(o.get("group_number")) or None, "relation": o.get("relation")}
        card = Paper(person_id=pid, kind="insurance", title=" ".join(filter(None, [o.get("insurer"), o.get("plan")]))[:200], coverage="medical",
                     dated_on=day(o.get("starts")), expires_on=day(o.get("ends")), notes=f"From {o.get('from') or 'the hospital'}’s record",
                     read_fields=[k for k, v in fields.items() if v], added_by=acc.id, **fields)
        db.add(card)
        db.flush()
    item.offer = {**o, "answer": "added" if card else "no", **({"paper_id": str(card.id)} if card else {})}
    audit(db, acc, pid, "connection.insurance", answer=body.answer)
    db.commit()
    return {"ok": True, "paper_id": str(card.id) if card else None}


@router.post("/people/{pid}/from-hospitals/medicines")
def answer_medicine(pid: uuid.UUID, body: OfferAnswer, db: Session = Depends(get_db), acc: Account = Depends(current_account)) -> dict:
    """The person says whether they take a medicine on a hospital's list. Add puts it in Medicines as the hospital has it,
    with no times to take it until someone sets them; no keeps it from being asked about again."""
    require_person(db, acc, pid, edit=True)
    o = _offer(db, pid, body.ref, "medicine", "That medicine has already been answered.").offer
    item = db.scalar(select(ConnectionItem).where(ConnectionItem.person_id == pid, ConnectionItem.ref == body.ref).limit(1))
    med = None
    if body.answer == "add":
        started = None
        try:
            started = date.fromisoformat(o["started_on"]) if o.get("started_on") else None
        except ValueError:
            pass
        med = Medication(person_id=pid, name=o["name"][:200], kind="rx", dose=o.get("dose"), instructions=o.get("instructions"),
                         prescriber=o.get("prescriber"), reason=o.get("reason"), started_on=started, times=[])
        db.add(med)
        db.flush()
    item.offer = {**o, "answer": "added" if med else "no", **({"medication_id": str(med.id)} if med else {})}
    audit(db, acc, pid, "connection.medicine", answer=body.answer)
    db.commit()
    return {"ok": True, "medication_id": str(med.id) if med else None}
