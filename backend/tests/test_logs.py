"""What the app logs never carries a secret from an address it called."""

from __future__ import annotations

import logging

import httpx

from tabberhealth import logs


def test_an_address_with_a_secret_in_it_never_reaches_the_log(caplog):
    """httpx logged every request's full address at INFO: the heartbeat's push token showed in the server's log."""
    logs.setup()
    caplog.set_level(logging.INFO)  # the app's own INFO lines still show
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200)))
    client.get("https://status.example.com/api/push/MADEUPPUSHTOKEN?status=up&msg=OK")
    client.post("https://ntfy.example.com/made-up-private-topic", content=b"Time for your medicine")
    logging.getLogger("tabberhealth.heartbeat").info("checked in")
    assert "MADEUPPUSHTOKEN" not in caplog.text and "made-up-private-topic" not in caplog.text
    assert "checked in" in caplog.text
    # A problem httpx itself warns about is still logged.
    assert logging.getLogger("httpx").isEnabledFor(logging.WARNING)
