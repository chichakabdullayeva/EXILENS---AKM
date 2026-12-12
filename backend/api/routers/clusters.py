"""Exposure clusters: findings of the workspace that describe the same exposed indicator across sources."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from api.deps import service
from api.security import Principal, require_principal

router = APIRouter(prefix="/clusters", tags=["clusters"])


def _iso(value):
    return value.isoformat(timespec="seconds") if value else None


@router.get("", summary="Exposure clusters with members, independent sources, dates, confidence and reasons")
def list_clusters(principal: Principal = Depends(require_principal)):
    from app.correlation import clusters
    with service():
        items = clusters(principal.company_id)
    for item in items:
        item["first_seen"], item["last_seen"] = _iso(item["first_seen"]), _iso(item["last_seen"])
        for member in item["members"]:
            member["found"] = _iso(member["found"])
    counts = {state: sum(1 for c in items if c["status"] == state) for state in ("Open", "Confirmed", "Rejected")}
    return {"items": items, "counts": counts}


@router.get("/{cluster_id}/timeline", summary="Exposure timeline of a cluster: every member's events and the cluster's own")
def cluster_timeline(cluster_id: int, principal: Principal = Depends(require_principal)):
    from app.timeline import cluster_timeline as build
    with service():
        return build(principal.company_id, cluster_id)


class DecisionIn(BaseModel):
    decision: Literal["Open", "Confirmed", "Rejected"]
    note: str = Field(min_length=1, max_length=900)


@router.post("/{cluster_id}/decision", summary="Confirm, reject or reopen a cluster (Confirmed reviews undecided findings)")
def decide_cluster(cluster_id: int, payload: DecisionIn, principal: Principal = Depends(require_principal)):
    from app.correlation import decide
    with service():
        confirmed = decide(principal.account_id, cluster_id, payload.decision, payload.note)
    return {"status": payload.decision, "findings_confirmed": confirmed}
