"""Additive tables for workspace profiles and account security state.

They are new tables (created by `Base.metadata.create_all` in `init_db`), so existing databases need no
ALTER TABLE migration and older code that does not know them keeps working.
"""
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.context_models import utc_now
from app.models import Base

INDUSTRIES = ("Finance", "Government", "Healthcare", "Education", "Retail", "Technology", "Telecommunications",
              "Energy", "Manufacturing", "Other")
SIZES = ("1-10", "11-50", "51-250", "251-1000", "1000+")


class CompanyProfile(Base):
    __tablename__ = "company_profiles"
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), primary_key=True)
    industry: Mapped[str | None] = mapped_column(String(40))
    country: Mapped[str | None] = mapped_column(String(2))          # ISO 3166-1 alpha-2
    size: Mapped[str | None] = mapped_column(String(12))
    website: Mapped[str | None] = mapped_column(String(200))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class AccountSecurity(Base):
    __tablename__ = "account_security"
    account_id: Mapped[int] = mapped_column(ForeignKey("workspace_accounts.id"), primary_key=True)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    reason: Mapped[str | None] = mapped_column(String(40))
    flagged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
