"""Additive tables for release 1.26: asset ownership, the software inventory with the CISA KEV and FIRST EPSS caches,
workspace MISP feeds and the workspace's own Discord bot.

New tables only (created by `Base.metadata.create_all` in `db.init_db`), so existing databases need no migration and
nothing existing is altered. Workspace rows are scoped through `company_id`; the KEV, EPSS and phishing caches are
public data shared by every workspace. Credentials (a MISP API key, a Discord bot token) are stored encrypted with
the platform key and never returned to the browser.
"""
from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.context_models import utc_now
from app.models import Base


class AssetOwner(Base):
    """The team (and optionally a contact) responsible for an asset: who acts when it is exposed."""
    __tablename__ = "asset_owners"
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id"), primary_key=True)
    team: Mapped[str] = mapped_column(String(80))
    contact: Mapped[str | None] = mapped_column(String(254))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class SoftwareItem(Base):
    """A product the workspace runs (vendor, product, optional version), matched against the CISA KEV catalog.

    Entered by the workspace Owner; EXILENS never scans systems to build it."""
    __tablename__ = "software_inventory"
    __table_args__ = (UniqueConstraint("company_id", "vendor_key", "product_key", "version"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    asset_id: Mapped[int | None] = mapped_column(ForeignKey("assets.id"))     # optional: the system it runs on
    vendor: Mapped[str] = mapped_column(String(80))
    product: Mapped[str] = mapped_column(String(120))
    version: Mapped[str] = mapped_column(String(40), default="")
    vendor_key: Mapped[str] = mapped_column(String(80), index=True)
    product_key: Mapped[str] = mapped_column(String(120), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class KevEntry(Base):
    """One entry of the CISA Known Exploited Vulnerabilities catalog (public, refreshed daily)."""
    __tablename__ = "kev_catalog"
    cve: Mapped[str] = mapped_column(String(24), primary_key=True)
    vendor: Mapped[str] = mapped_column(String(120))
    product: Mapped[str] = mapped_column(String(160))
    vendor_key: Mapped[str] = mapped_column(String(120), index=True)
    product_key: Mapped[str] = mapped_column(String(160), index=True)
    name: Mapped[str] = mapped_column(String(250))
    date_added: Mapped[str] = mapped_column(String(10))
    due_date: Mapped[str | None] = mapped_column(String(10))
    ransomware: Mapped[str] = mapped_column(String(16), default="Unknown")
    action: Mapped[str] = mapped_column(String(500), default="")


class EpssScore(Base):
    """FIRST EPSS probability of exploitation in the next 30 days, for a CVE in the KEV catalog."""
    __tablename__ = "epss_scores"
    cve: Mapped[str] = mapped_column(String(24), primary_key=True)
    epss: Mapped[float] = mapped_column(Float)
    percentile: Mapped[float] = mapped_column(Float)
    scored_on: Mapped[str] = mapped_column(String(10))


class MispFeed(Base):
    """A MISP instance or feed the workspace Owner connected (their own threat-intelligence platform)."""
    __tablename__ = "misp_feeds"
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), primary_key=True)
    url: Mapped[str] = mapped_column(String(300))
    credential: Mapped[str | None] = mapped_column(Text)            # encrypted MISP API key (optional for a feed)
    enabled: Mapped[bool] = mapped_column(default=True)
    last_checked: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_status: Mapped[str | None] = mapped_column(String(120))
    since: Mapped[int] = mapped_column(Integer, default=0)          # last attribute timestamp read


class DiscordConnector(Base):
    """The workspace's own Discord server, read through a bot its Owner created and invited (encrypted token)."""
    __tablename__ = "discord_connectors"
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), primary_key=True)
    credential: Mapped[str] = mapped_column(Text)                   # encrypted bot token
    channels: Mapped[str] = mapped_column(String(600))              # comma-separated channel IDs
    enabled: Mapped[bool] = mapped_column(default=True)
    cursors: Mapped[str] = mapped_column(Text, default="{}")        # channel ID -> last message ID read (JSON)
    last_checked: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_status: Mapped[str | None] = mapped_column(String(120))
