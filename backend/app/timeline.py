"""Exposure timeline: what happened to one exposure, in order, from records EXILENS already keeps.

Only events with a recorded time appear; nothing is estimated. For a finding:

* **Published**: when the source says the post was published (from the first observation, when the source gives it).
* **Detected**: when EXILENS recorded the finding.
* **Seen again**: every later evidence record (the same indicator re-observed at a source).
* **Also seen at**: the same indicator (same type and SHA-256 digest) found at another source of the workspace.
* **Correlated / cluster decision**: the exposure cluster that holds it, and an analyst's decision on that cluster.
* **Review**: each attribution decision, with the reviewer.
* **Investigation**: each status change of an investigation that holds the finding.

A cluster's timeline merges the timelines of its member findings with the cluster's own events. Indicators are masked
and source addresses are shown as they are on the Findings page; secrets are never stored, so never shown.
Every query is restricted to the caller's workspace.
"""
from datetime import timezone

from sqlalchemy import select

from app.context_models import Evidence
from app.db import get_session
from app.intel_models import ClusterMember, ExposureCluster
from app.models import (Account, Asset, AttributionReview, Case, CaseEvent, CaseEvidence, Finding, FindingAsset,
                        Observation)

LIMIT = 300
ORDER = ("published", "detected", "seen_again", "also_seen", "correlated", "review", "cluster_decision",
         "investigation")


def _utc(value):
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _event(kind, at, text, values=None, **extra):
    from api.rows import safe_url
    if "url" in extra:
        extra["url"] = safe_url(extra["url"])      # only http(s) or demo links, as on the Findings page
    return {"kind": kind, "at": _utc(at), "text": text, "values": values or {}, **extra}


def _workspace_findings(db, company_id, finding_ids):
    return {f.id: f for f in db.scalars(
        select(Finding).join(FindingAsset, FindingAsset.finding_id == Finding.id)
        .join(Asset, Asset.id == FindingAsset.asset_id)
        .where(Finding.id.in_(finding_ids), Asset.company_id == company_id))}


def _events_for(db, company_id, findings, *, siblings=True):
    """Timeline events of the given findings (already checked to belong to the workspace)."""
    from app.correlation import display_id
    ids = list(findings)
    events = []
    for finding in findings.values():
        events.append(_event("detected", finding.created_at, "Detected in {source} ({name}).",
                             {"source": finding.source_type, "name": finding.source_name}, finding_id=finding.id,
                             indicator=finding.entity_masked, url=finding.source_url))
    first = {}
    for evidence, source, url, published in db.execute(
            select(Evidence, Observation.source, Observation.url, Observation.published)
            .outerjoin(Observation, Observation.id == Evidence.observation_id)
            .where(Evidence.finding_id.in_(ids)).order_by(Evidence.id)):
        if evidence.finding_id not in first:
            first[evidence.finding_id] = evidence.id
            if published is not None:
                events.append(_event("published", published, "Published at the source ({source}).",
                                     {"source": source or findings[evidence.finding_id].source_type},
                                     finding_id=evidence.finding_id, url=url))
            continue
        events.append(_event("seen_again", evidence.created, "Seen again in {source}.",
                             {"source": source or evidence.origin}, finding_id=evidence.finding_id, url=url))
    if siblings:
        digests = {(f.entity_type, f.entity_sha256) for f in findings.values()}
        for other in db.scalars(
                select(Finding).join(FindingAsset, FindingAsset.finding_id == Finding.id)
                .join(Asset, Asset.id == FindingAsset.asset_id)
                .where(Asset.company_id == company_id, Finding.entity_sha256.in_({d for _, d in digests}),
                       Finding.id.not_in(ids)).order_by(Finding.created_at).limit(50)):
            if (other.entity_type, other.entity_sha256) in digests:
                events.append(_event("also_seen", other.created_at, "The same indicator was also found in {source}.",
                                     {"source": other.source_type}, finding_id=other.id, url=other.source_url))
    for review, email in db.execute(
            select(AttributionReview, Account.email).join(Account, Account.id == AttributionReview.reviewer_id)
            .where(AttributionReview.finding_id.in_(ids)).order_by(AttributionReview.created_at)):
        events.append(_event("review", review.created_at, "Attribution decision: {decision}.",
                             {"decision": review.decision}, finding_id=review.finding_id, actor=email,
                             note=review.note))
    clusters = db.execute(select(ExposureCluster, ClusterMember.finding_id)
                          .join(ClusterMember, ClusterMember.cluster_id == ExposureCluster.id)
                          .where(ClusterMember.finding_id.in_(ids), ExposureCluster.company_id == company_id)).all()
    seen_clusters = {}
    for cluster, _ in clusters:
        seen_clusters[cluster.id] = cluster
    for cluster in seen_clusters.values():
        label = display_id(cluster)
        events.append(_event("correlated", cluster.created_at, "Grouped into exposure cluster {cluster}.",
                             {"cluster": label}, cluster_id=cluster.id))
        if cluster.decided_at is not None:
            actor = db.scalar(select(Account.email).where(Account.id == cluster.decided_by)) if cluster.decided_by else None
            events.append(_event("cluster_decision", cluster.decided_at, "Cluster {cluster} marked {status}.",
                                 {"cluster": label, "status": cluster.status}, cluster_id=cluster.id, actor=actor))
    case_ids = {case_id for case_id, in db.execute(
        select(CaseEvidence.case_id).join(Case, Case.id == CaseEvidence.case_id)
        .where(CaseEvidence.finding_id.in_(ids), Case.company_id == company_id))}
    if case_ids:
        titles = dict(db.execute(select(Case.id, Case.title).where(Case.id.in_(case_ids))).all())
        for event, email in db.execute(select(CaseEvent, Account.email).join(Account, Account.id == CaseEvent.actor)
                                       .where(CaseEvent.case_id.in_(case_ids)).order_by(CaseEvent.id)):
            events.append(_event("investigation", event.created, "Investigation “{title}”: {status}.",
                                 {"title": titles.get(event.case_id, ""), "status": event.status},
                                 case_id=event.case_id, actor=email, note=event.note))
    events.sort(key=lambda e: (e["at"] or _utc(min(f.created_at for f in findings.values())), ORDER.index(e["kind"])))
    return events[:LIMIT]


def _out(events):
    return [{**e, "at": e["at"].isoformat(timespec="seconds") if e["at"] else None} for e in events]


def _summary(events):
    times = [e["at"] for e in events if e["at"] is not None]
    published = [e["at"] for e in events if e["kind"] == "published"]
    detected = [e["at"] for e in events if e["kind"] == "detected"]
    sources = sorted({e["values"].get("source") for e in events
                      if e["kind"] in ("detected", "also_seen", "seen_again") and e["values"].get("source")})
    first_public = min(published) if published else None
    first_detected = min(detected) if detected else None
    lag = None
    if first_public and first_detected:
        lag = round(max(0.0, (first_detected - first_public).total_seconds() / 3600), 1)
    return {"first_event": min(times).isoformat(timespec="seconds") if times else None,
            "last_event": max(times).isoformat(timespec="seconds") if times else None,
            "events": len(events), "sources": sources, "detection_lag_hours": lag}


def finding_timeline(company_id, finding_id):
    with get_session() as db:
        findings = _workspace_findings(db, company_id, [finding_id])
        if not findings:
            raise ValueError("Finding unavailable.")
        events = _events_for(db, company_id, findings)
    return {"finding_id": finding_id, "summary": _summary(events), "events": _out(events)}


def cluster_timeline(company_id, cluster_id):
    from app.correlation import display_id
    with get_session() as db:
        cluster = db.scalar(select(ExposureCluster).where(ExposureCluster.id == cluster_id,
                                                          ExposureCluster.company_id == company_id))
        if cluster is None:
            raise ValueError("Exposure cluster unavailable.")
        ids = list(db.scalars(select(ClusterMember.finding_id).where(ClusterMember.cluster_id == cluster.id)))
        findings = _workspace_findings(db, company_id, ids)
        events = _events_for(db, company_id, findings, siblings=False) if findings else []
        label, status = display_id(cluster), cluster.status
    return {"cluster_id": cluster_id, "display_id": label, "status": status, "summary": _summary(events),
            "events": _out(events)}
