"""Checking a connection for new records, in the worker: when it's connected, on the household's schedule, and on
"Check now". What a check brought in, or why it didn't work, is kept on the connection in plain words; a failure
also goes to Settings -> Health, without a name, a hospital or the error itself."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import problems
from ..jobs import enqueue
from ..models import Connection, Job
from . import NotAvailable, load, net, next_check, oauth, require, secret_for, smart, whoop, wyze

log = logging.getLogger("tabberhealth.connect")

KIND = "connection_pull"


def queued(db: Session, conn_id: uuid.UUID) -> bool:
    return any(j.payload.get("connection_id") == str(conn_id)
               for j in db.scalars(select(Job).where(Job.kind == KIND, Job.status.in_(["queued", "running"]))))


def check_soon(db: Session, conn: Connection) -> bool:
    """Queue a check, unless one is already waiting."""
    if queued(db, conn.id):
        return False
    enqueue(db, KIND, {"connection_id": str(conn.id)})
    return True


def due(db: Session, now: datetime | None = None) -> int:
    """Every 30 seconds, from the worker: queue the connections whose time has come."""
    now = now or datetime.now(UTC)
    if not net.available():
        return 0
    n = 0
    for conn in db.scalars(select(Connection).where(Connection.status == "on", Connection.next_at <= now)):
        n += check_soon(db, conn)
    db.commit()
    return n


def _what(conn: Connection) -> str:
    return {"smart": "the hospital records connection", "wyze": "the Wyze scale connection"}.get(conn.service, "the Whoop connection")


def run(db: Session, conn_id: uuid.UUID) -> None:
    conn = db.get(Connection, conn_id)
    if not conn or conn.status != "on":
        return
    now = datetime.now(UTC)
    after = next_check(load(db), conn.service, now)
    conn.last_tried_at = now
    conn.next_at = after
    kind = "connection_failed"
    try:
        conf = require(db, conn.service)
        if conn.service == "wyze":
            summary = wyze.pull(db, conn)  # renews its own access: Wyze's isn't OAuth
        else:
            token = oauth.fresh_token(conn, conf["client_id"], secret_for(conf, conn.base_url))
            db.commit()  # a renewed token is kept even if what follows fails: the old one no longer works
            summary = (smart.pull if conn.service == "smart" else whoop.pull)(db, conn, token)
        conn.summary = summary[:300]
        conn.error = None
        conn.last_ok_at = now
        db.commit()  # in here: what it brought in is written now, and a failure to write it is a failure like any other
    except oauth.SignInAgain:
        db.rollback()
        conn = db.get(Connection, conn_id)
        conn.status, conn.access_token, conn.refresh_token, conn.expires_at = "sign_in_again", None, None, None
        conn.error = ("Sign in again to bring in new records. " +
                      ("This health system only lets TabberHealth read for a short while after each sign-in."
                       if conn.service == "smart" and not conn.endpoints.get("had_refresh") else
                       "Wyze stopped accepting TabberHealth’s access. A new developer key may be needed if the old one passed its year."
                       if conn.service == "wyze" else
                       "The access TabberHealth had has run out or was taken back."))
        conn.last_tried_at, conn.next_at = now, None
        db.commit()
        if conn.endpoints.get("had_refresh"):
            problems.record(kind, f"On {problems.when()}, {_what(conn)} for someone in the household needs signing in again.", alert=False)
        return
    except (net.Failed, net.Refused, NotAvailable) as e:
        db.rollback()
        conn = db.get(Connection, conn_id)
        conn.error = str(e)[:300]
        conn.last_tried_at, conn.next_at = now, after
        db.commit()
        log.warning("a %s connection check didn't work", conn.service)  # no address, token or what came back
        problems.record(kind, f"On {problems.when()}, {_what(conn)} for someone in the household couldn’t bring in new records.", alert=False)
        return
    except Exception:
        db.rollback()
        log.exception("a %s connection check failed", db.get(Connection, conn_id).service if db.get(Connection, conn_id) else "?")
        conn = db.get(Connection, conn_id)
        if conn:
            conn.error = "Something went wrong in TabberHealth while bringing records in. Press Check now to try again."
            conn.last_tried_at, conn.next_at = now, after
            db.commit()
        problems.record(kind, f"On {problems.when()}, a connection for someone in the household stopped with an error.", alert=False)
        return
    if not db.scalar(select(Connection.id).where(Connection.error.is_not(None)).limit(1)):
        problems.resolve(kind)
