"""Short-lived browser login grants and revocable server-side sessions."""
import hashlib
import os
import re
import secrets
import time

from sqlalchemy import delete, or_, update

from app.db import get_session
from app.models import Account, BrowserLoginGrant, WorkspaceBrowserSession

IDLE_SECONDS = 20 * 60
MAX_SECONDS = 8 * 60 * 60
GRANT_SECONDS = 60
COOKIE_PATH = "/"
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")


def enabled():
    return os.getenv("EXILENS_BROWSER_SESSIONS") == "1"


def secure_cookie():
    return os.getenv("EXILENS_SECURE_COOKIES", "1") != "0"


def cookie_name():
    return "__Host-exilens-session" if secure_cookie() else "exilens-dev-session"


def digest(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest() if TOKEN.fullmatch(token) else None


def issue_grant(account_id):
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    with get_session() as db, db.begin():
        db.execute(delete(BrowserLoginGrant).where(BrowserLoginGrant.expires_at <= now))
        db.add(BrowserLoginGrant(token_digest=digest(token), account_id=account_id,
                                 expires_at=now + GRANT_SECONDS))
    return token


def exchange_grant(grant, old_cookie):
    hashed = digest(grant)
    if hashed is None:
        return None
    now = int(time.time())
    with get_session() as db, db.begin():
        account_id = db.scalar(delete(BrowserLoginGrant).where(
            BrowserLoginGrant.token_digest == hashed, BrowserLoginGrant.expires_at > now,
        ).returning(BrowserLoginGrant.account_id))
        if account_id is None or db.get(Account, account_id) is None:
            return None
        db.execute(delete(WorkspaceBrowserSession).where(or_(
            WorkspaceBrowserSession.token_digest == digest(old_cookie),
            WorkspaceBrowserSession.started_at <= now - MAX_SECONDS,
            WorkspaceBrowserSession.last_seen_at <= now - IDLE_SECONDS,
        )))
        token = secrets.token_urlsafe(32)
        db.add(WorkspaceBrowserSession(token_digest=digest(token), account_id=account_id,
                                       started_at=now, last_seen_at=now))
    return token


def current_account(cookie):
    hashed = digest(cookie)
    if hashed is None:
        return None
    now = int(time.time())
    with get_session() as db, db.begin():
        row = db.get(WorkspaceBrowserSession, hashed)
        if row is None or row.started_at <= now - MAX_SECONDS or row.last_seen_at <= now - IDLE_SECONDS:
            return None
        if db.get(Account, row.account_id) is None:
            return None
        if row.last_seen_at <= now - 30:
            db.execute(update(WorkspaceBrowserSession).where(
                WorkspaceBrowserSession.token_digest == hashed,
                WorkspaceBrowserSession.last_seen_at <= now - 30,
            ).values(last_seen_at=now))
        return row.account_id


def revoke(cookie):
    hashed = digest(cookie)
    if hashed is not None:
        with get_session() as db, db.begin():
            db.execute(delete(WorkspaceBrowserSession).where(WorkspaceBrowserSession.token_digest == hashed))
