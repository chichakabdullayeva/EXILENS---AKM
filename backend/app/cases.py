from collections import defaultdict

from sqlalchemy import select, update

from app.db import get_session
from app.models import Account, Asset, Case, CaseEvent, CaseEvidence, FindingAsset
from app.workspaces import member

STATES = ("Open", "Investigating", "Resolved", "Closed")


def related(findings):
    groups = defaultdict(list)
    for finding in findings:
        if finding.entity_type not in ("domain", "document_marker", "credential_marker", "github_alert"):
            groups[(finding.source_url.startswith("demo://"), finding.entity_type, finding.entity_sha256)].append(finding)
    return [items for items in groups.values() if len({f.source_type for f in items}) > 1]


def case_view(account_id):
    with get_session() as db:
        company = member(db, account_id).company_id
        cases = db.scalars(select(Case).where(Case.company_id == company).order_by(Case.id.desc())).all()
        events = db.scalars(select(CaseEvent).join(Case).where(Case.company_id == company)
                            .order_by(CaseEvent.id.desc())).all()
        evidence = db.execute(select(CaseEvidence.case_id, CaseEvidence.finding_id)
                              .join(Case).where(Case.company_id == company)).all()
        members = dict(db.execute(select(Account.id, Account.email).where(Account.company_id == company)).all())
        return cases, events, evidence, members


def save_case(account_id, title, note, status, assignee, findings, case_id=None, revision=0):
    title, note = title.strip(), note.strip()
    if not (0 < len(title) <= 150 and 0 < len(note) <= 1000 and status in STATES and findings):
        raise ValueError("Enter a title, an investigation note, a status and at least one evidence item.")
    with get_session() as db, db.begin():
        company = member(db, account_id).company_id
        if not db.scalar(select(Account.id).where(Account.id == assignee, Account.company_id == company,
                                                  Account.role != "Removed")):
            raise ValueError("Assignee unavailable.")
        ids = set(findings)
        visible = db.scalars(select(FindingAsset.finding_id).join(Asset).where(
            Asset.company_id == company, FindingAsset.finding_id.in_(ids))).all()
        if set(visible) != ids:
            raise ValueError("Evidence unavailable.")
        values = dict(title=title, status=status, assignee=assignee, revision=revision+1)
        if case_id is None:
            case = Case(company_id=company, **values)
            db.add(case)
            db.flush()
            case_id = case.id
        else:
            changed = db.execute(update(Case).where(Case.id == case_id, Case.company_id == company,
                                 Case.revision == revision).values(**values)).rowcount
            if not changed:
                raise ValueError("Case changed or unavailable. Refresh.")
            ids -= set(db.scalars(select(CaseEvidence.finding_id).where(CaseEvidence.case_id == case_id)))
        for fid in ids:
            db.add(CaseEvidence(case_id=case_id, finding_id=fid))
        db.add(CaseEvent(case_id=case_id, actor=account_id, note=note, status=status, assignee=assignee))
        return case_id
