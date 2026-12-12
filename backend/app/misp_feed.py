"""The workspace's own MISP instance as a source: indicators shared there that name the workspace's assets become
findings.

The Owner connects their MISP server (an https address and an API key with read access; the key is stored encrypted
and never returned). Every few hours EXILENS asks it, through MISP's documented REST search
(`POST /attributes/restSearch`), only for attributes whose value contains one of the workspace's verified domains,
newer than the last read. Only indicator types are kept (addresses, host names, URLs, IP addresses); free-text,
attachment and credential-like attributes are ignored, so no secret is copied from MISP. An email address becomes an
ordinary (masked) email finding, so it correlates with the same address found elsewhere; other indicators become
"MISP indicator" findings. The request goes only to the address the Owner entered, pinned to its public IP addresses.
"""
import time
from datetime import datetime, timezone

from sqlalchemy import select

from app.collectors.pinned import destination, request_json
from app.db import get_session
from app.expansion_models import MispFeed
from app.models import Asset
from app.workspaces import member

SOURCE = "misp"
PAGE = 200
FIRST_WINDOW = 30 * 86400            # the first read looks back 30 days
TYPES = {"domain", "hostname", "url", "link", "uri", "email", "email-src", "email-dst", "ip-src", "ip-dst",
         "domain|ip", "hostname|port", "whois-registrant-email", "target-email"}
EMAIL_TYPES = {"email", "email-src", "email-dst", "whois-registrant-email", "target-email"}
KEY_MAX = 200


def _cipher():
    from app import platform_settings as ps
    return ps.cipher()


def _company(db, account_id, owner=False):
    return member(db, account_id, owner=owner).company_id


def status(account_id):
    with get_session() as db:
        feed = db.get(MispFeed, _company(db, account_id))
        if feed is None:
            return {"configured": False}
        return {"configured": True, "url": feed.url, "enabled": feed.enabled, "has_key": bool(feed.credential),
                "last_checked": feed.last_checked.isoformat(timespec="seconds") if feed.last_checked else None,
                "last_status": feed.last_status}


def save(account_id, url, api_key, *, resolve=None):
    url = (url or "").strip().rstrip("/")
    api_key = (api_key or "").strip()
    if len(url) > 300:
        raise ValueError("Use a public HTTPS address on port 443. All destination addresses must be public.")
    (resolve or destination)(url + "/attributes/restSearch")
    if not 20 <= len(api_key) <= KEY_MAX or any(c.isspace() for c in api_key):
        raise ValueError("Paste the MISP API key exactly as MISP shows it (20 to 200 characters).")
    sealed = _cipher().encrypt(api_key.encode()).decode("ascii")
    with get_session() as db, db.begin():
        company = _company(db, account_id, owner=True)
        feed = db.get(MispFeed, company) or MispFeed(company_id=company)
        feed.url, feed.credential, feed.enabled, feed.since = url, sealed, True, 0
        feed.last_status = None
        db.add(feed)


def remove(account_id):
    with get_session() as db, db.begin():
        feed = db.get(MispFeed, _company(db, account_id, owner=True))
        if feed is not None:
            db.delete(feed)


def configured_companies():
    with get_session() as db:
        return list(db.scalars(select(MispFeed.company_id).where(MispFeed.enabled.is_(True))))


def _domains(db, company_id):
    return db.execute(select(Asset.id, Asset.value).where(Asset.company_id == company_id, Asset.kind == "Domain",
                                                          Asset.verified_at.is_not(None)).order_by(Asset.id)).all()


def attributes(payload):
    response = payload.get("response") if isinstance(payload, dict) else None
    items = response.get("Attribute") if isinstance(response, dict) else None
    if not isinstance(items, list):
        raise ValueError("MISP returned an unexpected format.")
    return [a for a in items if isinstance(a, dict)]


def misp_watch(company_id, *, request=request_json, now=None):
    """Read new MISP attributes naming this workspace's verified domains. Returns the number of new findings."""
    from app.collection import source_check
    from app.detector import Entity
    from app.pipeline import ingest_text
    now = int(now or time.time())
    with get_session() as db:
        feed = db.get(MispFeed, company_id)
        if feed is None or not feed.enabled:
            return 0
        url, sealed, since = feed.url, feed.credential, feed.since or (now - FIRST_WINDOW)
        domains = _domains(db, company_id)
    if not domains:
        return 0
    key = _cipher().decrypt(sealed.encode("ascii")).decode()
    total, newest, error, finished = 0, since, None, False
    try:
        for asset_id, domain in domains:
            body = {"returnFormat": "json", "value": f"%{domain}%", "timestamp": since, "limit": PAGE, "page": 1,
                    "includeEventTags": False, "deleted": False}
            items = attributes(request(url + "/attributes/restSearch", method="POST", body=body, provider="MISP",
                                       headers={"Authorization": key}))
            with source_check(asset_id, SOURCE, url.split("//", 1)[-1][:200]) as run:
                for item in items[:PAGE]:
                    kind, value = str(item.get("type", "")), str(item.get("value", ""))[:300]
                    if kind not in TYPES or domain not in value.lower():
                        continue
                    try:
                        newest = max(newest, int(item.get("timestamp") or 0))
                    except ValueError:
                        pass
                    event = item.get("Event") if isinstance(item.get("Event"), dict) else {}
                    info = str(event.get("info", ""))[:160]
                    event_id = str(item.get("event_id", ""))[:20]
                    address = value.split("|")[0]
                    entity = (Entity("email", address.lower()) if kind in EMAIL_TYPES and "@" in address
                              else Entity("misp_indicator", f"{kind}: {value}"[:250]))
                    run.findings += ingest_text(
                        SOURCE, "MISP (your instance)", f"misp://{url.split('//', 1)[-1]}/events/view/{event_id}",
                        f"Your MISP instance shares the {kind} indicator {value} in event {event_id} ({info}).",
                        asset_id=asset_id, visibility="private", provider_indicator=entity)
            total += run.findings
        finished = True
    except ValueError as exc:
        error = str(exc)[:120]
        raise
    finally:
        with get_session() as db, db.begin():
            feed = db.get(MispFeed, company_id)
            if feed is not None:
                feed.last_checked = datetime.now(timezone.utc)
                feed.last_status = "OK" if finished else (error or "Failed")
                if finished:
                    feed.since = newest + 1 if newest > since else since
    return total
