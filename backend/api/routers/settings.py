"""Workspace settings: team, analysts, exposure policies, asset relationships, AI allowance, demo data."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from api.deps import service
from api.security import Principal, require_owner, require_principal
from app.advisor import set_budget
from app.assessment import BUSINESS_PRIORITY
from app.collectors.demo import load_workspace_demo
from app.context import CATEGORIES, RELATIONS, context_view, link_assets, set_policy
from app.workspaces import add_analyst, member, team, workspace_view
from api import account_security
from api.errors import ApiError
from app.db import get_session
from app.models import Account
from app.profile_models import INDUSTRIES, SIZES, AccountSecurity, CompanyProfile
from sqlalchemy import select

from app import invitations
from app.account_models import AccountMfa

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("", summary="Team, policies, relationships and workspace options")
def settings(principal: Principal = Depends(require_principal)):
    with service():
        members = team(principal.account_id)
        _, policies, relations, budget = context_view(principal.account_id)
        company, role, assets, _ = workspace_view(principal.account_id)
    labels = {a.id: a.value for a in assets if a.kind != "Demo"}
    return {
        "company": company,
        "role": role,
        "email": principal.email,
        "members": [{"email": email, "role": member_role} for email, member_role in members],
        "policies": [{"category": p.category, "priority": p.priority, "revision": p.revision}
                     for p in policies.values()],
        "relations": [{"from": labels[r.parent], "relation": r.relation, "to": labels[r.child],
                       "reference": r.reference, "expires": r.expires.isoformat(timespec="seconds")}
                      for r in relations if r.parent in labels and r.child in labels],
        "ai_daily_limit": budget,
        "categories": sorted(set(CATEGORIES.values())),
        "priorities": list(BUSINESS_PRIORITY),
        "relation_types": list(RELATIONS),
        "assets": [{"id": k, "value": v} for k, v in labels.items()],
        "has_demo": any(a.kind == "Demo" for a in assets),
        "can_manage": principal.is_owner,
    }


class AnalystIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=12, max_length=256, repr=False)


@router.post("/analysts", status_code=201, summary="Create an Analyst account in this workspace (Owner)")
def create_analyst(payload: AnalystIn, principal: Principal = Depends(require_owner)):
    with service():
        account_security.ensure_not_breached(payload.password)
        add_analyst(principal.account_id, payload.email, payload.password)
    return {"ok": True}


class PolicyIn(BaseModel):
    category: str = Field(min_length=1, max_length=40)
    priority: Literal["Low", "Medium", "High", "Critical"]


@router.put("/policies", summary="Set a category's business priority (Owner, versioned)")
def save_policy(payload: PolicyIn, principal: Principal = Depends(require_owner)):
    with service():
        set_policy(principal.account_id, payload.category, payload.priority)
    return {"ok": True}


class RelationIn(BaseModel):
    parent: int = Field(ge=1)
    child: int = Field(ge=1)
    relation: Literal["operates", "hosts", "depends on", "belongs to"]
    reference: str = Field(min_length=1, max_length=200)
    days: int = Field(ge=1, le=365)


@router.post("/relations", status_code=201, summary="Record an expiring asset relationship (Owner)")
def save_relation(payload: RelationIn, principal: Principal = Depends(require_owner)):
    with service():
        link_assets(principal.account_id, payload.parent, payload.child, payload.relation, payload.reference,
                    payload.days)
    return {"ok": True}


class BudgetIn(BaseModel):
    limit: int = Field(ge=0, le=100)


@router.put("/ai-budget", summary="Daily allowance for opt-in advisory analysis (Owner; 0 disables)")
def save_budget(payload: BudgetIn, principal: Principal = Depends(require_owner)):
    with service():
        set_budget(principal.account_id, payload.limit)
    return {"ok": True}


@router.post("/demo", status_code=201, summary="Load fictional findings on training.example (Owner)")
def load_demo(principal: Principal = Depends(require_owner)):
    with service():
        count = load_workspace_demo(principal.account_id)
    return {"new_findings": count}


# -- workspace profile ----------------------------------------------------------------------------------------

class ProfileIn(BaseModel):
    company: str = Field(min_length=1, max_length=120)
    industry: Literal["Finance", "Government", "Healthcare", "Education", "Retail", "Technology",
                      "Telecommunications", "Energy", "Manufacturing", "Other"] | None = None
    country: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")
    size: Literal["1-10", "11-50", "51-250", "251-1000", "1000+"] | None = None
    website: str | None = Field(default=None, max_length=200, pattern=r"^https://[^\s/$.?#][^\s]*$")


@router.get("/profile", summary="Workspace profile")
def get_profile(principal: Principal = Depends(require_principal)):
    from app.models import Company
    with get_session() as db:
        company = db.get(Company, principal.company_id)
        profile = db.get(CompanyProfile, principal.company_id)
    return {"company": company.name if company else "", "industry": profile.industry if profile else None,
            "country": profile.country if profile else None, "size": profile.size if profile else None,
            "website": profile.website if profile else None, "industries": list(INDUSTRIES), "sizes": list(SIZES),
            "can_manage": principal.is_owner}


@router.put("/profile", summary="Update the workspace profile (Owner)")
def put_profile(payload: ProfileIn, principal: Principal = Depends(require_owner)):
    from app.models import Company
    with service(), get_session() as db, db.begin():
        company = db.get(Company, member(db, principal.account_id, owner=True).company_id)
        company.name = payload.company.strip()
        profile = db.get(CompanyProfile, company.id) or CompanyProfile(company_id=company.id)
        profile.industry, profile.country, profile.size, profile.website = (
            payload.industry, payload.country, payload.size, payload.website)
        db.add(profile)
    return {"ok": True}


# -- member security ------------------------------------------------------------------------------------------

@router.get("/members", summary="Workspace members with their password-change state")
def members(principal: Principal = Depends(require_principal)):
    with get_session() as db:
        rows = db.execute(select(Account.id, Account.email, Account.role, AccountSecurity.must_change_password,
                                 AccountSecurity.reason, AccountMfa.enabled)
                          .outerjoin(AccountSecurity, AccountSecurity.account_id == Account.id)
                          .outerjoin(AccountMfa, AccountMfa.account_id == Account.id)
                          .where(Account.company_id == principal.company_id, Account.role != "Removed")
                          .order_by(Account.role.desc(), Account.email)).all()
    return {"items": [{"id": i, "email": e, "role": r, "must_change_password": bool(m), "reason": reason,
                       "mfa_enabled": bool(second), "you": i == principal.account_id}
                      for i, e, r, m, reason, second in rows],
            "can_manage": principal.is_owner, "require_mfa": invitations.requires_mfa(principal.company_id)}


@router.post("/members/{account_id}/require-password-change",
             summary="Require a workspace member to change their password at the next request (Owner)")
def require_password_change(account_id: int, principal: Principal = Depends(require_owner)):
    with get_session() as db, db.begin():
        target = db.get(Account, account_id)
        if target is None or target.company_id != principal.company_id:
            raise ApiError(404, "Member unavailable.")
        account_security.require_change(db, account_id, "owner_request")
    return {"ok": True}



# -- invitations and the two-factor requirement -----------------------------------------------------------------

class InviteIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    role: Literal["Analyst", "Owner"] = "Analyst"


class MfaPolicyIn(BaseModel):
    require_mfa: bool


def _stamp(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat(timespec="seconds")


def _invitations_out(principal):
    return {"items": [{**item, "created": _stamp(item["created"]), "expires": _stamp(item["expires"])}
                      for item in invitations.pending(principal.account_id)]}


@router.get("/invitations", summary="Pending invitations (Owner)")
def list_invitations(principal: Principal = Depends(require_owner)):
    with service():
        return _invitations_out(principal)


@router.post("/invitations", status_code=201, summary="Invite someone by email to join this workspace (Owner)")
def create_invitation(payload: InviteIn, principal: Principal = Depends(require_owner)):
    with service():
        invitations.invite(principal.account_id, payload.email, payload.role)
        return _invitations_out(principal)


@router.post("/invitations/{invitation_id}/resend", summary="Send an invitation again with a new link (Owner)")
def resend_invitation(invitation_id: int, principal: Principal = Depends(require_owner)):
    with service():
        invitations.resend(principal.account_id, invitation_id)
        return _invitations_out(principal)


@router.delete("/invitations/{invitation_id}", summary="Revoke an invitation (Owner)")
def revoke_invitation(invitation_id: int, principal: Principal = Depends(require_owner)):
    with service():
        invitations.revoke(principal.account_id, invitation_id)
        return _invitations_out(principal)


@router.put("/security-policy", summary="Require two-factor sign-in for every member (Owner)")
def security_policy(payload: MfaPolicyIn, principal: Principal = Depends(require_owner)):
    with service():
        invitations.set_mfa_requirement(principal.account_id, payload.require_mfa)
        return {"require_mfa": invitations.requires_mfa(principal.company_id)}



@router.delete("/members/{account_id}", summary="Remove a member: access ends at once, history is kept (Owner)")
def remove_member(account_id: int, principal: Principal = Depends(require_owner)):
    from app.workspaces import remove_member as remove
    with service():
        email = remove(principal.account_id, account_id)
    return {"removed": email}
