"""Two-factor sign-in with an authenticator app (TOTP, RFC 6238: SHA-1, 30 seconds, 6 digits) and recovery codes.

The TOTP secret is stored encrypted (the platform Fernet key) and each code is accepted once. Ten single-use
recovery codes are shown once; only their SHA-256 digests are stored. After a correct password, an account with
two-factor sign-in gets a 5-minute challenge (only its digest is stored) that allows five code attempts.
"""
import base64
import hashlib
import hmac
import secrets
import time
from datetime import datetime, timezone
from urllib.parse import quote

from reportlab.graphics.barcode import qrencoder
from sqlalchemy import delete, select

from app.account_models import AccountMfa, MfaChallenge
from app.db import get_session
from app.models import Account
from app.platform_settings import cipher
from app.workspaces import hash_password

STEP = 30
DIGITS = 6
CHALLENGE_SECONDS = 300
CHALLENGE_ATTEMPTS = 5
RECOVERY_CODES = 10
INVALID_CODE = "Invalid code."
ALREADY_ON = "Two-factor sign-in is already on."
NOT_STARTED = "Start the two-factor setup again."
NOT_ON = "Two-factor sign-in is off."
EXPIRED = "The sign-in step expired. Sign in again."
WRONG_PASSWORD = "The current password is incorrect."


def totp(secret, step):
    key = base64.b32decode(secret)
    digest = hmac.new(key, step.to_bytes(8, "big"), hashlib.sha1).digest()
    offset = digest[-1] & 15
    return f"{(int.from_bytes(digest[offset:offset + 4], 'big') & 0x7FFFFFFF) % 10 ** DIGITS:0{DIGITS}d}"


def matching_step(secret, code, now, last_step):
    """The time step a code belongs to (one step of clock drift either way), or None. Used codes never match."""
    code = "".join(str(code or "").split())
    if len(code) != DIGITS or not code.isdigit():
        return None
    current = int(now // STEP)
    for step in (current - 1, current, current + 1):
        if step > last_step and hmac.compare_digest(totp(secret, step), code):
            return step
    return None


def qr_svg(text):
    """A compact SVG QR code (reportlab's encoder, no extra dependency)."""
    code = qrencoder.QRCode(None, qrencoder.QRErrorCorrectLevel.M)
    code.addData(text)
    code.make()
    size = len(code.modules)
    path = "".join(f"M{x + 4} {y + 4}h1v1h-1z" for y, row in enumerate(code.modules) for x, on in enumerate(row) if on)
    view = size + 8
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {view} {view}" shape-rendering="crispEdges">'
            f'<rect width="{view}" height="{view}" fill="#fff"/><path d="{path}" fill="#000"/></svg>')


def _digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def _recovery_codes():
    codes = [f"{secrets.token_hex(2)}-{secrets.token_hex(2)}" for _ in range(RECOVERY_CODES)]
    return codes, " ".join(_digest(code) for code in codes)


def status(account_id):
    with get_session() as db:
        row = db.get(AccountMfa, account_id)
        if row is None or not row.enabled:
            return {"enabled": False, "enabled_at": None, "recovery_remaining": 0}
        return {"enabled": True, "enabled_at": row.enabled_at, "recovery_remaining": len(row.recovery.split())}


def is_enabled(account_id):
    return status(account_id)["enabled"]


def start_setup(account_id):
    """A new pending secret (replacing an unfinished setup) with its otpauth URI and QR code."""
    box = cipher()
    secret = base64.b32encode(secrets.token_bytes(20)).decode()
    with get_session() as db, db.begin():
        account = db.get(Account, account_id)
        row = db.get(AccountMfa, account_id)
        if row is not None and row.enabled:
            raise ValueError(ALREADY_ON)
        row = row or AccountMfa(account_id=account_id)
        row.secret = box.encrypt(secret.encode()).decode()
        row.enabled, row.last_step, row.recovery = False, 0, ""
        row.created_at = datetime.now(timezone.utc)
        db.add(row)
        label = quote(f"EXILENS:{account.email}")
    uri = f"otpauth://totp/{label}?secret={secret}&issuer=EXILENS&algorithm=SHA1&digits={DIGITS}&period={STEP}"
    return {"secret": secret, "uri": uri, "qr_svg": qr_svg(uri)}


def confirm_setup(account_id, code, now=None):
    """Turn two-factor sign-in on once the app shows a correct code; returns the recovery codes (shown once)."""
    now = time.time() if now is None else now
    box = cipher()
    with get_session() as db, db.begin():
        row = db.get(AccountMfa, account_id)
        if row is None:
            raise ValueError(NOT_STARTED)
        if row.enabled:
            raise ValueError(ALREADY_ON)
        step = matching_step(box.decrypt(row.secret.encode()).decode(), code, now, row.last_step)
        if step is None:
            raise ValueError(INVALID_CODE)
        codes, digests = _recovery_codes()
        row.enabled, row.enabled_at, row.last_step, row.recovery = True, datetime.now(timezone.utc), step, digests
    return codes


def _check(db, row, code, now):
    """Accept a fresh TOTP code or an unused recovery code (consumed). Caller commits."""
    step = matching_step(cipher().decrypt(row.secret.encode()).decode(), code, now, row.last_step)
    if step is not None:
        row.last_step = step
        return True
    entered = "".join(str(code or "").lower().split())
    digests = row.recovery.split()
    match = next((d for d in digests if hmac.compare_digest(d, _digest(entered))), None)
    if match is None:
        return False
    digests.remove(match)
    row.recovery = " ".join(digests)
    return True


def _password_ok(account, password):
    return hmac.compare_digest(hash_password(password or "", bytes.fromhex(account.salt)), account.password_hash)


def disable(account_id, password, code, now=None):
    now = time.time() if now is None else now
    with get_session() as db, db.begin():
        account = db.get(Account, account_id)
        row = db.get(AccountMfa, account_id)
        if row is None or not row.enabled:
            raise ValueError(NOT_ON)
        if not _password_ok(account, password):
            raise ValueError(WRONG_PASSWORD)
        if not _check(db, row, code, now):
            raise ValueError(INVALID_CODE)
        db.delete(row)


def new_recovery_codes(account_id, code, now=None):
    now = time.time() if now is None else now
    with get_session() as db, db.begin():
        row = db.get(AccountMfa, account_id)
        if row is None or not row.enabled:
            raise ValueError(NOT_ON)
        if not _check(db, row, code, now):
            raise ValueError(INVALID_CODE)
        codes, row.recovery = _recovery_codes()
    return codes


def open_challenge(account_id, now=None):
    """Called after a correct password; returns the challenge token for the code step."""
    now = int(time.time()) if now is None else int(now)
    token = secrets.token_urlsafe(32)
    with get_session() as db, db.begin():
        db.execute(delete(MfaChallenge).where((MfaChallenge.expires <= now) | (MfaChallenge.account_id == account_id)))
        db.add(MfaChallenge(digest=_digest(token), account_id=account_id, expires=now + CHALLENGE_SECONDS))
    return token


def complete_challenge(token, code, now=None):
    """The account id when the code is right; the challenge is spent on success or after five wrong codes."""
    now = time.time() if now is None else now
    with get_session() as db, db.begin():
        challenge = db.scalar(select(MfaChallenge).where(MfaChallenge.digest == _digest(str(token or "")))
                              .with_for_update())
        if challenge is None or challenge.expires <= now:
            raise ValueError(EXPIRED)
        row = db.get(AccountMfa, challenge.account_id)
        if row is None or not row.enabled:
            db.delete(challenge)
            raise ValueError(EXPIRED)
        if _check(db, row, code, now):
            account_id = challenge.account_id
            db.delete(challenge)
            return account_id
        challenge.attempts += 1
        if challenge.attempts >= CHALLENGE_ATTEMPTS:
            db.delete(challenge)
    raise ValueError(INVALID_CODE)
