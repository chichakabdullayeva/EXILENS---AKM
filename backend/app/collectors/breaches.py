"""Known-breach lookup for a workspace's registered email addresses (XposedOrNot, free, no key).

Only Email assets on the workspace's own verified domain (or its subdomains) are looked up, so a workspace cannot use
EXILENS to query other people's addresses. One finding is recorded per (address, breach). XposedOrNot allows about
one request per second, so addresses are looked up one at a time with a pause in between.
"""
import json
import re
import time
from urllib.parse import quote

import requests
from sqlalchemy import select

from app.collection import source_check
from app.db import get_session
from app.detector import Entity
from app.models import Asset
from app.pipeline import ingest_text
from app.scope import scan_domain

ENDPOINT = "https://api.xposedornot.com/v1/check-email/"
MAX_EMAILS = 25
PAUSE_SECONDS = 1.2
BREACH_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._()-]{0,79}")


def lookup(email):
    """Breach names for one address ([] when the address is not in any known breach)."""
    with requests.get(ENDPOINT + quote(email, safe="@"), timeout=(5, 20), allow_redirects=False, stream=True,
                      headers={"User-Agent": "EXILENS-breach-check", "Accept": "application/json"}) as reply:
        if reply.status_code == 404:
            return []
        if reply.status_code == 429:
            raise ValueError("Breach lookup rate limit reached. The next check retries later.")
        if reply.status_code != 200:
            raise ValueError(f"Breach lookup returned HTTP {reply.status_code}")
        data = reply.raw.read(200_001, decode_content=True)
    if len(data) > 200_000:
        raise ValueError("Breach lookup response exceeds the size limit.")
    payload = json.loads(data or b"{}")
    breaches = payload.get("breaches") if isinstance(payload, dict) else None
    if not isinstance(breaches, list):
        return []
    # Documented as a nested list ([["Adobe", "LinkedIn"]]); accept a flat list too.
    names = breaches[0] if breaches and isinstance(breaches[0], list) else breaches
    return sorted({n.strip() for n in names if isinstance(n, str) and BREACH_NAME.fullmatch(n.strip())})


def owned_emails(asset_id):
    domain = scan_domain(asset_id)
    with get_session() as db:
        company = db.get(Asset, asset_id).company_id
        emails = db.scalars(select(Asset.value).where(Asset.company_id == company, Asset.kind == "Email")
                            .order_by(Asset.id)).all()
    return [e for e in emails if e.rsplit("@", 1)[-1] == domain or e.rsplit("@", 1)[-1].endswith("." + domain)]


def breach_check(asset_id, *, find=None, pause=PAUSE_SECONDS):
    """Record known breaches for the workspace's addresses on this verified domain; return new findings."""
    with source_check(asset_id, "breach_check", "xposedornot.com") as run:
        for index, email in enumerate(owned_emails(asset_id)[:MAX_EMAILS]):
            if index and pause:
                time.sleep(pause)
            for breach in (find or lookup)(email):
                run.findings += ingest_text(
                    "breach_check", "Known data breach", f"https://xposedornot.com/xposed#{quote(breach)}",
                    f"{email} appears in the {breach} data breach.", asset_id=asset_id,
                    provider_indicator=Entity("email", email), visibility="public")
        return run.findings
