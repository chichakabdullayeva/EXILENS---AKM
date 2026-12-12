from datetime import datetime, timezone

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Finding(Base):
    __tablename__ = "findings"
    __table_args__ = (UniqueConstraint("fingerprint", name="uq_finding_fingerprint"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_name: Mapped[str] = mapped_column(String(128), nullable=False)
    source_url: Mapped[str] = mapped_column(String(1024), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_masked: Mapped[str] = mapped_column(String(256), nullable=False)
    entity_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    matched_domain: Mapped[str] = mapped_column(String(253), nullable=False)
    risk_score: Mapped[int] = mapped_column(Integer, nullable=False)
    risk_level: Mapped[str] = mapped_column(String(12), nullable=False)
    reason: Mapped[str] = mapped_column(String(250), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )


class Company(Base):
    __tablename__ = "companies"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))


class Account(Base):
    __tablename__ = "workspace_accounts"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    role: Mapped[str] = mapped_column(String(12))
    salt: Mapped[str] = mapped_column(String(32))
    password_hash: Mapped[str] = mapped_column(String(64))


class Asset(Base):
    __tablename__ = "assets"
    __table_args__ = (UniqueConstraint("company_id", "kind", "value"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    value: Mapped[str] = mapped_column(String(254))
    priority: Mapped[str] = mapped_column(String(12))
    challenge: Mapped[str | None] = mapped_column(String(64))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DomainProof(Base):
    __tablename__ = "domain_proofs"
    domain: Mapped[str] = mapped_column(String(253), primary_key=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id"), unique=True)


class FindingAsset(Base):
    __tablename__ = "finding_assets"
    finding_id: Mapped[int] = mapped_column(ForeignKey("findings.id"), primary_key=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id"), index=True)


class SchemaVersion(Base):
    __tablename__ = "schema_versions"
    id: Mapped[int] = mapped_column(primary_key=True)

class SourceRun(Base):
    __tablename__ = "source_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id"), index=True)
    source: Mapped[str] = mapped_column(String(20))
    location: Mapped[str] = mapped_column(String(1024))
    started: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    finished: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), default="Running")
    error: Mapped[str | None] = mapped_column(String(120))
    cursor: Mapped[int | None] = mapped_column(BigInteger)
    findings: Mapped[int] = mapped_column(default=0)


class Observation(Base):
    __tablename__ = "observations"
    __table_args__ = (UniqueConstraint("asset_id", "source", "url", "digest"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id"), index=True)
    source: Mapped[str] = mapped_column(String(32))
    url: Mapped[str] = mapped_column(String(1024))
    digest: Mapped[str] = mapped_column(String(64))
    received: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    published: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

class AttributionReview(Base):
    __tablename__ = "attribution_reviews"
    finding_id: Mapped[int] = mapped_column(ForeignKey("findings.id"), primary_key=True)
    revision: Mapped[int] = mapped_column(primary_key=True)
    reviewer_id: Mapped[int] = mapped_column(ForeignKey("workspace_accounts.id"))
    decision: Mapped[str] = mapped_column(String(20))
    note: Mapped[str] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class Case(Base):
    __tablename__ = "incident_cases"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    title: Mapped[str] = mapped_column(String(150))
    status: Mapped[str] = mapped_column(String(24))
    assignee: Mapped[int] = mapped_column(ForeignKey("workspace_accounts.id"))
    revision: Mapped[int]


class CaseEvidence(Base):
    __tablename__ = "case_evidence"
    case_id: Mapped[int] = mapped_column(ForeignKey("incident_cases.id"), primary_key=True)
    finding_id: Mapped[int] = mapped_column(ForeignKey("findings.id"), primary_key=True)


class CaseJiraIssue(Base):
    __tablename__ = "case_jira_issues"
    case_id: Mapped[int] = mapped_column(ForeignKey("incident_cases.id"), primary_key=True)
    site: Mapped[str] = mapped_column(String(100))
    project: Mapped[str] = mapped_column(String(32))
    label: Mapped[str] = mapped_column(String(64))
    key: Mapped[str | None] = mapped_column(String(64))


class WorkspaceJira(Base):
    __tablename__ = "workspace_jira"
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), primary_key=True)
    revision: Mapped[str] = mapped_column(String(32))
    site: Mapped[str | None] = mapped_column(String(100))
    project: Mapped[str | None] = mapped_column(String(32))
    credential: Mapped[str | None] = mapped_column(Text)
    test_label: Mapped[str | None] = mapped_column(String(64))
    test_key: Mapped[str | None] = mapped_column(String(64))


class CaseEvent(Base):
    __tablename__ = "case_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("incident_cases.id"), index=True)
    actor: Mapped[int] = mapped_column(ForeignKey("workspace_accounts.id"))
    assignee: Mapped[int] = mapped_column(ForeignKey("workspace_accounts.id"))
    status: Mapped[str] = mapped_column(String(24))
    note: Mapped[str] = mapped_column(String(1000))
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class MonitorState(Base):
    __tablename__ = "monitor_state"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    last_run: Mapped[int] = mapped_column(BigInteger, default=0)
    retry_at: Mapped[int] = mapped_column(BigInteger, default=0)
    lease: Mapped[int] = mapped_column(BigInteger, default=0)
    failures: Mapped[int] = mapped_column(default=0)


class Delivery(Base):
    __tablename__ = "alert_deliveries"
    finding_id: Mapped[int] = mapped_column(ForeignKey("findings.id"), primary_key=True)
    channel: Mapped[str] = mapped_column(String(16), primary_key=True)
    attempts: Mapped[int] = mapped_column(default=0)
    due: Mapped[int] = mapped_column(BigInteger, default=0)
    status: Mapped[str] = mapped_column(String(20), default="Pending")

class DismissalRule(Base):
    __tablename__ = "dismissal_rules"
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id"), primary_key=True)
    kind: Mapped[str] = mapped_column(String(32), primary_key=True)
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    source: Mapped[str] = mapped_column(String(32), primary_key=True)

class WorkspaceSource(Base):
    __tablename__ = "workspace_sources"
    id: Mapped[int] = mapped_column(primary_key=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id"), index=True)
    source: Mapped[str] = mapped_column(String(20))
    location: Mapped[str] = mapped_column(String(300))
    enabled: Mapped[bool] = mapped_column(default=True)
    __table_args__ = (UniqueConstraint("asset_id", "source", "location"),)


class WorkspaceTelegram(Base):
    __tablename__ = "workspace_telegram"
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), primary_key=True)
    chat: Mapped[str] = mapped_column(String(32))


class WorkspaceTelegramBot(Base):
    __tablename__ = "workspace_telegram_bots"
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), primary_key=True)
    revision: Mapped[str] = mapped_column(String(32))
    chat: Mapped[str | None] = mapped_column(String(32))
    username: Mapped[str | None] = mapped_column(String(32))
    title: Mapped[str | None] = mapped_column(String(128))
    credential: Mapped[str | None] = mapped_column(Text)


class TelegramTestDelivery(Base):
    __tablename__ = "telegram_test_deliveries"
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), primary_key=True)
    chat: Mapped[str] = mapped_column(String(32))
    request_id: Mapped[str] = mapped_column(String(32))
    requested_at: Mapped[int] = mapped_column(BigInteger)
    due: Mapped[int] = mapped_column(BigInteger)
    attempts: Mapped[int] = mapped_column(default=0)
    status: Mapped[str] = mapped_column(String(20), default="Pending")


class TelegramPairing(Base):
    __tablename__ = "telegram_pairing"
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), primary_key=True)
    digest: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[int] = mapped_column(BigInteger)


class TelegramUpdates(Base):
    __tablename__ = "telegram_updates"
    id: Mapped[int] = mapped_column(primary_key=True)
    offset: Mapped[int] = mapped_column(BigInteger)

class LoginThrottle(Base):
    __tablename__ = "workspace_login_throttles"
    identity_digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    failures: Mapped[int] = mapped_column(default=0)
    expires_at: Mapped[int] = mapped_column(BigInteger, index=True)


class BrowserLoginGrant(Base):
    __tablename__ = "workspace_browser_login_grants"
    token_digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("workspace_accounts.id"))
    expires_at: Mapped[int] = mapped_column(BigInteger, index=True)


class WorkspaceBrowserSession(Base):
    __tablename__ = "workspace_browser_sessions"
    token_digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("workspace_accounts.id"), index=True)
    started_at: Mapped[int] = mapped_column(BigInteger, index=True)
    last_seen_at: Mapped[int] = mapped_column(BigInteger, index=True)
