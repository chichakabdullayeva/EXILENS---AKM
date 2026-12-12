"""Additive table for the platform-managed source catalog used by automatic monitoring.

Catalog sources are shared public sources (Telegram channels or groups, forum feeds) that EXILENS reads once per
cycle and matches against every workspace's verified domains, so customers do not configure sources one by one.
New table only: `Base.metadata.create_all` creates it and existing databases need no migration.
"""
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.context_models import utc_now
from app.models import Base


class CatalogSource(Base):
    __tablename__ = "catalog_sources"
    __table_args__ = (UniqueConstraint("source", "location"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(20))
    location: Mapped[str] = mapped_column(String(300))
    label: Mapped[str] = mapped_column(String(80))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    # Telegram: highest message id read, and the resolved peer so the username is not re-resolved every cycle.
    cursor: Mapped[int | None] = mapped_column(BigInteger)
    peer_id: Mapped[int | None] = mapped_column(BigInteger)
    peer_hash: Mapped[int | None] = mapped_column(BigInteger)
    last_checked: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_status: Mapped[str | None] = mapped_column(String(16))
    last_error: Mapped[str | None] = mapped_column(String(120))
    last_findings: Mapped[int | None] = mapped_column()
