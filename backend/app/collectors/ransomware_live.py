"""Ransomware.live recent victims (read-only), matched against every verified domain.

Licence: Ransomware.live's terms (https://www.ransomware.live/t&c) forbid using its data in a commercial product without
the owner's prior written approval and require naming "Ransomware.live" with a link. The collector therefore runs only
when DARKWEB_ENABLED is on and a platform administrator has recorded the approval (app.darkweb.ransomware_live_ready),
and every finding names the source.

Fair use: one request to /recentvictims per collection interval (at least 30 minutes; the provider caches for 30
minutes), cached in memory for 30 minutes, never one request per customer ("do not relay your customers' queries").
Bounded retries with exponential back-off on timeouts and 5xx answers; a 429 ends the run (the job backs off).
Nothing is downloaded except the JSON list: no leaked files, screenshots or archives.

A record matches a workspace when its `domain` is the verified domain or one of its subdomains, when the victim name
contains the domain as a whole token, or when the victim name equals the company name or a Brand asset (legal suffixes
ignored, at least 4 letters) — the same rules as RansomLook, so other organisations are never recorded.
"""
import json
import os
import re
import time
from urllib.parse import quote, urlsplit

import requests

from app import darkweb
from app.collection import source_check
from app.collectors.ransomware import matches as title_names_domain, normalize_name, workspace_names
from app.detector import Entity
from app.pipeline import ingest_text

SOURCE = "ransomware_live"
DEFAULT_BASE = "https://api.ransomware.live/v2"
API_HOSTS = {"api.ransomware.live", "api-pro.ransomware.live"}
SITE = "https://www.ransomware.live"
ATTRIBUTION = "Source: Ransomware.live (https://www.ransomware.live)"
CACHE_SECONDS = 1800
MAX_BYTES = 5_000_000
ATTEMPTS = 3
DOMAIN = re.compile(r"^(?=.{4,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
_cache = {}


def base_url():
    base = (os.getenv("RANSOMWARE_LIVE_BASE_URL", "").strip() or DEFAULT_BASE).rstrip("/")
    parts = urlsplit(base)
    if parts.scheme != "https" or parts.hostname not in API_HOSTS or parts.username or parts.port not in (None, 443):
        raise ValueError("RANSOMWARE_LIVE_BASE_URL must be an https:// address on api.ransomware.live or "
                         "api-pro.ransomware.live.")
    return base


def headers():
    from app import platform_settings as ps
    result = {"User-Agent": "EXILENS-darkweb", "Accept": "application/json"}
    key = ps.get("ransomware_live_api_key").strip()
    if key:
        result["X-API-KEY"] = key        # PRO endpoint (optional; the free v2 API needs no key)
    return result


def fetch_json(url, *, get=None, sleep=time.sleep, timeout=None):
    """GET a JSON document with bounded retries; ValueError with a readable reason when it cannot be read."""
    get = get or requests.get
    timeout = timeout or darkweb.request_timeout()
    delay, last = 1, ""
    for attempt in range(ATTEMPTS):
        try:
            with get(url, headers=headers(), timeout=(5, timeout), allow_redirects=False, stream=True) as reply:
                status = reply.status_code
                if status == 429:
                    raise ValueError("Ransomware.live rate limit reached. The next check retries later.")
                if status == 200:
                    data = reply.raw.read(MAX_BYTES + 1, decode_content=True)
                    if len(data) > MAX_BYTES:
                        raise ValueError("Ransomware.live response exceeds the size limit.")
                    try:
                        return json.loads(data or b"null")
                    except (json.JSONDecodeError, UnicodeDecodeError):
                        raise ValueError("Ransomware.live returned a response that is not JSON.") from None
                if status not in (500, 502, 503, 504):
                    raise ValueError(f"Ransomware.live returned HTTP {status}.")
                last = f"HTTP {status}"
        except (requests.Timeout, requests.ConnectionError) as exc:
            last = "timeout" if isinstance(exc, requests.Timeout) else "connection failed"
        if attempt < ATTEMPTS - 1:
            sleep(delay)
            delay *= 2
    raise ValueError(f"Ransomware.live did not answer after {ATTEMPTS} attempts ({last}).")


def normalize_domain(value):
    if not isinstance(value, str):
        return ""
    host = value.strip().casefold()
    host = re.sub(r"^[a-z][a-z0-9+.-]*://", "", host).split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
    host = host.rsplit("@", 1)[-1].split(":", 1)[0].rstrip(".")
    host = host[4:] if host.startswith("www.") else host
    return host if DOMAIN.fullmatch(host) else ""


def _text(record, name, limit):
    value = record.get(name)
    if not isinstance(value, str) or value.strip() in ("", "None"):
        return ""
    return re.sub(r"[\x00-\x1f<>]", " ", value).strip()[:limit]


def parse_victims(payload):
    """Well-formed victim records from /recentvictims (malformed entries are skipped, never guessed)."""
    if isinstance(payload, dict):
        payload = payload.get("victims") or payload.get("data") or []
    if not isinstance(payload, list):
        raise ValueError("Ransomware.live returned an unexpected response.")
    victims = []
    for record in payload:
        if not isinstance(record, dict):
            continue
        victim, group = _text(record, "victim", 200), _text(record, "group", 80)
        if not victim or not group:
            continue
        url = _text(record, "url", 300)
        if not url.startswith(SITE + "/"):
            url = f"{SITE}/group/{quote(group)}#{quote(victim)}"
        claim = urlsplit(_text(record, "claim_url", 300)).hostname or ""
        victims.append({
            "victim": victim, "group": group, "domain": normalize_domain(record.get("domain")),
            "discovered": _text(record, "discovered", 32), "attackdate": _text(record, "attackdate", 32),
            "country": _text(record, "country", 8), "activity": _text(record, "activity", 60),
            "description": _text(record, "description", 400), "url": url,
            "leak_site": claim if darkweb.ONION_HOST.fullmatch(claim) else "",
        })
    return victims


def recent_victims(*, get=None, sleep=time.sleep, now=None):
    """The latest victims (cached for 30 minutes per base URL)."""
    base = base_url()
    now = now or time.time()
    cached = _cache.get(base)
    if cached and now - cached[0] < CACHE_SECONDS:
        return cached[1]
    victims = parse_victims(fetch_json(base + "/recentvictims", get=get, sleep=sleep))
    _cache[base] = (now, victims)
    return victims


def match(record, domain, names):
    """(match kind, confidence) when this record names the workspace, else None."""
    domain = domain.casefold()
    by_domain = bool(record["domain"]) and (record["domain"] == domain or record["domain"].endswith("." + domain))
    by_domain = by_domain or title_names_domain(record["victim"], domain, set())
    by_name = bool(names) and normalize_name(record["victim"]) in names
    if by_domain and by_name:
        return "domain+name", "HIGH"
    if by_domain:
        return "domain", "MEDIUM"
    if by_name:
        return "name", "MEDIUM"
    return None


def collect_asset(asset_id, domain, victims):
    names = workspace_names(asset_id)
    with source_check(asset_id, SOURCE, "ransomware.live") as run:
        for record in victims:
            hit = match(record, domain, names)
            if hit is None:
                continue
            kind, confidence = hit
            discovered = record["discovered"] or record["attackdate"]
            text = (f"{record['victim']} was listed as a victim by the {record['group']} ransomware group"
                    f"{' (discovered ' + discovered + ')' if discovered else ''}. This is the group's claim, not a "
                    f"confirmed breach. {record['description']} {ATTRIBUTION}.")
            run.findings += ingest_text(SOURCE, f"Ransomware.live: {record['group']}", record["url"], text,
                                        asset_id=asset_id, provider_indicator=Entity("ransomware_claim", record["victim"]),
                                        visibility="public")
            darkweb.record_sighting(asset_id=asset_id, source_type=SOURCE, source_name="Ransomware.live",
                                    source_url=record["url"], kind="ransomware_claim", value=record["victim"],
                                    match_kind=kind, confidence=confidence, discovered=discovered,
                                    details={"group": record["group"], "country": record["country"],
                                             "sector": record["activity"], "leak_site": record["leak_site"]})
        return run.findings


def ransomware_live_collect(*, victims=None):
    """One collection run for every verified domain; returns new findings. Off unless approved and enabled."""
    if not darkweb.ransomware_live_ready():
        return 0
    from app.auto_monitoring import verified_domains
    records = recent_victims() if victims is None else victims
    total, errors = 0, []
    for asset_id, domain in verified_domains():
        try:
            total += collect_asset(asset_id, domain, records)
        except Exception as exc:  # noqa: BLE001 - one workspace must not stop the others
            errors.append(f"asset {asset_id}: {type(exc).__name__}")
    if errors:
        raise ValueError("Ransomware.live matching failed for " + ", ".join(errors[:5]))
    return total
