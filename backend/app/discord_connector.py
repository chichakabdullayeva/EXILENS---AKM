"""The workspace's own Discord server, read through a bot that the workspace Owner created and invited.

Discord lets an application read a server only when the server's owner or an administrator invites its bot, so
EXILENS never reads servers it was not invited to and never joins anything itself. The Owner creates a bot in the
Discord Developer Portal, turns on its Message Content intent, invites it with the "View Channels" and "Read Message
History" permissions only, and enters the bot token and the IDs of the channels to watch (at most MAX_CHANNELS). The
token is stored encrypted with the platform key and never returned.

Every run reads the messages posted since the last read in each listed channel (`GET /channels/{id}/messages?after=`)
and records those that name one of the workspace's verified domains. Messages are matched for this workspace only.
"""
import json
import re
from datetime import datetime, timezone

from sqlalchemy import select

from app.collectors.http import RateLimited, read_json
from app.db import get_session
from app.expansion_models import DiscordConnector
from app.models import Asset
from app.workspaces import member

SOURCE = "discord"
API = "https://discord.com/api/v10"
MAX_CHANNELS = 20
SNOWFLAKE = re.compile(r"^\d{17,20}$")
TOKEN = re.compile(r"^[A-Za-z0-9_\-]{20,100}\.[A-Za-z0-9_\-]{4,10}\.[A-Za-z0-9_\-]{20,100}$")


def _cipher():
    from app import platform_settings as ps
    return ps.cipher()


def channel_ids(text):
    ids = [part.strip() for part in re.split(r"[\s,]+", text or "") if part.strip()]
    if not ids or len(ids) > MAX_CHANNELS or not all(SNOWFLAKE.match(i) for i in ids):
        raise ValueError(f"Enter 1 to {MAX_CHANNELS} Discord channel IDs (17 to 20 digits each).")
    return list(dict.fromkeys(ids))


def status(account_id):
    with get_session() as db:
        row = db.get(DiscordConnector, member(db, account_id).company_id)
        if row is None:
            return {"configured": False}
        return {"configured": True, "channels": row.channels.split(","), "enabled": row.enabled,
                "last_checked": row.last_checked.isoformat(timespec="seconds") if row.last_checked else None,
                "last_status": row.last_status}


def save(account_id, token, channels):
    token = (token or "").strip().removeprefix("Bot ").strip()
    if not TOKEN.match(token):
        raise ValueError("Paste the bot token exactly as the Discord Developer Portal shows it.")
    ids = channel_ids(channels)
    sealed = _cipher().encrypt(token.encode()).decode("ascii")
    with get_session() as db, db.begin():
        company = member(db, account_id, owner=True).company_id
        row = db.get(DiscordConnector, company) or DiscordConnector(company_id=company)
        row.credential, row.channels, row.enabled, row.cursors, row.last_status = sealed, ",".join(ids), True, "{}", None
        db.add(row)


def remove(account_id):
    with get_session() as db, db.begin():
        row = db.get(DiscordConnector, member(db, account_id, owner=True).company_id)
        if row is not None:
            db.delete(row)


def configured_companies():
    with get_session() as db:
        return list(db.scalars(select(DiscordConnector.company_id).where(DiscordConnector.enabled.is_(True))))


def discord_watch(company_id, *, get=None):
    """Read new messages of the listed channels and record those naming a verified domain. Returns new findings."""
    from app.collection import source_check
    from app.pipeline import ingest_text
    from app.signals import mentions_domain
    with get_session() as db:
        row = db.get(DiscordConnector, company_id)
        if row is None or not row.enabled:
            return 0
        sealed, ids, cursors = row.credential, row.channels.split(","), json.loads(row.cursors or "{}")
        domains = db.execute(select(Asset.id, Asset.value).where(
            Asset.company_id == company_id, Asset.kind == "Domain", Asset.verified_at.is_not(None))).all()
    if not domains:
        return 0
    headers = {"Authorization": f"Bot {_cipher().decrypt(sealed.encode('ascii')).decode()}"}
    total, problem = 0, None
    try:
        for channel in ids:
            meta = read_json(f"{API}/channels/{channel}", provider="Discord", get=get, headers=headers, limit=200_000)
            guild = meta.get("guild_id") if isinstance(meta, dict) else None
            params = {"limit": 100}
            if channel in cursors:
                params["after"] = cursors[channel]
            messages = read_json(f"{API}/channels/{channel}/messages", provider="Discord", get=get, headers=headers,
                                 params=params, limit=3_000_000)
            messages = [m for m in messages if isinstance(m, dict) and SNOWFLAKE.match(str(m.get("id", "")))] \
                if isinstance(messages, list) else []
            if channel not in cursors:
                messages = messages[:100]   # first read: the newest messages only
            for asset_id, domain in domains:
                matched = [m for m in messages if mentions_domain(str(m.get("content", "")), domain)]
                if not matched:
                    continue
                with source_check(asset_id, SOURCE, f"discord.com/channels/{channel}") as run:
                    for message in matched:
                        url = f"https://discord.com/channels/{guild or '@me'}/{channel}/{message['id']}"
                        author = (message.get("author") or {}).get("username", "") \
                            if isinstance(message.get("author"), dict) else ""
                        published = None
                        try:
                            published = datetime.fromisoformat(str(message.get("timestamp")).replace("Z", "+00:00"))
                        except ValueError:
                            pass
                        run.findings += ingest_text(SOURCE, f"discord:{author}"[:128], url,
                                                    str(message.get("content", ""))[:20_000], asset_id=asset_id,
                                                    published=published, visibility="private")
                total += run.findings
            if messages:
                cursors[channel] = max((m["id"] for m in messages), key=int)
    except RateLimited:
        problem = "Discord rate limit reached. The next check retries later."
        raise
    except ValueError as exc:
        problem = str(exc)[:120]
        raise
    finally:
        with get_session() as db, db.begin():
            row = db.get(DiscordConnector, company_id)
            if row is not None:
                row.cursors = json.dumps(cursors)
                row.last_checked = datetime.now(timezone.utc)
                row.last_status = problem or "OK"
    return total
