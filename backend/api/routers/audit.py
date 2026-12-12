"""Audit log: workspace events for Owners, platform events for platform administrators."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from api.deps import service
from api.routers.platform import require_platform_admin
from api.security import Principal, require_owner
from app import audit

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("", summary="Who changed what in this workspace, newest first (Owner)")
def workspace_audit(principal: Principal = Depends(require_owner)):
    with service():
        return {"items": audit.events(principal.company_id), "retention_days": audit.RETENTION_DAYS}


@router.get("/platform", summary="Platform administration events, newest first (platform administrator)")
def platform_audit(_: Principal = Depends(require_platform_admin)):
    with service():
        return {"items": audit.events(None), "retention_days": audit.RETENTION_DAYS}
