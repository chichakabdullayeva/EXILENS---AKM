"""Asset registry, DNS TXT ownership verification and business priorities (existing services)."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import BaseModel, Field

from api.deps import service
from api.errors import ApiError
from api.rows import ReportFilters, row_out, workspace_rows
from api.security import Principal, require_owner, require_principal
from app.global_search import short_digest
from app.priority_import import MAX_PDF_BYTES, apply_priorities, preview_priorities
from app.db import get_session
from app.workspaces import CANARY, KINDS, PRIORITIES, add_asset, canary_labels, set_priority, verify_domain

router = APIRouter(prefix="/assets", tags=["assets"])
DIGEST_KINDS = ("Secret SHA-256", "Document SHA-256")


def asset_out(asset, principal: Principal, findings: int = 0, labels: dict | None = None) -> dict:
    digest = asset.kind in DIGEST_KINDS
    out = {
        "id": asset.id, "kind": asset.kind,
        "value": short_digest(asset.value) if digest else asset.value,
        "priority": asset.priority,
        "verified": bool(asset.verified_at) if asset.kind == "Domain" else None,
        "verified_at": asset.verified_at.isoformat(timespec="seconds") if asset.verified_at else None,
        "findings": findings,
    }
    if asset.kind == CANARY:
        out["given_to"] = (labels or {}).get(asset.id)
    if asset.kind == "Domain" and not asset.verified_at and principal.is_owner and asset.challenge:
        # The owner publishes this record; it proves control and is not a credential.
        out["dns_record"] = {"name": f"_exilens.{asset.value}", "type": "TXT", "value": f"exilens={asset.challenge}"}
    return out


@router.get("", summary="Registered assets with verification status and finding counts")
def list_assets(principal: Principal = Depends(require_principal)):
    with service():
        data = workspace_rows(principal.account_id, ReportFilters(include_demo=False))
    counts: dict[int, int] = {}
    for row in data.rows:
        counts[row["Asset ID"]] = counts.get(row["Asset ID"], 0) + 1
    with get_session() as db:
        labels = canary_labels(db, [a.id for a in data.assets if a.kind == CANARY])
    return {
        "items": [asset_out(a, principal, counts.get(a.id, 0), labels) for a in data.assets],
        "kinds": list(KINDS),
        "priorities": list(PRIORITIES),
        "can_manage": principal.is_owner,
    }


@router.get("/graph", summary="Asset ownership graph: assets, recorded and derived relationships, owner teams, open findings")
def asset_graph(principal: Principal = Depends(require_principal)):
    from app.asset_graph import graph
    with service():
        return graph(principal.account_id)


class OwnerIn(BaseModel):
    team: str = Field(default="", max_length=80)
    contact: str | None = Field(default=None, max_length=254)


@router.put("/{asset_id}/owner", summary="Record the team that owns an asset; an empty team clears it (Owner)")
def asset_owner(asset_id: int, payload: OwnerIn, principal: Principal = Depends(require_owner)):
    from app.asset_graph import set_owner
    with service():
        return {"team": set_owner(principal.account_id, asset_id, payload.team, payload.contact)}


@router.get("/{asset_id}", summary="One asset with its associated masked findings")
def asset_detail(asset_id: int, principal: Principal = Depends(require_principal)):
    with service():
        data = workspace_rows(principal.account_id, ReportFilters(include_demo=False))
    asset = next((a for a in data.assets if a.id == asset_id), None)
    if asset is None:
        raise ApiError(404, "Asset is unavailable.")
    rows = [row for row in data.rows if row["Asset ID"] == asset_id]
    with get_session() as db:
        labels = canary_labels(db, [asset.id] if asset.kind == CANARY else [])
    return {"asset": asset_out(asset, principal, len(rows), labels), "findings": [row_out(r) for r in rows[:50]]}


VARIANT_KINDS = ("Brand", "Project reference")


@router.get("/{asset_id}/variants", summary="Name variants EXILENS looks for: legal form, spacing, transliteration")
def asset_variants(asset_id: int, principal: Principal = Depends(require_principal)):
    """The search keywords generated for a brand or project name (app.name_variants), with the rule behind each one.
    Look-alike letters and digits are matched without generating keywords (see the matching rules)."""
    from sqlalchemy import select

    from app.models import Asset
    from app.name_variants import RULES, keyword_variants
    from app.workspaces import member
    with service(), get_session() as db:
        account = member(db, principal.account_id)
        asset = db.scalar(select(Asset).where(Asset.id == asset_id, Asset.company_id == account.company_id))
        if asset is None:
            raise ApiError(404, "Asset is unavailable.")
        if asset.kind not in VARIANT_KINDS:
            raise ApiError(400, "Name variants are generated for brand and project names only.")
        value = asset.value
    return {"keywords": [{"keyword": k, "rule": rule, "confidence": confidence}
                         for k, rule, confidence in keyword_variants(value)],
            "matching_rules": [{"rule": label, "confidence": confidence} for label, confidence in RULES.values()]}


class AssetIn(BaseModel):
    kind: Literal["Domain", "Email", "IP", "Key identifier", "Secret SHA-256", "Document SHA-256", "Repository",
                  "Project reference", "Brand", "Cloud tenant", "ASN", "Canary email"]
    value: str = Field(min_length=1, max_length=254)
    priority: Literal["Low", "Medium", "High", "Critical"] = "Medium"
    given_to: str | None = Field(default=None, max_length=120)  # Canary email: the one party it was given to


@router.post("", status_code=201, summary="Register an asset (Owner)")
def create_asset(payload: AssetIn, principal: Principal = Depends(require_owner)):
    with service():
        asset_id = add_asset(principal.account_id, payload.kind, payload.value, payload.priority, payload.given_to)
    return {"id": asset_id}


class DocumentFingerprintIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    priority: Literal["Low", "Medium", "High", "Critical"] = "High"
    # SHA-256 values of winnowed five-word shingles, computed in the browser (frontend/src/lib/fingerprint.ts).
    fingerprints: list[str] = Field(min_length=1, max_length=5000)


@router.post("/document-fingerprints", status_code=201,
             summary="Register a confidential document for similarity matching from browser-computed fingerprints (Owner)")
def create_document_fingerprint(payload: DocumentFingerprintIn, principal: Principal = Depends(require_owner)):
    from app.doc_fingerprint import register_document
    with service():
        asset_id = register_document(principal.account_id, payload.name, payload.priority, payload.fingerprints)
    return {"id": asset_id}


class PriorityIn(BaseModel):
    priority: Literal["Low", "Medium", "High", "Critical"]


@router.patch("/{asset_id}", summary="Change an asset's business priority (Owner)")
def update_priority(asset_id: int, payload: PriorityIn, principal: Principal = Depends(require_owner)):
    with service():
        set_priority(principal.account_id, asset_id, payload.priority)
    return {"ok": True}


@router.post("/{asset_id}/verify", summary="Verify domain ownership through the published DNS TXT record (Owner)")
def verify(asset_id: int, principal: Principal = Depends(require_owner)):
    with service():
        verify_domain(principal.account_id, asset_id)
    return {"verified": True}


@router.delete("/{asset_id}", summary="Delete an asset with its findings; a domain's DNS proof is released (Owner)")
def remove_asset(asset_id: int, principal: Principal = Depends(require_owner)):
    from app.erasure import delete_asset
    with service(), get_session() as db, db.begin():
        try:
            value = delete_asset(db, principal.company_id, asset_id)
        except LookupError:
            raise ApiError(404, "Not found.") from None
    return {"deleted": value}



async def _policy(file: UploadFile | None, text: str | None):
    if file is not None:
        content = await file.read(MAX_PDF_BYTES + 1)
        return (file.filename or "policy.csv")[:120], content
    if text:
        return "policy.csv", text.encode()
    raise ApiError(400, "The policy contains no asset priorities.")


def _changes_out(changes):
    return [{"id": c[0], "kind": c[1], "value": c[2], "current": c[3], "new": c[4]} for c in changes]


@router.post("/priority-import/preview", summary="Preview a CSV or text-PDF priority policy (Owner)")
async def preview_import(file: UploadFile | None = File(default=None), csv: str | None = Form(default=None, max_length=64_000),
                         principal: Principal = Depends(require_owner)):
    name, content = await _policy(file, csv)
    with service():
        from starlette.concurrency import run_in_threadpool
        changes = await run_in_threadpool(preview_priorities, principal.account_id, name, content)
    return {"changes": _changes_out(changes)}


@router.post("/priority-import/apply", summary="Apply a previewed priority policy (Owner)")
async def apply_import(file: UploadFile | None = File(default=None), csv: str | None = Form(default=None, max_length=64_000),
                       principal: Principal = Depends(require_owner)):
    name, content = await _policy(file, csv)
    with service():
        from starlette.concurrency import run_in_threadpool
        count = await run_in_threadpool(apply_priorities, principal.account_id, name, content)
    return {"updated": count}
