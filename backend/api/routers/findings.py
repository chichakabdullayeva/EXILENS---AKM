"""Findings list, detail and the existing triage actions (attribution review, recurrence suppression)."""
from __future__ import annotations

import json
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select

from api.deps import page_window, report_filters, service
from api.errors import ApiError
from api.rows import ReportFilters, row_out, workspace_rows
from api.security import Principal, require_principal
from app import advisor, playbooks
from app.assessment import DECISIONS, assessment_index, dismiss_recurrence, record_review
from app.cases import case_view, related
from app.context import context_view
from app.db import get_session
from app.models import Asset, DismissalRule, FindingAsset
from app.workspaces import member

router = APIRouter(prefix="/findings", tags=["findings"])

SORTS = {
    "priority": lambda r: (r["BPS"], r["TCS"]),
    "detected": lambda r: (r["Detected UTC"], r["Finding ID"]),
    "risk": lambda r: ({"HIGH": 3, "MEDIUM": 2, "LOW": 1}.get(r["Risk"], 0), r["Score"]),
    "id": lambda r: r["Finding ID"],
}
SEARCH_FIELDS = ("Finding ID", "Indicator (masked)", "Asset", "Source", "Source name", "Exposure", "Category")


def matches(row, search: str) -> bool:
    if not search:
        return True
    if search.startswith("#") and search[1:].isdigit() and len(search) < 12:
        return row["Finding ID"] == int(search[1:])
    needle = search.removeprefix("#").casefold()
    return any(needle in str(row[field]).casefold() for field in SEARCH_FIELDS)


@router.get("", summary="Paginated, filtered and searchable masked findings")
def list_findings(
    filters: ReportFilters = Depends(report_filters),
    search: Annotated[str, Query(max_length=120)] = "",
    exposure: Annotated[str | None, Query(max_length=40)] = None,
    sort: Literal["priority", "detected", "risk", "id"] = "priority",
    order: Literal["asc", "desc"] = "desc",
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
    principal: Principal = Depends(require_principal),
):
    with service():
        data = workspace_rows(principal.account_id, filters)
    search = " ".join(search.split())
    rows = [row for row in data.rows if matches(row, search) and (not exposure or row["Exposure"] == exposure)]
    rows.sort(key=SORTS[sort], reverse=order == "desc")
    start, end = page_window(page, page_size, len(rows))
    return {
        "total": len(rows),
        "page": page,
        "page_size": page_size,
        "items": [row_out(row) for row in rows[start:end]],
        "sources_present": data.sources_present,
        "has_demo": data.has_demo,
        "show_demo": data.show_demo,
    }


@router.get("/related", summary="The same masked indicator seen in more than one source")
def related_findings(include_demo: bool = True, principal: Principal = Depends(require_principal)):
    with service():
        data = workspace_rows(principal.account_id, ReportFilters(include_demo=include_demo))
    groups = related(data.findings)
    return [{"indicator": group[0].entity_masked, "type": group[0].entity_type,
             "sources": sorted({f.source_type for f in group}), "finding_ids": [f.id for f in group]}
            for group in groups]


def _visible_row(principal: Principal, finding_id: int, include_demo: bool = True):
    data = workspace_rows(principal.account_id, ReportFilters(include_demo=include_demo))
    row = next((r for r in data.rows if r["Finding ID"] == finding_id), None)
    if row is None:
        raise ApiError(404, "Finding unavailable.")
    return row


@router.get("/{finding_id}", summary="One masked finding with evidence, review history and investigations")
def finding_detail(finding_id: int, principal: Principal = Depends(require_principal)):
    with service():
        row = _visible_row(principal, finding_id)
        _, histories = assessment_index(principal.account_id)
        evidence, _, _, budget = context_view(principal.account_id)
        cases, _, case_links, _ = case_view(principal.account_id)
        with get_session() as db:
            company = member(db, principal.account_id).company_id
            link = db.execute(select(FindingAsset.asset_id).join(Asset, Asset.id == FindingAsset.asset_id)
                              .where(FindingAsset.finding_id == finding_id, Asset.company_id == company)).first()
            from app.models import Finding
            finding = db.get(Finding, finding_id)
            suppressed = bool(link and finding and db.get(
                DismissalRule, (link[0], finding.entity_type, finding.entity_sha256, finding.source_type)))
    linked_cases = {case_id for case_id, fid in case_links if fid == finding_id}
    events = evidence.get(finding_id, [])
    canary_given_to = None
    if row["Type"] == "canary_email" and events and events[0].affected_id:
        from app.workspaces import canary_labels
        with get_session() as db:
            canary_given_to = canary_labels(db, [events[0].affected_id]).get(events[0].affected_id)
    return {
        "finding": row_out(row),
        "reviews": [{"revision": review.revision, "decision": review.decision, "note": review.note,
                     "reviewer": reviewer, "created_at": review.created_at.isoformat(timespec="seconds")}
                    for review, reviewer in histories.get(finding_id, [])],
        "evidence": [{"id": e.id, "observation_id": e.observation_id, "origin": e.origin,
                      "visibility": e.visibility, "validity": e.validity, "environment": e.environment,
                      "created_at": e.created.isoformat(timespec="seconds") if e.created else None}
                     for e in events],
        "investigations": [{"id": c.id, "title": c.title, "status": c.status} for c in cases if c.id in linked_cases],
        "suppressed": suppressed,
        "advisory_available": bool(budget and events and row["Exposure"] in ("Likely exposure", "Unverified finding")
                                   and row["BPS"] >= 50),
        "decisions": list(DECISIONS),
        "playbook": playbooks.steps(row["Type"]),
        "playbook_guide": playbooks.guide(row["Type"]),
        "canary_given_to": canary_given_to,
    }


@router.get("/{finding_id}/timeline", summary="Exposure timeline: published, detected, seen again, reviews, cluster and investigation events")
def finding_timeline(finding_id: int, principal: Principal = Depends(require_principal)):
    from app.timeline import finding_timeline as build
    with service():
        return build(principal.company_id, finding_id)


class ReviewIn(BaseModel):
    decision: Literal["Confirmed", "Rejected", "Needs evidence"]
    note: str = Field(min_length=1, max_length=1000)
    expected_revision: int = Field(ge=0, le=1_000_000)


@router.post("/{finding_id}/review", summary="Record an attribution decision (Owner or Analyst)")
def review(finding_id: int, payload: ReviewIn, principal: Principal = Depends(require_principal)):
    with service():
        record_review(principal.account_id, finding_id, payload.decision, payload.note, payload.expected_revision)
    flagged = []
    if payload.decision == "Confirmed":
        # A confirmed exposure of a member's own address requires that member to change their password.
        from api import account_security
        from app.models import Finding
        with get_session() as db, db.begin():
            finding = db.get(Finding, finding_id)
            flagged = account_security.flag_exposed_members(db, principal.company_id, finding.entity_type,
                                                            finding.entity_sha256)
    return {"ok": True, "members_required_to_change_password": len(flagged)}


@router.post("/{finding_id}/takedown", summary="Registrar abuse contact and a complaint text for a look-alike finding")
def takedown(finding_id: int, principal: Principal = Depends(require_principal)):
    from api.routers.attack_surface import takedown_for
    with service():
        row = _visible_row(principal, finding_id)
        if row["Type"] != "lookalike":
            raise ApiError(400, "A takedown request is available for look-alike domains only.")
        name = row["Indicator (masked)"]
        evidence = [f"EXILENS found {name} on {row['Detected UTC'][:10]} ({row['Source name']}).",
                    f"Detector reasons: {row['Reason']}."]
        brand = row["Asset"]
    return takedown_for(principal.company_id, name, brand, evidence)


class SuppressionIn(BaseModel):
    enabled: bool


@router.post("/{finding_id}/suppression", summary="Suppress or allow future weak matches for 30 days")
def suppression(finding_id: int, payload: SuppressionIn, principal: Principal = Depends(require_principal)):
    with service():
        dismiss_recurrence(principal.account_id, finding_id, payload.enabled)
    return {"ok": True, "suppressed": payload.enabled}


@router.post("/{finding_id}/advisory", summary="Opt-in advisory analysis of the latest evidence (operator-configured)")
def advisory(finding_id: int, principal: Principal = Depends(require_principal)):
    with service():
        evidence, _, _, _ = context_view(principal.account_id)
        events = evidence.get(finding_id, [])
        if not events:
            raise ApiError(404, "Finding unavailable.")
        answer = advisor.advice(principal.account_id, events[0].id)
    return json.loads(answer)
