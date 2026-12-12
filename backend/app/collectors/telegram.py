"""Domain matching within public Telegram channels: workspace sources and the automatic catalog."""
import re
from contextlib import asynccontextmanager
from pathlib import Path

from app.collection import source_check
from app.config import get_settings
from app.pipeline import ingest_text
from app.scope import scan_domain
from app.signals import mentions_domain


def normalize_public_channel(channel: str) -> str:
    channel = channel.strip().removeprefix("@").removeprefix("https://t.me/")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{4,31}", channel):
        raise ValueError(f"Expected public channel username, got: {channel!r}")
    return channel


@asynccontextmanager
async def telegram_connection(client, preauthorized):
    if not preauthorized:
        async with client:
            yield
        return

    await client.connect()
    try:
        if not await client.is_user_authorized():
            raise ValueError("The cloud Telegram session is invalid. Reauthorize it before starting the worker.")
        yield
    finally:
        await client.disconnect()


RECENT_MESSAGES = 200


async def channel_matches(client, channel, domain, previous, limit):
    """Yield each message that mentions the domain once.

    Telegram's server-side search indexes an address such as user@example.com as one word, so a search for
    example.com misses it. The search pass still drains older matches after an outage; the second pass reads the
    latest messages and matches the domain locally, which also catches emails, URLs and defanged forms.
    """
    returned = set()
    seen = 0
    async for message in client.iter_messages(channel, search=domain, limit=limit):
        if seen >= 50 and message.id <= previous:
            break
        seen += 1
        returned.add(message.id)
        yield message
    async for message in client.iter_messages(channel, limit=RECENT_MESSAGES):
        if message.id not in returned and mentions_domain(message.message, domain):
            returned.add(message.id)
            yield message


def telegram_client():
    """Return (client, preauthorized) for the operator's monitoring account."""
    from telethon import TelegramClient
    from telethon.sessions import StringSession

    settings = get_settings()
    if not (settings.telegram_api_id and settings.telegram_api_hash):
        raise ValueError("Telegram collection is not configured on this server.")
    preauthorized = bool(settings.telegram_session_string)
    if preauthorized:
        session = StringSession(settings.telegram_session_string)
    else:
        Path(".sessions").mkdir(exist_ok=True)
        session = ".sessions/exilens"
    return TelegramClient(session, int(settings.telegram_api_id), settings.telegram_api_hash), preauthorized


def require_public(peer):
    if not getattr(peer, "username", None) or not (
            getattr(peer, "broadcast", False) or getattr(peer, "megagroup", False)):
        raise ValueError("Expected a public Telegram channel or public group.")


async def read_channel(channel, *, cursor=None, peer=None):
    """Read one public channel once for automatic (fan-out) matching.

    Returns the latest RECENT_MESSAGES messages, plus every message back to `cursor` when more arrived since the
    last read, and the resolved (id, access_hash) so later reads skip username resolution, which Telegram rate
    limits strictly.
    """
    client, preauthorized = telegram_client()
    async with telegram_connection(client, preauthorized):
        if peer and all(peer):
            from telethon.tl.types import InputPeerChannel
            target = InputPeerChannel(*peer)
        else:
            target = await client.get_entity(channel)
            require_public(target)
            resolved = (getattr(target, "id", None), getattr(target, "access_hash", None))
            peer = resolved if all(resolved) else None
        messages = [m async for m in client.iter_messages(target, limit=RECENT_MESSAGES)]
        if cursor and messages and messages[-1].id > cursor + 1:
            messages += [m async for m in client.iter_messages(target, limit=800, min_id=cursor,
                                                                  max_id=messages[-1].id)]
    return messages, peer


async def scan_telegram(*, asset_id=None, channels=None) -> int:
    try:
        import telethon  # noqa: F401
    except ImportError as exc:
        raise RuntimeError("Install the Python requirements first") from exc

    settings = get_settings()
    channels = settings.telegram_channels if channels is None else channels
    if not (settings.telegram_api_id and settings.telegram_api_hash and channels):
        raise ValueError("Set TELEGRAM_API_ID, TELEGRAM_API_HASH and TELEGRAM_CHANNELS in .env")
    domain = scan_domain(asset_id)
    client, preauthorized = telegram_client()
    total = 0
    errors = []
    for item in channels:
        channel = normalize_public_channel(item).lower()
        try:
            with source_check(asset_id, "telegram", channel) as check:
                async with telegram_connection(client, preauthorized):
                    require_public(await client.get_entity(channel))
                    # Re-read recent matches for edits. After an outage, also drain
                    # every unseen match back to the previous successful checkpoint.
                    previous = check.cursor or 0
                    limit = None if check.cursor is not None else 50
                    check.cursor = previous
                    async for message in channel_matches(client, channel, domain, previous, limit):
                        check.cursor = max(check.cursor or 0, message.id)
                        if message.message:
                            check.findings += ingest_text(
                                "telegram", f"@{channel}", f"https://t.me/{channel}/{message.id}",
                                message.message, asset_id=asset_id,
                                published=message.edit_date or message.date, visibility="public")
                    total += check.findings
        except Exception as exc:
            errors.append(f"{channel}: {type(exc).__name__}")
    if errors:
        raise RuntimeError("Telegram checks failed: " + ", ".join(errors))
    return total
