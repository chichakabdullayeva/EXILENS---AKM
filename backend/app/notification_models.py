"""Additive tables for workspace webhooks and the weekly exposure report.

New tables only (created by `Base.metadata.create_all`), so existing databases need no migration.
"""
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.context_models import utc_now
from app.models import Base


class WorkspaceWebhook(Base):
    """One HTTPS webhook per workspace. The URL and the signing secret are stored encrypted (Fernet)."""
    __tablename__ = "workspace_webhooks"
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), primary_key=True)
    url: Mapped[str] = mapped_column(Text)
    secret: Mapped[str] = mapped_column(Text)
    host: Mapped[str] = mapped_column(String(253))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    last_status: Mapped[str | None] = mapped_column(String(16))
    last_error: Mapped[str | None] = mapped_column(String(160))
    last_sent: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WeeklyReport(Base):
    """Weekly exposure report settings and the last delivery per workspace."""
    __tablename__ = "weekly_reports"
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    webhook: Mapped[bool] = mapped_column(Boolean, default=True)
    telegram: Mapped[bool] = mapped_column(Boolean, default=True)
    enabled_at: Mapped[int] = mapped_column(BigInteger, default=0)
    last_sent: Mapped[int] = mapped_column(BigInteger, default=0)
    last_status: Mapped[str | None] = mapped_column(String(16))
    last_error: Mapped[str | None] = mapped_column(String(160))
