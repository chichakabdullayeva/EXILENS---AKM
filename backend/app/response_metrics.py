"""Response-time metrics for the findings in a report: time to detect, to triage and to resolve.

- Time to detect: from when the source published the post (when the source says so) to when EXILENS recorded it.
- Time to triage: from detection to the first attribution decision.
- Time to resolve: from opening an investigation that holds the finding to marking it Resolved or Closed.
Medians are used because a few very old posts or forgotten cases would distort an average.
"""
from datetime import timezone
from statistics import median

from sqlalchemy import func, select

from app.context_models import Evidence
from app.db import get_session
from app.models import AttributionReview, CaseEvent, CaseEvidence, Finding, Observation

RESOLVED = ("Resolved", "Closed")


def _utc(value):
    return value.replace(tzinfo=timezone.utc) if value is not None and value.tzinfo is None else value


def _median(values):
    return round(median(values), 1) if values else None


def summary(finding_ids):
    ids = list(finding_ids)
    empty = {"detection": {"median_minutes": None, "samples": 0},
             "triage": {"median_hours": None, "samples": 0, "pending": len(ids)},
             "resolution": {"median_hours": None, "resolved": 0, "open": 0}}
    if not ids:
        return empty
    with get_session() as db:
        first_evidence = (select(Evidence.finding_id, func.min(Evidence.id).label("evidence_id"))
                          .where(Evidence.finding_id.in_(ids)).group_by(Evidence.finding_id).subquery())
        published = db.execute(select(Finding.created_at, Observation.published)
                               .join(first_evidence, first_evidence.c.finding_id == Finding.id)
                               .join(Evidence, Evidence.id == first_evidence.c.evidence_id)
                               .join(Observation, Observation.id == Evidence.observation_id)
                               .where(Observation.published.is_not(None))).all()
        reviews = dict(db.execute(select(AttributionReview.finding_id, func.min(AttributionReview.created_at))
                                  .where(AttributionReview.finding_id.in_(ids))
                                  .group_by(AttributionReview.finding_id)).all())
        created = dict(db.execute(select(Finding.id, Finding.created_at).where(Finding.id.in_(ids))).all())
        case_ids = set(db.scalars(select(CaseEvidence.case_id).where(CaseEvidence.finding_id.in_(ids))))
        events = db.execute(select(CaseEvent.case_id, CaseEvent.status, CaseEvent.created)
                            .where(CaseEvent.case_id.in_(case_ids)).order_by(CaseEvent.id)).all() if case_ids else []
    detection = [max(0.0, (_utc(found) - _utc(posted)).total_seconds() / 60) for found, posted in published]
    triage = [max(0.0, (_utc(reviews[fid]) - _utc(created[fid])).total_seconds() / 3600) for fid in reviews if fid in created]
    opened, closed = {}, {}
    for case_id, status, at in events:
        opened.setdefault(case_id, _utc(at))
        if status in RESOLVED and case_id not in closed:
            closed[case_id] = _utc(at)
    resolution = [max(0.0, (closed[c] - opened[c]).total_seconds() / 3600) for c in closed if c in opened]
    return {"detection": {"median_minutes": _median(detection), "samples": len(detection)},
            "triage": {"median_hours": _median(triage), "samples": len(triage), "pending": len(ids) - len(triage)},
            "resolution": {"median_hours": _median(resolution), "resolved": len(closed),
                           "open": len(case_ids) - len(closed)}}
