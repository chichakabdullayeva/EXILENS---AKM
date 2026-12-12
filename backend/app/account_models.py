"""Additive tables for two-factor sign-in, legal consent, email verification and password reset.

New tables only (created by `Base.metadata.create_all`), so existing databases need no migration.
"""
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.context_models import utc_now
from app.models import Base


class AccountMfa(Base):
    """An authenticator-app (TOTP) secret, stored encrypted, and the SHA-256 digests of unused recovery codes."""
    __tablename__ = "account_mfa"
    account_id: Mapped[int] = mapped_column(ForeignKey("workspace_accounts.id"), primary_key=True)
    secret: Mapped[str] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    enabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_step: Mapped[int] = mapped_column(BigInteger, default=0)   # a code is accepted once
    recovery: Mapped[str] = mapped_column(Text, default="")         # space-separated SHA-256 digests


class MfaChallenge(Base):
    """A password that was correct for an account with two-factor sign-in, waiting for its code (5 minutes)."""
    __tablename__ = "mfa_challenges"
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("workspace_accounts.id"), index=True)
    expires: Mapped[int] = mapped_column(BigInteger)
    attempts: Mapped[int] = mapped_column(Integer, default=0)


class LegalAcceptance(Base):
    """The Terms of Service and Privacy Policy version an account accepted, and when."""
    __tablename__ = "legal_acceptance"
    account_id: Mapped[int] = mapped_column(ForeignKey("workspace_accounts.id"), primary_key=True)
    version: Mapped[str] = mapped_column(String(20))
    accepted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class EmailVerification(Base):
    """Created at registration when email is configured. No row means the account predates verification (verified)."""
    __tablename__ = "email_verifications"
    account_id: Mapped[int] = mapped_column(ForeignKey("workspace_accounts.id"), primary_key=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    token_digest: Mapped[str | None] = mapped_column(String(64), index=True)
    expires: Mapped[int] = mapped_column(BigInteger, default=0)
    sent_at: Mapped[int] = mapped_column(BigInteger, default=0)


class PasswordReset(Base):
    """A one-hour, single-use password reset link (only its SHA-256 digest is stored)."""
    __tablename__ = "password_resets"
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("workspace_accounts.id"), index=True)
    expires: Mapped[int] = mapped_column(BigInteger)
    created: Mapped[int] = mapped_column(BigInteger)


class Invitation(Base):
    """A 7-day emailed invitation to join a workspace (only the token's SHA-256 is stored)."""
    __tablename__ = "workspace_invitations"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    email: Mapped[str] = mapped_column(String(254))
    role: Mapped[str] = mapped_column(String(16))
    token_digest: Mapped[str] = mapped_column(String(64), unique=True)
    invited_by: Mapped[int] = mapped_column(ForeignKey("workspace_accounts.id"))
    created: Mapped[int] = mapped_column(BigInteger)
    expires: Mapped[int] = mapped_column(BigInteger)


class WorkspaceSecurityPolicy(Base):
    """Workspace-wide sign-in requirements set by an Owner."""
    __tablename__ = "workspace_security_policy"
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), primary_key=True)
    require_mfa: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class OAuthState(Base):
    """A pending Google sign-in (10 minutes): digests of the state and of the browser binding, plus nonce and PKCE."""
    __tablename__ = "oauth_states"
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    browser: Mapped[str] = mapped_column(String(64))
    nonce: Mapped[str] = mapped_column(String(64))
    verifier: Mapped[str] = mapped_column(String(128))
    expires: Mapped[int] = mapped_column(BigInteger)


class GoogleSignup(Base):
    """A verified Google address without an account, waiting for a workspace name and consent (15 minutes)."""
    __tablename__ = "google_signups"
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    email: Mapped[str] = mapped_column(String(254))
    expires: Mapped[int] = mapped_column(BigInteger)


class EmailChange(Base):
    """A requested new address, confirmed by a 24-hour single-use link sent to that address."""
    __tablename__ = "email_changes"
    account_id: Mapped[int] = mapped_column(ForeignKey("workspace_accounts.id"), primary_key=True)
    new_email: Mapped[str] = mapped_column(String(254))
    token_digest: Mapped[str] = mapped_column(String(64), unique=True)
    created: Mapped[int] = mapped_column(BigInteger)
    expires: Mapped[int] = mapped_column(BigInteger)
