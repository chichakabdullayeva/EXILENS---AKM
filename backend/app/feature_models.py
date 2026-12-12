"""Additive tables for release 1.20 (canary addresses, audit log, attack surface, operations).

New tables only (created by `Base.metadata.create_all`), so existing databases need no migration.
"""
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.context_models import utc_now
from app.models import Base


class CanaryLabel(Base):
    """Who a canary (honeytoken) address was given to. The address itself is the asset's value."""
    __tablename__ = "canary_labels"
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id"), primary_key=True)
    given_to: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class AuditEvent(Base):
    """One change made through the API (or a sign-in). Request bodies are never recorded."""
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id"), index=True)  # None: platform event
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("workspace_accounts.id"))
    action: Mapped[str] = mapped_column(String(80))
    target: Mapped[str] = mapped_column(String(160), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)


class EmailPosture(Base):
    """The latest email security posture (SPF, DMARC, MTA-STS, TLS-RPT, DKIM) of a verified domain, as JSON."""
    __tablename__ = "email_posture"
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id"), primary_key=True)
    result: Mapped[str] = mapped_column(Text)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class Subdomain(Base):
    """A hostname under a verified domain, seen in Certificate Transparency logs."""
    __tablename__ = "subdomains"
    __table_args__ = (UniqueConstraint("asset_id", "name"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id"), index=True)
    name: Mapped[str] = mapped_column(String(253))
    first_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    cname: Mapped[str | None] = mapped_column(String(253))
    addresses: Mapped[str | None] = mapped_column(String(300))
    takeover: Mapped[str | None] = mapped_column(String(80))       # the service an unclaimed CNAME points to
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LookalikeDomain(Base):
    """A registered domain that imitates a verified domain (typo, homoglyph, other TLD, added word)."""
    __tablename__ = "lookalike_domains"
    __table_args__ = (UniqueConstraint("asset_id", "name"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id"), index=True)
    name: Mapped[str] = mapped_column(String(253))
    technique: Mapped[str] = mapped_column(String(32))
    addresses: Mapped[str | None] = mapped_column(String(300))
    mx: Mapped[bool] = mapped_column(Boolean, default=False)
    first_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class WorkspaceNtfy(Base):
    """A workspace's ntfy push topic (phone and desktop notifications). The topic URL is stored encrypted."""
    __tablename__ = "workspace_ntfy"
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), primary_key=True)
    url: Mapped[str] = mapped_column(Text)
    host: Mapped[str] = mapped_column(String(253))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    last_status: Mapped[str | None] = mapped_column(String(16))
    last_error: Mapped[str | None] = mapped_column(String(160))
    last_sent: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class JobError(Base):
    """The last error of an automatic job that is currently failing (cleared when it succeeds again)."""
    __tablename__ = "job_errors"
    key: Mapped[str] = mapped_column(String(96), primary_key=True)
    error: Mapped[str] = mapped_column(String(200))
    failed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class OpsAlert(Base):
    """An operations alert already sent to the platform administrators (so each problem is reported once)."""
    __tablename__ = "ops_alerts"
    key: Mapped[str] = mapped_column(String(96), primary_key=True)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
