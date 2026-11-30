"""The only way out for a connection: https, to hosts the operator named, never to this network unless named for that
too, checked when connecting so a name can't be switched in between. Tested against a real TLS server on this machine."""

from __future__ import annotations

import datetime as dt
import ipaddress
import json
import socket
import ssl
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from tabberhealth.config import get_settings
from tabberhealth.connect import net


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        if self.path.startswith("/away"):
            self.send_response(302)
            self.send_header("Location", "https://elsewhere.example.test/data")
            self.end_headers()
            return
        if self.path.startswith("/hop"):
            self.send_response(302)
            self.send_header("Location", "/data")
            self.end_headers()
            return
        body = json.dumps({"resourceType": "Bundle", "path": self.path, "pad": "x" * 2000}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


@pytest.fixture(scope="module")
def tls_server(tmp_path_factory):
    """A https server on 127.0.0.1 with its own certificate, for "localhost"."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = dt.datetime.now(dt.UTC)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(days=1))
            .not_valid_after(now + dt.timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), True)
            .sign(key, hashes.SHA256()))
    d = tmp_path_factory.mktemp("tls")
    (d / "cert.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (d / "key.pem").write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(d / "cert.pem", d / "key.pem")
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.server_address[1], d / "cert.pem"
    srv.shutdown()


@pytest.fixture
def local(tls_server, monkeypatch):
    port, ca = tls_server
    s = get_settings()
    monkeypatch.setattr(s, "connect_hosts", f"localhost:{port},fhir.example.test")
    monkeypatch.setattr(s, "connect_private_hosts", "")
    monkeypatch.setattr(s, "connect_ca_file", ca)
    return port


def test_only_https_to_named_hosts(monkeypatch):
    monkeypatch.setattr(get_settings(), "connect_hosts", "fhir.example.test")
    for url, words in (("http://fhir.example.test/r4", "https"), ("https://other.example.test/r4", "isn’t allowed"),
                       ("https://fhir.example.test:8443/r4", "isn’t allowed"), ("https://you@example.com/", "isn’t one"),
                       ("ftp://fhir.example.test/", "https"), ("https://FHIR.example.test./r4", None)):
        if words is None:
            net.check_url(url)  # the same host, written differently
            continue
        with pytest.raises(net.Refused, match=words):
            net.check_url(url)


def test_a_private_server_is_refused_unless_named_for_it(local, monkeypatch):
    with pytest.raises(net.Refused, match="private network"):
        net.get_json(f"https://localhost:{local}/data")
    monkeypatch.setattr(get_settings(), "connect_private_hosts", f"localhost:{local}")
    assert net.get_json(f"https://localhost:{local}/data", params={"patient": "p1"})["path"] == "/data?patient=p1"
    # a proxy in the environment isn't used: health requests go only where they're addressed
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")
    assert net.get_json(f"https://localhost:{local}/data")["resourceType"] == "Bundle"


@pytest.mark.parametrize("ip", ["10.0.0.7", "192.168.1.20", "127.0.0.1", "169.254.169.254", "100.64.0.1", "::1",
                                "::ffff:127.0.0.1", "fd00::1", "fe80::1", "0.0.0.0", "2002:c0a8:0101::1"])
def test_dns_that_points_home_is_refused(local, monkeypatch, ip):
    """A public-looking name that resolves to this network (or to a cloud's metadata address) is refused when connecting."""
    real = socket.getaddrinfo
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, *a, **k: [(socket.AF_INET6 if ":" in ip else socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443))]
                        if host == "fhir.example.test" else real(host, *a, **k))
    with pytest.raises(net.Refused, match="private network"):
        net.get_json("https://fhir.example.test/r4/metadata")


def test_one_private_address_among_public_ones_is_refused(monkeypatch):
    monkeypatch.setattr(get_settings(), "connect_private_hosts", "")
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.215.14", 443)),
                                                                (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.3", 443))])
    with pytest.raises(net.Refused):
        net.resolve("fhir.example.test", 443)
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.215.14", 443))])
    assert net.resolve("fhir.example.test", 443) == ["93.184.215.14"]


def test_the_name_is_checked_when_connecting_too(local, monkeypatch):
    """Even if something got past the first check, the connection itself won't go to a host that isn't named."""
    with pytest.raises(net.Refused):
        net.GuardedBackend().connect_tcp("elsewhere.example.test", 443)


def test_redirects(local, monkeypatch):
    monkeypatch.setattr(get_settings(), "connect_private_hosts", f"localhost:{local}")
    with pytest.raises(net.Failed, match="another address"):
        net.get_json(f"https://localhost:{local}/away")
    assert net.get_json(f"https://localhost:{local}/hop")["path"] == "/data"  # the same server: followed


def test_size_limit(local, monkeypatch):
    monkeypatch.setattr(get_settings(), "connect_private_hosts", f"localhost:{local}")
    monkeypatch.setattr(net, "MAX_JSON", 500)
    with pytest.raises(net.Failed, match="more than"):
        net.get_json(f"https://localhost:{local}/data")


def test_certificate_is_checked(local, monkeypatch):
    monkeypatch.setattr(get_settings(), "connect_private_hosts", f"localhost:{local}")
    monkeypatch.setattr(get_settings(), "connect_ca_file", None)
    with pytest.raises(net.Failed, match="couldn’t be reached"):
        net.get_json(f"https://localhost:{local}/data")


def test_only_what_a_request_for_records_needs_can_be_sent(local):
    for params in ({"name": "Alex Example"}, {"birthdate": "1981-02-14"}, {"code": "13457-7"}):
        with pytest.raises(net.Refused):
            net.get_json(f"https://localhost:{local}/data", params=params)
    with pytest.raises(net.Refused):
        net.post_form(f"https://localhost:{local}/token", {"grant_type": "authorization_code", "note": "Alex Example"})
