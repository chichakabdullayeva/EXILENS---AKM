"""Additive tables for platform-wide settings and discovered Telegram channels.

New tables only (created by `Base.metadata.create_all`), so existing databases need no migration.
"""
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.context_models import utc_now
from app.models import Base


class PlatformSetting(Base):
    """One platform-wide setting. Secret values (provider API keys) are stored encrypted."""
    __tablename__ = "platform_settings"
    name: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
    secret: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class CatalogSuggestion(Base):
    """A public Telegram channel or group found by keyword discovery, waiting for (or past) a catalog decision."""
    __tablename__ = "catalog_suggestions"
    id: Mapped[int] = mapped_column(primary_key=True)
    location: Mapped[str] = mapped_column(String(300), unique=True)
    title: Mapped[str] = mapped_column(String(120))
    keyword: Mapped[str] = mapped_column(String(60))
    members: Mapped[int | None] = mapped_column()
    status: Mapped[str] = mapped_column(String(12), default="Pending")  # Pending, Added, Dismissed
    found_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class PlatformAdmin(Base):
    """A platform administrator, tied to the account (so it survives an email change)."""
    __tablename__ = "platform_admins"
    account_id: Mapped[int] = mapped_column(ForeignKey("workspace_accounts.id"), primary_key=True)
    added_by: Mapped[int | None] = mapped_column(ForeignKey("workspace_accounts.id"))
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
