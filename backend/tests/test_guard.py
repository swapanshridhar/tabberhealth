"""When a connection can't get through at all, the host's firewall (which lets connections out by address, and can fall
behind a service that moves) is asked to look its names up again, and the request is tried once more. The request to
the host carries nothing: the host decides which names, so the app can't open anything new."""

from __future__ import annotations

import threading
import time

import httpx
import pytest

from tabberhealth.config import get_settings
from tabberhealth.connect import net

HOST = "service.example.test"


@pytest.fixture
def outside(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "connect_hosts", HOST)
    calls = {"n": 0, "fail": 1}

    def handle(req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] <= calls["fail"]:
            raise httpx.ConnectTimeout("dropped by the firewall", request=req)
        return httpx.Response(200, json={"ok": True})

    monkeypatch.setattr(net, "transport", lambda: httpx.MockTransport(handle))
    return calls


def _host_that_answers(folder, after: float = 0.2) -> threading.Thread:
    def run():
        until = time.time() + 5
        while time.time() < until:
            if (folder / "refresh").exists():
                time.sleep(after)
                (folder / "refreshed").write_text("done\n")
                return
            time.sleep(0.05)

    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t


def test_the_firewall_is_asked_to_look_again_and_it_is_tried_once_more(outside, tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "guard_dir", tmp_path)
    _host_that_answers(tmp_path)
    assert net.get_json(f"https://{HOST}/thing") == {"ok": True}
    assert outside["n"] == 2 and (tmp_path / "refresh").read_text().strip().isdigit()  # a time, nothing else


def test_without_the_folder_it_fails_at_once(outside, monkeypatch):
    monkeypatch.setattr(get_settings(), "guard_dir", None)
    with pytest.raises(net.Failed, match="couldn’t be reached"):
        net.get_json(f"https://{HOST}/thing")
    assert outside["n"] == 1


def test_a_host_that_never_answers_or_still_cant_be_reached_is_a_failure(outside, tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "guard_dir", tmp_path)
    monkeypatch.setattr(net, "GUARD_WAIT_S", 0.5)
    with pytest.raises(net.Failed, match="couldn’t be reached"):
        net.get_json(f"https://{HOST}/thing")
    assert outside["n"] == 1  # nobody said it was refreshed: not tried again
    outside.update(n=0, fail=5)
    _host_that_answers(tmp_path)
    with pytest.raises(net.Failed, match="couldn’t be reached"):
        net.get_json(f"https://{HOST}/thing")
    assert outside["n"] == 2  # tried once more, and only once
