"""Password exposure checks (Pwned Passwords k-anonymity) and forced password changes.

Pwned Passwords is free and never receives the password or its full hash: only the first five hex characters
of the SHA-1 are sent, the response lists matching suffixes and the comparison happens locally. Requests use
padding so the response size does not reveal the match. If the service is unreachable the check fails open
(returns None) so sign-in and registration keep working; that outcome is logged.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import re
import secrets
from datetime import datetime, timezone

import requests
from sqlalchemy import delete, select

from app import browser_session, workspaces
from app.db import get_session
from app.models import Account, WorkspaceBrowserSession
from app.profile_models import AccountSecurity

log = logging.getLogger("exilens.api.security")
RANGE_URL = "https://api.pwnedpasswords.com/range/{}"
PREFIX = re.compile(r"[0-9A-F]{5}")
REASONS = ("breached_password", "exposed_email", "owner_request")


def enabled() -> bool:
    return os.getenv("EXILENS_PWNED_PASSWORDS", "1") != "0"


def fetch_range(prefix: str) -> str | None:
    """Return the Pwned Passwords range body for a 5-character SHA-1 prefix, or None if unavailable."""
    prefix = prefix.upper()
    if not PREFIX.fullmatch(prefix) or not enabled():
        return None
    try:
        response = requests.get(RANGE_URL.format(prefix), timeout=4, allow_redirects=False,
                                headers={"Add-Padding": "true", "User-Agent": "EXILENS-password-check"})
        if response.status_code == 200 and len(response.content) < 2_000_000:
            return response.text
    except (requests.RequestException, OSError) as exc:  # offline or blocked: fail open
        log.warning("Pwned Passwords unavailable: %s", type(exc).__name__)
    return None


def breach_count(password: str) -> int | None:
    """How often the password appears in known breaches; 0 if never; None when the check is unavailable."""
    digest = hashlib.sha1(password.encode("utf-8")).hexdigest().upper()
    body = fetch_range(digest[:5])
    if body is None:
        return None
    suffix = digest[5:]
    for line in body.splitlines():
        candidate, _, count = line.strip().partition(":")
        if candidate == suffix:
            try:
                return int(count)
            except ValueError:
                return 0
    return 0


def ensure_not_breached(password: str) -> None:
    """Refuse a new password that appears in known breaches (fails open when the service is unreachable)."""
    count = breach_count(password)
    if count:
        raise ValueError("This password appears in known data breaches. Choose a different password.")


def security_row(db, account_id: int) -> AccountSecurity:
    row = db.get(AccountSecurity, account_id)
    if row is None:
        row = AccountSecurity(account_id=account_id, must_change_password=False)
        db.add(row)
    return row


def must_change(account_id: int) -> bool:
    with get_session() as db:
        row = db.get(AccountSecurity, account_id)
        return bool(row and row.must_change_password)


def require_change(db, account_id: int, reason: str) -> None:
    if reason not in REASONS:
        raise ValueError("Invalid reason.")
    row = security_row(db, account_id)
    if not row.must_change_password:
        row.must_change_password = True
        row.reason = reason
        row.flagged_at = datetime.now(timezone.utc)


def change_password(account_id: int, email: str, current: str, new: str, keep_token: str) -> None:
    """Verify the current password (through the throttled login), store the new hash, revoke other sessions."""
    if not 12 <= len(new) <= 256:
        raise ValueError("Use a password of 12 to 256 characters.")
    if hmac.compare_digest(current, new):
        raise ValueError("Choose a password different from the current one.")
    try:
        verified = workspaces.login(email, current)
    except ValueError:
        raise ValueError("The current password is incorrect.") from None
    if verified != account_id:
        raise ValueError("The current password is incorrect.")
    ensure_not_breached(new)
    salt = secrets.token_bytes(16)
    keep = browser_session.digest(keep_token)
    with get_session() as db, db.begin():
        account = db.get(Account, account_id)
        account.salt = salt.hex()
        account.password_hash = workspaces.hash_password(new, salt)
        row = security_row(db, account_id)
        row.must_change_password = False
        row.reason = None
        row.password_changed_at = datetime.now(timezone.utc)
        db.execute(delete(WorkspaceBrowserSession).where(WorkspaceBrowserSession.account_id == account_id,
                                                         WorkspaceBrowserSession.token_digest != keep))


def reset_password(token: str, new: str) -> None:
    """Set a new password from an emailed reset link; every session of the account is revoked."""
    from app import email_flows
    if not 12 <= len(new) <= 256:
        raise ValueError("Use a password of 12 to 256 characters.")
    email_flows.check_reset(token)          # validate before the breach check so a typo does not spend the link
    ensure_not_breached(new)
    account_id = email_flows.reset_account(token)
    salt = secrets.token_bytes(16)
    with get_session() as db, db.begin():
        account = db.get(Account, account_id)
        account.salt = salt.hex()
        account.password_hash = workspaces.hash_password(new, salt)
        row = security_row(db, account_id)
        row.must_change_password = False
        row.reason = None
        row.password_changed_at = datetime.now(timezone.utc)
        email_flows.mark_verified(db, account_id)
        db.execute(delete(WorkspaceBrowserSession).where(WorkspaceBrowserSession.account_id == account_id))


def flag_exposed_members(db, company_id: int, entity_type: str, entity_sha256: str) -> list[int]:
    """When a confirmed finding is the address of a workspace member, require that member to change password."""
    if entity_type != "email":
        return []
    flagged = []
    for account_id, email in db.execute(select(Account.id, Account.email).where(Account.company_id == company_id)):
        if hmac.compare_digest(hashlib.sha256(email.casefold().encode()).hexdigest(), entity_sha256):
            require_change(db, account_id, "exposed_email")
            flagged.append(account_id)
    return flagged
