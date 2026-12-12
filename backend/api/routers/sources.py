"""Owner-configured monitoring sources, check-now, paste and leak dump checks, and execution history.

Destination validation (including the EXI-002 forum SSRF and IPv6 policy) stays inside the existing
`normalize_location` / collector code paths; this router only forwards owner input to them.
"""
from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from api.deps import service
from api.errors import ApiError
from api.security import Principal, require_owner, require_principal
from app.auto_monitoring import coverage
from app.collection import collection_history
from app.collectors.pastes import check_workspace_paste
from app.global_search import safe_location
from app.leak_dumps import MAX_LINE, MAX_LINES, check_leak_dump
from app.overview_data import source_health
from app.source_runner import SOURCE_TYPES
from app.workspace_monitoring import (check_source_now, save_workspace_source, set_workspace_source_enabled,
                                      workspace_monitoring)
from app.workspaces import workspace_view

router = APIRouter(prefix="/sources", tags=["sources"])
SourceType = Literal["paste", "telegram", "forum", "github_public", "reddit"]


def iso(value):
    return value.isoformat(timespec="seconds") if value else None


@router.get("", summary="Saved sources with health, recent checks and observations")
def list_sources(principal: Principal = Depends(require_principal)):
    with service():
        _, _, assets, _ = workspace_view(principal.account_id)
        sources, telegram_paired = workspace_monitoring(principal.account_id)
        runs, observations = collection_history(principal.account_id)
        automatic = coverage(principal.company_id)
    domains = {a.id: a.value for a in assets if a.kind == "Domain"}
    verified = [{"id": a.id, "value": a.value} for a in assets if a.kind == "Domain" and a.verified_at]
    show = (lambda value: value) if principal.is_owner else safe_location
    health = source_health(sources, list(runs), domains)
    return {
        "can_manage": principal.is_owner,
        "types": list(SOURCE_TYPES),
        "verified_domains": verified,
        "automatic": {
            **automatic,
            "sources": [{**s, "last_checked": iso(s["last_checked"])} for s in automatic["sources"]],
            "checks": [{**c, "last_checked": iso(c["last_checked"])} for c in automatic["checks"]],
            "certificate": automatic["certificate"] and {**automatic["certificate"],
                                                         "last_checked": iso(automatic["certificate"]["last_checked"])},
        },
        "items": [{**item, "location": show(item["location"]), "started": iso(item["started"]),
                   "finished": iso(item["finished"])} for item in health],
        "runs": [{"id": r.id, "source": r.source, "location": show(r.location), "asset_id": r.asset_id,
                  "domain": domains.get(r.asset_id), "started": iso(r.started), "finished": iso(r.finished),
                  "status": r.status, "findings": r.findings, "error": r.error} for r in runs],
        "observations": [{"id": o.id, "source": o.source, "url": safe_location(o.url), "asset_id": o.asset_id,
                          "received": iso(o.received), "published": iso(o.published), "digest": o.digest}
                         for o in observations],
    }


class SourceIn(BaseModel):
    asset_id: int = Field(ge=1)
    source: SourceType
    location: str = Field(min_length=1, max_length=300)


@router.post("", status_code=201, summary="Save a scheduled source for a verified domain (Owner)")
def create_source(payload: SourceIn, principal: Principal = Depends(require_owner)):
    with service():
        save_workspace_source(principal.account_id, payload.asset_id, payload.source, payload.location)
    return {"ok": True}


class EnabledIn(BaseModel):
    enabled: bool


@router.patch("/{source_id}", summary="Pause or resume a scheduled source (Owner)")
def toggle_source(source_id: int, payload: EnabledIn, principal: Principal = Depends(require_owner)):
    with service():
        set_workspace_source_enabled(principal.account_id, source_id, payload.enabled)
    return {"ok": True, "enabled": payload.enabled}


@router.post("/{source_id}/check", summary="Run one saved source now and report new findings (Owner)")
def check_now(source_id: int, principal: Principal = Depends(require_owner)):
    try:
        with service():
            count = check_source_now(principal.account_id, source_id)
    except ApiError:
        raise
    except Exception as exc:  # provider/network failures are reported, never hidden as success
        raise ApiError(502, f"Source check failed: {type(exc).__name__}") from None
    return {"new_findings": count}


class PasteIn(BaseModel):
    asset_id: int = Field(ge=1)
    url: str = Field(min_length=8, max_length=300)


@router.post("/paste-check", summary="Check one approved public raw paste for a verified domain (Owner)")
def paste_check(payload: PasteIn, principal: Principal = Depends(require_owner)):
    try:
        with service():
            count = check_workspace_paste(principal.account_id, payload.asset_id, payload.url)
    except ApiError:
        raise
    except Exception as exc:
        raise ApiError(502, f"Source check failed: {type(exc).__name__}") from None
    return {"new_findings": count}


class LeakDumpIn(BaseModel):
    upload_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    label: str = Field(min_length=1, max_length=120)
    visibility: Literal["public", "unknown"]
    lines: list[Annotated[str, Field(max_length=MAX_LINE)]] = Field(min_length=1, max_length=MAX_LINES)


@router.post("/leak-dump", summary="Check lines of a leak dump against every verified domain (Owner)")
def leak_dump(payload: LeakDumpIn, principal: Principal = Depends(require_owner)):
    with service():
        return check_leak_dump(principal.account_id, payload.upload_id, payload.label, payload.visibility,
                               payload.lines)
