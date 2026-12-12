"""Sign in with Google (OpenID Connect, authorization code flow with PKCE).

* The client id and secret are set in Settings -> Platform (or GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET); the redirect
  URI is always the configured site address + /api/v1/auth/google/callback, never derived from the request.
* `state` is single use, expires after 10 minutes and is bound to the browser that started the sign-in through a
  separate cookie, so a sign-in started elsewhere cannot be completed in the victim's browser (login CSRF).
* The ID token is verified against Google's published keys: signature (RS256), issuer, audience, expiry, nonce and a
  verified email address.
* A Google sign-in replaces the password step only: an account with two-factor sign-in still has to enter a code.
"""
import base64
import hashlib
import secrets
import time
from urllib.parse import urlencode

import requests
from joserfc import jwt
from joserfc.errors import JoseError
from joserfc.jwk import KeySet
from sqlalchemy import delete, select

from app import mailer, platform_settings
from app.account_models import GoogleSignup, OAuthState
from app.db import get_session
from app.models import Account
from app.workspaces import REMOVED, email_address

AUTHORIZE = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN = "https://oauth2.googleapis.com/token"
CERTS = "https://www.googleapis.com/oauth2/v3/certs"
ISSUERS = ["https://accounts.google.com", "accounts.google.com"]
STATE_SECONDS = 600
SIGNUP_SECONDS = 900
FAILED = "Google sign-in did not complete. Try again."
EXPIRED = "This Google sign-up expired. Start again."


def _digest(value):
    return hashlib.sha256(str(value or "").encode()).hexdigest()


def client():
    return platform_settings.get("google_client_id").strip(), platform_settings.get("google_client_secret").strip()


def configured():
    client_id, secret = client()
    return bool(client_id and secret and mailer.public_url())


def redirect_uri():
    return f"{mailer.public_url()}/api/v1/auth/google/callback"


def start(now=None):
    """Return (Google authorization URL, browser binding token for a cookie)."""
    if not configured():
        raise ValueError("Google sign-in is not configured on this server.")
    now = int(time.time()) if now is None else now
    state, browser, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32), secrets.token_urlsafe(24)
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    with get_session() as db, db.begin():
        db.execute(delete(OAuthState).where(OAuthState.expires <= now))
        db.add(OAuthState(digest=_digest(state), browser=_digest(browser), nonce=nonce, verifier=verifier,
                          expires=now + STATE_SECONDS))
    query = {"client_id": client()[0], "redirect_uri": redirect_uri(), "response_type": "code",
             "scope": "openid email profile", "state": state, "nonce": nonce, "code_challenge": challenge,
             "code_challenge_method": "S256", "prompt": "select_account"}
    return f"{AUTHORIZE}?{urlencode(query)}", browser


def _exchange(code, verifier):
    client_id, secret = client()
    reply = requests.post(TOKEN, data={"code": code, "client_id": client_id, "client_secret": secret,
                                       "redirect_uri": redirect_uri(), "grant_type": "authorization_code",
                                       "code_verifier": verifier}, timeout=10, allow_redirects=False)
    if reply.status_code != 200:
        raise ValueError(FAILED)
    token = reply.json().get("id_token")
    if not isinstance(token, str):
        raise ValueError(FAILED)
    return token


def _keys():
    reply = requests.get(CERTS, timeout=10, allow_redirects=False)
    if reply.status_code != 200:
        raise ValueError(FAILED)
    return reply.json()


def finish(code, state, browser, *, exchange=None, keys=None, now=None):
    """Verify the callback and return the Google account's verified email address."""
    now = int(time.time()) if now is None else now
    with get_session() as db, db.begin():
        row = db.get(OAuthState, _digest(state))
        if row is not None:
            db.delete(row)                                    # single use, whatever happens next
    if row is None or row.expires <= now or not browser or row.browser != _digest(browser) or not code:
        raise ValueError(FAILED)
    try:
        token = (exchange or _exchange)(code, row.verifier)
        decoded = jwt.decode(token, KeySet.import_key_set((keys or _keys)()), algorithms=["RS256"])
        jwt.JWTClaimsRegistry(now=now, leeway=60, iss={"essential": True, "values": ISSUERS},
                              aud={"essential": True, "value": client()[0]},
                              nonce={"essential": True, "value": row.nonce},
                              exp={"essential": True}).validate(decoded.claims)
    except (JoseError, ValueError, KeyError, TypeError, requests.RequestException):
        raise ValueError(FAILED) from None
    claims = decoded.claims
    if claims.get("email_verified") is not True or not isinstance(claims.get("email"), str):
        raise ValueError(FAILED)
    try:
        return email_address(claims["email"])
    except ValueError:
        raise ValueError(FAILED) from None


def account_for(email):
    """(account id or None, removed?) for a verified Google address."""
    with get_session() as db:
        account = db.scalar(select(Account).where(Account.email == email))
        if account is None:
            return None, False
        return account.id, account.role == REMOVED


def start_signup(email, now=None):
    now = int(time.time()) if now is None else now
    token = secrets.token_urlsafe(32)
    with get_session() as db, db.begin():
        db.execute(delete(GoogleSignup).where((GoogleSignup.expires <= now) | (GoogleSignup.email == email)))
        db.add(GoogleSignup(digest=_digest(token), email=email, expires=now + SIGNUP_SECONDS))
    return token


def signup_email(token, now=None, *, consume=False):
    now = int(time.time()) if now is None else now
    with get_session() as db, db.begin():
        row = db.get(GoogleSignup, _digest(token))
        if row is None or row.expires <= now:
            raise ValueError(EXPIRED)
        email = row.email
        if consume:
            db.delete(row)
    return email
