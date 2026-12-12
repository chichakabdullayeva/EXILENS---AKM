"""Onboarding checklist computed from real workspace state, and the Pwned Passwords range proxy."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse
from sqlalchemy import func, select

from api import account_security
from api.deps import service
from api.errors import ApiError
from api.security import Principal, require_principal
from app.db import get_session
from app.models import (Account, Asset, AttributionReview, FindingAsset, TelegramTestDelivery, WorkspaceJira,
                        WorkspaceSource, WorkspaceTelegram, WorkspaceTelegramBot)
from app.auto_monitoring import enabled
from app.profile_models import CompanyProfile

router = APIRouter(tags=["onboarding"])

# Ordered steps: id, title, page to open, owner-only action.
STEPS = (
    ("profile", "Complete the workspace profile", "settings", True),
    ("domain", "Register your primary domain", "assets", True),
    ("verify", "Verify domain ownership with the DNS TXT record", "assets", True),
    ("assets", "Add emails, brands, repositories and other assets", "assets", True),
    ("secrets", "Register secret fingerprints (hashed in your browser)", "assets", True),
    ("source", "Start monitoring (automatic after domain verification)", "sources", True),
    ("alerts", "Connect Telegram alerts", "alerts", True),
    ("alert_test", "Receive a Telegram test message", "alerts", True),
    ("team", "Add an analyst to the team", "settings", True),
    ("review", "Review a finding and record a decision", "findings", False),
)


def workspace_state(company: int) -> dict[str, bool]:
    with get_session() as db:
        profile = db.get(CompanyProfile, company)
        assets = db.execute(select(Asset.kind, Asset.verified_at).where(Asset.company_id == company,
                                                                        Asset.kind != "Demo")).all()
        sources = db.scalar(select(func.count()).select_from(WorkspaceSource).join(Asset)
                            .where(Asset.company_id == company))
        bot = db.get(WorkspaceTelegramBot, company)
        paired = db.get(WorkspaceTelegram, company)
        test = db.get(TelegramTestDelivery, company)
        members = db.scalar(select(func.count()).select_from(Account).where(Account.company_id == company))
        reviews = db.scalar(select(func.count()).select_from(AttributionReview)
                            .join(FindingAsset, FindingAsset.finding_id == AttributionReview.finding_id)
                            .join(Asset, Asset.id == FindingAsset.asset_id).where(Asset.company_id == company))
        jira = db.get(WorkspaceJira, company)
    kinds = [kind for kind, _ in assets]
    return {
        "profile": bool(profile and profile.industry and profile.country),
        "domain": "Domain" in kinds,
        "verify": any(kind == "Domain" and verified for kind, verified in assets),
        "assets": len([k for k in kinds if k not in ("Domain", "Secret SHA-256", "Document SHA-256")]) > 0,
        "secrets": any(k in ("Secret SHA-256", "Document SHA-256") for k in kinds),
        "source": bool(sources) or (enabled() and any(verified for kind, verified in assets if kind == "Domain")),
        "alerts": bool((bot and bot.credential) or paired),
        "alert_test": bool(test and test.status == "Sent"),
        "team": (members or 0) > 1,
        "review": bool(reviews),
        "jira": bool(jira and jira.credential),
    }


@router.get("/onboarding", summary="Setup checklist derived from the workspace's real state")
def onboarding(principal: Principal = Depends(require_principal)):
    with service():
        state = workspace_state(principal.company_id)
    steps = [{"id": step, "title": title, "page": page, "owner_only": owner_only, "done": state[step]}
             for step, title, page, owner_only in STEPS]
    done = sum(step["done"] for step in steps)
    return {"steps": steps, "done": done, "total": len(steps), "complete": done == len(steps)}


@router.get("/exposure/password-range/{prefix}", response_class=PlainTextResponse,
            summary="Pwned Passwords k-anonymity range for a 5-character SHA-1 prefix (the password never leaves the browser)")
def password_range(prefix: str, principal: Principal = Depends(require_principal)):
    if not account_security.PREFIX.fullmatch(prefix.upper()):
        raise ApiError(422, "Invalid prefix.")
    body = account_security.fetch_range(prefix)
    if body is None:
        raise ApiError(503, "The password breach service is unavailable. Try again later.")
    return PlainTextResponse(body, headers={"Cache-Control": "no-store"})
