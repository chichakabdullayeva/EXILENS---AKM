"""Automatic monitoring: platform-managed sources matched against every workspace's verified domains.

Customers do not add sources. A platform administrator (EXILENS_PLATFORM_ADMINS) curates a catalog of public
Telegram channels/groups and forum feeds. The worker reads each catalog source once per cycle and matches the
content against all verified domains locally ("fan-out"), so one read serves every workspace and the cost does
not grow with the number of customers. Each verified domain is also watched in Certificate Transparency logs for
look-alike hostnames.

Isolation: a workspace receives only findings whose entities match its own verified domain (entity extraction is
scoped to that domain in `ingest_text`), recorded against its own asset. Catalog locations are shown to
customers only by their label.
"""
import asyncio
import re
import os
import time
from datetime import datetime, timezone

from sqlalchemy import func, select

from app.catalog_models import CatalogSource
from app.collection import source_check
from app.db import get_session
from app.leases import claim, release
from app.models import Asset, MonitorState, SourceRun
from app.pipeline import ingest_text
from app.signals import mentions_domain
from app.source_runner import normalize_location

CATALOG_TYPES = ("telegram", "forum")
# Catalog Telegram channels are read every 10 minutes (the peer is cached, so a read is one or two history requests).
INTERVALS = {"telegram": 600, "forum": 3600, "certificate": 86400, "breach_check": 86400, "github_search": 21600,
             "brave_search": 86400, "telegram_discovery": 86400, "ransomware_watch": 3600,
             "telegram_global": 10800,  # every 3 h; each domain at most once per 20 h, free searches only
             "email_security": 86400, "subdomains": 86400, "typosquat": 86400, "backup": 86400,
             "gist_watch": 600,   # new public GitHub gists, read once for every workspace
             "correlation": 600,  # exposure clusters across sources (app.correlation)
             # Release 1.26 sources
             "cisa_kev": 86400, "phishing_database": 21600, "openphish": 43200, "misp": 21600, "bluesky": 3600,
             "gitlab_snippets": 900, "mastodon": 10800, "matrix": 3600, "common_crawl": 604800, "discord": 900}
GIST_JOB = "auto:gists"
# Streams read once for every workspace: a workspace run is recorded only on a match, so the Sources page shows the
# time of the last read of the stream itself (MonitorState of the job).
STREAM_JOBS = {"gist_watch": GIST_JOB, "bluesky": "auto:bluesky", "gitlab_snippets": "auto:gitlab-snippets",
               "mastodon": "auto:mastodon", "matrix": "auto:matrix", "phishing_database": "auto:phishing-database",
               "openphish": "auto:openphish", "cisa_kev": "auto:cisa-kev"}
# Per-workspace automatic checks shown on the Sources page: SourceRun.source -> provider key in providers().
WORKSPACE_CHECKS = (("github_search", "github_search"), ("telegram_search", "brave_search"),
                    ("paste_search", "brave_search"), ("breach_check", "breach_check"),
                    ("ransomware_watch", "ransomware_watch"), ("telegram_global", "telegram_global"),
                    ("email_security", "attack_surface"), ("subdomains", "attack_surface"),
                    ("typosquat", "attack_surface"), ("ransomware_live", "ransomware_live"),
                    ("onion_page", "onion_sources"), ("gist_watch", "github_search"),
                    ("phishing_database", "phishing_database"), ("openphish", "openphish"),
                    ("cisa_kev", "cisa_kev"), ("common_crawl", "common_crawl"), ("bluesky", "bluesky"),
                    ("gitlab_snippets", "gitlab_snippets"), ("mastodon", "mastodon"), ("matrix", "matrix"),
                    ("misp", "workspace:misp"), ("discord", "workspace:discord"))
ADMINS_ENV = "EXILENS_PLATFORM_ADMINS"
SWITCH_ENV = "EXILENS_AUTO_MONITORING"


def enabled():
    return os.getenv(SWITCH_ENV, "1").strip() != "0"


def platform_admins():
    return {email.strip().casefold() for email in os.getenv(ADMINS_ENV, "").split(",") if email.strip()}


def is_platform_admin(email, account_id=None):
    """EXILENS_PLATFORM_ADMINS (by address, the bootstrap that can never be locked out) or the admin panel list (by
    account, so it survives an email change)."""
    if email and email.casefold() in platform_admins():
        return True
    if account_id is None:
        return False
    from app.models import Account
    from app.platform_models import PlatformAdmin
    with get_session() as db:
        account = db.get(Account, account_id)
        return bool(account and account.role != "Removed" and db.get(PlatformAdmin, account_id))


# Catalog management (platform administrators only; the API layer enforces that).

def catalog():
    with get_session() as db:
        return db.scalars(select(CatalogSource).order_by(CatalogSource.source, CatalogSource.label)).all()


# A pasted list may be numbered or bulleted: "1) …", "2. …", "- …", "• …".
LIST_MARKER = re.compile(r"^\s*(?:\(?\d{1,4}[.)]|[-*•–])\s+")
DISCORD = re.compile(r"^(?:https?://)?(?:www\.)?(?:discord\.gg|discord(?:app)?\.com)/", re.I)
DISCORD_REFUSED = ("Discord servers cannot be monitored: Discord allows reading a server only through a bot that its "
                   "owner invites.")
# Feed addresses of common forum and blog engines (phpBB, XenForo, Discourse, MyBB, vBulletin, WordPress, Blogger).
FEED_HINT = re.compile(r"feed|rss|atom|xml|syndication", re.I)
FEED_REQUIRED = ("Enter the site's RSS or Atom feed address (for example …/feed, …/rss or …/index.rss), "
                 "not its home page.")


def looks_like_feed(url):
    from urllib.parse import urlsplit
    parts = urlsplit(url.strip())
    return bool(FEED_HINT.search(f"{parts.path}?{parts.query}"))


def add_catalog_source(source, location, label):
    if source not in CATALOG_TYPES:
        raise ValueError("Unsupported catalog source.")
    label = " ".join(label.split())
    if not 1 <= len(label) <= 80:
        raise ValueError("Enter a label of up to 80 characters.")
    if DISCORD.match(location.strip()):
        raise ValueError(DISCORD_REFUSED)
    if source == "telegram":
        # @name, t.me/name and https://t.me/name all mean the same public channel; private invite links stay as
        # written so the usual refusal explains them.
        from app.collectors.telegram_discovery import as_username
        location = as_username(location) or location
    if source == "forum" and not looks_like_feed(location):
        raise ValueError(FEED_REQUIRED)
    location = normalize_location(source, location)
    with get_session() as db, db.begin():
        if db.scalar(select(CatalogSource.id).filter_by(source=source, location=location)):
            raise ValueError("This catalog source already exists.")
        entry = CatalogSource(source=source, location=location, label=label, enabled=True)
        db.add(entry)
        db.flush()
        return entry.id


def catalog_entry(db, entry_id):
    entry = db.get(CatalogSource, entry_id)
    if entry is None:
        raise ValueError("This catalog source is unavailable.")
    return entry


def set_catalog_enabled(entry_id, value):
    with get_session() as db, db.begin():
        catalog_entry(db, entry_id).enabled = value


def delete_catalog_source(entry_id):
    with get_session() as db, db.begin():
        db.delete(catalog_entry(db, entry_id))


def suggestions():
    from app.platform_models import CatalogSuggestion
    with get_session() as db:
        return db.scalars(select(CatalogSuggestion).order_by((CatalogSuggestion.status == "Pending").desc(),
                                                             CatalogSuggestion.id.desc()).limit(200)).all()


def decide_suggestion(suggestion_id, accept):
    """Accept a discovered channel into the catalog, or dismiss it so discovery does not suggest it again."""
    from app.platform_models import CatalogSuggestion
    with get_session() as db, db.begin():
        suggestion = db.get(CatalogSuggestion, suggestion_id)
        if suggestion is None or suggestion.status != "Pending":
            raise ValueError("This suggestion is unavailable.")
        if accept and not db.scalar(select(CatalogSource.id).filter_by(source="telegram", location=suggestion.location)):
            db.add(CatalogSource(source="telegram", location=suggestion.location, enabled=True,
                                 label=" ".join(suggestion.title.split())[:80] or suggestion.location))
        suggestion.status = "Added" if accept else "Dismissed"


# Collection.

def verified_domains():
    with get_session() as db:
        return db.execute(select(Asset.id, Asset.value).where(Asset.kind == "Domain", Asset.verified_at.is_not(None))
                          .order_by(Asset.id)).all()


def fan_out(source, location, items):
    """Match fetched items [(url, name, text, published)] against every verified domain; return new findings.

    A check is recorded in a workspace's history only when the source mentioned its domain, so workspaces do
    not see one empty run per catalog source per cycle.
    """
    total, errors = 0, []
    for asset_id, domain in verified_domains():
        matched = [item for item in items if mentions_domain(item[2], domain)]
        if not matched:
            continue
        try:
            with source_check(asset_id, source, location) as run:
                for url, name, text, published in matched:
                    run.findings += ingest_text(source, name, url, text, asset_id=asset_id, published=published,
                                                visibility="public")
            total += run.findings
        except Exception as exc:  # one workspace's failure must not hide the others' findings
            errors.append(type(exc).__name__)
    if errors:
        raise RuntimeError("Automatic matching failed for some workspaces: " + ", ".join(sorted(set(errors))))
    return total


def telegram_items(entry):
    from app.collectors.telegram import read_channel
    peer = (entry.peer_id, entry.peer_hash) if entry.peer_id and entry.peer_hash else None
    messages, peer = asyncio.run(read_channel(entry.location, cursor=entry.cursor, peer=peer))
    try:
        from app.collectors.telegram_snowball import snowball
        snowball(messages, entry.location)
    except Exception:  # noqa: BLE001 - growing the catalog must never fail the read itself
        pass
    items = [(f"https://t.me/{entry.location}/{m.id}", f"@{entry.location}", m.message, m.edit_date or m.date)
             for m in messages if getattr(m, "message", None)]
    cursor = max([entry.cursor or 0, *(m.id for m in messages)]) or None
    return items, {"cursor": cursor, "peer_id": peer[0] if peer else None, "peer_hash": peer[1] if peer else None}


def forum_items(entry):
    from urllib.parse import urlsplit

    from app.collectors.feeds import forum_entries
    name = urlsplit(entry.location).hostname[:128]
    return [(link, name, body, None) for link, body in forum_entries(entry.location)], {}


def scan_catalog_source(entry_id):
    """Read one catalog source once, match it for every workspace and record the outcome on the entry."""
    with get_session() as db:
        entry = catalog_entry(db, entry_id)
        db.expunge(entry)
    status, error, count, updates = "OK", None, 0, {}
    try:
        items, updates = (telegram_items if entry.source == "telegram" else forum_items)(entry)
        count = fan_out(entry.source, entry.location, items)
    except Exception as exc:
        status, error = "Failed", (str(exc) if isinstance(exc, ValueError) else type(exc).__name__)[:120]
        if entry.source == "telegram":
            updates = {"peer_id": None, "peer_hash": None}  # resolve the username again next time
        raise
    finally:
        with get_session() as db, db.begin():
            stored = db.get(CatalogSource, entry_id)
            if stored is not None:
                for field, value in updates.items():
                    setattr(stored, field, value)
                stored.last_checked = datetime.now(timezone.utc)
                stored.last_status, stored.last_error, stored.last_findings = status, error, count
    return count


def providers():
    """Which search providers are usable right now (no secrets are returned)."""
    from app import darkweb, platform_settings as ps
    from app.collectors import common_crawl, phishing, social
    return {
        "github_search": bool(ps.get("github_token")),
        "brave_search": bool(ps.get("brave_api_key")) and ps.flag("brave_storage_rights"),
        "breach_check": True,
        "ransomware_watch": True,       # RansomLook: free, no key
        # Free daily searches of the collection account; off while Telegram requires Premium for it.
        "telegram_global": telegram_ready() and not telegram_global_refused(),
        "attack_surface": True,         # public DNS and Certificate Transparency: free, no key
        "telegram_discovery": telegram_ready() and bool(ps.keywords()),
        # Dark web (app.darkweb): off unless DARKWEB_ENABLED; Ransomware.live also needs the recorded written
        # approval, reviewed onion pages need DARKWEB_TOR_ENABLED and a non-empty allowlist.
        "ransomware_live": darkweb.ransomware_live_ready(),
        "onion_sources": darkweb.onion_ready(),
        # Release 1.26: public feeds on by default; OpenPhish only with recorded written consent; social sources
        # only with the operator's credential (app.collectors.social.ready).
        "phishing_database": True,
        "openphish": phishing.ready("openphish"),
        "cisa_kev": True,               # matched against the software inventory the Owner enters
        "common_crawl": common_crawl.ready(),
        "bluesky": social.ready("bluesky"),
        "gitlab_snippets": social.ready("gitlab_snippets"),
        "mastodon": social.ready("mastodon"),
        "matrix": social.ready("matrix"),
    }


def telegram_global_refused():
    from app.collectors.telegram_global import premium_refused
    return premium_refused()


def telegram_ready():
    from app.config import get_settings
    settings = get_settings()
    return bool(settings.telegram_api_id and settings.telegram_api_hash and settings.telegram_session_string)


def automatic_jobs():
    """(lease key, interval, label, callable) for every automatic check that should run."""
    from app import platform_settings as ps
    from app.collectors.breaches import breach_check
    from app.collectors.certificates import certificate_watch
    from app.collectors.ransomware import ransomware_watch
    from app.collectors.email_security import email_security_check
    from app.collectors.subdomains import subdomain_inventory
    from app.collectors.telegram_global import telegram_global_search
    from app.collectors.typosquat import lookalike_scan
    from app.collectors.discovery import AUTOMATIC_SEARCHES, search_public_index
    from app.collectors.github_search import github_code_search
    from app.collectors.gists import gist_watch
    from app.collectors.telegram_discovery import discover_channels
    with get_session() as db:
        entries = db.execute(select(CatalogSource.id, CatalogSource.source)
                             .where(CatalogSource.enabled.is_(True)).order_by(CatalogSource.id)).all()
    available = providers()
    jobs = []
    from app.backup import offsite_backup, s3_settings
    if s3_settings() is not None:
        jobs.append(("auto:backup", INTERVALS["backup"], "off-site backup", offsite_backup))
    if available["telegram_discovery"]:
        jobs.append(("auto:telegram-discovery", INTERVALS["telegram_discovery"], "telegram discovery", discover_channels))
    if telegram_ready():   # scheduled even while paused: the job itself re-checks Telegram's answer weekly
        jobs.append(("auto:telegram-global", INTERVALS["telegram_global"], "telegram global search", telegram_global_search))
    from app import darkweb
    if available["ransomware_live"]:
        from app.collectors.ransomware_live import ransomware_live_collect
        jobs.append(("auto:ransomware-live", darkweb.interval_seconds(), "ransomware.live victims",
                     ransomware_live_collect))
    if available["onion_sources"]:
        from app.collectors.onion import onion_collect
        jobs.append(("auto:onion-pages", darkweb.interval_seconds(), "reviewed onion pages", onion_collect))
    from app.correlation import correlate_all
    jobs.append(("auto:correlation", INTERVALS["correlation"], "exposure correlation", correlate_all))
    if available["github_search"]:
        jobs.append((GIST_JOB, INTERVALS["gist_watch"], "public github gists",
                     lambda: gist_watch(ps.get("github_token"))))
    jobs += release_126_jobs(available)
    jobs += [(f"auto:catalog:{entry_id}", INTERVALS[source], f"catalog {source} #{entry_id}",
              lambda entry_id=entry_id: scan_catalog_source(entry_id)) for entry_id, source in entries]
    for asset_id, _ in verified_domains():
        jobs.append((f"auto:certificate:{asset_id}", INTERVALS["certificate"], f"certificate asset {asset_id}",
                     lambda asset_id=asset_id: certificate_watch(asset_id)))
        jobs.append((f"auto:breach:{asset_id}", INTERVALS["breach_check"], f"breach check asset {asset_id}",
                     lambda asset_id=asset_id: breach_check(asset_id)))
        jobs.append((f"auto:ransomware:{asset_id}", INTERVALS["ransomware_watch"], f"ransomware leak sites asset {asset_id}",
                     lambda asset_id=asset_id: ransomware_watch(asset_id)))
        jobs.append((f"auto:email-security:{asset_id}", INTERVALS["email_security"], f"email security asset {asset_id}",
                     lambda asset_id=asset_id: email_security_check(asset_id)))
        jobs.append((f"auto:subdomains:{asset_id}", INTERVALS["subdomains"], f"subdomain inventory asset {asset_id}",
                     lambda asset_id=asset_id: subdomain_inventory(asset_id)))
        jobs.append((f"auto:typosquat:{asset_id}", INTERVALS["typosquat"], f"look-alike domains asset {asset_id}",
                     lambda asset_id=asset_id: lookalike_scan(asset_id)))
        if available["common_crawl"]:
            from app.collectors.common_crawl import crawl_check
            jobs.append((f"auto:common-crawl:{asset_id}", INTERVALS["common_crawl"], f"common crawl index asset {asset_id}",
                         lambda asset_id=asset_id: crawl_check(asset_id)))
        if available["github_search"]:
            jobs.append((f"auto:github:{asset_id}", INTERVALS["github_search"], f"github search asset {asset_id}",
                         lambda asset_id=asset_id: github_code_search(asset_id, ps.get("github_token"))))
        if available["brave_search"]:
            for source, host in AUTOMATIC_SEARCHES:
                jobs.append((f"auto:brave:{asset_id}:{host}", INTERVALS["brave_search"], f"{source} {host} asset {asset_id}",
                             lambda asset_id=asset_id, source=source, host=host: search_public_index(asset_id, source, host)))
    return jobs


def release_126_jobs(available):
    """Global feeds and streams (one read for everyone) and the workspace-owned MISP and Discord connectors."""
    from app import discord_connector, misp_feed
    from app.collectors import kev, phishing, social
    from app.expansion_models import SoftwareItem
    jobs = []
    for feed in ("phishing_database", "openphish"):
        if available[feed]:
            jobs.append((STREAM_JOBS[feed], INTERVALS[feed], f"{feed.replace('_', ' ')} feed",
                         lambda feed=feed: phishing.phishing_watch(feed)))
    with get_session() as db:
        has_inventory = db.scalar(select(SoftwareItem.id).limit(1)) is not None
    if has_inventory:
        jobs.append((STREAM_JOBS["cisa_kev"], INTERVALS["cisa_kev"], "cisa kev catalog", kev.kev_watch))
    watchers = {"bluesky": social.bluesky_watch, "gitlab_snippets": social.gitlab_watch,
                "mastodon": social.mastodon_watch, "matrix": social.matrix_watch}
    for source, watch in watchers.items():
        if available[source]:
            jobs.append((STREAM_JOBS[source], INTERVALS[source], source.replace("_", " "), watch))
    for company_id in misp_feed.configured_companies():
        jobs.append((f"auto:misp:{company_id}", INTERVALS["misp"], f"misp workspace {company_id}",
                     lambda company_id=company_id: misp_feed.misp_watch(company_id)))
    for company_id in discord_connector.configured_companies():
        jobs.append((f"auto:discord:{company_id}", INTERVALS["discord"], f"discord workspace {company_id}",
                     lambda company_id=company_id: discord_connector.discord_watch(company_id)))
    return jobs


def failure_reason(exc):
    """A printable reason for a failed job. EXILENS's own messages (ValueError, RuntimeError) and import problems are
    shown in full; any other exception only by its type, so a URL or token in a library message is never logged."""
    if isinstance(exc, (ValueError, RuntimeError, ImportError)):
        return f"{type(exc).__name__}: {exc}"[:200]
    return type(exc).__name__


def record_job_error(key, reason):
    """Remember why a job failed (None clears it after a success); shown in operations alerts and the admin console."""
    from app.feature_models import JobError
    with get_session() as db, db.begin():
        row = db.get(JobError, key)
        if reason is None:
            if row is not None:
                db.delete(row)
        else:
            db.merge(JobError(key=key, error=reason, failed_at=datetime.now(timezone.utc)))


def run_automatic(now=None):
    """Run every due automatic job once under a worker lease; return printable result rows."""
    if not enabled():
        return []
    clock = time.time if now is None else lambda: now
    results = []
    for key, interval, label, job in automatic_jobs():
        lease = claim(key, interval, int(clock()))
        if lease is None:
            continue
        reason = None
        started = time.monotonic()
        try:
            results.append((label, "OK", job()))
            success = True
        except Exception as exc:
            reason = failure_reason(exc)
            results.append((label, "Failed", reason))
            success = False
        release(key, lease, success, int(clock()))
        from app.source_health import record
        record(key, success, (time.monotonic() - started) * 1000, reason, at=int(clock()))
        try:
            record_job_error(key, reason)
        except Exception:  # noqa: BLE001 - bookkeeping must never stop the other jobs
            pass
    return results


# What a workspace sees.

def coverage(company_id):
    with get_session() as db:
        entries = db.scalars(select(CatalogSource).where(CatalogSource.enabled.is_(True))
                             .order_by(CatalogSource.source, CatalogSource.label)).all()
        verified = db.scalar(select(func.count()).select_from(Asset).where(
            Asset.company_id == company_id, Asset.kind == "Domain", Asset.verified_at.is_not(None))) or 0
        def latest(source):
            return db.scalars(select(SourceRun).join(Asset, Asset.id == SourceRun.asset_id).where(
                Asset.company_id == company_id, SourceRun.source == source)
                .order_by(SourceRun.id.desc()).limit(1)).first()
        certificate = latest("certificate")
        available = providers()
        checks = []
        from app.collectors.telegram_global import REFUSED_NOTE
        refused = telegram_ready() and telegram_global_refused()
        streams = {source: db.get(MonitorState, key) for source, key in STREAM_JOBS.items()}
        from app.expansion_models import DiscordConnector, MispFeed
        own = {"workspace:misp": db.get(MispFeed, company_id) is not None,
               "workspace:discord": db.get(DiscordConnector, company_id) is not None}
        for source, provider in WORKSPACE_CHECKS:
            run = latest(source)
            last_checked, status, findings = ((run.finished or run.started), run.status, run.findings) if run else                 (None, None, None)
            stream = streams.get(source)
            if stream is not None and stream.last_run:
                # A stream is read once for everyone and a workspace run is recorded only on a match, so a
                # workspace with nothing found still sees when the stream was last read.
                read_at = datetime.fromtimestamp(stream.last_run, timezone.utc)
                if last_checked is None or read_at > last_checked.replace(tzinfo=last_checked.tzinfo or timezone.utc):
                    last_checked, status, findings = read_at, "OK", findings or 0
            configured = own[provider] if provider in own else available[provider]
            checks.append({"source": source, "configured": configured,
                           "last_checked": last_checked, "status": status, "findings": findings,
                           "note": REFUSED_NOTE if source == "telegram_global" and refused else None})
    return {
        "checks": checks,
        "enabled": enabled(),
        "verified_domains": verified,
        "sources": [{"source": e.source, "label": e.label, "last_checked": e.last_checked,
                     "status": e.last_status} for e in entries],
        "certificate": {"last_checked": certificate.finished or certificate.started, "status": certificate.status,
                        "findings": certificate.findings} if certificate else None,
    }


def active_for(company_id):
    """True when automatic monitoring covers this workspace (enabled, catalog present, domain verified)."""
    data = coverage(company_id)
    return data["enabled"] and data["verified_domains"] > 0


BULK_LIMIT = 200


def bulk_add_catalog(text):
    """Add many catalog sources from text: one per line, `source[, label]` (also `|` or a tab before the label).

    A Telegram channel/group is written as @name, t.me/name or name; an https:// address is an RSS/Atom feed of a
    forum. Returns one result per line: added, exists or invalid (with the reason). Nothing is fetched here: each
    source is read by the worker on its next cycle.
    """
    from urllib.parse import urlsplit
    results = []
    lines = [LIST_MARKER.sub("", line).strip() for line in (text or "").splitlines()]
    lines = [line for line in lines if line and not line.startswith("#")]
    if len(lines) > BULK_LIMIT:
        raise ValueError("Add at most 200 sources at a time.")
    for line in lines:
        location, label = line, ""
        for separator in ("\t", "|", ","):
            if separator in line:
                location, _, label = line.partition(separator)
                break
        location, label = location.strip(), label.strip()
        is_feed = location.lower().startswith(("http://", "https://")) and not re.match(
            r"^https?://(?:www\.)?(?:t|telegram)\.me/", location, re.I)
        source = "forum" if is_feed else "telegram"
        if not label:
            label = (urlsplit(location).hostname or location) if is_feed else location.split("/")[-1].lstrip("@")
        try:
            add_catalog_source(source, location, label[:80])
            results.append({"line": line, "source": source, "status": "added", "message": None})
        except ValueError as exc:
            message = str(exc)
            status = "exists" if message == "This catalog source already exists." else "invalid"
            results.append({"line": line, "source": source, "status": status, "message": message})
    return results
