"""HTTPS requests to a workspace-supplied address (a customer's MISP instance), pinned to the public IP addresses
that the host name resolved to.

The address is validated like a forum feed (app.collectors.forum_http.forum_destination): https on port 443, no user
name or password, a real public host name, and every resolved address public. The connection is then made to one of
those checked addresses and TLS is verified for the host name, so DNS rebinding cannot redirect the request into
EXILENS's own network. Redirects are never followed.
"""
import http.client
import ipaddress
import json
import socket
import ssl
import time
from contextlib import closing
from urllib.parse import quote

import requests

from app.collectors.forum_http import forum_destination

POLICY = "Use a public HTTPS address on port 443. All destination addresses must be public."


def destination(url):
    try:
        return forum_destination(url)
    except ValueError as exc:
        if "resolve" in str(exc):
            raise ValueError("Could not resolve the address to a public destination.") from None
        raise ValueError(POLICY) from None


def request_json(url, *, method="POST", headers=None, body=None, limit=10_000_000, provider="The server",
                 resolve=destination):
    """Send one JSON request to the validated, pinned address and return the decoded JSON answer."""
    parsed, host, addresses = resolve(url)
    payload = json.dumps(body).encode() if body is not None else None
    head = {"Accept": "application/json", "User-Agent": "EXILENS-monitor", "Accept-Encoding": "identity",
            **(headers or {})}
    if payload is not None:
        head.update({"Content-Type": "application/json", "Content-Length": str(len(payload))})
    target = quote(parsed.path or "/", safe="/%:@!$&'()*+,;=-._~")
    if parsed.query:
        target += "?" + quote(parsed.query, safe="/?%:@!$&'()*+,;=-._~")
    context = ssl.create_default_context(cafile=requests.certs.where())
    deadline = time.monotonic() + 6
    for address in addresses:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        family = socket.AF_INET6 if address.version == 6 else socket.AF_INET
        with socket.socket(family, socket.SOCK_STREAM) as raw:
            raw.settimeout(remaining)
            try:
                raw.connect((str(address), 443))
            except OSError:
                continue
            if ipaddress.ip_address(raw.getpeername()[0]) != address:
                raise ValueError(POLICY)
            with context.wrap_socket(raw, server_hostname=host) as tls:
                tls.settimeout(30)
                with closing(http.client.HTTPSConnection(host, port=443, context=context)) as conn:
                    conn.auto_open = False
                    conn.sock = tls
                    conn.request(method, target, body=payload, headers=head)
                    with conn.getresponse() as reply:
                        if reply.status in (401, 403):
                            raise ValueError(f"{provider} refused the API key (HTTP {reply.status}).")
                        if reply.status != 200:
                            raise ValueError(f"{provider} returned HTTP {reply.status}.")
                        data = reply.read(limit + 1)
                        if len(data) > limit:
                            raise ValueError(f"{provider} response exceeds the size limit.")
                        try:
                            return json.loads(data or b"null")
                        except (json.JSONDecodeError, UnicodeDecodeError):
                            raise ValueError(f"{provider} returned a response that is not JSON.") from None
    raise ValueError(f"Could not connect to {provider}.")
