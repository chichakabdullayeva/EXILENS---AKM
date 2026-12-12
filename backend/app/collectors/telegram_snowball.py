"""Grow the Telegram catalog from the channels it already reads ("snowball" discovery).

Leak channels forward each other's posts and advertise each other with t.me links. Every catalog read already
returns those messages, so the channels they point to are recorded as catalog suggestions at no extra Telegram cost:

* A channel a post was **forwarded from** is known to be public (Telegram sent its entity with the message). With
  auto-add switched on it joins the catalog directly, at most DAILY_AUTO_ADDS a day so one busy channel cannot flood
  the worker.
* A channel only **linked** (t.me/name) is not resolved here (resolving usernames is strictly rate limited, and a
  link may point to a bot or a person), so it always waits for an administrator's one-click decision.

Nothing is fetched from the referenced channels here; an added channel is read by the worker on its next cycle.
"""
import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from app.collectors.telegram_discovery import USERNAME, record_suggestions, username_of
from app.db import get_session
from app.platform_models import CatalogSuggestion

PER_READ = 20                 # references kept from one channel read
DAILY_AUTO_ADDS = 20          # forwarded channels added to the catalog per 24 hours
FORWARDED, LINKED = "forwarded in @", "linked in @"
LINK = re.compile(r"(?<![A-Za-z0-9.-])(?:https?://)?(?:www\.)?(?:t|telegram)\.me/(?:s/)?([A-Za-z][A-Za-z0-9_]{4,31})(?![A-Za-z0-9_])",
                  re.I)
# t.me paths that are not channel usernames.
RESERVED = {"joinchat", "addstickers", "addemoji", "addlist", "addtheme", "share", "proxy", "socks", "login",
            "setlanguage", "boost", "contact", "giftcode", "invoice", "iv", "confirmphone", "premium"}


def _public_username(chat):
    username = username_of(chat) if chat is not None else None
    public = getattr(chat, "broadcast", False) or getattr(chat, "megagroup", False)
    return username if public and isinstance(username, str) and USERNAME.fullmatch(username) else None


def _links(message):
    texts = [getattr(message, "message", None) or ""]
    # Hidden links (text with a URL behind it) carry the address in the message entities.
    texts += [e.url for e in getattr(message, "entities", None) or [] if isinstance(getattr(e, "url", None), str)]
    for text in texts:
        for name in LINK.findall(text):
            yield name


def references(messages, source):
    """([forwarded], [linked]) suggestion rows (location, title, members, keyword) found in one channel's messages."""
    source = source.lower()
    forwarded, linked, seen = {}, {}, {source}
    for message in messages:
        chat = getattr(getattr(message, "forward", None), "chat", None)
        name = _public_username(chat)
        if name and name.lower() not in seen:
            seen.add(name.lower())
            title = str(getattr(chat, "title", "") or name)[:120]
            forwarded[name.lower()] = (name.lower(), title, getattr(chat, "participants_count", None),
                                       (FORWARDED + source)[:60])
        for name in _links(message):
            key = name.lower()
            # Bot usernames always end in "bot"; they are never channels.
            if key in seen or key in RESERVED or key.endswith("bot"):
                continue
            seen.add(key)
            linked[key] = (key, name, None, (LINKED + source)[:60])
    rows = list(forwarded.values())[:PER_READ]
    return rows, list(linked.values())[:max(0, PER_READ - len(rows))]


def added_today():
    since = datetime.now(timezone.utc) - timedelta(days=1)
    with get_session() as db:
        return db.scalar(select(func.count()).select_from(CatalogSuggestion).where(
            CatalogSuggestion.keyword.like(FORWARDED + "%"), CatalogSuggestion.status == "Added",
            CatalogSuggestion.found_at >= since)) or 0


def snowball(messages, source):
    """Record the channels one catalog read pointed to; return {"new": n, "added": n}."""
    from app import platform_settings
    forwarded, linked = references(messages, source)
    if not (forwarded or linked):
        return {"new": 0, "added": 0}
    budget = max(0, DAILY_AUTO_ADDS - added_today())
    auto_add = platform_settings.flag("telegram_auto_add") and budget > 0
    suggested, added, _ = record_suggestions(forwarded, auto_add=auto_add, limit=budget)
    pending, _, _ = record_suggestions(linked, auto_add=False)
    return {"new": suggested + added + pending, "added": added}
