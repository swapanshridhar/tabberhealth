"""Messages to the household's phones, through ntfy or Home Assistant: dose
reminders, reports ready to review, and problems with the install (see
problems.py).

Two kinds of address. The household's, set by an admin in Settings ->
Notifications, gets every message, named, as it always has. And each login
may add its own ntfy topic, on the household's ntfy server, for reminders on
its own phone: those are sent only where both sides said yes (gets_reminders),
and to a person's own login they don't name anyone.

Both go only to an address on this network, or to an outside host whoever runs the server allowed, over https
(house.py): a reminder names a person and their medicine."""

from __future__ import annotations

import logging
import re
import uuid
from datetime import UTC, datetime
from urllib.parse import urlsplit, urlunsplit

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import house, problems
from .models import Account, Document, Grant, LabResult, Role, Setting

log = logging.getLogger("tabberhealth.notify")

# ntfy's own rule for a topic name: letters, digits, - and _, at most 64.
TOPIC = re.compile(r"[-_A-Za-z0-9]{1,64}")


def _general(db: Session) -> dict:
    s = db.get(Setting, "general")
    return s.value if s and isinstance(s.value, dict) else {}


def _post(url: str, **kw) -> httpx.Response:
    with house.client(house.listed, timeout=5) as c:
        return c.post(url, **kw)


def refusal(url: str, *, unknown_ok: bool = False) -> str | None:
    """Why messages wouldn't be sent to this address, in words for Settings; None if they would. Looked up the way
    TabberHealth will reach it, from this server. `unknown_ok`: a name that can't be found right now passes (saving
    Settings shouldn't fail on a moment's trouble looking names up; sending checks again)."""
    from .ai.providers import is_local_url

    url = (url or "").strip()
    if not url:
        return None
    try:
        parts = urlsplit(url)
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError:
        return "That address isn’t one TabberHealth can use."
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return "The address must start with http:// or https://."
    local = is_local_url(url)
    if local is True:
        return None
    if local is None:
        return None if unknown_ok else f"{parts.hostname} couldn’t be found from this server, so messages wouldn’t arrive."
    if parts.scheme != "https" and (house.listed(parts.hostname, 443) or house.listed(parts.hostname, port)):
        return f"{parts.hostname} is outside your network, so TabberHealth only sends to it over https."
    if parts.scheme != "https" or not house.listed(parts.hostname, port):
        return (f"{parts.hostname} isn’t on your network. Reminders name people and their medicines, so TabberHealth "
                "only sends them to a server on your network. Whoever runs this server can allow it in "
                "TABBERHEALTH_OUTSIDE_HOSTS.")
    return None


def targets(db: Session) -> list[tuple[str, bool]]:
    """(address, is_ntfy) for each configured service: ntfy gets plain text,
    Home Assistant a JSON event, by which setting the address is in."""
    g = _general(db)
    return [(u, ntfy) for u, ntfy in ((g.get("ntfy_url"), True), (g.get("ha_webhook"), False)) if u]


def send(db: Session, title: str, body: str, person: str | None = None, tag: str = "pill") -> bool:
    """Send to every configured service; True if all of them took it."""
    ok = True
    for url, ntfy in targets(db):
        try:
            if ntfy:
                r = _post(url, content=body.encode(), headers={"Title": title, "Tags": tag})
            else:
                r = _post(url, json={"title": title, "message": body, "person": person})
            ok = ok and r.status_code < 400
        except httpx.HTTPError as e:
            log.warning("notification failed: %s", e if isinstance(e, house.Refused) else type(e).__name__)
            ok = False
    return ok


# ---------------------------------------------------------------- each login's own topic


def _server(db: Session):
    """The household's ntfy address taken apart, or None. A login's own topic goes to
    the same scheme, host and port (and any path before the topic, for a server behind
    a proxy at /ntfy/): someone who isn't an admin chooses only a topic name, so the
    server never sends anything to an address of their choosing."""
    url = (_general(db).get("ntfy_url") or "").strip()
    try:
        parts = urlsplit(url)
        parts.port  # noqa: B018 - raises on a port that isn't one
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    return parts


def server_shown(db: Session) -> str | None:
    """Where a login's topic will be, to show beside the field: no password or token
    that the admin's address may carry."""
    p = _server(db)
    if not p:
        return None
    host = f"[{p.hostname}]" if ":" in p.hostname else p.hostname
    return f"{p.scheme}://{host}{f':{p.port}' if p.port else ''}{p.path.rsplit('/', 1)[0]}/"


def clean_topic(topic: str) -> str:
    """The topic as ntfy accepts it, or ValueError saying what's wrong, in words."""
    t = (topic or "").strip()
    if not TOPIC.fullmatch(t):
        raise ValueError("A topic name is up to 64 letters, digits, dashes (-) and underscores (_), with no spaces.")
    return t


def login_url(db: Session, topic: str | None) -> str | None:
    """The address for a login's own topic on the household's ntfy server, or None."""
    p = _server(db)
    if not p or not topic or not TOPIC.fullmatch(topic):
        return None
    return urlunsplit((p.scheme, p.netloc, p.path.rsplit("/", 1)[0] + "/" + topic, p.query, ""))


def gets_reminders(g: Grant) -> bool:
    """Whether reminders about g's person go to g's login: for their own record unless they
    switched it off; for anyone else's only if they asked and the record's owner (or, with no
    owner, a caregiver) allowed it. Emergency-only access never gets them."""
    if g.role == Role.self_:
        return g.reminders_wanted is not False
    if g.role == Role.emergency:
        return False
    return bool(g.reminders_wanted) and bool(g.reminders_allowed)


def logins_for(db: Session, person_ids) -> list[tuple[str, list[tuple[uuid.UUID, bool]]]]:
    """(address, [(person id, is their own record)]) for each login with its own topic that gets
    reminders about any of these people. A login whose topic is the household's own address is
    left out: it already gets the named message there."""
    ids = list(person_ids)
    if not ids or not _server(db):
        return []
    household = (_general(db).get("ntfy_url") or "").strip()
    rows = db.execute(select(Grant, Account).join(Account, Account.id == Grant.account_id)
                      .where(Grant.person_id.in_(ids), Account.ntfy_topic.is_not(None))
                      .order_by(Account.created_at, Account.id)).all()
    out: dict[uuid.UUID, tuple[str, list]] = {}
    for g, a in rows:
        url = login_url(db, a.ntfy_topic)
        if not url or url == household or not gets_reminders(g):
            continue
        out.setdefault(a.id, (url, []))[1].append((g.person_id, g.role == Role.self_))
    # in the order asked for, so a message listing several people reads the same as the household's
    order = {pid: i for i, pid in enumerate(ids)}
    return [(url, sorted(ps, key=lambda x: order[x[0]])) for url, ps in out.values()]


def post_topic(url: str, title: str, body: str, tag: str) -> bool:
    """One message to one login's topic. Whatever goes wrong is caught, so the next login
    still gets theirs, and logged without the address, which can say whose topic it is."""
    try:
        r = _post(url, content=body.encode(), headers={"Title": title, "Tags": tag})
        if r.status_code < 400:
            return True
        log.warning("a login's own ntfy topic refused a message: %s", r.status_code)
    except Exception as e:  # noqa: BLE001 - one login's topic must never stop the others
        log.warning("a message to a login's own ntfy topic failed: %s", type(e).__name__)
    return False


def deliver(sends: list[tuple[str, str]], title: str, tag: str, what: str) -> None:
    """Send each (address, text) to logins' own topics, every one even if some fail, and keep
    Settings -> Health up to date about it, naming no one: `what` says only which message."""
    sends = list(dict.fromkeys(sends))  # two logins sharing a topic get one message
    if not sends:
        return
    failed = sum(not post_topic(url, title, body, tag) for url, body in sends)
    if failed:
        problems.record("notify_login_failed", f"{what} couldn’t reach {failed} of {len(sends)} logins’ own ntfy "
                                               f"topics on {problems.when()}.", alert=False)
    else:
        problems.resolve("notify_login_failed")


def try_topic(db: Session, topic: str) -> bool | None:
    """A message to a login's topic to show it arrives; None with no household ntfy server."""
    url = login_url(db, topic)
    if not url:
        return None
    return post_topic(url, "TabberHealth", "A test from TabberHealth. Your reminders will arrive here.", "bell")


# ---------------------------------------------------------------- reports ready


def reports_ready(db: Session, person_id: uuid.UUID | None) -> None:
    """Once nothing more is being read for this person, say once how many values
    wait: a batch of reports is one message. No name and no result. It shows on a
    lock screen, and ntfy may be someone else's server, so it says only that there
    is something to look at; who and what are in the app. The same words go to the
    logins that get this person's reminders on their own topic."""
    if not person_id:
        return
    if db.scalar(select(Document.id).where(Document.person_id == person_id, Document.status.in_(["queued", "processing"])).limit(1)):
        return
    docs = list(db.scalars(select(Document).where(Document.person_id == person_id, Document.status == "review",
                                                  Document.ready_told_at.is_(None))))
    if not docs:
        return
    for d in docs:
        d.ready_told_at = datetime.now(UTC)
    n = db.scalar(select(func.count()).select_from(LabResult).where(LabResult.document_id.in_([d.id for d in docs]),
                                                                    LabResult.status.in_(["pending", "auto"])))
    db.commit()
    if not targets(db):
        return
    # a scan's report has no values to count
    text = f"{n} value{'' if n == 1 else 's'} ready to review" if n else f"{len(docs)} report{'' if len(docs) == 1 else 's'} ready to review"
    if send(db, "TabberHealth", text, tag="memo"):
        problems.resolve("notify_failed")
    else:
        problems.record("notify_failed", f"A message that a report is ready couldn’t be delivered on {problems.when()}.", alert=False)
    deliver([(url, text) for url, _ in logins_for(db, [person_id])], "TabberHealth", "memo", "A message that a report is ready")
