"""Lab reports by email: the attachments of mail sent to one address, read from a Gmail mailbox, go to Review like
any upload.

A household admin links the mailbox once, signing in at Google with read-only access (gmail.readonly), so Google
itself refuses any sending, deleting or changing; TabberHealth only ever reads. Only mail delivered to the address
the household chose is read (a tagged address such as you+labs@example.com, so the rest of the mailbox is never
looked at), and only its PDF and picture attachments are kept. With a list of senders, only mail from those that
Gmail's own check confirms counts. Each report starts with the person chosen here and moves to whoever its printed
name fits, as one shared from a phone does (ingest/pipeline.py); anything less is held for someone to say whose it is.

What leaves the server: the sign-in, the search (the chosen address), and requests for those messages, through
net.py like every connection. Tokens are sealed and never logged."""

from __future__ import annotations

import base64
import logging
import re
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import problems
from ..config import get_settings
from ..jobs import enqueue
from ..models import Job, Person, Setting
from ..sealed import seal, unseal
from . import net, oauth

log = logging.getLogger("tabberhealth.mail")

KEY = "mail_import"
KIND = "mail_pull"
SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
EVERY = timedelta(hours=1)
LOOK_BACK_DAYS = 30  # each check looks this far back; messages seen before are skipped
SEEN_MAX = 5000
MESSAGES_MAX = 50  # in one check
KEEP = {"application/pdf": ".pdf", "image/jpeg": ".jpg", "image/png": ".png", "image/heic": ".heic", "image/heif": ".heif",
        "image/tiff": ".tiff", "image/webp": ".webp"}
SMALLEST_PICTURE = 30_000  # a logo or a signature in the email, not a photo of a report
ADDRESS = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SENDER = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$|^@[^@\s]+\.[^@\s]+$")


class SignInAgain(Exception):
    pass


def _hosts() -> set[tuple[str, int]]:
    s = get_settings()
    return {net._host_port(u) for u in (s.gmail_url, s.google_oauth_url)}


def hosts() -> list[str]:
    """What TABBERHEALTH_CONNECT_HOSTS needs for this, as it's written there."""
    return sorted(h if p == 443 else f"{h}:{p}" for h, p in _hosts())


def callback_uri() -> str:
    return get_settings().public_url.rstrip("/") + "/api/mail/callback"


def load(db: Session) -> dict:
    s = db.get(Setting, KEY)
    v = s.value if s and isinstance(s.value, dict) else {}
    return {
        "on": bool(v.get("on")), "client_id": v.get("client_id") or "", "client_secret": unseal(v.get("client_secret")),
        "address": v.get("address") or "", "person_id": v.get("person_id"), "senders": list(v.get("senders") or []),
        "refresh_token": unseal(v.get("refresh_token")), "mailbox": v.get("mailbox"),
        "state": v.get("state"), "verifier": unseal(v.get("verifier")), "state_at": v.get("state_at"), "started_by": v.get("started_by"),
        "seen": list(v.get("seen") or []), "next_at": v.get("next_at"), "last_ok_at": v.get("last_ok_at"),
        "last_tried_at": v.get("last_tried_at"), "summary": v.get("summary"), "error": v.get("error"),
    }


SEALED = ("client_secret", "refresh_token", "verifier")


def _store(db: Session, cur: dict) -> None:
    db.merge(Setting(key=KEY, value={k: (seal(v) if k in SEALED else v) for k, v in cur.items()}))
    db.commit()


def save(db: Session, values: dict) -> dict:
    cur = load(db)
    for k in ("on", "client_id", "client_secret", "person_id"):
        if values.get(k) is not None:
            cur[k] = values[k]
    if values.get("address") is not None:
        address = values["address"].strip().lower()
        if address and not ADDRESS.match(address):
            raise ValueError("That isn’t an email address.")
        if address != cur["address"]:
            cur["seen"] = []  # another address: its mail from the last month is read too
        cur["address"] = address
    if values.get("senders") is not None:
        senders = [s.strip().lower() for s in values["senders"] if s.strip()]
        if bad := [s for s in senders if not SENDER.match(s)]:
            raise ValueError(f"“{bad[0]}” isn’t an email address or an @domain.")
        cur["senders"] = sorted(set(senders))[:50]
    if cur["person_id"] and not db.get(Person, uuid.UUID(str(cur["person_id"]))):
        cur["person_id"] = None
    _store(db, cur)
    return load(db)


def why_not(db: Session, conf: dict | None = None) -> str | None:
    """Why mail can't be read now, in plain words, or None when it can."""
    from . import server_why

    if why := server_why():
        return why
    missing = sorted(h if p == 443 else f"{h}:{p}" for h, p in _hosts() if not net._listed(h, p, net.allowed_hosts()))
    if missing:
        return (f"This server isn’t allowed to reach {' and '.join(missing)}, which reading Gmail needs. Whoever runs it "
                "can add them to TABBERHEALTH_CONNECT_HOSTS.")
    conf = conf or load(db)
    if not conf["client_id"] or not conf["client_secret"]:
        return "A household admin needs to enter the client ID and secret of the household’s Google app."
    if not conf["address"]:
        return "Choose the address whose mail is read."
    return None


def _person(db: Session, conf: dict) -> Person | None:
    if conf["person_id"]:
        p = db.get(Person, uuid.UUID(str(conf["person_id"])))
        if p:
            return p
    return db.scalar(select(Person).order_by(Person.created_at).limit(1))


# ---------------------------------------------------------------- linking the mailbox


def start(db: Session, account_id: uuid.UUID) -> str:
    """Where to send the admin to give read-only access to the mailbox."""
    conf = load(db)
    if why := why_not(db, conf):
        raise net.Refused(why)
    verifier, challenge = oauth.pkce()
    state = base64.urlsafe_b64encode(uuid.uuid4().bytes + uuid.uuid4().bytes).rstrip(b"=").decode()
    conf.update(state=oauth._digest(state), verifier=verifier, state_at=datetime.now(UTC).isoformat(), started_by=str(account_id))
    _store(db, conf)
    q = {"response_type": "code", "client_id": conf["client_id"], "redirect_uri": callback_uri(), "scope": SCOPE,
         "state": state, "code_challenge": challenge, "code_challenge_method": "S256", "access_type": "offline",
         "prompt": "consent", "include_granted_scopes": "false"}
    q["login_hint"] = _base(conf["address"])
    return get_settings().google_accounts_url.rstrip("/") + "/o/oauth2/v2/auth?" + urlencode(q)


def _token_url() -> str:
    return get_settings().google_oauth_url.rstrip("/") + "/token"


def finish(db: Session, state: str, code: str) -> None:
    """The answer from Google: keep the read-only access, if it's for the mailbox the address belongs to."""
    conf = load(db)
    at = datetime.fromisoformat(conf["state_at"]) if conf["state_at"] else None
    if (not conf["state"] or not state or oauth._digest(state) != conf["state"] or not at
            or datetime.now(UTC) - at > timedelta(minutes=oauth.STATE_MINUTES)):
        raise net.Refused("That sign-in has expired. Start again from Settings.")
    verifier = conf["verifier"]
    conf.update(state=None, verifier=None, state_at=None)
    _store(db, conf)
    out = net.post_form(_token_url(), {"grant_type": "authorization_code", "code": code, "redirect_uri": callback_uri(),
                                       "code_verifier": verifier, "client_id": conf["client_id"], "client_secret": conf["client_secret"]})
    if SCOPE not in str(out.get("scope", "")).split() or not out.get("refresh_token"):
        raise net.Refused("Google didn’t give read access to the mail. Start again and tick “Read your email”.")
    mailbox = str(net.get_json(f"{get_settings().gmail_url.rstrip('/')}/gmail/v1/users/me/profile", token=out["access_token"])
                  .get("emailAddress") or "").lower()
    if mailbox != _base(conf["address"]):
        raise net.Refused(f"That was the wrong Google account. Sign in as {_base(conf['address'])}, whose mail is read.")
    conf.update(refresh_token=out["refresh_token"], mailbox=mailbox, error=None, next_at=datetime.now(UTC).isoformat())
    _store(db, conf)


def _base(address: str) -> str:
    """The mailbox an address is delivered to: you+labs@example.com is you@example.com's."""
    local, _, domain = address.partition("@")
    return f"{local.split('+')[0]}@{domain}"


def unlink(db: Session) -> bool:
    """Forget the access, and tell Google to end it. True if Google was told."""
    conf = load(db)
    told = False
    if conf["refresh_token"]:
        try:
            net.post_form(get_settings().google_oauth_url.rstrip("/") + "/revoke", {"token": conf["refresh_token"]})
            told = True
        except (net.Failed, net.Refused):
            pass
    conf.update(refresh_token=None, mailbox=None, next_at=None, error=None)
    _store(db, conf)
    return told


# ---------------------------------------------------------------- checking for mail


def queued(db: Session) -> bool:
    return db.scalar(select(Job.id).where(Job.kind == KIND, Job.status.in_(["queued", "running"])).limit(1)) is not None


def check_soon(db: Session) -> bool:
    if queued(db):
        return False
    enqueue(db, KIND, {})
    return True


def due(db: Session, now: datetime | None = None) -> int:
    """Every 30 seconds, from the worker: queue a check when it's time."""
    now = now or datetime.now(UTC)
    conf = load(db)
    if not conf["on"] or not conf["refresh_token"] or not net.available():
        return 0
    if conf["next_at"] and datetime.fromisoformat(conf["next_at"]) > now:
        return 0
    n = int(check_soon(db))
    db.commit()
    return n


def _access(conf: dict) -> str:
    try:
        out = net.post_form(_token_url(), {"grant_type": "refresh_token", "refresh_token": conf["refresh_token"],
                                           "client_id": conf["client_id"], "client_secret": conf["client_secret"]})
    except net.Failed as e:
        if e.status in (400, 401):  # Google says invalid_grant: the access was taken back, or ran out
            raise SignInAgain() from e
        raise
    if not out.get("access_token"):
        raise SignInAgain()
    return out["access_token"]


def _confirmed(headers: dict[str, str], sender: str) -> bool:
    """Gmail's own check says the sender is who they say: DMARC passed, or DKIM was signed by their domain."""
    results = headers.get("authentication-results", "")
    if "mx.google.com" not in results:
        return False
    domain = sender.rpartition("@")[2]
    return bool(re.search(r"\bdmarc=pass\b", results)) or bool(re.search(rf"\bdkim=pass\b[^;]*header\.(?:i|d)=@?{re.escape(domain)}\b", results))


def _from(headers: dict[str, str]) -> str:
    from email.utils import parseaddr

    return parseaddr(headers.get("from", ""))[1].lower()


def _allowed(conf: dict, headers: dict[str, str]) -> bool:
    if not conf["senders"]:
        return True
    sender = _from(headers)
    listed = sender in conf["senders"] or f"@{sender.rpartition('@')[2]}" in conf["senders"]
    return listed and _confirmed(headers, sender)


def _parts(part: dict):
    yield part
    for p in part.get("parts") or []:
        yield from _parts(p)


def _attachments(message: dict) -> list[tuple[str, str, dict]]:
    """(filename, mime, body) for each PDF or picture attached, not the logos in the email."""
    out = []
    for p in _parts(message.get("payload") or {}):
        name, body = (p.get("filename") or "").strip(), p.get("body") or {}
        mime = (p.get("mimeType") or "").lower()
        if not name or mime not in KEEP:
            if name.lower().endswith(".pdf") and mime in ("application/octet-stream", ""):
                mime = "application/pdf"
            else:
                continue
        if mime.startswith("image/") and int(body.get("size") or 0) < SMALLEST_PICTURE:
            continue
        out.append((name, mime, body))
    return out


def _data(base: str, token: str, message_id: str, body: dict) -> bytes:
    raw = body.get("data")
    if not raw and body.get("attachmentId"):
        raw = net.get_json(f"{base}/messages/{message_id}/attachments/{body['attachmentId']}", token=token,
                           limit=net.MAX_FILE * 2).get("data")
    return base64.urlsafe_b64decode((raw or "") + "=" * (-len(raw or "") % 4))


def pull(db: Session) -> str:
    """Bring in what's new. What it brought in, in words."""
    from ..ingest.uploads import add_document

    conf = load(db)
    if why := why_not(db, conf):
        raise net.Refused(why)
    person = _person(db, conf)
    if not person:
        return "There’s nobody in TabberHealth yet to bring reports in for."
    token = _access(conf)
    base = f"{get_settings().gmail_url.rstrip('/')}/gmail/v1/users/me"
    q = f"deliveredto:{conf['address']} has:attachment newer_than:{LOOK_BACK_DAYS}d"
    ids, page = [], None
    while len(ids) < MESSAGES_MAX * 4:
        out = net.get_json(f"{base}/messages", token=token, params={"q": q, "maxResults": 100, **({"pageToken": page} if page else {})})
        ids += [m["id"] for m in out.get("messages") or [] if isinstance(m, dict) and m.get("id")]
        page = out.get("nextPageToken")
        if not page:
            break
    seen = set(conf["seen"])
    new = [i for i in ids if i not in seen][:MESSAGES_MAX]
    reports = emails = skipped = 0
    for mid in new:
        m = net.get_json(f"{base}/messages/{mid}", token=token, params={"format": "full"})
        headers = {h.get("name", "").lower(): h.get("value", "") for h in (m.get("payload") or {}).get("headers") or []}
        took = 0
        if _allowed(conf, headers):
            for name, mime, body in _attachments(m):
                data = _data(base, token, mid, body)
                if data and len(data) <= net.MAX_FILE:
                    filename = name if "." in name else name + KEEP.get(mime, "")
                    took += bool(add_document(db, person.id, data, filename[:200], source="mail"))
        else:
            skipped += 1
        seen.add(mid)
        reports += took
        emails += bool(took)
        db.commit()  # each message's reports are kept as it goes: a failure later doesn't lose them
        conf = {**load(db), "seen": list(seen)[-SEEN_MAX:]}
        _store(db, conf)
    if not reports:
        words = "Nothing new."
    else:
        words = f"{reports} report{'s' if reports != 1 else ''} from {emails} email{'s' if emails != 1 else ''}, in Review."
    if skipped:
        words += f" {skipped} email{'s' if skipped != 1 else ''} from senders not on the list left alone."
    return words


def run(db: Session) -> None:
    now = datetime.now(UTC)
    conf = load(db)
    if not conf["on"] or not conf["refresh_token"]:
        return
    try:
        words = pull(db)
    except SignInAgain:
        db.rollback()
        conf = load(db)
        conf.update(refresh_token=None, next_at=None, last_tried_at=now.isoformat(),
                    error="Google stopped accepting TabberHealth’s access to the mailbox. Link it again.")
        _store(db, conf)
        problems.record("mail_failed", f"On {problems.when()}, the mailbox lab reports come from needs linking again.", alert=False)
        return
    except (net.Failed, net.Refused) as e:
        db.rollback()
        conf = load(db)
        conf.update(error=str(e)[:300], last_tried_at=now.isoformat(), next_at=(now + EVERY).isoformat())
        _store(db, conf)
        log.warning("a mail check didn't work")  # no address, token or what came back
        problems.record("mail_failed", f"On {problems.when()}, lab reports couldn’t be brought in from the mailbox.", alert=False)
        return
    except Exception:
        db.rollback()
        log.exception("a mail check failed")
        conf = load(db)
        conf.update(error="Something went wrong in TabberHealth while reading the mail. Press Check now to try again.",
                    last_tried_at=now.isoformat(), next_at=(now + EVERY).isoformat())
        _store(db, conf)
        problems.record("mail_failed", f"On {problems.when()}, reading lab reports from the mailbox stopped with an error.", alert=False)
        return
    conf = load(db)
    conf.update(summary=words[:300], error=None, last_ok_at=now.isoformat(), last_tried_at=now.isoformat(), next_at=(now + EVERY).isoformat())
    _store(db, conf)
    problems.resolve("mail_failed")
