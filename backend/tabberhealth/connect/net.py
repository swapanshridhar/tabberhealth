"""The only way a connection reaches outside the house.

Every request goes over https, to a host the server's operator named in
TABBERHEALTH_CONNECT_HOSTS, and to an address on the internet: a name that
resolves to this network (or to the server itself, or a cloud's metadata
address) is refused unless the operator listed it in
TABBERHEALTH_CONNECT_PRIVATE_HOSTS too. The address is checked when the
connection is made, not before, so a name can't change what it points to in
between. Redirects to another host aren't followed, answers are cut off past
a size, and every request has a time limit.

What goes out is limited in code as well: GETs carry only the search
parameters below, form posts only OAuth's own fields, and JSON posts and
extra headers only the sign-in and request-signing fields named below (Wyze's).
Nothing from the record (a name, a birth date, a value) has a way to be sent.
"""

from __future__ import annotations

import ipaddress
import socket
import ssl
import time
from urllib.parse import urljoin, urlsplit

import httpcore
import httpx

from ..config import get_settings

TIMEOUT = httpx.Timeout(20.0, connect=10.0)
GUARD_WAIT_S = 20.0  # how long to wait for the host's firewall to look its names up again
DEADLINE_S = 60.0  # one request, start to finish, however slowly it trickles in
MAX_JSON = 20_000_000
MAX_FILE = 50_000_000  # a report's PDF
MAX_REDIRECTS = 3

# What a request may carry. Search parameters ask for the person's own records by the id the source gave them;
# the form fields are OAuth's. Anything else is refused before it's sent.
QUERY_KEYS = {"patient", "category", "_lastUpdated", "_count", "start", "end", "limit", "nextToken",
              "service-category", "date",  # a hospital's appointments, from today on
              # Wyze: whose readings (their own Wyze user id), which days, and the request's one-time number
              "family_member_id", "start_time", "end_time", "nonce", "forward", "mfaPhoneType", "sessionId", "userId",
              # Gmail, read-only: the search (the household's own lab-mail address), paging, and how much of a message
              "q", "maxResults", "pageToken", "format"}
FORM_KEYS = {"grant_type", "code", "redirect_uri", "code_verifier", "client_id", "client_secret", "refresh_token",
             "token", "token_type_hint", "scope"}
# Wyze's sign-in (the Wyze account's email and its password, hashed), a code for two-step sign-in, renewing access,
# and the app details Wyze asks every request to name.
JSON_KEYS = {"email", "password", "nonce", "mfa_type", "verification_id", "verification_code", "refresh_token",
             "access_token", "sv", "sc", "app_name", "app_ver", "app_version", "phone_id", "phone_system_type", "ts"}
HEADER_KEYS = {"keyid", "apikey", "x-api-key", "appid", "appinfo", "phoneid", "access_token", "requestid", "signature2",
               "content-type"}


class Refused(Exception):
    """The request wasn't made: the host isn't allowed, or the address is private. Says so in plain words."""


class Failed(Exception):
    """The request was made and didn't work. `status` is the HTTP status, if there was one."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def _split(env: str) -> set[str]:
    return {h.strip().lower().rstrip(".") for h in env.split(",") if h.strip()}


def allowed_hosts() -> set[str]:
    return _split(get_settings().connect_hosts)


def available() -> bool:
    """Has whoever runs the server allowed any outside host at all?"""
    return bool(allowed_hosts())


def _host_port(url: str) -> tuple[str, int]:
    try:
        u = urlsplit(url)
        port = u.port or 443
    except ValueError as e:
        raise Refused("That address isn’t one TabberHealth can use.") from e
    if u.scheme != "https":
        raise Refused("TabberHealth only connects over https.")
    if not u.hostname or u.username or u.password:
        raise Refused("That address isn’t one TabberHealth can use.")
    return u.hostname.lower().rstrip("."), port


def _listed(host: str, port: int, names: set[str]) -> bool:
    return (host if port == 443 else f"{host}:{port}") in names or f"{host}:{port}" in names


def check_url(url: str) -> None:
    """Refuse an address this server isn't allowed to reach. Doesn't look it up: see GuardedBackend."""
    host, port = _host_port(url)
    if not _listed(host, port, allowed_hosts()):
        raise Refused(f"This server isn’t allowed to reach {host}. Whoever runs it can add it to "
                      "TABBERHEALTH_CONNECT_HOSTS.")


def _public(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address):
        inner = ip.ipv4_mapped or ip.sixtofour or (ip.teredo[1] if ip.teredo else None)
        if inner is not None:
            return _public(inner)
    return ip.is_global and not ip.is_multicast


def resolve(host: str, port: int) -> list[str]:
    """The addresses to connect to, if this host may be reached at them."""
    try:
        ips = [ipaddress.ip_address(host)]
    except ValueError:
        try:
            ips = [ipaddress.ip_address(a[4][0].split("%")[0])
                   for a in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
        except (OSError, ValueError) as e:
            raise Failed(f"{host} couldn’t be found.") from e
    if not ips:
        raise Failed(f"{host} couldn’t be found.")
    if not _listed(host, port, _split(get_settings().connect_private_hosts)) and not all(_public(i) for i in ips):
        raise Refused(f"{host} is on a private network, so TabberHealth won’t connect to it.")
    return [str(i) for i in ips]


class GuardedBackend(httpcore.SyncBackend):
    """Connects to the checked address itself, so the name can't be looked up again to somewhere else.
    TLS still checks the certificate against the name."""

    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        if not _listed(host.lower().rstrip("."), port, allowed_hosts()):
            raise Refused(f"This server isn’t allowed to reach {host}.")
        last: Exception | None = None
        for ip in resolve(host, port):
            try:
                return super().connect_tcp(ip, port, timeout=timeout, local_address=local_address, socket_options=socket_options)
            except httpcore.ConnectError as e:
                last = e
        raise httpcore.ConnectError(str(last))


class GuardedTransport(httpx.HTTPTransport):
    def __init__(self) -> None:
        ctx = ssl.create_default_context()
        try:
            import certifi

            ctx.load_verify_locations(certifi.where())
        except ImportError:  # pragma: no cover - httpx brings certifi
            pass
        ca = get_settings().connect_ca_file
        if ca:
            ctx.load_verify_locations(str(ca))
        super().__init__(verify=ctx, trust_env=False)
        # No proxy from the environment, and our own way of connecting.
        self._pool = httpcore.ConnectionPool(ssl_context=ctx, max_connections=4, network_backend=GuardedBackend())


def transport() -> httpx.BaseTransport:
    """Tests put a stand-in for the outside world here."""
    return GuardedTransport()


def _client() -> httpx.Client:
    return httpx.Client(transport=transport(), timeout=TIMEOUT, follow_redirects=False, trust_env=False,
                        headers={"User-Agent": "TabberHealth"})


class _Unreachable(Exception):
    pass


def ask_guard() -> bool:
    """A firewall that lets connections out by address can be behind when a service moves to new ones (Amazon's load
    balancers do, often). Ask the host to look its own list of names up again, through the shared folder, and wait for
    it to say it has. The request carries nothing: the host decides which names, so this can't open anything new."""
    d = get_settings().guard_dir
    if not d:
        return False
    asked = time.time()
    try:
        (d / "refresh").write_text(f"{int(asked)}\n")
    except OSError:
        return False
    done = d / "refreshed"
    while True:
        try:
            if done.stat().st_mtime >= asked - 1:
                return True
        except OSError:
            pass
        if time.time() - asked >= GUARD_WAIT_S:
            return False
        time.sleep(0.25)


def _send(method: str, url: str, **kw) -> httpx.Response:
    """One request; if it couldn't connect at all, once more after the host's firewall has looked its names up again."""
    host = _host_port(url)[0]
    try:
        return _attempt(method, url, **kw)
    except _Unreachable:
        if ask_guard():
            try:
                return _attempt(method, url, **kw)
            except _Unreachable:
                pass
        raise Failed(f"{host} couldn’t be reached.") from None


def _attempt(method: str, url: str, *, params: dict | None = None, form: dict | None = None, token: str | None = None,
             accept: str = "application/json", limit: int | None = None, auth: str | None = None,
             body: bytes | None = None, extra: dict | None = None) -> httpx.Response:
    for k in params or {}:
        if k not in QUERY_KEYS:
            raise Refused(f"TabberHealth doesn’t send “{k}”.")
    for k in form or {}:
        if k not in FORM_KEYS:
            raise Refused(f"TabberHealth doesn’t send “{k}”.")
    for k in extra or {}:
        if k.lower() not in HEADER_KEYS:
            raise Refused(f"TabberHealth doesn’t send “{k}”.")
    headers = {"Accept": accept, **(extra or {})}
    if token or auth:
        headers["Authorization"] = auth or f"Bearer {token}"
    limit = limit or MAX_JSON
    started = time.monotonic()
    host = _host_port(url)
    check_url(url)  # before anything is set up to send
    with _client() as c:
        for _ in range(MAX_REDIRECTS + 1):
            check_url(url)
            try:
                req = c.build_request(method, url, params=params, data=form, content=body, headers=headers)
                r = c.send(req, stream=True)
                try:
                    if r.is_redirect:
                        nxt = urljoin(url, r.headers.get("location", ""))
                        if _host_port(nxt) != host or method != "GET":
                            raise Failed(f"{host[0]} sent TabberHealth to another address, so it stopped there.")
                        url, params = nxt, None
                        continue
                    body = bytearray()
                    for chunk in r.iter_bytes():
                        body += chunk
                        if len(body) > limit:
                            raise Failed(f"{host[0]} sent more than TabberHealth takes in one go.")
                        if time.monotonic() - started > DEADLINE_S:
                            raise Failed(f"{host[0]} took too long to answer.")
                finally:
                    r.close()
                kept = {k: v for k, v in r.headers.items() if k.lower() not in ("content-encoding", "content-length", "transfer-encoding")}
                return httpx.Response(r.status_code, headers=kept, content=bytes(body), request=req)
            except (httpx.ConnectError, httpx.ConnectTimeout, httpcore.ConnectError) as e:
                raise _Unreachable() from e
            except httpx.TimeoutException as e:
                raise Failed(f"{host[0]} took too long to answer.") from e
            except httpx.HTTPError as e:
                raise Failed(f"{host[0]} couldn’t be reached.") from e
    raise Failed(f"{host[0]} sent TabberHealth to another address too many times.")


def _ok(r: httpx.Response) -> httpx.Response:
    if r.status_code >= 400:
        host = r.request.url.host
        if r.status_code in (401, 403):
            raise Failed(f"{host} didn’t accept TabberHealth’s sign-in.", r.status_code)
        if r.status_code == 429:
            raise Failed(f"{host} asked TabberHealth to slow down.", r.status_code)
        raise Failed(f"{host} answered with an error ({r.status_code}).", r.status_code)
    return r


def get_json(url: str, *, params: dict | None = None, token: str | None = None,
             accept: str = "application/json", limit: int | None = None) -> dict:
    r = _ok(_send("GET", url, params=params, token=token, accept=accept, limit=limit))
    try:
        out = r.json()
    except ValueError as e:
        raise Failed(f"{r.request.url.host} answered in a form TabberHealth can’t read.") from e
    if not isinstance(out, dict):
        raise Failed(f"{r.request.url.host} answered in a form TabberHealth can’t read.")
    return out


def get_signed(url: str, *, params: dict, headers: dict) -> tuple[int, dict]:
    """A GET whose signature is in its headers (Wyze's). The status and the answer, for the caller to judge."""
    r = _send("GET", url, params=params, extra=headers)
    return r.status_code, _json_or_empty(r)


def post_json(url: str, payload: dict, *, headers: dict | None = None, params: dict | None = None,
              compact: str | None = None) -> tuple[int, dict]:
    """A JSON post (Wyze's sign-in and its renewing of access). Only JSON_KEYS may be sent. `compact` is the exact text
    to send when it has been signed already. The status and the answer, for the caller to judge."""
    for k in payload:
        if k not in JSON_KEYS:
            raise Refused(f"TabberHealth doesn’t send “{k}”.")
    import json

    text = compact if compact is not None else json.dumps(payload, separators=(",", ":"))
    if json.loads(text) != payload:
        raise Refused("TabberHealth only sends what it was asked to.")
    r = _send("POST", url, params=params, body=text.encode(), extra={"Content-Type": "application/json", **(headers or {})})
    return r.status_code, _json_or_empty(r)


def _json_or_empty(r: httpx.Response) -> dict:
    try:
        out = r.json() if r.content else {}
    except ValueError:
        return {}
    return out if isinstance(out, dict) else {}


def get_file(url: str, *, token: str | None = None, accept: str = "application/pdf") -> tuple[bytes, str]:
    r = _ok(_send("GET", url, token=token, accept=accept, limit=MAX_FILE))
    return r.content, r.headers.get("content-type", "").split(";")[0].strip()


def post_form(url: str, form: dict, *, basic: tuple[str, str] | None = None) -> dict:
    """An OAuth request: a token, a refresh, a revocation. `basic` sends the client's id and secret as HTTP Basic."""
    auth = None
    if basic:
        import base64
        from urllib.parse import quote

        auth = "Basic " + base64.b64encode(f"{quote(basic[0], safe='')}:{quote(basic[1], safe='')}".encode()).decode()
    r = _send("POST", url, form=form, auth=auth)
    host = r.request.url.host
    if r.status_code >= 400:
        raise Failed(f"{host} refused the request ({r.status_code}).", r.status_code)
    try:
        out = r.json() if r.content else {}
    except ValueError as e:
        raise Failed(f"{host} answered in a form TabberHealth can’t read.") from e
    if not isinstance(out, dict):
        raise Failed(f"{host} answered in a form TabberHealth can’t read.")
    return out


def delete(url: str, *, token: str) -> None:
    """Whoop's way of letting go of TabberHealth's access."""
    _ok(_send("DELETE", url, token=token))
