"""Session cookies, CSRF and the authenticated-account dependency.

Sessions reuse the existing revocable server-side session table (`app.browser_session`): the browser
holds only an opaque random token in an HttpOnly, SameSite=Strict cookie; the database stores its
SHA-256 digest with idle (20 min) and absolute (8 h) expiry. Login rotates any previous session.

CSRF: every state-changing request (POST/PUT/PATCH/DELETE) must
  * come from an allowed Origin (or same-origin fetch metadata) and
  * when authenticated, carry `X-CSRF-Token` equal to a value derived from the session token. The value is
    returned in the JSON body of /auth/session and /auth/login, kept in memory by the SPA and never stored
    in localStorage. A cross-site page cannot read it.
"""
from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass

from fastapi import Depends, Request
from starlette.concurrency import run_in_threadpool

from api.config import api_settings
from api.errors import ApiError
from app import browser_session
from app.db import get_session
from app.models import Account, Company
from app.account_models import AccountMfa, EmailVerification, WorkspaceSecurityPolicy
from app.profile_models import AccountSecurity

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
# Reachable while a password change is required; everything else answers 403 until it is done.
PASSWORD_CHANGE_PATHS = ("/api/v1/auth/session", "/api/v1/auth/password", "/api/v1/auth/logout",
                         "/api/v1/exposure/password-range/")
# Reachable before the account's email address is verified.
VERIFY_PATHS = ("/api/v1/auth/session", "/api/v1/auth/logout", "/api/v1/auth/email/")
VERIFY_REQUIRED = "Verify your email address to continue."
# Reachable while the workspace requires two-factor sign-in and the account has not set it up yet.
MFA_SETUP_PATHS = ("/api/v1/auth/session", "/api/v1/auth/logout", "/api/v1/auth/mfa", "/api/v1/auth/password",
                   "/api/v1/exposure/password-range/")
MFA_SETUP_REQUIRED = "Your workspace requires two-factor sign-in. Set it up to continue."
CSRF_HEADER = "x-csrf-token"


def cookie_name() -> str:
    return browser_session.cookie_name()


def csrf_for(token: str) -> str:
    return hashlib.sha256(b"exilens-csrf:" + token.encode("ascii", "ignore")).hexdigest()


def start_session(account_id: int, old_cookie: str) -> str:
    """Create a new server-side session, revoking the previous one (fixation protection)."""
    grant = browser_session.issue_grant(account_id)
    token = browser_session.exchange_grant(grant, old_cookie or "")
    if token is None:
        raise ApiError(401, "Invalid login.")
    return token


def set_session_cookie(response, token: str) -> None:
    response.set_cookie(cookie_name(), token, max_age=browser_session.MAX_SECONDS, path="/",
                        secure=browser_session.secure_cookie(), httponly=True, samesite="strict")


def clear_session_cookie(response) -> None:
    response.delete_cookie(cookie_name(), path="/", secure=browser_session.secure_cookie(),
                           httponly=True, samesite="strict")


def origin_allowed(request: Request) -> bool:
    origin = request.headers.get("origin")
    if origin is None:
        # Browsers always send Origin on cross-origin state-changing fetches. Without one, accept only
        # explicit same-origin fetch metadata or non-browser clients that send no fetch metadata at all.
        site = request.headers.get("sec-fetch-site")
        return site in (None, "same-origin", "none")
    allowed = set(api_settings().allowed_origins)
    host = request.headers.get("host", "")
    allowed.add(f"{request.url.scheme}://{host}")
    return origin in allowed


@dataclass(frozen=True)
class Principal:
    account_id: int
    company_id: int
    company: str
    email: str
    role: str
    token: str
    must_change_password: bool = False
    email_verified: bool = True
    mfa_setup_required: bool = False

    @property
    def is_owner(self) -> bool:
        return self.role == "Owner"

    @property
    def csrf(self) -> str:
        return csrf_for(self.token)


def _load_principal(token: str) -> Principal | None:
    account_id = browser_session.current_account(token)
    if account_id is None:
        return None
    with get_session() as db:
        account = db.get(Account, account_id)
        if account is None or account.role == "Removed":
            return None
        company = db.get(Company, account.company_id)
        security = db.get(AccountSecurity, account.id)
        verification = db.get(EmailVerification, account.id)
        policy = db.get(WorkspaceSecurityPolicy, account.company_id)
        second_factor = db.get(AccountMfa, account.id)
        return Principal(account.id, account.company_id, company.name if company else "", account.email,
                         account.role, token, bool(security and security.must_change_password),
                         verification is None or verification.verified_at is not None,
                         bool(policy and policy.require_mfa) and not (second_factor and second_factor.enabled))


async def optional_principal(request: Request) -> Principal | None:
    token = request.cookies.get(cookie_name(), "")
    if not token:
        return None
    return await run_in_threadpool(_load_principal, token)


async def require_principal(request: Request, principal: Principal | None = Depends(optional_principal)) -> Principal:
    if principal is None:
        raise ApiError(401, "Your session has expired. Sign in again.")
    if request.method not in SAFE_METHODS:
        supplied = request.headers.get(CSRF_HEADER, "")
        if not supplied or not hmac.compare_digest(supplied, principal.csrf):
            raise ApiError(403, "Security token missing or invalid. Refresh the page.")
    if principal.must_change_password and not request.url.path.startswith(PASSWORD_CHANGE_PATHS):
        raise ApiError(403, "Change your password to continue.")
    if not principal.email_verified and not request.url.path.startswith(VERIFY_PATHS):
        raise ApiError(403, VERIFY_REQUIRED)
    if principal.mfa_setup_required and not request.url.path.startswith(MFA_SETUP_PATHS):
        raise ApiError(403, MFA_SETUP_REQUIRED)
    request.state.audit_principal = principal  # the audit middleware records successful changes by this account
    return principal


async def require_owner(principal: Principal = Depends(require_principal)) -> Principal:
    if not principal.is_owner:
        raise ApiError(403, "Access denied.")
    return principal
