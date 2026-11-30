"""The way TabberHealth's own messages leave this server: notifications, the AI, speech to text.

What they carry is about the household (a reminder names a person and a medicine, Ask sends a question and the
values it looks up), so each goes only to an address on this network, unless whoever runs the server named the host
in TABBERHEALTH_OUTSIDE_HOSTS, and then only over https. The address is checked when the connection is made, and the
connection goes to the checked address, so a name can't point somewhere else in between. No proxy from the
environment, and no redirects.

Connections that bring records in (connect/net.py) have their own, stricter rules.
"""

from __future__ import annotations

import ipaddress
import socket
import ssl
from collections.abc import Callable

import httpcore
import httpx

from .config import get_settings
from .connect.net import _listed, _public, _split

Policy = Callable[[str, int], bool]  # (host, port) -> may it be outside this network


class Refused(httpx.TransportError):
    """Not sent: the address is outside this network and isn't allowed. Says so in plain words. An httpx error, so
    the callers' `except httpx.HTTPError` already treat it as a message that couldn't be delivered."""


class NotFound(OSError):
    """The name couldn't be looked up from this server."""


def outside_hosts() -> set[str]:
    return _split(get_settings().outside_hosts)


def listed(host: str, port: int) -> bool:
    """Did whoever runs the server allow this outside host? A bare name means port 443."""
    return _listed(host.lower().rstrip("."), port, outside_hosts())


def never(host: str, port: int) -> bool:
    return False


def addresses(host: str, port: int) -> list[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    """Looked up now, every time: never an answer kept from before."""
    try:
        return [ipaddress.ip_address(host)]
    except ValueError:
        pass
    try:
        ips = [ipaddress.ip_address(a[4][0].split("%")[0]) for a in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
    except (OSError, ValueError) as e:
        raise NotFound(f"{host} couldn’t be found from this server.") from e
    if not ips:
        raise NotFound(f"{host} couldn’t be found from this server.")
    return ips


def pinned(host: str, port: int, outside_ok: Policy) -> list[str]:
    """The addresses to connect to, or Refused if any of them is outside this network and the host isn't allowed."""
    ips = addresses(host, port)
    if any(_public(i) for i in ips) and not outside_ok(host.lower().rstrip("."), port):
        raise Refused(f"{host} isn’t on your network, so TabberHealth didn’t send to it.")
    return [str(i) for i in ips]


class _Backend(httpcore.SyncBackend):
    def __init__(self, outside_ok: Policy) -> None:
        self.outside_ok = outside_ok

    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        try:
            ips = pinned(host, port, self.outside_ok)
        except NotFound as e:
            raise httpcore.ConnectError(str(e)) from e
        last: Exception | None = None
        for ip in ips:
            try:
                return super().connect_tcp(ip, port, timeout=timeout, local_address=local_address, socket_options=socket_options)
            except httpcore.ConnectError as e:
                last = e
        raise httpcore.ConnectError(str(last))


def _context() -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    try:
        import certifi

        ctx.load_verify_locations(certifi.where())
    except ImportError:  # pragma: no cover - httpx brings certifi
        pass
    return ctx


def _guarded(outside_ok: Policy) -> httpx.HTTPTransport:
    ctx = _context()
    t = httpx.HTTPTransport(verify=ctx, trust_env=False)
    t._pool = httpcore.ConnectionPool(ssl_context=ctx, network_backend=_Backend(outside_ok))
    return t


class Transport(httpx.BaseTransport):
    """Outside this network only over https: plain http, which anyone on the way can read, stays on this network
    whatever the policy says. Which one to use is chosen by the request's scheme, which connect_tcp can't see."""

    def __init__(self, outside_ok: Policy) -> None:
        self.secure = _guarded(outside_ok)
        self.plain = _guarded(never)

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        return (self.secure if request.url.scheme == "https" else self.plain).handle_request(request)

    def close(self) -> None:
        self.secure.close()
        self.plain.close()


def client(outside_ok: Policy, **kw) -> httpx.Client:
    return httpx.Client(transport=Transport(outside_ok), trust_env=False, follow_redirects=False, **kw)
