"""Send a fixed test message to a workspace's paired private Telegram chat."""
import os
import time
from uuid import uuid4

import requests
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.db import get_session
from app.dispatch import send
from app.models import TelegramTestDelivery, WorkspaceTelegram, WorkspaceTelegramBot
from app.telegram_bot import KEY_ERROR, bot_settings
from app.workspace_monitoring import BOT_TOKEN_ENV
from app.workspaces import member

COOLDOWN = 60
MAX_ATTEMPTS = 3
ACTIVE = ("Pending", "Sending")
MESSAGE = "EXILENS test notification. Telegram alerts are connected."


def telegram_test_status(account_id):
    with get_session() as db:
        company_id = member(db, account_id, owner=True).company_id
        test = db.get(TelegramTestDelivery, company_id)
        return test.status if test else None


def queue_telegram_test(account_id):
    now = int(time.time())
    with get_session() as db, db.begin():
        company_id = member(db, account_id, owner=True).company_id
        bot = db.get(WorkspaceTelegramBot, company_id, with_for_update=True)
        if bot and bot.credential and bot_settings(bot) is None:
            raise ValueError(KEY_ERROR)
        chat = bot.chat if bot else db.scalar(select(WorkspaceTelegram.chat).where(
            WorkspaceTelegram.company_id == company_id).with_for_update())
        if chat is None:
            raise ValueError("Pair a Telegram chat before sending a test.")
        values = dict(chat=chat, request_id=uuid4().hex, requested_at=now, due=now, status="Pending", attempts=0)
        insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
        queued = db.scalar(insert(TelegramTestDelivery).values(company_id=company_id, **values)
                           .on_conflict_do_update(
                               index_elements=["company_id"], set_=values,
                               where=(TelegramTestDelivery.status.not_in(ACTIVE)
                                      & (TelegramTestDelivery.requested_at <= now - COOLDOWN)),
                           ).returning(TelegramTestDelivery.company_id))
        if queued is None:
            raise ValueError("A recent Telegram test is queued or still within its cooldown.")


def deliver_telegram_tests(now=None):
    now = int(time.time()) if now is None else now
    due = (TelegramTestDelivery.status.in_(ACTIVE), TelegramTestDelivery.due <= now)
    with get_session() as db:
        jobs = db.execute(select(TelegramTestDelivery.company_id, TelegramTestDelivery.chat,
                                 TelegramTestDelivery.request_id)
                          .where(*due).order_by(TelegramTestDelivery.due).limit(50)).all()
    sent = 0
    for company, chat, request_id in jobs:
        identity = (TelegramTestDelivery.company_id == company,
                    TelegramTestDelivery.request_id == request_id)
        with get_session() as db, db.begin():
            bot = db.get(WorkspaceTelegramBot, company)
            if bot:
                settings = bot_settings(bot)
                paired = select(WorkspaceTelegramBot.company_id).where(
                    WorkspaceTelegramBot.company_id == company, WorkspaceTelegramBot.chat == chat,
                    WorkspaceTelegramBot.revision == bot.revision).exists()
            else:
                settings = {"token_env": BOT_TOKEN_ENV, "chat": chat} if os.getenv(BOT_TOKEN_ENV) else None
                paired = select(WorkspaceTelegram.company_id).where(
                    WorkspaceTelegram.company_id == company, WorkspaceTelegram.chat == chat).exists()
            if not settings:
                continue
            # A process that stopped during its final attempt cannot retry indefinitely.
            db.execute(update(TelegramTestDelivery).where(
                *identity, *due, TelegramTestDelivery.attempts >= MAX_ATTEMPTS,
            ).values(status="Failed"))
            attempt = db.scalar(update(TelegramTestDelivery).where(
                *identity, *due, paired, TelegramTestDelivery.attempts < MAX_ATTEMPTS,
            ).values(status="Sending", due=now + COOLDOWN, attempts=TelegramTestDelivery.attempts + 1)
                .returning(TelegramTestDelivery.attempts))
        if attempt is None:
            continue
        status = "Sent"
        try:
            send("telegram", settings, MESSAGE, "")
            sent += 1
        except (OSError, ValueError, KeyError, requests.RequestException):
            status = "Failed" if attempt == MAX_ATTEMPTS else "Pending"
        with get_session() as db, db.begin():
            db.execute(update(TelegramTestDelivery).where(
                *identity, TelegramTestDelivery.attempts == attempt,
            ).values(status=status, due=now + COOLDOWN))
    return sent
