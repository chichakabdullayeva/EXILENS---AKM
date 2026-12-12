from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base


def utc_now():
    return datetime.now(timezone.utc)


class Evidence(Base):
    __tablename__ = "finding_evidence"
    id: Mapped[int] = mapped_column(primary_key=True)
    finding_id: Mapped[int] = mapped_column(ForeignKey("findings.id"), index=True)
    observation_id: Mapped[int | None] = mapped_column(ForeignKey("observations.id"))
    affected_id: Mapped[int | None] = mapped_column(ForeignKey("assets.id"))
    visibility: Mapped[str] = mapped_column(String(16))
    validity: Mapped[str] = mapped_column(String(16))
    environment: Mapped[str] = mapped_column(String(16))
    origin: Mapped[str] = mapped_column(String(32))
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class Policy(Base):
    __tablename__ = "category_policy"
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), primary_key=True)
    category: Mapped[str] = mapped_column(String(40), primary_key=True)
    revision: Mapped[int] = mapped_column(primary_key=True)
    priority: Mapped[str] = mapped_column(String(12))
    actor: Mapped[int] = mapped_column(ForeignKey("workspace_accounts.id"))
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class AssetRelation(Base):
    __tablename__ = "asset_relations"
    __table_args__ = (UniqueConstraint("parent", "child", "relation"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    parent: Mapped[int] = mapped_column(ForeignKey("assets.id"))
    child: Mapped[int] = mapped_column(ForeignKey("assets.id"))
    relation: Mapped[str] = mapped_column(String(32))
    actor: Mapped[int] = mapped_column(ForeignKey("workspace_accounts.id"))
    reference: Mapped[str] = mapped_column(String(200))
    expires: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AIConsent(Base):
    __tablename__ = "ai_consent"
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), primary_key=True)
    daily_limit: Mapped[int]


class AIAdvice(Base):
    __tablename__ = "ai_advice"
    __table_args__ = (UniqueConstraint("company_id","day","slot"), UniqueConstraint("company_id","cache_key"))
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"))
    evidence_id: Mapped[int] = mapped_column(ForeignKey("finding_evidence.id"))
    cache_key: Mapped[str] = mapped_column(String(64))
    day: Mapped[str] = mapped_column(String(10))
    slot: Mapped[int]
    status: Mapped[str] = mapped_column(String(16))
    answer: Mapped[str | None] = mapped_column(Text)


class CaseTrigger(Base):
    __tablename__ = "exposure_case_triggers"
    finding_id: Mapped[int] = mapped_column(ForeignKey("findings.id"), primary_key=True)
    case_id: Mapped[int | None] = mapped_column(ForeignKey("incident_cases.id"))


class DismissalExpiry(Base):
    __tablename__ = "dismissal_expiries"
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id"), primary_key=True)
    kind: Mapped[str] = mapped_column(String(32), primary_key=True)
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    source: Mapped[str] = mapped_column(String(32), primary_key=True)
    expires_epoch: Mapped[int] = mapped_column()
