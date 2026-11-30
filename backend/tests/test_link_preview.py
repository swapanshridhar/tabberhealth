"""A link to TabberHealth shared in a message shows its name, a line about it and its picture, the same for every page,
and nothing about anyone; the picture's address is whole when the server knows its own."""

from __future__ import annotations

from pathlib import Path

from tabberhealth import main
from tabberhealth.config import get_settings

WEB = Path(__file__).resolve().parents[2] / "web"


def test_the_page_says_what_a_preview_shows():
    html = (WEB / "index.html").read_text()
    for tag in ('property="og:title" content="TabberHealth"', 'property="og:image" content="/og-image.png"',
                'name="twitter:card" content="summary_large_image"'):
        assert tag in html
    assert (WEB / "public" / "og-image.png").stat().st_size > 10_000


def test_the_pictures_address_is_whole_when_the_server_knows_its_own(tmp_path, monkeypatch):
    (tmp_path / "index.html").write_text('<meta property="og:image" content="/og-image.png" />')
    monkeypatch.setattr(main, "WEB_DIST", tmp_path)
    monkeypatch.setattr(get_settings(), "public_url", "https://health.example.com/")
    assert 'content="https://health.example.com/og-image.png"' in main._index()
    monkeypatch.setattr(get_settings(), "public_url", 'https://x.example.com/"><script>')
    assert "<script>" not in main._index()
    monkeypatch.setattr(get_settings(), "public_url", "")
    assert 'content="/og-image.png"' in main._index()
