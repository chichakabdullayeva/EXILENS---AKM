"""Direct HTTPS transport for workspace-controlled RSS/Atom destinations."""
import gzip
import http.client
import io
import ipaddress
import re
import socket
import ssl
import time
from contextlib import closing
from urllib.parse import quote, urlsplit

import dns.exception
import dns.resolver
import requests

LIMIT = 2_000_000
POLICY_ERROR = "Use a public HTTPS forum feed on port 443. All destination addresses must be public."
LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", re.ASCII)
# Keep the same conservative policy on supported Python versions, whose
# special-purpose address tables differ. Exclude transition and embedded ranges.
SPECIAL_V6 = tuple(map(ipaddress.ip_network, ("2001::/23", "2001:db8::/32", "2002::/16", "3fff::/20")))
UNICAST_V6 = ipaddress.ip_network("2000::/3")
SPECIAL_V4 = tuple(map(ipaddress.ip_network, ("192.0.0.0/24", "192.88.99.0/24")))


def public_address(text):
    address = ipaddress.ip_address(text)
    if not address.is_global or address.is_multicast or address.is_reserved or "%" in text:
        raise ValueError(POLICY_ERROR)
    if address.version == 6:
        if address not in UNICAST_V6 or any(address in block for block in SPECIAL_V6):
            raise ValueError(POLICY_ERROR)
    elif any(address in block for block in SPECIAL_V4):
        raise ValueError(POLICY_ERROR)
    return address


def forum_destination(url):
    """Return one canonical TLS identity and the complete approved DNS snapshot."""
    if not isinstance(url, str) or len(url) > 2048:
        raise ValueError(POLICY_ERROR)
    if any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in url) or any(c in url for c in "#\\"):
        raise ValueError(POLICY_ERROR)
    try:
        parsed = urlsplit(url)
        host = parsed.hostname or ""
        port = parsed.port
    except ValueError:
        raise ValueError(POLICY_ERROR) from None
    if parsed.scheme != "https" or not host or port not in (None, 443) or "@" in parsed.netloc:
        raise ValueError(POLICY_ERROR)
    # urlsplit accepts text following a closing IPv6 bracket and empty ports.
    authority = f"[{host}]" if ":" in host else host
    if parsed.netloc.lower() not in (authority, authority + ":443") or "%" in host:
        raise ValueError(POLICY_ERROR)
    try:
        host = host.encode("idna").decode("ascii").lower().removesuffix(".")
    except UnicodeError:
        raise ValueError(POLICY_ERROR) from None
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        return parsed, str(literal), (public_address(str(literal)),)
    labels = host.split(".")
    if (len(host) > 253 or len(labels) < 2 or not all(LABEL.fullmatch(s) for s in labels)
            or re.fullmatch(r"(?:[0-9]+|0x[0-9a-f]+)", labels[-1])
            or labels[-1] in {"localhost", "local", "internal", "onion"} or host.endswith(".home.arpa")):
        raise ValueError(POLICY_ERROR)
    try:
        answers = dns.resolver.resolve_name(host + ".", family=socket.AF_UNSPEC, lifetime=4, search=False)
    except (dns.exception.DNSException, OSError):
        raise ValueError("Could not resolve the forum feed to a public destination.") from None
    addresses = tuple(dict.fromkeys(public_address(text) for text in answers.addresses()))
    if not addresses:
        raise ValueError(POLICY_ERROR)
    return parsed, host, addresses


def fetch_forum(url):
    parsed, host, addresses = forum_destination(url)
    context = ssl.create_default_context(cafile=requests.certs.where())
    target = quote(parsed.path or "/", safe="/%:@!$&'()*+,;=-._~")
    if parsed.query:
        target += "?" + quote(parsed.query, safe="/?%:@!$&'()*+,;=-._~")
    deadline = time.monotonic() + 4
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
            peer = raw.getpeername()
            if ipaddress.ip_address(peer[0]) != address or peer[1] != 443:
                raise ValueError(POLICY_ERROR)
            with context.wrap_socket(raw, server_hostname=host) as tls:
                tls.settimeout(12)
                # Supply the verified socket directly. http.client must never reconnect by hostname.
                with closing(http.client.HTTPSConnection(host, port=443, context=context)) as conn:
                    conn.auto_open = False
                    conn.sock = tls
                    conn.request("GET", target, headers={"Accept-Encoding": "identity"})
                    with conn.getresponse() as reply:
                        if reply.status != 200:
                            raise ValueError(f"Forum feed returned HTTP {reply.status}. Use its final HTTPS URL.")
                        data = reply.read(LIMIT + 1)
                        if len(data) > LIMIT:
                            raise ValueError("Source response exceeds 2 MB.")
                        encoding = reply.getheader("Content-Encoding", "identity").lower()
                        if encoding == "gzip":
                            with gzip.GzipFile(fileobj=io.BytesIO(data)) as decoded:
                                data = decoded.read(LIMIT + 1)
                            if len(data) > LIMIT:
                                raise ValueError("Source response exceeds 2 MB.")
                        elif encoding != "identity":
                            raise ValueError("Unsupported forum feed content encoding.")
                        return data
    raise ValueError("Could not connect to the public forum feed.")
