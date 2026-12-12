"""Incident cases (app.cases) and the existing Jira ticket workflow (app.jira).

A Jira ticket is reported as linked only when the backend stored a verified issue key. A request that
Jira did not confirm stays "Awaiting Jira verification" and is never shown as created.
"""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from api.deps import service
from api.errors import ApiError
from api.rows import ReportFilters, workspace_rows
from api.security import Principal, require_principal
from app.cases import STATES, case_view, save_case
from app.jira import case_jira_status, create_case_issue, verify_case_issue
from app.overview_data import case_severity

router = APIRouter(prefix="/investigations", tags=["investigations"])
Status = Literal["Open", "Investigating", "Resolved", "Closed"]


def _context(principal: Principal):
    cases, events, evidence, members = case_view(principal.account_id)
    data = workspace_rows(principal.account_id, ReportFilters(include_demo=True))
    findings = {f.id: f for f in data.findings}
    linked: dict[int, list[int]] = {}
    for case_id, finding_id in evidence:
        linked.setdefault(case_id, []).append(finding_id)
    return cases, events, linked, members, findings


def _case_out(case, linked, members, risk_by_id):
    ids = linked.get(case.id, [])
    return {"id": case.id, "title": case.title, "status": case.status, "revision": case.revision,
            "assignee_id": case.assignee, "assignee": members.get(case.assignee),
            "severity": case_severity(ids, risk_by_id), "findings": len(ids)}


def _assignable(principal):
    """Members who can own an investigation (removed members keep their name in history only)."""
    from sqlalchemy import select
    from app.db import get_session
    from app.models import Account
    with get_session() as db:
        return set(db.scalars(select(Account.id).where(Account.company_id == principal.company_id,
                                                       Account.role != "Removed")).all())


@router.get("", summary="Workspace investigations")
def list_cases(principal: Principal = Depends(require_principal)):
    with service():
        cases, _, linked, members, findings = _context(principal)
        assignable = _assignable(principal)
    risk_by_id = {fid: f.risk_level for fid, f in findings.items()}
    return {
        "items": [_case_out(c, linked, members, risk_by_id) for c in cases],
        "members": [{"id": mid, "email": email} for mid, email in members.items() if mid in assignable],
        "states": list(STATES),
        "findings": [{"id": f.id, "indicator": f.entity_masked, "source_name": f.source_name,
                      "risk": f.risk_level} for f in sorted(findings.values(), key=lambda f: -f.id)[:500]],
    }


def _jira(principal: Principal, case_id: int):
    issue, configured = case_jira_status(principal.account_id, case_id)
    if issue and issue.key:
        state = "Jira ticket linked"
    elif issue:
        state = "Awaiting Jira verification"
    elif configured:
        state = "No Jira ticket yet"
    else:
        state = "Not configured"
    return {"state": state, "configured": configured,
            "key": issue.key if issue else None,
            "label": issue.label if issue and not issue.key else None,
            "url": f"{issue.site}/browse/{issue.key}" if issue and issue.key else None}


@router.get("/{case_id}", summary="Investigation detail with masked evidence, timeline and Jira state")
def case_detail(case_id: int, principal: Principal = Depends(require_principal)):
    with service():
        cases, events, linked, members, findings = _context(principal)
        case = next((c for c in cases if c.id == case_id), None)
        if case is None:
            raise ApiError(404, "Investigation unavailable.")
        jira = _jira(principal, case_id)
    risk_by_id = {fid: f.risk_level for fid, f in findings.items()}
    return {
        "case": _case_out(case, linked, members, risk_by_id),
        "evidence": [{"id": fid, "indicator": findings[fid].entity_masked, "source_name": findings[fid].source_name,
                      "source": findings[fid].source_type, "risk": findings[fid].risk_level}
                     for fid in linked.get(case_id, []) if fid in findings],
        "events": [{"id": e.id, "created_at": e.created.isoformat(timespec="seconds") if e.created else None,
                    "author": members.get(e.actor), "assignee": members.get(e.assignee), "status": e.status,
                    "note": e.note} for e in events if e.case_id == case_id],
        "jira": jira,
    }


class CaseIn(BaseModel):
    title: str = Field(min_length=1, max_length=150)
    note: str = Field(min_length=1, max_length=1000)
    status: Status = "Open"
    assignee_id: int = Field(ge=1)
    finding_ids: list[int] = Field(min_length=1, max_length=200)


@router.post("", status_code=201, summary="Open an investigation with at least one finding as evidence")
def create_case(payload: CaseIn, principal: Principal = Depends(require_principal)):
    with service():
        case_id = save_case(principal.account_id, payload.title, payload.note, payload.status,
                            payload.assignee_id, payload.finding_ids)
    return {"id": case_id}


class CaseUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=150)
    note: str = Field(min_length=1, max_length=1000)
    status: Status
    assignee_id: int = Field(ge=1)
    add_finding_ids: list[int] = Field(default_factory=list, max_length=200)
    revision: int = Field(ge=0)


@router.put("/{case_id}", summary="Update status, assignee and notes; add evidence (optimistic revision check)")
def update_case(case_id: int, payload: CaseUpdate, principal: Principal = Depends(require_principal)):
    with service():
        cases, _, linked, _, _ = _context(principal)
        if not any(c.id == case_id for c in cases):
            raise ApiError(404, "Investigation unavailable.")
        prior = linked.get(case_id, [])
        save_case(principal.account_id, payload.title, payload.note, payload.status, payload.assignee_id,
                  list(dict.fromkeys([*prior, *payload.add_finding_ids])), case_id, payload.revision)
    return {"id": case_id}


@router.post("/{case_id}/jira", summary="Create the Jira ticket for this investigation")
def create_jira(case_id: int, principal: Principal = Depends(require_principal)):
    with service():
        key = create_case_issue(principal.account_id, case_id)
        return {"key": key, "jira": _jira(principal, case_id)}


class JiraKeyIn(BaseModel):
    key: str = Field(min_length=3, max_length=64)


@router.post("/{case_id}/jira/verify", summary="Link a Jira ticket by key after verifying its label in Jira")
def verify_jira(case_id: int, payload: JiraKeyIn, principal: Principal = Depends(require_principal)):
    with service():
        verify_case_issue(principal.account_id, case_id, payload.key)
        return {"jira": _jira(principal, case_id)}
