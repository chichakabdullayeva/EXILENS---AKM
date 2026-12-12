"""Owner-configured public sources and private Telegram pairing."""
import hashlib
import os
import re
import secrets
import time

import requests
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.db import get_session
from app.models import (
    Asset, TelegramPairing, TelegramTestDelivery, TelegramUpdates, WorkspaceSource, WorkspaceTelegram,
    WorkspaceTelegramBot,
)
from app.source_runner import SOURCE_TYPES, normalize_location, run_source
from app.workspaces import member, owned_asset
from app.notification_models import WorkspaceWebhook

BOT_TOKEN_ENV = "EXILENS_WORKSPACE_TELEGRAM_TOKEN"


def workspace_monitoring(account_id):
    with get_session() as db:
        company = member(db, account_id).company_id
        sources = db.scalars(select(WorkspaceSource).join(Asset).where(Asset.company_id == company)
                             .order_by(WorkspaceSource.id)).all()
        bot = db.get(WorkspaceTelegramBot, company)
        return sources, bool(bot.chat) if bot else db.get(WorkspaceTelegram, company) is not None


def save_workspace_source(account_id, asset_id, source, location):
    if source not in SOURCE_TYPES:
        raise ValueError("Unsupported workspace source.")
    with get_session() as db, db.begin():
        asset = owned_asset(db, account_id, asset_id)
        if asset.kind != "Domain" or not asset.verified_at:
            raise ValueError("Choose a verified domain.")
        location = normalize_location(source, location)
        insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
        db.execute(insert(WorkspaceSource).values(asset_id=asset.id, source=source, location=location, enabled=True)
                   .on_conflict_do_update(index_elements=["asset_id", "source", "location"],
                                          set_={"enabled": True}))


def set_workspace_source_enabled(account_id, source_id, enabled):
    with get_session() as db, db.begin():
        owner = member(db, account_id, owner=True)
        source = db.scalar(select(WorkspaceSource).join(Asset)
                           .where(WorkspaceSource.id == source_id, Asset.company_id == owner.company_id))
        if source is None:
            raise ValueError("This source is unavailable.")
        source.enabled = enabled


def check_source_now(account_id, source_id):
    """Run one saved source immediately for its verified domain (owner only)."""
    with get_session() as db:
        owner = member(db, account_id, owner=True)
        source = db.scalar(select(WorkspaceSource).join(Asset)
                           .where(WorkspaceSource.id == source_id, Asset.company_id == owner.company_id,
                                  Asset.kind == "Domain", Asset.verified_at.is_not(None)))
        if source is None:
            raise ValueError("This source is unavailable.")
        asset_id, kind, location = source.asset_id, source.source, source.location
    return run_source(asset_id, kind, location)


def telegram_pairing_link(account_id):
    username = os.getenv("EXILENS_WORKSPACE_TELEGRAM_BOT", "").strip().lstrip("@")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{4,31}", username):
        raise ValueError("Workspace Telegram pairing is not configured.")
    token = secrets.token_urlsafe(24)
    digest = hashlib.sha256(token.encode()).hexdigest()
    expires_at = int(time.time()) + 900
    with get_session() as db, db.begin():
        company = member(db, account_id, owner=True).company_id
        bot = db.get(WorkspaceTelegramBot, company)
        if bot and bot.credential:
            raise ValueError("Disconnect your Telegram group before pairing a private chat.")
        insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
        db.execute(insert(TelegramPairing).values(company_id=company, digest=digest,
                   expires_at=expires_at).on_conflict_do_update(
                       index_elements=["company_id"],
                       set_={"digest": digest, "expires_at": expires_at}))
    return f"https://t.me/{username}?start={token}"


def disconnect_telegram(account_id):
    with get_session() as db, db.begin():
        company = member(db, account_id, owner=True).company_id
        insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
        values = dict(revision=secrets.token_hex(16), chat=None, username=None, title=None, credential=None)
        db.execute(insert(WorkspaceTelegramBot).values(company_id=company, **values)
                   .on_conflict_do_update(index_elements=["company_id"], set_=values))
        db.execute(delete(TelegramPairing).where(TelegramPairing.company_id == company))
        db.execute(delete(WorkspaceTelegram).where(WorkspaceTelegram.company_id == company))
        db.execute(delete(TelegramTestDelivery).where(TelegramTestDelivery.company_id == company))


def accept_telegram_pairing(db, message, now):
    chat = message.get("chat", {})
    text = message.get("text", "")
    match = re.fullmatch(r"/start ([A-Za-z0-9_-]{32})", text)
    if chat.get("type") != "private" or not match or not isinstance(chat.get("id"), int):
        return
    digest = hashlib.sha256(match[1].encode()).hexdigest()
    pairing = db.scalar(delete(TelegramPairing).where(
        TelegramPairing.digest == digest, TelegramPairing.expires_at > now,
    ).returning(TelegramPairing.company_id))
    if pairing is not None:
        bot = db.get(WorkspaceTelegramBot, pairing)
        if bot and bot.credential:
            return
        if bot:
            db.delete(bot)
        destination = str(chat["id"])
        insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
        db.execute(insert(WorkspaceTelegram).values(company_id=pairing, chat=destination)
                   .on_conflict_do_update(index_elements=["company_id"], set_={"chat": destination}))
        db.execute(delete(TelegramTestDelivery).where(TelegramTestDelivery.company_id == pairing,
                                                      TelegramTestDelivery.chat != destination))


def poll_telegram_pairings():
    token = os.getenv(BOT_TOKEN_ENV)
    if not token:
        return
    with get_session() as db:
        saved = db.get(TelegramUpdates, 1)
        offset = saved.offset if saved else 0
    try:
        response = requests.post(f"https://api.telegram.org/bot{token}/getUpdates",
                                 json={"offset": offset, "limit": 50, "allowed_updates": ["message"]},
                                 timeout=10, allow_redirects=False)
        if response.status_code != 200:
            return
        payload = response.json()
    except (requests.RequestException, ValueError):
        return
    updates = payload.get("result", []) if payload.get("ok") else []
    if updates:
        with get_session() as db, db.begin():
            now = int(time.time())
            for update in updates:
                accept_telegram_pairing(db, update.get("message", {}), now)
            db.merge(TelegramUpdates(id=1, offset=max(update["update_id"] for update in updates) + 1))


def with_workspace_monitoring(config, *, telegram_enabled):
    with get_session() as db:
        sources = db.execute(select(WorkspaceSource, Asset.company_id).join(Asset)
                             .where(WorkspaceSource.enabled.is_(True), Asset.kind == "Domain",
                                    Asset.verified_at.is_not(None))).all()
        chats = db.scalars(select(WorkspaceTelegram)).all() if telegram_enabled else []
        bots = db.execute(select(WorkspaceTelegramBot.company_id, WorkspaceTelegramBot.revision,
                                 WorkspaceTelegramBot.chat)).all()
        hooks = db.scalars(select(WorkspaceWebhook.company_id).where(WorkspaceWebhook.enabled.is_(True))).all()
        from app.feature_models import WorkspaceNtfy
        pushes = db.scalars(select(WorkspaceNtfy.company_id).where(WorkspaceNtfy.enabled.is_(True))).all()
        from app.expansion_models import AssetOwner
        owned = db.scalars(select(Asset.company_id).join(AssetOwner, AssetOwner.asset_id == Asset.id)
                           .where(AssetOwner.contact.is_not(None)).distinct()).all()
    monitors = list(config.get("monitors", []))
    configured = {(job["asset"], job["source"], job["location"]) for job in monitors}
    monitors.extend(
        {"company": company, "asset": source.asset_id, "source": source.source, "location": source.location}
        for source, company in sources if (source.asset_id, source.source, source.location) not in configured
    )
    notifications = {str(company): dict(routes) for company, routes in config.get("notifications", {}).items()}
    for chat in chats:
        notifications.setdefault(str(chat.company_id), {}).setdefault(
            "telegram", {"token_env": BOT_TOKEN_ENV, "chat": chat.chat},
        )
    for company, revision, chat in bots:
        company = str(company)
        if chat:
            notifications.setdefault(company, {})["telegram"] = {"workspace_bot": revision}
        elif company in notifications:
            notifications[company].pop("telegram", None)
            if not notifications[company]:
                del notifications[company]
    for company in hooks:
        # A webhook the Owner saved in the UI replaces an operator-configured one for that workspace.
        notifications.setdefault(str(company), {})["webhook"] = {"workspace_webhook": True}
    for company in pushes:
        notifications.setdefault(str(company), {})["ntfy"] = {"workspace_ntfy": True}
    for company in owned:
        # Alerts for an asset with a recorded owner team also go to that team by email (app/team_alerts.py).
        notifications.setdefault(str(company), {})["team"] = {"asset_owner": True}
    return {**config, "monitors": monitors, "notifications": notifications}
