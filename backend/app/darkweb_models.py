"""Additive tables for dark-web intelligence (created by init_db; nothing existing is altered)."""
from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base


def _now():
    return datetime.now(timezone.utc)


class DarkwebSighting(Base):
    """One observation of a monitored organisation on a dark-web source, kept separate from its risk score.

    The key is a stable fingerprint of the source, the source URL, the asset and the normalized evidence, so collecting
    the same observation again only moves `last_seen` forward instead of creating a duplicate."""
    __tablename__ = "darkweb_sightings"
    fingerprint: Mapped[str] = mapped_column(String(64), primary_key=True)
    finding_id: Mapped[int | None] = mapped_column(ForeignKey("findings.id", ondelete="CASCADE"), index=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id", ondelete="CASCADE"), index=True)
    source_type: Mapped[str] = mapped_column(String(32))
    source_name: Mapped[str] = mapped_column(String(128))
    source_url: Mapped[str] = mapped_column(String(1024))
    matched: Mapped[str] = mapped_column(String(254))          # the domain or name that matched
    match_kind: Mapped[str] = mapped_column(String(16))        # domain, name, domain+name or phrase
    confidence: Mapped[str] = mapped_column(String(8))         # LOW, MEDIUM or HIGH (never the risk score)
    discovered: Mapped[str] = mapped_column(String(32), default="")   # the date the source gives, as written
    details: Mapped[str] = mapped_column(Text, default="{}")   # sanitized JSON metadata (group, country, ...)
    first_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class OnionSource(Base):
    """The latest fetch of each allowlisted onion page (for the admin console; no page content is kept)."""
    __tablename__ = "onion_sources"
    url: Mapped[str] = mapped_column(String(300), primary_key=True)
    last_checked: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_success: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(12), default="")      # OK or Failed
    error: Mapped[str] = mapped_column(String(200), default="")
    title: Mapped[str] = mapped_column(String(200), default="")
    size: Mapped[int] = mapped_column(Integer, default=0)
    digest: Mapped[str] = mapped_column(String(64), default="")
