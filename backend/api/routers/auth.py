"""Sign-in (with optional two-factor step), registration, session, password change, two-factor setup and sign-out.

Password hashing and login throttling stay in app.workspaces. New passwords are checked against Pwned Passwords
(k-anonymity); a sign-in with a breached password succeeds but requires a password change before anything else.
"""
from __future__ import annotations

import hmac
import secrets
from typing import Literal

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from api import account_security
from api.errors import ApiError
from api.security import (Principal, clear_session_cookie, cookie_name, optional_principal, require_principal,
                          set_session_cookie, start_session, _load_principal)
from app import browser_session, email_flows, google_auth, invitations, legal, mailer, mfa, workspaces
from app.auto_monitoring import is_platform_admin
from app.db import get_session
from app.profile_models import INDUSTRIES, SIZES, CompanyProfile
from app.models import Account

router = APIRouter(prefix="/auth", tags=["auth"])

Industry = Literal["Finance", "Government", "Healthcare", "Education", "Retail", "Technology", "Telecommunications",
                   "Energy", "Manufacturing", "Other"]
Size = Literal["1-10", "11-50", "51-250", "251-1000", "1000+"]
assert set(Industry.__args__) == set(INDUSTRIES) and set(Size.__args__) == set(SIZES)


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class RegisterIn(BaseModel):
    company: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=12, max_length=256)
    domain: str | None = Field(default=None, max_length=253)
    industry: Industry | None = None
    country: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")
    size: Size | None = None
    accept_terms: bool = False
    turnstile_token: str | None = Field(default=None, max_length=2048)


class PasswordIn(BaseModel):
    current: str = Field(min_length=1, max_length=256)
    new: str = Field(min_length=12, max_length=256)


class AccountOut(BaseModel):
    id: int
    email: str
    role: str
    company: str


class SessionOut(BaseModel):
    account: AccountOut
    csrf: str
    must_change_password: bool = False
    email_verified: bool = True
    mfa_setup_required: bool = False
    platform_admin: bool = False
    idle_seconds: int = browser_session.IDLE_SECONDS
    max_seconds: int = browser_session.MAX_SECONDS


def session_out(principal: Principal) -> SessionOut:
    return SessionOut(account=AccountOut(id=principal.account_id, email=principal.email, role=principal.role,
                                         company=principal.company), csrf=principal.csrf,
                      must_change_password=principal.must_change_password,
                      email_verified=principal.email_verified, mfa_setup_required=principal.mfa_setup_required,
                      platform_admin=is_platform_admin(principal.email, principal.account_id))


async def _sign_in(request: Request, response: Response, account_id: int) -> SessionOut:
    token = await run_in_threadpool(start_session, account_id, request.cookies.get(cookie_name(), ""))
    principal = await run_in_threadpool(_load_principal, token)
    if principal is None:
        raise ApiError(401, "Invalid login.")
    set_session_cookie(response, token)
    response.headers["Cache-Control"] = "no-store"
    request.state.audit_principal = principal      # recorded as "Signed in" by the audit middleware
    return session_out(principal)


def _flag_if_breached(account_id: int, password: str) -> None:
    if account_security.breach_count(password):
        with get_session() as db, db.begin():
            account_security.require_change(db, account_id, "breached_password")


@router.post("/login", response_model=SessionOut, summary="Sign in with email and password")
async def login(payload: LoginIn, request: Request, response: Response):
    try:
        account_id = await run_in_threadpool(workspaces.login, payload.email, payload.password)
    except ValueError:
        # One message for unknown accounts, wrong passwords and throttled identities.
        from app import audit
        await run_in_threadpool(audit.failed_sign_in, payload.email)
        raise ApiError(401, "Invalid login.") from None
    await run_in_threadpool(_flag_if_breached, account_id, payload.password)
    if await run_in_threadpool(mfa.is_enabled, account_id):
        # The password was right; a session starts only after the authenticator code (POST /auth/login/mfa).
        challenge = await run_in_threadpool(mfa.open_challenge, account_id)
        return JSONResponse({"mfa_required": True, "challenge": challenge}, status_code=202,
                            headers={"Cache-Control": "no-store"})
    return await _sign_in(request, response, account_id)


class MfaLoginIn(BaseModel):
    challenge: str = Field(min_length=20, max_length=100)
    code: str = Field(min_length=6, max_length=20)


@router.post("/login/mfa", response_model=SessionOut, summary="Finish signing in with an authenticator or recovery code")
async def login_mfa(payload: MfaLoginIn, request: Request, response: Response):
    try:
        account_id = await run_in_threadpool(mfa.complete_challenge, payload.challenge, payload.code)
    except ValueError as exc:
        raise ApiError(401, str(exc)) from None
    return await _sign_in(request, response, account_id)


def _register(payload: RegisterIn, *, google: bool = False) -> int:
    """Create a workspace and its Owner. With `google`, Google already verified the address and there is no password
    to check (a random one is set; the Owner can choose one later with a reset link)."""
    if not payload.accept_terms:
        raise ValueError(legal.REQUIRED)
    domain = None
    if payload.domain:
        domain = workspaces.normalized_asset("Domain", payload.domain)  # validate before creating anything
    if not google:
        account_security.ensure_not_breached(payload.password)
    account_id = workspaces.register(payload.company, payload.email, payload.password)
    legal.record(account_id)
    if not google:
        email_flows.start_verification(account_id)   # only when email is configured; otherwise verified
    with get_session() as db, db.begin():
        company_id = db.get(Account, account_id).company_id
        db.add(CompanyProfile(company_id=company_id, industry=payload.industry, country=payload.country,
                              size=payload.size))
    if domain:
        try:
            workspaces.add_asset(account_id, "Domain", domain, "Critical")
        except ValueError:
            pass  # the workspace exists; the owner can add the domain from Assets
    return account_id


@router.post("/register", response_model=SessionOut, status_code=201,
             summary="Create a workspace with its first Owner account (optional profile and primary domain)")
async def register(payload: RegisterIn, request: Request, response: Response):
    from app import turnstile
    try:
        await run_in_threadpool(turnstile.verify, payload.turnstile_token, request.client.host if request.client else None)
        account_id = await run_in_threadpool(_register, payload)
    except ValueError as exc:
        raise ApiError(400, str(exc)) from None
    return await _sign_in(request, response, account_id)


@router.get("/session", response_model=SessionOut, summary="Current session and CSRF token")
async def session(response: Response, principal: Principal = Depends(require_principal)):
    response.headers["Cache-Control"] = "no-store"
    return session_out(principal)


@router.post("/password", response_model=SessionOut, summary="Change the password; other sessions are revoked")
async def change_password(payload: PasswordIn, request: Request, principal: Principal = Depends(require_principal)):
    try:
        await run_in_threadpool(account_security.change_password, principal.account_id, principal.email,
                                payload.current, payload.new, principal.token)
    except ValueError as exc:
        raise ApiError(400, str(exc)) from None
    refreshed = await run_in_threadpool(_load_principal, principal.token)
    if refreshed is None:
        raise ApiError(401, "Your session has expired. Sign in again.")
    return session_out(refreshed)


@router.post("/logout", status_code=204, summary="Revoke the current session")
async def logout(request: Request, principal: Principal | None = Depends(optional_principal)):
    token = request.cookies.get(cookie_name(), "")
    if principal is not None:
        supplied = request.headers.get("x-csrf-token", "")
        if not supplied or not hmac.compare_digest(supplied, principal.csrf):
            raise ApiError(403, "Security token missing or invalid. Refresh the page.")
        await run_in_threadpool(browser_session.revoke, token)
    response = Response(status_code=204, headers={"Cache-Control": "no-store"})
    clear_session_cookie(response)
    return response


# -- two-factor sign-in ----------------------------------------------------------------------------------------

class CodeIn(BaseModel):
    code: str = Field(min_length=6, max_length=20)


class DisableIn(CodeIn):
    password: str = Field(min_length=1, max_length=256)


def _mfa_out(state):
    return {**state, "enabled_at": state["enabled_at"].isoformat(timespec="seconds") if state["enabled_at"] else None}


@router.get("/mfa", summary="Two-factor sign-in state of the current account")
async def mfa_status(principal: Principal = Depends(require_principal)):
    return _mfa_out(await run_in_threadpool(mfa.status, principal.account_id))


@router.post("/mfa/setup", summary="Start two-factor setup: a new authenticator secret and QR code")
async def mfa_setup(response: Response, principal: Principal = Depends(require_principal)):
    try:
        setup = await run_in_threadpool(mfa.start_setup, principal.account_id)
    except ValueError as exc:
        raise ApiError(400, str(exc)) from None
    response.headers["Cache-Control"] = "no-store"
    return setup


@router.post("/mfa/enable", summary="Turn two-factor sign-in on with a code from the app; returns recovery codes once")
async def mfa_enable(payload: CodeIn, principal: Principal = Depends(require_principal)):
    try:
        codes = await run_in_threadpool(mfa.confirm_setup, principal.account_id, payload.code)
    except ValueError as exc:
        raise ApiError(400, str(exc)) from None
    return {**_mfa_out(await run_in_threadpool(mfa.status, principal.account_id)), "recovery_codes": codes}


@router.post("/mfa/recovery-codes", summary="Replace the recovery codes (needs a current code)")
async def mfa_recovery(payload: CodeIn, principal: Principal = Depends(require_principal)):
    try:
        codes = await run_in_threadpool(mfa.new_recovery_codes, principal.account_id, payload.code)
    except ValueError as exc:
        raise ApiError(400, str(exc)) from None
    return {**_mfa_out(await run_in_threadpool(mfa.status, principal.account_id)), "recovery_codes": codes}


@router.post("/mfa/disable", summary="Turn two-factor sign-in off (needs the password and a current code)")
async def mfa_disable(payload: DisableIn, principal: Principal = Depends(require_principal)):
    try:
        await run_in_threadpool(mfa.disable, principal.account_id, payload.password, payload.code)
    except ValueError as exc:
        raise ApiError(400, str(exc)) from None
    return _mfa_out(await run_in_threadpool(mfa.status, principal.account_id))


# -- email verification and password reset ----------------------------------------------------------------------

class TokenIn(BaseModel):
    token: str = Field(min_length=20, max_length=100)


class ForgotIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    turnstile_token: str | None = Field(default=None, max_length=2048)


class ResetIn(TokenIn):
    new: str = Field(min_length=12, max_length=256)


@router.get("/options", summary="Public sign-in options (email links, Google sign-in, Turnstile site key)")
async def options():
    from app import turnstile
    return {"email": await run_in_threadpool(mailer.configured),
            "google": await run_in_threadpool(google_auth.configured),
            "turnstile_site_key": await run_in_threadpool(turnstile.site_key)}


@router.post("/email/verify", summary="Confirm an email address with the emailed link")
async def verify_email(payload: TokenIn):
    try:
        await run_in_threadpool(email_flows.confirm_email, payload.token)
    except ValueError as exc:
        raise ApiError(400, str(exc)) from None
    return {"verified": True}


@router.post("/email/resend", summary="Send the verification email again (at most once a minute)")
async def resend_email(principal: Principal = Depends(require_principal)):
    try:
        sent = await run_in_threadpool(email_flows.resend_verification, principal.account_id)
    except ValueError as exc:
        raise ApiError(400, str(exc)) from None
    return {"sent": sent}


@router.post("/password/forgot", status_code=202, summary="Email a password reset link (same answer for every address)")
async def forgot_password(payload: ForgotIn, request: Request):
    from app import turnstile
    try:
        await run_in_threadpool(turnstile.verify, payload.turnstile_token, request.client.host if request.client else None)
        await run_in_threadpool(email_flows.request_reset, payload.email)
    except ValueError as exc:
        raise ApiError(400, str(exc)) from None
    return {"sent": True}


@router.post("/password/reset", summary="Choose a new password with an emailed reset link; all sessions end")
async def reset_password(payload: ResetIn):
    try:
        await run_in_threadpool(account_security.reset_password, payload.token, payload.new)
    except ValueError as exc:
        raise ApiError(400, str(exc)) from None
    return {"ok": True}


# -- invitations (public accept page) ---------------------------------------------------------------------------

class AcceptInviteIn(TokenIn):
    password: str = Field(min_length=12, max_length=256)
    accept_terms: bool = False


@router.get("/invitation", summary="The workspace, address and role of an invitation link")
async def invitation(token: str = ""):
    try:
        return await run_in_threadpool(invitations.lookup, token)
    except ValueError as exc:
        raise ApiError(400, str(exc)) from None


def _accept(payload: AcceptInviteIn) -> int:
    if not payload.accept_terms:
        raise ValueError(legal.REQUIRED)
    invitations.lookup(payload.token)                 # a dead link fails before the breach check
    account_security.ensure_not_breached(payload.password)
    return invitations.accept(payload.token, payload.password)


@router.post("/invitation/accept", response_model=SessionOut, status_code=201,
             summary="Accept an invitation with your own password; signs you in")
async def accept_invitation(payload: AcceptInviteIn, request: Request, response: Response):
    try:
        account_id = await run_in_threadpool(_accept, payload)
    except ValueError as exc:
        raise ApiError(400, str(exc)) from None
    return await _sign_in(request, response, account_id)


# -- Google sign-in --------------------------------------------------------------------------------------------

GOOGLE_COOKIE = "exilens-google"
GOOGLE_COOKIE_PATH = "/api/v1/auth/google"


def _back_to_login(error: str = "google") -> RedirectResponse:
    response = RedirectResponse(f"/login?error={error}", status_code=303)
    response.delete_cookie(GOOGLE_COOKIE, path=GOOGLE_COOKIE_PATH)
    return response


@router.get("/google/start", summary="Start signing in with Google (redirects to Google)")
async def google_start():
    try:
        url, browser = await run_in_threadpool(google_auth.start)
    except ValueError:
        return _back_to_login("google_unavailable")
    response = RedirectResponse(url, status_code=303)
    # Binds the sign-in to this browser. Lax so it comes back with Google's top-level redirect to the callback.
    response.set_cookie(GOOGLE_COOKIE, browser, max_age=google_auth.STATE_SECONDS, path=GOOGLE_COOKIE_PATH,
                        secure=browser_session.secure_cookie(), httponly=True, samesite="lax")
    return response


@router.get("/google/callback", summary="Google redirects here after sign-in")
async def google_callback(request: Request, code: str = "", state: str = "", error: str = ""):
    if error or not code or not state:
        return _back_to_login()
    try:
        email = await run_in_threadpool(google_auth.finish, code, state, request.cookies.get(GOOGLE_COOKIE, ""))
    except ValueError:
        return _back_to_login()
    account_id, removed = await run_in_threadpool(google_auth.account_for, email)
    if removed:
        return _back_to_login()
    if account_id is None:
        token = await run_in_threadpool(google_auth.start_signup, email)
        response = RedirectResponse(f"/register/google#token={token}", status_code=303)
    elif await run_in_threadpool(mfa.is_enabled, account_id):
        challenge = await run_in_threadpool(mfa.open_challenge, account_id)
        response = RedirectResponse(f"/login#mfa={challenge}", status_code=303)   # the fragment never reaches a server
    else:
        await run_in_threadpool(email_flows.confirm_by_provider, account_id)
        token = await run_in_threadpool(start_session, account_id, request.cookies.get(cookie_name(), ""))
        response = RedirectResponse("/overview", status_code=303)
        set_session_cookie(response, token)
    response.delete_cookie(GOOGLE_COOKIE, path=GOOGLE_COOKIE_PATH)
    response.headers["Cache-Control"] = "no-store"
    return response


class GoogleSignupIn(BaseModel):
    token: str = Field(min_length=20, max_length=100)
    company: str = Field(min_length=1, max_length=120)
    domain: str | None = Field(default=None, max_length=253)
    industry: Industry | None = None
    country: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")
    size: Size | None = None
    accept_terms: bool = False


@router.get("/google/signup", summary="The Google address waiting for a new workspace")
async def google_signup(token: str = ""):
    try:
        return {"email": await run_in_threadpool(google_auth.signup_email, token)}
    except ValueError as exc:
        raise ApiError(400, str(exc)) from None


def _google_register(payload: GoogleSignupIn) -> int:
    if not payload.accept_terms:
        raise ValueError(legal.REQUIRED)
    email = google_auth.signup_email(payload.token, consume=True)
    return _register(RegisterIn(company=payload.company, email=email, password=secrets.token_urlsafe(32),
                                domain=payload.domain, industry=payload.industry, country=payload.country,
                                size=payload.size, accept_terms=True), google=True)


@router.post("/google/signup", response_model=SessionOut, status_code=201,
             summary="Create a workspace for a Google-verified address")
async def google_complete(payload: GoogleSignupIn, request: Request, response: Response):
    try:
        account_id = await run_in_threadpool(_google_register, payload)
    except ValueError as exc:
        raise ApiError(400, str(exc)) from None
    return await _sign_in(request, response, account_id)


# -- changing the email address ---------------------------------------------------------------------------------

class EmailChangeIn(BaseModel):
    password: str = Field(min_length=1, max_length=256)
    new_email: str = Field(min_length=3, max_length=254)


def _pending_out(pending):
    from datetime import datetime, timezone
    if pending is None:
        return {"pending": None}
    return {"pending": {"new_email": pending["new_email"],
                        "expires": datetime.fromtimestamp(pending["expires"], timezone.utc).isoformat(timespec="seconds")}}


@router.get("/email/change", summary="A pending change of the account's email address")
async def email_change_status(principal: Principal = Depends(require_principal)):
    return _pending_out(await run_in_threadpool(email_flows.pending_email_change, principal.account_id))


@router.post("/email/change", summary="Send a confirmation link to a new email address (needs the current password)")
async def email_change(payload: EmailChangeIn, principal: Principal = Depends(require_principal)):
    try:
        await run_in_threadpool(email_flows.request_email_change, principal.account_id, payload.password,
                                payload.new_email)
    except ValueError as exc:
        raise ApiError(400, str(exc)) from None
    return _pending_out(await run_in_threadpool(email_flows.pending_email_change, principal.account_id))


@router.post("/email/change/confirm", summary="Confirm the new address with the emailed link; every session ends")
async def email_change_confirm(payload: TokenIn):
    try:
        email = await run_in_threadpool(email_flows.confirm_email_change, payload.token)
    except ValueError as exc:
        raise ApiError(400, str(exc)) from None
    return {"email": email}
