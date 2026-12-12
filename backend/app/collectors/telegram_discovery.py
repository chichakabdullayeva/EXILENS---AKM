"""Find public Telegram channels and groups by keyword, so nobody has to type channel names one by one.

Telegram's contact search returns public chats whose title or username matches a keyword. New public ones are stored
as catalog suggestions. With auto-add switched on they join the automatic monitoring catalog directly (at most
AUTO_ADD_LIMIT per run, so a noisy keyword cannot flood the worker); otherwise a platform administrator accepts or
dismisses them with one click.
"""
import re

from sqlalchemy import select

from app.catalog_models import CatalogSource
from app.db import get_session
from app.platform_models import CatalogSuggestion

PER_KEYWORD = 20
AUTO_ADD_LIMIT = 10
USERNAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{4,31}")
LINK = re.compile(r"^(?:https?://)?(?:www\.)?(?:t|telegram)\.me/(?:s/)?", re.I)


def as_username(keyword):
    """A keyword written as @name, t.me/name or a bare username, or None."""
    candidate = LINK.sub("", keyword.strip()).lstrip("@").split("/")[0].split("?")[0]
    return candidate if USERNAME.fullmatch(candidate) else None


def username_of(chat):
    """The public username, also for chats that only list `usernames` (several or collectible names)."""
    if isinstance(getattr(chat, "username", None), str):
        return chat.username
    for entry in getattr(chat, "usernames", None) or []:
        if getattr(entry, "active", True) and isinstance(getattr(entry, "username", None), str):
            return entry.username
    return None


async def search_public_chats(keywords):
    """[(username, title, members, keyword)] for public channels/groups matching any keyword."""
    from telethon.errors import RPCError
    from telethon.tl.functions.contacts import ResolveUsernameRequest, SearchRequest

    from app.collectors.telegram import telegram_client, telegram_connection
    client, preauthorized = telegram_client()
    found = {}
    async with telegram_connection(client, preauthorized):
        for keyword in keywords:
            chats = []
            name = as_username(keyword)
            if name:
                # An exact username is resolved directly: keyword search does not always return it.
                try:
                    chats += getattr(await client(ResolveUsernameRequest(username=name)), "chats", []) or []
                except (RPCError, ValueError):
                    pass
            result = await client(SearchRequest(q=name or keyword, limit=PER_KEYWORD))
            chats += getattr(result, "chats", []) or []
            for chat in chats:
                username = username_of(chat)
                public = getattr(chat, "broadcast", False) or getattr(chat, "megagroup", False)
                if public and isinstance(username, str) and USERNAME.fullmatch(username):
                    found.setdefault(username.lower(), (username.lower(), str(getattr(chat, "title", "") or username)[:120],
                                                        getattr(chat, "participants_count", None), keyword[:60]))
    return list(found.values())


def record_suggestions(chats, *, auto_add, limit=AUTO_ADD_LIMIT):
    """Store new chats as suggestions (or catalog sources with auto-add, at most `limit`). Returns (suggested, added,
    known)."""
    suggested = added = known_count = 0
    with get_session() as db, db.begin():
        known = set(db.scalars(select(CatalogSuggestion.location)))
        known |= set(db.scalars(select(CatalogSource.location).where(CatalogSource.source == "telegram")))
        for location, title, members, keyword in chats:
            if location in known:
                known_count += 1      # already in the catalog, suggested earlier or dismissed
                continue
            known.add(location)
            status = "Pending"
            if auto_add and added < limit:
                db.add(CatalogSource(source="telegram", location=location, label=" ".join(title.split())[:80] or location,
                                     enabled=True))
                status, added = "Added", added + 1
            else:
                suggested += 1
            db.add(CatalogSuggestion(location=location, title=title, keyword=keyword,
                                     members=members if isinstance(members, int) else None, status=status))
    return suggested, added, known_count


def discover_channels():
    """Run keyword discovery once; return {"new": channels found now, "known": matches seen before}."""
    import asyncio

    from app import platform_settings
    keywords = platform_settings.keywords()
    if not keywords:
        return {"new": 0, "known": 0}
    chats = asyncio.run(search_public_chats(keywords))
    suggested, added, known = record_suggestions(chats, auto_add=platform_settings.flag("telegram_auto_add"))
    return {"new": suggested + added, "known": known}
