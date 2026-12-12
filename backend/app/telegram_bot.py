"""Company-owned Telegram bots and verified group destinations."""
import json
import os
import re
from uuid import uuid4

import requests
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.db import get_session
from app.models import TelegramPairing, TelegramTestDelivery, WorkspaceTelegram, WorkspaceTelegramBot
from app.workspaces import member

KEY_ENV = "EXILENS_TELEGRAM_ENCRYPTION_KEY"
KEY_ERROR = "Telegram credential encryption is unavailable. Contact your EXILENS operator."
BOT_ERROR = "Telegram bot could not be verified. Check the BotFather token."
GROUP_ERROR = "Telegram group could not be verified. Add your bot to the group and allow it to send messages."


def telegram_request(token, method, data):
    try:
        response = requests.post(f"https://api.telegram.org/bot{token}/{method}", json=data,
                                 timeout=10, allow_redirects=False)
        if response.status_code == 200:
            result = response.json()
            if isinstance(result, dict) and result.get("ok") is True:
                return result
    except (requests.RequestException, ValueError):
        pass
    raise ValueError("Telegram did not accept the request.")


def credential_cipher():
    try:
        return Fernet(os.environ[KEY_ENV].strip().encode("ascii"))
    except (KeyError, ValueError):
        raise ValueError(KEY_ERROR) from None


def group_id(value):
    value = value.strip()
    link = re.fullmatch(r"https://t\.me/c/([1-9][0-9]{3,13})/(?:[1-9][0-9]*/)?[1-9][0-9]*(?:\?[^#]*)?", value)
    if link:
        value = f"-100{link[1]}"
    if not re.fullmatch(r"-[1-9][0-9]{3,16}", value):
        raise ValueError("Enter a Telegram group ID or a private t.me/c message link.")
    return value


def verify_group(token, chat):
    try:
        bot = telegram_request(token, "getMe", {})["result"]
        bot_id, username = bot["id"], bot["username"]
        if (bot.get("is_bot") is not True or type(bot_id) is not int
                or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{4,31}", username)):
            raise ValueError
    except (ValueError, TypeError, KeyError, AttributeError):
        raise ValueError(BOT_ERROR) from None
    try:
        group = telegram_request(token, "getChat", {"chat_id": chat})["result"]
        if str(group["id"]) != chat or group["type"] not in {"group", "supergroup"}:
            raise ValueError
        membership = telegram_request(token, "getChatMember", {"chat_id": chat, "user_id": bot_id})["result"]
        role = membership["status"]
        can_send = (role in {"administrator", "creator"}
                    or (role == "member" and group.get("permissions", {}).get("can_send_messages", True))
                    or (role == "restricted" and membership.get("is_member")
                        and membership.get("can_send_messages")))
        if membership["user"]["id"] != bot_id or not can_send:
            raise ValueError
        return username, str(group.get("title", ""))[:128]
    except (ValueError, TypeError, KeyError, AttributeError):
        raise ValueError(GROUP_ERROR) from None


def save_workspace_bot(account_id, token, destination):
    with get_session() as db:
        company = member(db, account_id, owner=True).company_id
    token = token.strip()
    if not re.fullmatch(r"[0-9]{1,20}:[A-Za-z0-9_-]{20,100}", token):
        raise ValueError(BOT_ERROR)
    chat = group_id(destination)
    cipher = credential_cipher()
    username, title = verify_group(token, chat)
    revision = uuid4().hex
    credential = cipher.encrypt(json.dumps([company, chat, revision, token]).encode()).decode("ascii")
    with get_session() as db, db.begin():
        if member(db, account_id, owner=True).company_id != company:
            raise ValueError("Access denied.")
        values = dict(revision=revision, chat=chat, username=username, title=title, credential=credential)
        insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
        db.execute(insert(WorkspaceTelegramBot).values(company_id=company, **values)
                   .on_conflict_do_update(index_elements=["company_id"], set_=values))
        for model in (TelegramPairing, WorkspaceTelegram, TelegramTestDelivery):
            db.execute(delete(model).where(model.company_id == company))


def bot_settings(connection):
    if not connection or not connection.credential:
        return None
    try:
        credential = credential_cipher().decrypt(connection.credential.encode("ascii"))
        company, chat, revision, token = json.loads(credential)
        if (company, chat, revision) == (connection.company_id, connection.chat, connection.revision):
            return {"token": token, "chat": chat}
    except (InvalidToken, ValueError, TypeError):
        pass
    return None


def workspace_bot_status(account_id):
    with get_session() as db:
        company = member(db, account_id, owner=True).company_id
        connection = db.get(WorkspaceTelegramBot, company)
        if connection and connection.credential:
            return {"username": connection.username, "title": connection.title, "chat": connection.chat,
                    "ready": bot_settings(connection) is not None}
    return None


def resolve_telegram_alert(company, settings):
    with get_session() as db:
        connection = db.get(WorkspaceTelegramBot, company)
        if connection is None:
            return settings if "workspace_bot" not in settings else None
        if connection.revision == settings.get("workspace_bot"):
            return bot_settings(connection)
    return None
