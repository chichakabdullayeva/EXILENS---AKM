"""Public phishing feeds matched against every workspace's domains and brands.

* **Phishing.Database** (github.com/Phishing-Database/Phishing.Database, MIT licence): the list of phishing links
  first seen today, read every few hours from GitHub's raw host. On by default.
* **OpenPhish community feed**: its terms allow personal or academic use only and forbid commercial use (security
  operations, threat intelligence, customer protection) without OpenPhish's prior written consent. The connector is
  therefore off until a platform administrator records that written consent (`openphish_approved` = "1"), exactly
  like Ransomware.live.

A listed address is kept for a workspace only when its host contains the workspace's domain name label or a
registered brand (at least MIN_TERM characters, so short names do not match everything), or its path names the
verified domain, and the address is not on the verified domain itself. Nothing is visited: the address is recorded as
text, defanged (hxxps://example[.]com) and never as a clickable link. One read serves every workspace.
"""
import hashlib
import re
from urllib.parse import urlsplit

from sqlalchemy import select

from app.collectors.http import read_text
from app.db import get_session
from app.models import Asset

FEEDS = {
    "phishing_database": ("https://raw.githubusercontent.com/Phishing-Database/Phishing.Database/master/"
                          "phishing-links-NEW-today.txt", "Phishing.Database (MIT)"),
    "openphish": ("https://raw.githubusercontent.com/openphish/public_feed/refs/heads/main/feed.txt",
                  "OpenPhish community feed"),
}
APPROVAL = {"openphish": "openphish_approved"}
MAX_LINES = 200_000
MIN_TERM = 5
URL = re.compile(r"^https?://[^\s]{4,2000}$", re.I)


def ready(feed):
    from app import platform_settings as ps
    return feed in FEEDS and (feed not in APPROVAL or ps.flag(APPROVAL[feed]))


def parse_urls(text):
    out = []
    for line in text.splitlines()[:MAX_LINES]:
        line = line.strip()
        if URL.match(line):
            out.append(line)
    return out


def _key(value):
    return re.sub(r"[^a-z0-9]+", "", value.casefold())


def watch_terms():
    """[(asset_id, domain, {terms})] for every verified domain; terms are the domain's first label and the
    workspace's registered brands, normalised (letters and digits only)."""
    with get_session() as db:
        domains = db.execute(select(Asset.id, Asset.company_id, Asset.value).where(
            Asset.kind == "Domain", Asset.verified_at.is_not(None)).order_by(Asset.id)).all()
        brands = db.execute(select(Asset.company_id, Asset.value).where(Asset.kind == "Brand")).all()
    by_company = {}
    for company_id, value in brands:
        by_company.setdefault(company_id, set()).add(_key(value))
    out = []
    for asset_id, company_id, domain in domains:
        domain = domain.lower()
        terms = {_key(domain.split(".")[0])} | by_company.get(company_id, set())
        out.append((asset_id, domain, {t for t in terms if len(t) >= MIN_TERM}))
    return out


def matches(url, domain, terms):
    """The matched term, or None. The verified domain's own addresses never match."""
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
    except ValueError:
        return None
    if not host or host == domain or host.endswith("." + domain):
        return None
    flat = _key(host)
    for term in sorted(terms):
        if term in flat:
            return term
    if domain in parts.path.lower():
        return domain
    return None


def defang(url):
    """hxxps://host[.]tld/path: readable, never clickable or auto-linked."""
    scheme, _, rest = url.partition("://")
    host, slash, path = rest.partition("/")
    return f"{scheme.lower().replace('http', 'hxxp')}://{host.replace('.', '[.]')}{slash}{path}"


def phishing_watch(feed, get=None):
    """Read one feed and record matching addresses for every workspace. Returns new findings."""
    from app.collection import source_check
    from app.detector import Entity
    from app.pipeline import ingest_text
    if not ready(feed):
        raise ValueError("This phishing feed is not enabled on this server.")
    url, label = FEEDS[feed]
    listed = parse_urls(read_text(url, provider=label, limit=40_000_000, timeout=40, get=get))
    total = 0
    for asset_id, domain, terms in watch_terms():
        hits = [(item, term) for item in listed if (term := matches(item, domain, terms))]
        if not hits:
            continue
        with source_check(asset_id, feed, urlsplit(url).hostname) as run:
            for item, term in hits[:200]:
                digest = hashlib.sha256(item.encode()).hexdigest()[:24]
                run.findings += ingest_text(
                    feed, label, f"feed://{feed}/{digest}",
                    f"{defang(item)} is listed on the {label} phishing feed and its address contains '{term}', "
                    f"the name of {domain}. EXILENS did not open the page.",
                    asset_id=asset_id, visibility="public", provider_indicator=Entity("phishing_url", defang(item)[:250]))
        total += run.findings
    return total
