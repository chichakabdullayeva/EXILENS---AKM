"""Offline contracts for DNS selection, the connected peer, TLS and HTTP."""
import gzip
import io
import socket
import ssl
from http.client import parse_headers
from unittest.mock import MagicMock, Mock

import dns.exception
import dns.resolver
import pytest

from app.collectors import forum_http
from app.source_runner import normalize_location

URL = "https://forum.example/feed?q=events"
V4 = "93.184.216.34"
V6 = "2606:4700:4700::1111"


def answers(*addresses):
    return Mock(addresses=Mock(return_value=addresses))


@pytest.mark.parametrize("url", [
    "http://forum.example/feed", "https://name@forum.example/feed", URL + "#part",
    "https://localhost/", "https://server.local/", "https://forum.example:8443/",
    "https://[::1]/", "https://[fe80::1]/", "https://[fc00::1]/", "https://[ff02::1]/",
    "https://[::1]:443/", f"https://[{V6}]:8443/",
    "https://[::]/", "https://[::ffff:127.0.0.1]/", "https://[2002::1]/",
    "https://127.0.0.1/", "https://10.0.0.1/", "https://169.254.1.1/",
    "https://100.64.0.1/", "https://224.0.0.1/", "https://0.0.0.0/",
    "https://192.0.2.1/", "https://[2001:db8::1]/",
])
def test_intake_and_fetch_reject_ineligible_destination_before_io(monkeypatch, url):
    resolver = Mock(side_effect=AssertionError("unexpected DNS"))
    transport = Mock(side_effect=AssertionError("unexpected socket"))
    monkeypatch.setattr(dns.resolver, "resolve_name", resolver)
    monkeypatch.setattr(socket, "socket", transport)
    with pytest.raises(ValueError):
        normalize_location("forum", url)
    with pytest.raises(ValueError):
        forum_http.fetch_forum(url)
    resolver.assert_not_called()
    transport.assert_not_called()


@pytest.mark.parametrize("records", [answers(V4, "fd00::1"), answers(), dns.exception.Timeout()])
def test_incomplete_or_mixed_resolution_never_connects(monkeypatch, records):
    resolver = Mock(side_effect=records if isinstance(records, Exception) else None, return_value=records)
    transport = Mock(side_effect=AssertionError("unexpected socket"))
    monkeypatch.setattr(dns.resolver, "resolve_name", resolver)
    monkeypatch.setattr(socket, "socket", transport)
    with pytest.raises(ValueError):
        normalize_location("forum", URL)
    with pytest.raises(ValueError):
        forum_http.fetch_forum(URL)
    transport.assert_not_called()


@pytest.fixture
def wire(monkeypatch):
    # http.client formats and parses real HTTP messages on an in-memory socket.
    raw = MagicMock()
    raw.__enter__.return_value = raw
    tls = MagicMock()
    tls.__enter__.return_value = tls
    tls.makefile.return_value = io.BytesIO(b"HTTP/1.1 200 OK\r\nContent-Length: 6\r\n\r\n<rss/>")
    factory = Mock(return_value=raw)
    monkeypatch.setattr(socket, "socket", factory)
    wrap = Mock(return_value=tls)
    def handshake(context, sock, *, server_hostname):
        assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
        return wrap(sock, server_hostname=server_hostname)
    monkeypatch.setattr(ssl.SSLContext, "wrap_socket", handshake)
    return raw, tls, wrap


@pytest.mark.parametrize("address,url", [
    (V4, URL), (V6, URL), (V6, "https://forum.example:443/feed?q=events"),
])
def test_pinned_socket_preserves_http_and_tls_identity(monkeypatch, wire, address, url):
    raw, tls, wrap = wire
    resolver = Mock(side_effect=[answers(address)])
    monkeypatch.setattr(dns.resolver, "resolve_name", resolver)
    raw.getpeername.return_value = (address, 443)
    assert forum_http.fetch_forum(url) == b"<rss/>"
    resolver.assert_called_once_with("forum.example.", family=socket.AF_UNSPEC, lifetime=4, search=False)
    raw.connect.assert_called_once_with((address, 443))
    wrap.assert_called_once_with(raw, server_hostname="forum.example")
    request = tls.sendall.call_args.args[0]
    assert b"GET /feed?q=events HTTP/1.1\r\n" in request
    assert b"Host: forum.example\r\n" in request


@pytest.mark.parametrize("address", [V6, "2606:4700:4700::abcd"], ids=["numeric-ending", "hex-ending"])
@pytest.mark.parametrize("port", ["", ":443"], ids=["implicit-443", "explicit-443"])
def test_direct_ipv6_literal_preserves_http_authority(monkeypatch, wire, address, port):
    raw, tls, wrap = wire
    resolver = Mock(side_effect=AssertionError("unexpected DNS for an IP literal"))
    monkeypatch.setattr(dns.resolver, "resolve_name", resolver)
    raw.getpeername.return_value = (address, 443, 0, 0)

    assert forum_http.fetch_forum(f"https://[{address}]{port}/feed") == b"<rss/>"
    resolver.assert_not_called()
    raw.connect.assert_called_once_with((address, 443))
    wrap.assert_called_once_with(raw, server_hostname=address)
    request = io.BytesIO(tls.sendall.call_args.args[0])
    assert request.readline() == b"GET /feed HTTP/1.1\r\n"
    assert parse_headers(request).get_all("Host") == [f"[{address}]"]


def test_changed_peer_stops_before_tls_or_request(monkeypatch, wire):
    raw, tls, wrap = wire
    monkeypatch.setattr(dns.resolver, "resolve_name", lambda *a, **kw: answers(V4))
    raw.getpeername.return_value = ("10.0.0.1", 443)
    with pytest.raises(ValueError, match="public"):
        forum_http.fetch_forum(URL)
    wrap.assert_not_called()
    tls.sendall.assert_not_called()


def test_certificate_failure_stops_before_request(monkeypatch, wire):
    raw, tls, wrap = wire
    monkeypatch.setattr(dns.resolver, "resolve_name", lambda *a, **kw: answers(V4))
    raw.getpeername.return_value = (V4, 443)
    wrap.side_effect = ssl.SSLCertVerificationError()
    with pytest.raises(ssl.SSLCertVerificationError):
        forum_http.fetch_forum(URL)
    tls.sendall.assert_not_called()


@pytest.mark.parametrize("headers,body,error", [
    (b"302 Found\r\nLocation: https://elsewhere.example/", b"", "302"),
    (b"200 OK", b"x" * 2_000_001, "2 MB"),
    (b"200 OK\r\nContent-Encoding: gzip", gzip.compress(b"x" * 2_000_001), "2 MB"),
], ids=["redirect", "wire-limit", "decoded-limit"])
def test_rejected_response_ends_request(monkeypatch, wire, headers, body, error):
    raw, tls, _ = wire
    resolver = Mock(side_effect=[answers(V4)])
    monkeypatch.setattr(dns.resolver, "resolve_name", resolver)
    raw.getpeername.return_value = (V4, 443)
    tls.makefile.return_value = io.BytesIO(b"HTTP/1.1 " + headers + b"\r\n\r\n" + body)
    with pytest.raises(ValueError, match=error):
        forum_http.fetch_forum(URL)
    assert resolver.call_count == raw.connect.call_count == tls.sendall.call_count == 1
