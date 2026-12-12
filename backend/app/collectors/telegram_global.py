"""Global search of public Telegram posts for every verified domain (channels.searchPosts, free daily quota only).

Telegram can search the text of posts in *all* public channels, including channels EXILENS does not follow, so a
leak posted in a channel outside the catalog is still found. Each account gets a small number of free full-text
searches per day; after that Telegram asks for Stars. EXILENS asks first (channels.checkSearchPostsFlood) and never
pays: the request never carries `allow_paid_stars`, and when the free searches are used up the run stops. Domains are
searched least recently searched first, at most once every 20 hours each, so every domain gets its turn.

A post is recorded only when its text names the verified domain, and only against the workspace that owns it; scoring,
masking and alerts are the same as for every other source (`ingest_text`).

Limitation: Telegram indexes an email address as one word, so a post that mentions the domain only inside an address
(user@company.example) may not be returned by this search. Catalog channels are read in full and still catch those.
"""
import asyncio
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from app.collection import source_check
from app.db import get_session
from app.models import Asset, SourceRun
from app.pipeline import ingest_text
from app.signals import mentions_domain

SOURCE = "telegram_global"
PER_DOMAIN = 50
SEARCH_AGAIN_AFTER = timedelta(hours=20)


def _aware(value):
    return value.replace(tzinfo=timezone.utc) if value is not None and value.tzinfo is None else value


def due_domains(now=None):
    """[(asset_id, domain)] of verified domains not searched in the last 20 hours, never-searched first."""
    now = now or datetime.now(timezone.utc)
    with get_session() as db:
        last = {asset_id: _aware(started) for asset_id, started in db.execute(
            select(SourceRun.asset_id, func.max(SourceRun.started))
            .where(SourceRun.source == SOURCE, SourceRun.status == "OK").group_by(SourceRun.asset_id)).all()}
        domains = db.execute(select(Asset.id, Asset.value).where(
            Asset.kind == "Domain", Asset.verified_at.is_not(None)).order_by(Asset.id)).all()
    due = [(asset_id, domain) for asset_id, domain in domains
           if last.get(asset_id) is None or now - last[asset_id] >= SEARCH_AGAIN_AFTER]
    return sorted(due, key=lambda item: (last.get(item[0]) is not None, last.get(item[0]) or now, item[0]))


def has_free_search(flood):
    """True when Telegram says this search costs nothing (free query or a free slot left)."""
    return bool(getattr(flood, "query_is_free", False)) or (getattr(flood, "remains", 0) or 0) > 0


def matching_posts(found, domain):
    """[(url, name, text, published)] for public channel posts in a search result that name the domain."""
    from app.collectors.telegram_discovery import username_of
    chats = {getattr(chat, "id", None): chat for chat in getattr(found, "chats", None) or []}
    items = []
    for message in getattr(found, "messages", None) or []:
        text = getattr(message, "message", None)
        channel = chats.get(getattr(getattr(message, "peer_id", None), "channel_id", None))
        name = username_of(channel) if channel is not None else None
        if not text or not name or not mentions_domain(text, domain):
            continue
        items.append((f"https://t.me/{name}/{message.id}", f"@{name}", text,
                      getattr(message, "edit_date", None) or getattr(message, "date", None)))
    return items


async def search_domains(domains):
    """Search each domain while free searches last; return ({asset_id: posts}, refusal or None).

    Posts found before Telegram refuses a request are kept, so a refusal halfway through never wastes the searches
    already made. A domain verified by two workspaces is searched once.
    """
    from telethon.errors import RPCError
    try:
        from telethon.tl.functions.channels import CheckSearchPostsFloodRequest, SearchPostsRequest
    except ImportError:
        raise ValueError("The installed Telethon is too old for global post search; rebuild the worker image "
                         "(Telethon 1.46 or newer).") from None
    from telethon.tl.types import InputPeerEmpty

    from app.collectors.telegram import telegram_client, telegram_connection
    client, preauthorized = telegram_client()
    results, searched = {}, {}
    async with telegram_connection(client, preauthorized):
        for asset_id, domain in domains:
            if domain not in searched:
                try:
                    if not has_free_search(await client(CheckSearchPostsFloodRequest(query=domain))):
                        break                         # free searches used up: the rest go first next time
                    # Never authorise a Stars payment: no allow_paid_stars on the request.
                    found = await client(SearchPostsRequest(offset_rate=0, offset_peer=InputPeerEmpty(), offset_id=0,
                                                            limit=PER_DOMAIN, query=domain))
                except RPCError as exc:
                    return results, exc
                searched[domain] = matching_posts(found, domain)
            results[asset_id] = searched[domain]
    return results, None


REFUSED_SETTING = "telegram_global_refused"   # epoch seconds of Telegram's last "not allowed for this account"
RECHECK_AFTER = 7 * 86400
REFUSED_NOTE = ("Telegram requires a Premium account for global post search; EXILENS does not pay for it. "
                "Catalog channels are still read every 10 minutes. Checked again weekly.")


def premium_refused(now=None):
    """True while Telegram's last answer (within a week) was that the collection account may not use the search."""
    from app import platform_settings as ps
    value = ps.get(REFUSED_SETTING).strip()
    return value.isdigit() and (now or time.time()) - int(value) < RECHECK_AFTER


def refusal_reason(refusal):
    """A readable reason: the error class and Telegram's code (Telethon names known errors by class)."""
    message = getattr(refusal, "message", None) or ""
    name = type(refusal).__name__
    return message if name == "RPCError" else f"{name} ({message})" if message else name


def telegram_global_search(now=None):
    """Search the due verified domains within Telegram's free daily quota; return the number of new findings.

    When Telegram answers 403 (the account may not use global search, for example PREMIUM_ACCOUNT_REQUIRED), the
    search pauses for a week instead of failing every hour: EXILENS never pays for searches."""
    from telethon.errors import RPCError
    from app import platform_settings as ps
    clock = now.timestamp() if isinstance(now, datetime) else now
    if premium_refused(clock):
        return 0
    domains = due_domains(now)
    if not domains:
        return 0
    try:
        results, refusal = asyncio.run(search_domains(domains))
    except RPCError as exc:                           # refused while connecting
        results, refusal = {}, exc
    total = 0
    for asset_id, _domain in domains:
        if asset_id not in results:
            continue                                  # not searched this time (free searches used up)
        with source_check(asset_id, SOURCE, "telegram") as run:
            for url, name, text, published in results[asset_id]:
                run.findings += ingest_text(SOURCE, name, url, text, asset_id=asset_id, published=published,
                                            visibility="public")
        total += run.findings
    if refusal is not None:
        if getattr(refusal, "code", None) == 403:
            # Not allowed for this account (Premium required): pause and look again in a week, never pay.
            ps.save(REFUSED_SETTING, str(int(clock or time.time())))
            return total
        # Anything else (for example FLOOD): reported as a failed run and retried with back-off, never with payment.
        raise ValueError(f"Telegram refused the global post search: {refusal_reason(refusal)}") from None
    return total
