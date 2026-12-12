"""Reviewed onion pages read through Tor, matched against every verified domain.

Restrictions (enforced here, tested in tests/test_darkweb.py):
- Only the exact pages on the administrator's allowlist are requested (v3 .onion, ports 80/443, no credentials in the
  address). Links on a page are never followed; nothing is crawled.
- Every request goes through the Tor SOCKS5 proxy with remote DNS (socks5h), so no address is resolved locally and no
  clearnet, private, loopback or metadata address can be reached.
- Redirects are followed by hand (at most 3) and only to another page on an allowlisted onion host.
- GET only: no forms, sign-ins, uploads or purchases. Only text/html, text/plain and XHTML are read, up to 1 MB
  (DARKWEB_MAX_RESPONSE_BYTES); anything else is refused before its body is read. Nothing is executed.
- Only the page title, a size, a hash and a short sanitized text snippet around a match are stored; the HTML itself
  is never stored or rendered.
"""
import hashlib
import re
from datetime import datetime, timezone
from urllib.parse import urldefrag, urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup

from app import darkweb
from app.collection import source_check
from app.collectors.ransomware import workspace_names
from app.db import get_session
from app.detector import Entity
from app.pipeline import ingest_text

SOURCE = "onion_page"
TEXT_TYPES = ("text/html", "text/plain", "application/xhtml+xml")
REDIRECTS = (301, 302, 303, 307, 308)
MAX_REDIRECTS = 3
SNIPPET = 160
DOMAIN_SIGNAL = "domain named on the page"
DROP_TAGS = ("script", "style", "noscript", "template", "iframe", "object", "embed", "svg", "form")


def tor_client():
    host, port = darkweb.socks_proxy()
    return httpx.Client(proxy=f"socks5h://{host}:{port}", timeout=httpx.Timeout(float(darkweb.request_timeout())),
                        follow_redirects=False, trust_env=False,
                        headers={"User-Agent": "Mozilla/5.0", "Accept": "text/html,text/plain;q=0.9"})


def fetch_page(url, allowed_hosts, client, limit=None):
    """(final url, body bytes, encoding, content type) of an allowlisted page; ValueError when it is refused."""
    limit = limit or darkweb.max_response_bytes()
    current = darkweb.onion_url(url)
    if urlsplit(current).hostname not in allowed_hosts:
        raise ValueError("The page is not on the allowlist.")
    for _ in range(MAX_REDIRECTS + 1):
        with client.stream("GET", current) as reply:
            if reply.status_code in REDIRECTS:
                location = reply.headers.get("location", "")
                try:
                    target = darkweb.onion_url(urldefrag(urljoin(current, location))[0])
                except ValueError:
                    raise ValueError("A redirect away from the onion allowlist was refused.") from None
                if urlsplit(target).hostname not in allowed_hosts:
                    raise ValueError("A redirect away from the onion allowlist was refused.")
                current = target
                continue
            if reply.status_code != 200:
                raise ValueError(f"The page answered HTTP {reply.status_code}.")
            content_type = reply.headers.get("content-type", "").split(";", 1)[0].strip().casefold()
            if content_type not in TEXT_TYPES:
                raise ValueError("Not a text page; nothing was downloaded.")
            declared = reply.headers.get("content-length", "")
            if declared.isdigit() and int(declared) > limit:
                raise ValueError("The page is larger than the size limit.")
            body = bytearray()
            for chunk in reply.iter_bytes():
                body += chunk
                if len(body) > limit:
                    raise ValueError("The page is larger than the size limit.")
            return current, bytes(body), reply.encoding or "utf-8", content_type
    raise ValueError("Too many redirects.")


def page_text(body, encoding, content_type):
    """(title, visible text) with markup, scripts and styles removed."""
    raw = body.decode(encoding if encoding else "utf-8", errors="replace")
    if content_type == "text/plain":
        return "", " ".join(raw.split())[:200_000]
    soup = BeautifulSoup(raw, "html.parser")
    for tag in soup(DROP_TAGS):
        tag.decompose()
    title = " ".join(soup.title.get_text(" ").split())[:200] if soup.title else ""
    return title, " ".join(soup.get_text(" ").split())[:200_000]


def _domain_pattern(domain):
    return re.compile(rf"(?<![a-z0-9-]){re.escape(domain.casefold())}(?![a-z0-9-]|\.[a-z0-9])")


def _name_pattern(name):
    # A whole phrase, never part of a host name or address ("northwind" in "northwind.example" is not a name match).
    return re.compile(r"(?<![a-z0-9.@-])" + r"[^a-z0-9]+".join(map(re.escape, name.split()))
                      + r"(?![a-z0-9@-]|\.[a-z0-9])")


def match_page(text, domain, names):
    """[(match kind, matched value, confidence, snippet)]: the verified domain as a whole token (MEDIUM), the exact
    company/brand name as a whole phrase (LOW, a weak signal) or both (HIGH). Never a substring of another word."""
    folded = text.casefold()
    found = _domain_pattern(domain).search(folded)
    named = None
    for name in sorted(names):
        hit = _name_pattern(name).search(folded)
        if hit:
            named = (name, hit)
            break
    def snippet(hit):
        start, end = max(0, hit.start() - SNIPPET), min(len(text), hit.end() + SNIPPET)
        return ("…" if start else "") + text[start:end] + ("…" if end < len(text) else "")
    if found and named:
        return [("domain+name", domain, "HIGH", snippet(found))]
    if found:
        return [("domain", domain, "MEDIUM", snippet(found))]
    if named:
        return [("phrase", named[0], "LOW", snippet(named[1]))]
    return []


def _record_source(url, status, *, error="", title="", size=0, digest="", now=None):
    from app.darkweb_models import OnionSource
    now = now or datetime.now(timezone.utc)
    with get_session() as db, db.begin():
        row = db.get(OnionSource, url) or OnionSource(url=url)
        row.last_checked, row.status, row.error = now, status, error[:200]
        if status == "OK":
            row.last_success, row.title, row.size, row.digest = now, title[:200], size, digest
        db.merge(row)


def onion_collect(*, client=None):
    """Read every allowlisted page once and record mentions of verified domains; returns new findings."""
    if not darkweb.onion_ready():
        return 0
    from app.auto_monitoring import verified_domains
    urls = darkweb.allowlist()
    hosts = {urlsplit(url).hostname for url in urls}
    own = client is None
    client = client or tor_client()
    pages, failed = [], 0
    try:
        for url in urls:
            try:
                _, body, encoding, content_type = fetch_page(url, hosts, client)
                title, text = page_text(body, encoding, content_type)
            except Exception as exc:  # noqa: BLE001 - one page must not stop the others
                failed += 1
                _record_source(url, "Failed", error=str(exc) if isinstance(exc, ValueError) else type(exc).__name__)
                continue
            _record_source(url, "OK", title=title, size=len(body), digest=hashlib.sha256(body).hexdigest())
            pages.append((url, title, text))
    finally:
        if own:
            client.close()
    if not pages:
        raise ValueError(f"No allowlisted onion page could be read ({failed} failed). Check that Tor is running.")
    total = 0
    for asset_id, domain in verified_domains():
        names = workspace_names(asset_id)
        with source_check(asset_id, SOURCE, "onion") as run:
            for url, title, text in pages:
                host = urlsplit(url).hostname
                for kind, value, confidence, snippet in match_page(text, domain, names):
                    body = (f"{title or host}: {snippet}\nMentioned on a reviewed dark-web page ({host}). This is an "
                            "unverified mention, not a confirmed breach.")
                    run.findings += ingest_text(SOURCE, f"Onion page: {title or host}"[:128], url, body,
                                                asset_id=asset_id, provider_indicator=Entity("darkweb_mention", value),
                                                visibility="public",
                                                signals=(DOMAIN_SIGNAL,) if kind != "phrase" else ())
                    darkweb.record_sighting(asset_id=asset_id, source_type=SOURCE, source_name=f"Onion page: {host}",
                                            source_url=url, kind="darkweb_mention", value=value, match_kind=kind,
                                            confidence=confidence, details={"title": title, "onion": host})
        total += run.findings
    return total
