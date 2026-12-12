"""Certificate Transparency watch: newly certified hostnames that imitate a verified domain.

Every public TLS certificate is logged in Certificate Transparency logs. crt.sh indexes them, so a hostname such as
exilens-login.com or exi1ens.site shows up there as soon as an attacker gets a certificate for a phishing site.
The query uses the domain's brand label (the part before the first dot), which needs no API key.
"""
import json
import re

import requests
from sqlalchemy import select

from app.collection import source_check
from app.db import get_session
from app.detector import Entity
from app.models import Asset
from app.pipeline import ingest_text
from app.scope import scan_domain
from app.signals import looks_similar

ENDPOINT = "https://crt.sh/"
LOCATION = "crt.sh"
MAX_BYTES = 8_000_000
MAX_HOSTS = 200
HOSTNAME = re.compile(r"(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9-]{2,63}", re.ASCII)


def brand_label(domain):
    """The searchable brand part of a domain, or None when it is too short to search without noise."""
    label = domain.split(".", 1)[0]
    return label if len(label) >= 4 and re.fullmatch(r"[a-z0-9-]+", label) else None


def fetch_certificates(label):
    return fetch_query(f"%{label}%")


def fetch_query(query, *, exclude_expired=True):
    """Certificate rows from crt.sh for an identity query (for example %brand% or %.example.com)."""
    params = {"q": query, "output": "json", "deduplicate": "Y"}
    if exclude_expired:
        params["exclude"] = "expired"
    with requests.get(ENDPOINT, params=params, timeout=(5, 60), allow_redirects=False, stream=True,
                      headers={"User-Agent": "EXILENS-certificate-watch"}) as reply:
        if reply.status_code != 200:
            raise ValueError(f"Certificate search returned HTTP {reply.status_code}")
        data = bytearray()
        for chunk in reply.iter_content(65536):
            data.extend(chunk)
            if len(data) > MAX_BYTES:
                raise ValueError("Certificate search result exceeds the size limit.")
    rows = json.loads(data or b"[]")
    if not isinstance(rows, list):
        raise ValueError("Unexpected certificate search response.")
    return rows


def imitating_hosts(rows, domain, owned):
    """Hostnames from certificate rows that contain the brand label or are one edit away from the domain."""
    label = brand_label(domain)
    hosts = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        for name in str(row.get("name_value", "")).lower().splitlines():
            name = name.strip().removeprefix("*.").rstrip(".")
            if not HOSTNAME.fullmatch(name) or any(name == own or name.endswith("." + own) for own in owned):
                continue
            if (label and label in name) or looks_similar(name, domain):
                hosts.add(name)
    return sorted(hosts)[:MAX_HOSTS]


def certificate_watch(asset_id, *, fetch=None):
    """Record look-alike hostnames from Certificate Transparency for one verified domain."""
    domain = scan_domain(asset_id)
    with get_session() as db:
        company = db.get(Asset, asset_id).company_id
        owned = set(db.scalars(select(Asset.value).where(Asset.company_id == company, Asset.kind == "Domain")))
    with source_check(asset_id, "certificate", LOCATION) as run:
        label = brand_label(domain)
        if label is None:
            return 0
        for host in imitating_hosts((fetch or fetch_certificates)(label), domain, owned):
            run.findings += ingest_text(
                "certificate", "Certificate Transparency", f"https://crt.sh/?q={host}",
                f"A TLS certificate was issued for {host}, which resembles {domain}.", asset_id=asset_id,
                provider_indicator=Entity("lookalike", host), visibility="public")
        return run.findings
