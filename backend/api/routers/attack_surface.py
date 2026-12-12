"""Attack surface: email security posture, subdomain inventory and look-alike domains of the verified domains."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends
from sqlalchemy import select

from api.deps import service
from api.errors import ApiError
from api.security import Principal, require_principal
from app.db import get_session
from app.feature_models import EmailPosture, LookalikeDomain, Subdomain
from app.models import Asset, Company

router = APIRouter(prefix="/attack-surface", tags=["attack surface"])
LIMIT = 300


def iso(value):
    return value.isoformat(timespec="seconds") if value else None


@router.get("", summary="Email security, subdomains and look-alike domains of every verified domain")
def attack_surface(principal: Principal = Depends(require_principal)):
    with service(), get_session() as db:
        domains = db.execute(select(Asset.id, Asset.value).where(
            Asset.company_id == principal.company_id, Asset.kind == "Domain", Asset.verified_at.is_not(None))
            .order_by(Asset.value)).all()
        out = []
        for asset_id, domain in domains:
            posture = db.get(EmailPosture, asset_id)
            subdomains = db.scalars(select(Subdomain).where(Subdomain.asset_id == asset_id)
                                    .order_by(Subdomain.takeover.is_(None), Subdomain.first_seen.desc()).limit(LIMIT)).all()
            lookalikes = db.scalars(select(LookalikeDomain).where(LookalikeDomain.asset_id == asset_id)
                                    .order_by(LookalikeDomain.mx.desc(), LookalikeDomain.first_seen.desc()).limit(LIMIT)).all()
            out.append({
                "asset_id": asset_id, "domain": domain,
                "email": json.loads(posture.result) if posture else None,
                "email_checked_at": iso(posture.checked_at) if posture else None,
                "subdomains": [{"id": s.id, "name": s.name, "first_seen": iso(s.first_seen), "last_seen": iso(s.last_seen),
                                "cname": s.cname, "addresses": s.addresses.split(",") if s.addresses else [],
                                "takeover": s.takeover} for s in subdomains],
                "lookalikes": [{"id": d.id, "name": d.name, "technique": d.technique, "mx": d.mx,
                                "addresses": d.addresses.split(",") if d.addresses else [],
                                "first_seen": iso(d.first_seen), "last_seen": iso(d.last_seen)} for d in lookalikes],
            })
    return {"domains": out}


def takedown_for(company_id, name, brand_domain, evidence):
    from app.takedown import prepare
    with get_session() as db:
        company = db.get(Company, company_id).name
    return prepare(name, brand_domain, company, evidence)


@router.post("/lookalikes/{lookalike_id}/takedown", summary="Registrar abuse contact and a complaint text for a look-alike")
def lookalike_takedown(lookalike_id: int, principal: Principal = Depends(require_principal)):
    with service(), get_session() as db:
        row = db.execute(select(LookalikeDomain, Asset.value).join(Asset, Asset.id == LookalikeDomain.asset_id).where(
            LookalikeDomain.id == lookalike_id, Asset.company_id == principal.company_id)).first()
        if row is None:
            raise ApiError(404, "This look-alike domain is unavailable.")
        lookalike, brand = row
        evidence = [f"{lookalike.name} is registered (first seen by EXILENS {lookalike.first_seen:%Y-%m-%d}).",
                    f"It differs from {brand} by: {lookalike.technique}."]
        if lookalike.mx:
            evidence.append("It has an MX record, so it can send and receive email.")
        if lookalike.addresses:
            evidence.append(f"It resolves to {lookalike.addresses.replace(',', ', ')}.")
        name = lookalike.name
    return takedown_for(principal.company_id, name, brand, evidence)
