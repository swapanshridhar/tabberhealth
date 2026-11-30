"""When reports have been read, one message to ntfy or Home Assistant: a count,
and nothing about whose they are or what they say."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest
from test_api import run_jobs, setup_alex
from test_phone import JAMIE, add_family, doc_of, report, scan_report, share

from tabberhealth import notify
from tabberhealth.models import Setting


@pytest.fixture
def sent(monkeypatch):
    out: list[dict] = []
    monkeypatch.setattr(notify, "targets", lambda db: [("http://ntfy.test/x", True)])
    monkeypatch.setattr(notify, "send", lambda db, title, body, person=None, tag="": out.append({"title": title, "body": body}) or True)
    return out


def test_says_how_many_values_are_ready_and_nothing_about_them(client, db, sent):
    setup_alex(client)
    share(client, report())
    run_jobs()
    assert sent == [{"title": "TabberHealth", "body": "2 values ready to review"}]


def test_what_goes_out_has_no_name_and_no_value(client, db, monkeypatch):
    # the real send, up to the wire: this is what reaches ntfy, and Home Assistant
    posted = []
    monkeypatch.setattr(notify, "_post", lambda url, **kw: posted.append(kw) or SimpleNamespace(status_code=200))
    db.merge(Setting(key="general", value={"ntfy_url": "http://ntfy.test/x", "ha_webhook": "http://ha.test/x"}))
    db.commit()
    setup_alex(client)
    share(client, report())
    run_jobs()
    assert len(posted) == 2
    said = repr(posted)
    for private in ("Alex", "Example", "120", "LDL", "ldl"):
        assert private not in said
    assert posted[1]["json"]["person"] is None


def test_a_scan_report_has_no_values_to_count(client, db, sent):
    setup_alex(client)
    client.post("/api/reports", files=[("files", ("x.pdf", scan_report(), "application/pdf"))])
    run_jobs()
    assert sent == [{"title": "TabberHealth", "body": "1 report ready to review"}]


def test_a_batch_is_one_message(client, db, sent):
    setup_alex(client)
    share(client, report(on=date(2026, 1, 5)))
    share(client, report(on=date(2026, 2, 5)))
    share(client, report(on=date(2026, 3, 5)))
    run_jobs()
    assert sent == [{"title": "TabberHealth", "body": "6 values ready to review"}]


def test_only_says_it_once(client, db, sent):
    setup_alex(client)
    share(client, report(on=date(2026, 1, 5)))
    run_jobs()
    share(client, report(on=date(2026, 2, 5)))
    run_jobs()
    assert [m["body"] for m in sent] == ["2 values ready to review"] * 2  # the second counts only the new report


def test_counts_what_was_filed_to_someone_else_too(client, db, sent):
    setup_alex(client)
    add_family(client, db, ("Jamie", "Jamie Example", JAMIE.birth_date))
    share(client, report(JAMIE))
    run_jobs()
    assert sent == [{"title": "TabberHealth", "body": "2 values ready to review"}]


def test_no_message_when_nothing_waits(client, db, sent):
    setup_alex(client)
    client.post("/api/reports", files=[("files", ("x.csv", b"just,some\ntext,here\n", "text/csv"))])
    run_jobs()
    assert sent == []


def test_a_failed_message_doesnt_fail_the_report(client, db, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("no")

    monkeypatch.setattr(notify, "reports_ready", boom)
    setup_alex(client)
    did = share(client, report()).json()["added"][0]["id"]
    run_jobs()
    assert doc_of(client, did)["document"]["status"] == "review"
