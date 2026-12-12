"""Email verification at registration and password reset by email.

Tokens are random 32-byte values sent only by email; the database keeps their SHA-256. Verification links last 48
hours, reset links one hour and are single use. A reset request never reveals whether an address has an account.
Accounts created before email was configured have no verification row and count as verified.
"""
import hashlib
import secrets
import time
from datetime import datetime, timezone

from sqlalchemy import delete, select

from app import mailer
from app.account_models import EmailVerification, PasswordReset
from app.db import get_session
from app.models import Account
from app.workspaces import email_address

VERIFY_SECONDS = 48 * 3600
RESET_SECONDS = 3600
RESEND_SECONDS = 60
INVALID_LINK = "This link is invalid or has expired. Request a new one."
TOO_SOON = "Wait a minute before requesting another email."


def _digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def is_verified(account_id):
    with get_session() as db:
        row = db.get(EmailVerification, account_id)
        return row is None or row.verified_at is not None


def _send_verification(email, token):
    mailer.send(email, "Confirm your EXILENS email address",
                "Confirm the email address of your EXILENS account by opening this link within 48 hours:\n\n"
                f"{mailer.link('/verify-email', token)}\n\n"
                "If you did not create an EXILENS workspace, ignore this message.")


def start_verification(account_id, now=None):
    """At registration: require verification and send the link when email is configured. Returns whether sent."""
    if not mailer.configured():
        return False
    now = int(time.time()) if now is None else now
    token = secrets.token_urlsafe(32)
    with get_session() as db, db.begin():
        email = db.get(Account, account_id).email
        row = db.get(EmailVerification, account_id) or EmailVerification(account_id=account_id)
        row.verified_at, row.token_digest, row.expires, row.sent_at = None, _digest(token), now + VERIFY_SECONDS, now
        db.add(row)
    try:
        _send_verification(email, token)
    except ValueError:
        return False  # the account can ask for the email again
    return True


def resend_verification(account_id, now=None):
    now = int(time.time()) if now is None else now
    token = secrets.token_urlsafe(32)
    with get_session() as db, db.begin():
        row = db.get(EmailVerification, account_id)
        if row is None or row.verified_at is not None:
            return False
        if now - row.sent_at < RESEND_SECONDS:
            raise ValueError(TOO_SOON)
        row.token_digest, row.expires, row.sent_at = _digest(token), now + VERIFY_SECONDS, now
        email = db.get(Account, account_id).email
    _send_verification(email, token)
    return True


def confirm_email(token, now=None):
    now = int(time.time()) if now is None else now
    with get_session() as db, db.begin():
        row = db.scalar(select(EmailVerification).where(EmailVerification.token_digest == _digest(str(token or ""))))
        if row is None or row.expires <= now:
            raise ValueError(INVALID_LINK)
        row.verified_at, row.token_digest = datetime.now(timezone.utc), None
        return row.account_id


def mark_verified(db, account_id):
    """A completed password reset proves control of the inbox."""
    row = db.get(EmailVerification, account_id)
    if row is not None and row.verified_at is None:
        row.verified_at, row.token_digest = datetime.now(timezone.utc), None


def request_reset(email, now=None):
    """Email a reset link when the address has an account. Always returns None (no account enumeration)."""
    if not mailer.configured():
        raise ValueError("Password reset by email is not available on this server.")
    now = int(time.time()) if now is None else now
    try:
        email = email_address(email)
    except ValueError:
        return
    token = secrets.token_urlsafe(32)
    with get_session() as db, db.begin():
        account = db.scalar(select(Account).where(Account.email == email))
        if account is None or account.role == "Removed":
            return
        db.execute(delete(PasswordReset).where(PasswordReset.expires <= now))
        recent = db.scalar(select(PasswordReset).where(PasswordReset.account_id == account.id,
                                                       PasswordReset.created > now - RESEND_SECONDS))
        if recent is not None:
            return  # one email per minute per account, silently
        db.add(PasswordReset(digest=_digest(token), account_id=account.id, expires=now + RESET_SECONDS, created=now))
    try:
        mailer.send(email, "Reset your EXILENS password",
                    "Someone asked to reset the password of your EXILENS account. Open this link within one hour to "
                    f"choose a new password:\n\n{mailer.link('/reset-password', token)}\n\n"
                    "If it was not you, ignore this message: your password stays the same.")
    except ValueError:
        pass  # the response is identical either way


def reset_account(token, now=None):
    """The account id for a valid reset link; the link and every other pending reset for the account are spent."""
    now = int(time.time()) if now is None else now
    with get_session() as db, db.begin():
        row = db.get(PasswordReset, _digest(str(token or "")))
        if row is None or row.expires <= now:
            raise ValueError(INVALID_LINK)
        account_id = row.account_id
        db.execute(delete(PasswordReset).where(PasswordReset.account_id == account_id))
    return account_id


def check_reset(token, now=None):
    now = int(time.time()) if now is None else now
    with get_session() as db:
        row = db.get(PasswordReset, _digest(str(token or "")))
        if row is None or row.expires <= now:
            raise ValueError(INVALID_LINK)


def confirm_by_provider(account_id):
    """Google confirmed the address (signed `email_verified`), so a pending verification is complete."""
    with get_session() as db, db.begin():
        mark_verified(db, account_id)


# -- changing the account's email address -------------------------------------------------------------------------

CHANGE_SECONDS = 24 * 3600
ADDRESS_TAKEN = "This address already has an EXILENS account."
SAME_ADDRESS = "Enter a different address from the current one."


def _masked(email):
    local, _, domain = email.partition("@")
    return f"{local[:2]}***@{domain}"


def request_email_change(account_id, password, new_email, now=None):
    """Send a confirmation link to the new address (and a notice to the current one). Needs the current password."""
    from app.account_models import EmailChange
    from app.mfa import WRONG_PASSWORD
    from app.workspaces import login
    if not mailer.configured():
        raise ValueError(mailer.NOT_CONFIGURED)
    now = int(time.time()) if now is None else now
    new_email = email_address(new_email)
    token = secrets.token_urlsafe(32)
    with get_session() as db:
        current_email = db.get(Account, account_id).email
    try:   # the same throttled check as sign-in, so a stolen session cannot be used to guess the password
        if login(current_email, password) != account_id:
            raise ValueError(WRONG_PASSWORD)
    except ValueError:
        raise ValueError(WRONG_PASSWORD) from None
    with get_session() as db, db.begin():
        account = db.get(Account, account_id)
        if new_email == account.email:
            raise ValueError(SAME_ADDRESS)
        if db.scalar(select(Account.id).where(Account.email == new_email)) is not None:
            raise ValueError(ADDRESS_TAKEN)
        row = db.get(EmailChange, account_id)
        if row is not None and now - row.created < RESEND_SECONDS:
            raise ValueError(TOO_SOON)
        row = row or EmailChange(account_id=account_id)
        row.new_email, row.token_digest, row.created, row.expires = new_email, _digest(token), now, now + CHANGE_SECONDS
        db.add(row)
        current = account.email
    mailer.send(new_email, "Confirm your new EXILENS email address",
                "Open this link within 24 hours to use this address for your EXILENS account:\n\n"
                f"{mailer.link('/confirm-email-change', token)}\n\n"
                "If you did not ask for this, ignore this message.")
    try:
        mailer.send(current, "Your EXILENS email address is changing",
                    f"Someone signed in to your EXILENS account asked to change its email address to {_masked(new_email)}."
                    " The change happens only after the new address is confirmed. If it was not you, change your "
                    "password now.")
    except ValueError:
        pass  # the notice is best effort; the confirmation link already went out


def pending_email_change(account_id, now=None):
    from app.account_models import EmailChange
    now = int(time.time()) if now is None else now
    with get_session() as db:
        row = db.get(EmailChange, account_id)
        if row is None or row.expires <= now:
            return None
        return {"new_email": row.new_email, "expires": row.expires}


def confirm_email_change(token, now=None):
    """Switch the account to the confirmed address; every session ends (sign in again with the new address)."""
    from app.account_models import EmailChange
    from app.models import WorkspaceBrowserSession
    from sqlalchemy.exc import IntegrityError
    now = int(time.time()) if now is None else now
    try:
        with get_session() as db, db.begin():
            row = db.scalar(select(EmailChange).where(EmailChange.token_digest == _digest(str(token or ""))))
            if row is None or row.expires <= now:
                raise ValueError(INVALID_LINK)
            account = db.get(Account, row.account_id)
            if account is None or account.role == "Removed":
                raise ValueError(INVALID_LINK)
            account.email = row.new_email
            mark_verified(db, account.id)
            db.delete(row)
            db.execute(delete(PasswordReset).where(PasswordReset.account_id == account.id))
            db.execute(delete(WorkspaceBrowserSession).where(WorkspaceBrowserSession.account_id == account.id))
            return account.email
    except IntegrityError:
        raise ValueError(ADDRESS_TAKEN) from None
