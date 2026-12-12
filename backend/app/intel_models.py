"""Additive tables for the intelligence expansion (release 1.24): document similarity fingerprints, exposure clusters
and source health events.

New tables only (created by `Base.metadata.create_all` in `db.init_db`), so existing databases need no migration and
nothing existing is altered. Every row is scoped to a workspace through `company_id` or an asset of the workspace.
"""
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.context_models import utc_now
from app.models import Base


class DocumentFingerprint(Base):
    """One keyed shingle fingerprint of a registered document (app.doc_fingerprint).

    `digest` is HMAC-SHA256(workspace key, SHA-256 of a normalised five-word shingle), truncated to 128 bits: without
    the server-side key it cannot be tested against a dictionary, and the document text itself is never sent or stored.
    """
    __tablename__ = "document_fingerprints"
    __table_args__ = (UniqueConstraint("asset_id", "digest"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id"), index=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    digest: Mapped[str] = mapped_column(String(32), index=True)


class DocumentProfile(Base):
    """Size of a registered document's fingerprint set, so a match can be expressed as a share of the document."""
    __tablename__ = "document_profiles"
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id"), primary_key=True)
    shingles: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class ExposureCluster(Base):
    """Findings of one workspace that describe the same exposed indicator across sources (app.correlation)."""
    __tablename__ = "exposure_clusters"
    __table_args__ = (UniqueConstraint("company_id", "key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    key: Mapped[str] = mapped_column(String(64))            # SHA-256 of entity type + entity digest; no plaintext
    entity_type: Mapped[str] = mapped_column(String(32))
    entity_masked: Mapped[str] = mapped_column(String(256))
    status: Mapped[str] = mapped_column(String(16), default="Open")   # Open, Confirmed, Rejected
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("workspace_accounts.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class ClusterMember(Base):
    __tablename__ = "exposure_cluster_members"
    __table_args__ = (UniqueConstraint("cluster_id", "finding_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    cluster_id: Mapped[int] = mapped_column(ForeignKey("exposure_clusters.id"), index=True)
    finding_id: Mapped[int] = mapped_column(ForeignKey("findings.id"), index=True)


class SourceHealthEvent(Base):
    """One finished run of an automatic job: outcome, duration and error class (app.source_health)."""
    __tablename__ = "source_health_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    job: Mapped[str] = mapped_column(String(96), index=True)
    source: Mapped[str] = mapped_column(String(40), index=True)
    ok: Mapped[bool] = mapped_column()
    duration_ms: Mapped[int] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(String(200))
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
