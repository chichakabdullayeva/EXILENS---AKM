"""Dark-web intelligence: configuration, the reviewed onion allowlist, sightings and the workspace overview.

Three sources feed the existing pipeline (`app.pipeline.ingest_text`), so findings, risk scores, deduplication,
alerts, cases and reviews work exactly as for every other source:

- RansomLook (`ransomware_watch`, CC BY 4.0) — on by default, unchanged.
- Ransomware.live (`ransomware_live`) — its terms forbid use in a commercial product without the owner's written
  approval, so the collector runs only when DARKWEB_ENABLED is on AND a platform administrator has recorded that
  approval in the admin console.
- Reviewed onion pages (`onion_page`) — read through Tor (SOCKS5, remote DNS) only when DARKWEB_ENABLED and
  DARKWEB_TOR_ENABLED are on, and only the exact pages an administrator put on the allowlist. Links are never followed.

A sighting records how an organisation was matched and with what confidence (LOW/MEDIUM/HIGH), separately from the
risk score, plus first/last seen. New dark-web findings stay unverified until an analyst reviews them.
"""
import hashlib
import json
import os
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from sqlalchemy import func, select

from app.db import get_session

SOURCES = ("ransomware_watch", "ransomware_live", "onion_page", "darkweb_feed")
SOURCE_LABELS = {"ransomware_watch": "RansomLook", "ransomware_live": "Ransomware.live",
                 "onion_page": "Reviewed onion page", "darkweb_feed": "Dark web intelligence feed"}
CONFIDENCE = ("LOW", "MEDIUM", "HIGH")
CORROBORATION_DAYS = 30
NEW_DAYS = 7
MAX_ALLOWLIST = 50
ONION_HOST = re.compile(r"^[a-z2-7]{56}\.onion$")   # v3 onion services only (v2 addresses no longer work)


def _flag(name, default):
    value = os.getenv(name, "").strip().casefold()
    return default if not value else value in ("1", "true", "yes", "on")


def _int(name, default, low, high):
    try:
        return max(low, min(high, int(os.getenv(name, "").strip() or default)))
    except ValueError:
        return default


def enabled():
    """Master switch for the new dark-web collectors (RansomLook is not affected)."""
    return _flag("DARKWEB_ENABLED", False)


def feed_enabled():
    return enabled() and _flag("DARKWEB_FEED_ENABLED", True)


def tor_enabled():
    return enabled() and _flag("DARKWEB_TOR_ENABLED", False)


def interval_seconds():
    # Ransomware.live caches for 30 minutes; polling faster brings nothing new and breaks its fair-use rules.
    return 60 * _int("DARKWEB_COLLECTION_INTERVAL_MINUTES", 60, 30, 1440)


def request_timeout():
    return _int("DARKWEB_REQUEST_TIMEOUT", 20, 5, 60)


def max_response_bytes():
    return _int("DARKWEB_MAX_RESPONSE_BYTES", 1_048_576, 65_536, 1_048_576)


def socks_proxy():
    host = os.getenv("TOR_SOCKS_HOST", "").strip() or "127.0.0.1"
    port = _int("TOR_SOCKS_PORT", 9050, 1, 65535)
    if not re.fullmatch(r"[A-Za-z0-9.-]{1,253}", host):
        raise ValueError("TOR_SOCKS_HOST is not a valid host name.")
    return host, port


def ransomware_live_approved():
    from app import platform_settings as ps
    return ps.flag("ransomware_live_approved")


def ransomware_live_ready():
    return feed_enabled() and ransomware_live_approved()


# -- onion allowlist -------------------------------------------------------------------------------------------------

def onion_url(value):
    """The normalized onion page URL, or ValueError saying why it is not accepted."""
    url = value.strip()
    if len(url) > 300:
        raise ValueError("Address is too long.")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise ValueError("Not a valid address.") from None
    if parts.scheme not in ("http", "https"):
        raise ValueError("Use an http:// or https:// onion address.")
    if parts.username or parts.password or "@" in parts.netloc:
        raise ValueError("Addresses with a user name or password are not allowed.")
    host = (parts.hostname or "").casefold()
    if not ONION_HOST.fullmatch(host):
        raise ValueError("Only v3 .onion addresses (56 characters) can be added.")
    if port not in (None, 80, 443):
        raise ValueError("Only the standard web ports (80 and 443) are allowed.")
    if parts.fragment:
        raise ValueError("Remove the # part of the address.")
    path = parts.path or "/"
    return f"{parts.scheme}://{host}{'' if port is None else ':' + str(port)}{path}" + (
        f"?{parts.query}" if parts.query else "")


def parse_allowlist(text):
    """(accepted URLs, [(line, reason)]) for the allowlist text (one URL per line; # starts a comment)."""
    accepted, rejected = [], []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            url = onion_url(line)
        except ValueError as exc:
            rejected.append((line[:120], str(exc)))
            continue
        if url not in accepted:
            accepted.append(url)
    if len(accepted) > MAX_ALLOWLIST:
        rejected += [(url, f"At most {MAX_ALLOWLIST} pages.") for url in accepted[MAX_ALLOWLIST:]]
        accepted = accepted[:MAX_ALLOWLIST]
    return accepted, rejected


def allowlist_text(text):
    """The allowlist as stored: `#` comment lines kept (who reviewed a page and when), addresses normalized,
    blank lines and repeated addresses dropped. Call it only for text without rejected lines."""
    lines, seen = [], set()
    for line in (text or "").splitlines():
        line = "".join(ch for ch in line.strip() if ch.isprintable())
        if not line:
            continue
        if line.startswith("#"):
            lines.append(line[:200])
            continue
        url = onion_url(line)
        if url not in seen:
            seen.add(url)
            lines.append(url)
    return "\n".join(lines)


def allowlist():
    from app import platform_settings as ps
    return parse_allowlist(ps.get("darkweb_onion_allowlist"))[0]


def onion_ready():
    return tor_enabled() and bool(allowlist())


# -- sightings and confidence ---------------------------------------------------------------------------------------

def sighting_key(source_type, source_url, asset_id, match_kind, matched):
    raw = f"{source_type}|{source_url}|{asset_id}|{match_kind}|{matched.casefold().strip()}"
    return hashlib.sha256(raw.encode()).hexdigest()


def clean_details(details):
    """Sanitized metadata: short plain strings only, no markup."""
    out = {}
    for key, value in (details or {}).items():
        if isinstance(value, (str, int, float)) and str(value).strip() and str(value) != "None":
            out[str(key)[:32]] = re.sub(r"[<>\x00-\x1f]", " ", str(value)).strip()[:200]
    return out


def record_sighting(*, asset_id, source_type, source_name, source_url, kind, value, match_kind, confidence,
                    discovered="", details=None, now=None):
    """Insert or refresh the sighting for an observation that ingest_text has just recorded; return its confidence."""
    from app.darkweb_models import DarkwebSighting
    from app.models import Finding
    from app.pipeline import finding_fingerprint
    now = now or datetime.now(timezone.utc)
    key = sighting_key(source_type, source_url, asset_id, match_kind, value)
    with get_session() as db, db.begin():
        finding_id = db.scalar(select(Finding.id).where(Finding.fingerprint == finding_fingerprint(
            asset_id, source_type, source_url, kind, value)))
        row = db.get(DarkwebSighting, key)
        if row is None:
            db.add(DarkwebSighting(fingerprint=key, finding_id=finding_id, asset_id=asset_id, source_type=source_type,
                                   source_name=source_name[:128], source_url=source_url[:1024], matched=value[:254],
                                   match_kind=match_kind, confidence=confidence, discovered=str(discovered or "")[:32],
                                   details=json.dumps(clean_details(details)), first_seen=now, last_seen=now))
            return confidence
        row.last_seen = now
        row.finding_id = row.finding_id or finding_id
        if CONFIDENCE.index(confidence) > CONFIDENCE.index(row.confidence):
            row.confidence = confidence
        return row.confidence


def raised(confidence):
    return CONFIDENCE[min(len(CONFIDENCE) - 1, CONFIDENCE.index(confidence) + 1)]


def _aware(value):
    return value if value is None or value.tzinfo else value.replace(tzinfo=timezone.utc)


def overview(company_id, now=None):
    """Dark-web findings of one workspace with confidence, verification state and collection status."""
    from app.context import decision
    from app.darkweb_models import DarkwebSighting
    from app.models import Asset, Finding, FindingAsset, SourceRun
    now = now or datetime.now(timezone.utc)
    with get_session() as db:
        rows = db.execute(select(Finding, Asset).join(FindingAsset, FindingAsset.finding_id == Finding.id)
                          .join(Asset, Asset.id == FindingAsset.asset_id)
                          .where(Asset.company_id == company_id, Finding.source_type.in_(SOURCES))
                          .order_by(Finding.id.desc()).limit(500)).all()
        ids = [finding.id for finding, _ in rows]
        sightings = {}
        if ids:
            for row in db.scalars(select(DarkwebSighting).where(DarkwebSighting.finding_id.in_(ids))
                                  .order_by(DarkwebSighting.last_seen)):
                sightings[row.finding_id] = row
        by_asset = {}
        for finding, asset in rows:
            by_asset.setdefault(asset.id, []).append((finding.source_type, _aware(finding.created_at)))
        items = []
        for finding, asset in rows:
            sighting = sightings.get(finding.id)
            created = _aware(finding.created_at)
            confidence = sighting.confidence if sighting else ("LOW" if finding.entity_type == "darkweb_mention"
                                                               else "MEDIUM")
            others = {source for source, seen in by_asset[asset.id] if source != finding.source_type
                      and abs((seen - created).days) <= CORROBORATION_DAYS}
            if others:
                confidence = raised(confidence)
            state = decision(db, finding, asset)["Exposure"]
            details = json.loads(sighting.details) if sighting and sighting.details else {}
            items.append({
                "id": finding.id, "source_type": finding.source_type,
                "source_label": SOURCE_LABELS.get(finding.source_type, finding.source_type),
                "source_name": finding.source_name, "source_url": finding.source_url,
                "organization": asset.value, "matched": sighting.matched if sighting else finding.entity_masked,
                "match_kind": sighting.match_kind if sighting else "name",
                "entity_type": finding.entity_type, "risk_score": finding.risk_score, "risk_level": finding.risk_level,
                "confidence": confidence, "corroborated_by": sorted(SOURCE_LABELS.get(s, s) for s in others),
                "verification": state, "discovered": (sighting.discovered if sighting else "") or None,
                "first_seen": (_aware(sighting.first_seen) if sighting else created).isoformat(timespec="seconds"),
                "last_seen": (_aware(sighting.last_seen) if sighting else created).isoformat(timespec="seconds"),
                "created_at": created.isoformat(timespec="seconds"),
                "group": details.get("group"), "country": details.get("country"),
            })
        last = db.execute(select(SourceRun.source, func.max(SourceRun.finished)).join(Asset, Asset.id == SourceRun.asset_id)
                          .where(Asset.company_id == company_id, SourceRun.source.in_(SOURCES),
                                 SourceRun.status == "OK").group_by(SourceRun.source)).all()
    last_success = {source: _aware(finished).isoformat(timespec="seconds") for source, finished in last if finished}
    distribution = {}
    for item in items:
        distribution[item["source_type"]] = distribution.get(item["source_type"], 0) + 1
    recent = now - timedelta(days=NEW_DAYS)
    return {
        "summary": {
            "total": len(items),
            "new": sum(1 for item in items if datetime.fromisoformat(item["created_at"]) >= recent
                       and item["verification"] != "False positive"),
            "ransomware_claims": sum(1 for item in items if item["entity_type"] == "ransomware_claim"),
            "onion_sources": len(allowlist()) if tor_enabled() else 0,
            "high_risk": sum(1 for item in items if item["risk_level"] == "HIGH"),
            "last_success": max(last_success.values(), default=None),
        },
        "distribution": [{"source_type": source, "label": SOURCE_LABELS.get(source, source), "count": count}
                         for source, count in sorted(distribution.items(), key=lambda pair: -pair[1])],
        "collectors": [
            {"source_type": "ransomware_watch", "label": SOURCE_LABELS["ransomware_watch"], "enabled": True,
             "last_success": last_success.get("ransomware_watch")},
            {"source_type": "ransomware_live", "label": SOURCE_LABELS["ransomware_live"],
             "enabled": ransomware_live_ready(), "last_success": last_success.get("ransomware_live")},
            {"source_type": "onion_page", "label": SOURCE_LABELS["onion_page"], "enabled": onion_ready(),
             "last_success": last_success.get("onion_page")},
        ],
        "items": items,
    }
