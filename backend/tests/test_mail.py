"""Lab reports by email: a Gmail mailbox linked read-only, only mail to the chosen address read, only its reports kept,
and they go to Review like an upload."""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

import pytest
from fake_sources import GMAIL_HOST, GOOGLE_HOST, LABS, MAILBOX, FakeGmail, bodies, note_pdf
from sqlalchemy import select
from test_api import setup_alex
from test_connections import run_jobs

from tabberhealth.config import get_settings
from tabberhealth.connect import mail, net
from tabberhealth.models import Document

PNG_LOGO = b"\x89PNG\r\n\x1a\n" + b"0" * 2000  # a logo in the email, not a report
REPORT = note_pdf(["Made-up Lab", "Patient: Alex Example", "Glucose 99 mg/dL"])


@pytest.fixture
def gmail(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "connect_hosts", f"{GMAIL_HOST},{GOOGLE_HOST}")
    monkeypatch.setattr(s, "public_url", "https://tabberhealth.example.test")
    monkeypatch.setattr(s, "gmail_url", f"https://{GMAIL_HOST}")
    monkeypatch.setattr(s, "google_oauth_url", f"https://{GOOGLE_HOST}")
    monkeypatch.setattr(s, "google_accounts_url", "https://accounts.example.test")
    fake = FakeGmail()
    monkeypatch.setattr(net, "transport", lambda: __import__("httpx").MockTransport(fake.handle))
    return fake


def _set_up(client, **extra):
    r = client.put("/api/settings/mail", json={"on": True, "client_id": "google-made-up-client", "client_secret": "google-made-up-secret",
                                               "address": LABS, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def _link(client, fake):
    url = client.post("/api/settings/mail/link").json()["url"]
    assert urlsplit(url).netloc == "accounts.example.test"
    q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
    assert q["login_hint"] == MAILBOX and q["redirect_uri"] == "https://tabberhealth.example.test/api/mail/callback"
    return client.get("/api/mail/callback", params=fake.login(url), follow_redirects=False)


def _docs(db):
    return list(db.scalars(select(Document).where(Document.source == "mail").order_by(Document.filename)))


def test_what_it_needs_is_said_plainly(client, monkeypatch):
    setup_alex(client)
    monkeypatch.setattr(get_settings(), "connect_hosts", "")
    monkeypatch.setattr(get_settings(), "public_url", "https://tabberhealth.example.test")
    assert "isn’t set up to reach services outside" in client.get("/api/settings/mail").json()["why"]
    monkeypatch.setattr(get_settings(), "connect_hosts", "gmail.googleapis.com")
    assert "oauth2.googleapis.com" in client.get("/api/settings/mail").json()["why"]


def test_linked_read_only_and_only_reports_to_the_chosen_address_come_in(client, db, gmail):
    pid = setup_alex(client)
    out = _set_up(client)
    assert out["why"] is None and out["linked"] is False and out["has_secret"] and "client_secret" not in out
    gmail.add(LABS, "results@example.org", [("report.pdf", "application/pdf", REPORT), ("logo.png", "image/png", PNG_LOGO)])
    gmail.add(MAILBOX, "friend@example.net", [("holiday.pdf", "application/pdf", note_pdf(["Not a report"]))])  # not to +labs
    back = _link(client, gmail)
    assert back.status_code == 303 and back.headers["location"].endswith("mail=linked")
    s = client.get("/api/settings/mail").json()
    assert s["linked"] and s["mailbox"] == MAILBOX
    run_jobs()
    assert [(d.filename, str(d.person_id)) for d in _docs(db)] == [("report.pdf", pid)]  # the logo and the other mail left alone
    s = client.get("/api/settings/mail").json()
    assert s["summary"] == "1 report from 1 email, in Review." and s["error"] is None
    # read-only, and nothing about the household beyond the address searched for is sent
    sent = bodies(gmail.requests)
    assert all(r.method in ("GET", "POST") for r in gmail.requests)
    assert all(r.url.host == GOOGLE_HOST for r in gmail.requests if r.method == "POST")
    assert "Alex" not in sent and "1981" not in sent
    # checked again: what was read before isn't read again
    client.post("/api/settings/mail/check")
    run_jobs()
    assert len(_docs(db)) == 1 and client.get("/api/settings/mail").json()["summary"] == "Nothing new."
    gmail.add(LABS, "results@example.org", [("scan.jpg", "image/jpeg", b"\xff\xd8\xff" + b"1" * 40_000)])
    client.post("/api/settings/mail/check")
    run_jobs()
    assert [d.filename for d in _docs(db)] == ["report.pdf", "scan.jpg"]


def test_with_a_list_only_confirmed_senders_on_it_count(client, db, gmail):
    setup_alex(client)
    _set_up(client, senders=["@example.org", "me@example.com"])
    gmail.add(LABS, "results@example.org", [("a.pdf", "application/pdf", REPORT)])
    gmail.add(LABS, "results@example.org", [("forged.pdf", "application/pdf", note_pdf(["x"]))], checked=False)
    gmail.add(LABS, "stranger@example.net", [("b.pdf", "application/pdf", note_pdf(["y"]))])
    _link(client, gmail)
    run_jobs()
    assert [d.filename for d in _docs(db)] == ["a.pdf"]
    assert client.get("/api/settings/mail").json()["summary"] == (
        "1 report from 1 email, in Review. 2 emails from senders not on the list left alone.")
    assert client.put("/api/settings/mail", json={"senders": ["not an address"]}).status_code == 422


def test_the_wrong_google_account_is_refused(client, gmail):
    setup_alex(client)
    _set_up(client)
    gmail.account = "someone.else@example.com"
    back = _link(client, gmail)
    assert "mail_problem=" in back.headers["location"] and "wrong" in back.headers["location"]
    assert client.get("/api/settings/mail").json()["linked"] is False


def test_access_taken_back_at_google_says_link_again_and_unlinking_tells_google(client, db, gmail):
    setup_alex(client)
    _set_up(client)
    _link(client, gmail)
    run_jobs()
    gmail.refresh_tokens.clear()  # taken back in the Google account
    client.post("/api/settings/mail/check")
    run_jobs()
    s = client.get("/api/settings/mail").json()
    assert s["linked"] is False and "Link it again" in s["error"]
    _link(client, gmail)
    assert client.delete("/api/settings/mail/link").json()["revoked"] is True and gmail.revoked == 1
    assert client.get("/api/settings/mail").json()["linked"] is False


def test_only_a_household_admin(client, new_client, gmail):
    setup_alex(client)
    other = new_client()
    for call in (lambda: other.get("/api/settings/mail"), lambda: other.put("/api/settings/mail", json={"on": True}),
                 lambda: other.post("/api/settings/mail/link")):
        assert call().status_code in (401, 403)
    assert client.put("/api/settings/mail", json={"address": "not an address"}).status_code == 422


def test_nothing_is_checked_until_its_time(client, db, gmail):
    from datetime import UTC, datetime, timedelta

    setup_alex(client)
    _set_up(client)
    _link(client, gmail)
    run_jobs()
    assert mail.due(db) == 0
    assert mail.due(db, datetime.now(UTC) + timedelta(hours=1, minutes=1)) == 1
    assert mail.due(db, datetime.now(UTC) + timedelta(hours=1, minutes=1)) == 0  # already waiting
