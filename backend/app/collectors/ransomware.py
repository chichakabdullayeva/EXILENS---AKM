"""Ransomware leak-site claims for a workspace's verified domain (RansomLook public API: free, no key, CC BY 4.0).

Ransomware groups publish their victims on dark-web leak blogs. RansomLook (https://www.ransomlook.io) monitors those
blogs and publishes the posts through a free API whose data "can be used ... even commercially, provided that
appropriate credit is given" (CC BY 4.0), so every finding names RansomLook as its source. EXILENS never visits the
onion sites itself and never downloads leaked data. A post is the group's claim, not a confirmed breach.

A post matches a workspace when its victim title contains the verified domain (or one of its subdomains) as a whole
token, or when the title equals the workspace's company name or one of its registered Brand assets (legal suffixes
such as "Inc" or "GmbH" are ignored, at least 4 letters), so other organisations' posts are never recorded.
"""
import json
import re
from urllib.parse import quote

import requests
from sqlalchemy import select

from app.collection import source_check
from app.db import get_session
from app.detector import Entity
from app.models import Asset, Company
from app.pipeline import ingest_text
from app.scope import scan_domain

API = "https://www.ransomlook.io/api"
SITE = "https://www.ransomlook.io"
SOURCE = "ransomware_watch"
ATTRIBUTION = "RansomLook (CC BY 4.0)"
RECENT_DAYS = 2
MAX_BYTES = 5_000_000
MIN_NAME = 4
LEGAL = re.compile(r"\b(?:inc|llc|ltd|limited|gmbh|ag|sa|spa|srl|bv|nv|plc|corp|corporation|co|company|llp|oy|ab|as|"
                   r"mmc|qsc|asc|pty|sarl|kg|kft|sro|doo)\b")


def _get(path, params):
    with requests.get(API + path, params=params, timeout=(5, 30), allow_redirects=False, stream=True,
                      headers={"User-Agent": "EXILENS-ransomware-watch", "Accept": "application/json"}) as reply:
        if reply.status_code == 429:
            raise ValueError("Ransomware leak-site lookup rate limit reached. The next check retries later.")
        if reply.status_code != 200:
            raise ValueError(f"Ransomware leak-site lookup returned HTTP {reply.status_code}")
        data = reply.raw.read(MAX_BYTES + 1, decode_content=True)
    if len(data) > MAX_BYTES:
        raise ValueError("Ransomware leak-site response exceeds the size limit.")
    payload = json.loads(data or b"{}")
    return payload if isinstance(payload, dict) else {}


def _posts(payload):
    """(group, victim title, discovered, description, link) for every well-formed post."""
    items = []
    for post in payload.get("posts") or []:
        if not isinstance(post, dict):
            continue
        group, title = post.get("group_name"), post.get("post_title")
        if not (isinstance(group, str) and isinstance(title, str) and group.strip() and title.strip()):
            continue
        description = post.get("description") if isinstance(post.get("description"), str) else ""
        link = post.get("link") if isinstance(post.get("link"), str) and post["link"].startswith("/") else ""
        items.append((group.strip()[:80], title.strip()[:200], str(post.get("discovered") or "")[:32],
                      description.strip()[:400], link[:200]))
    return items


def recent_posts(days=RECENT_DAYS):
    return _posts(_get("/posts", {"days": days}))


def search_posts(term):
    return _posts(_get("/search", {"q": term}))


def normalize_name(name):
    words = re.sub(r"[^a-z0-9]+", " ", name.casefold().replace("s.p.a", "spa").replace("s.r.l", "srl"))
    return " ".join(LEGAL.sub(" ", words).split())


def matches(title, domain, names):
    """True when a leak-site victim title names this workspace (its domain or its exact company/brand name)."""
    folded = title.casefold()
    # Whole token: "mail.northwind.example" matches, "northwind.example.evil.test" and "xnorthwind.example" do not.
    if re.search(rf"(?<![a-z0-9-]){re.escape(domain.casefold())}(?![a-z0-9-]|\.[a-z0-9])", folded):
        return True
    normalized = normalize_name(title)
    return bool(normalized) and normalized in names


def workspace_names(asset_id):
    """Normalized company name and Brand assets of the workspace that owns this asset."""
    with get_session() as db:
        company_id = db.get(Asset, asset_id).company_id
        names = [db.get(Company, company_id).name, *db.scalars(select(Asset.value).where(
            Asset.company_id == company_id, Asset.kind == "Brand")).all()]
    return {n for n in (normalize_name(name) for name in names if name) if len(n.replace(" ", "")) >= MIN_NAME}


def ransomware_watch(asset_id, *, recent=None, search=None):
    """Record ransomware leak-site claims that name this verified domain's workspace; return new findings."""
    domain = scan_domain(asset_id)
    names = workspace_names(asset_id)
    with source_check(asset_id, SOURCE, "ransomlook.io") as run:
        items = list((recent or recent_posts)())
        items += (search or search_posts)(domain)
        seen = set()
        for group, title, discovered, description, link in items:
            if (group, title) in seen or not matches(title, domain, names):
                continue
            seen.add((group, title))
            url = SITE + link if link else f"{SITE}/group/{quote(group)}#{quote(title)}"
            text = (f"{title} was listed as a victim by the {group} ransomware group on its dark-web leak site"
                    f"{' (discovered ' + discovered + ')' if discovered else ''}. This is the group's claim, not a "
                    f"confirmed breach. {description} Source: {ATTRIBUTION}.")
            run.findings += ingest_text(SOURCE, f"Ransomware leak site: {group}", url, text, asset_id=asset_id,
                                        provider_indicator=Entity("ransomware_claim", title), visibility="public")
            by_domain = matches(title, domain, set())
            by_name = normalize_name(title) in names
            from app.darkweb import record_sighting
            record_sighting(asset_id=asset_id, source_type=SOURCE, source_name="RansomLook", source_url=url,
                            kind="ransomware_claim", value=title,
                            match_kind="domain+name" if by_domain and by_name else "domain" if by_domain else "name",
                            confidence="HIGH" if by_domain and by_name else "MEDIUM", discovered=discovered,
                            details={"group": group})
        return run.findings
