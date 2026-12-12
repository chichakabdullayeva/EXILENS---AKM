"""Cross-source correlation: the same exposed indicator found in several places becomes one exposure cluster.

A workspace's findings are grouped by what was exposed, never by where it was found:

* the same address (email, address:password pair or canary address) → one account;
* the same username, the same access token or registered secret (compared by their stored SHA-256 digest, so no
  plaintext is needed), the same registered document (exact fragment or similarity match) or the same look-alike
  host.

Domain mentions, IP addresses, document classification markers and credential keywords are never correlated on their
own: they are shared by unrelated posts, and grouping on them would merge unrelated incidents.

A cluster exists when one indicator was seen at two or more locations. Its confidence is explained in words:
High with three or more independent source types (or two for exact proof: a credential pair, a registered secret or
document, a canary address), Medium with two source types, Low when every location is in one source type (reposts).
Analysts confirm or reject a cluster; confirming records a "Confirmed" attribution review on each member finding that
has no decision yet, rejecting only marks the grouping as wrong and leaves every finding's own decision untouched.
"""
import hashlib
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.db import get_session
from app.intel_models import ClusterMember, ExposureCluster
from app.models import Asset, AttributionReview, Company, Finding, FindingAsset

GROUPS = {"email": "account", "credential_pair": "account", "canary_email": "account", "username": "username",
          "api_token": "secret", "registered_secret": "secret", "document_fragment": "document",
          "document_similar": "document", "document_partial": "document", "lookalike": "lookalike host"}
EXACT_PROOF = {"credential_pair", "registered_secret", "document_fragment", "document_similar", "canary_email"}
STATES = ("Open", "Confirmed", "Rejected")
PRIORITY_ORDER = {"Low": 0, "Medium": 1, "High": 2, "Critical": 3}
GROUP_WORDS = {"account": "address", "username": "username", "secret": "secret (compared by SHA-256 digest)",
               "document": "registered document", "lookalike host": "look-alike host"}


def cluster_key(entity_type, digest, masked):
    group = GROUPS[entity_type]
    if entity_type in ("document_similar", "document_partial"):
        # The value names the document and the share matched; the document is what is correlated.
        digest = hashlib.sha256(masked.split(":", 1)[0].casefold().encode()).hexdigest()
    return group, hashlib.sha256(f"{group}|{digest}".encode()).hexdigest()


def _company_findings(db, company_id):
    return db.execute(
        select(Finding.id, Finding.entity_type, Finding.entity_sha256, Finding.entity_masked, Finding.source_type,
               Finding.source_url)
        .join(FindingAsset, FindingAsset.finding_id == Finding.id).join(Asset, Asset.id == FindingAsset.asset_id)
        .where(Asset.company_id == company_id, Finding.entity_type.in_(GROUPS),
               ~Finding.source_url.startswith("demo://"))).all()


def correlate(company_id):
    """Create or extend the workspace's clusters from its findings; return the number of new memberships."""
    added = 0
    with get_session() as db, db.begin():
        groups = {}
        for finding_id, kind, digest, masked, _, url in _company_findings(db, company_id):
            _, key = cluster_key(kind, digest, masked)
            entry = groups.setdefault(key, {"kind": kind, "masked": masked, "findings": set(), "urls": set()})
            entry["findings"].add(finding_id)
            entry["urls"].add(url)
        existing = {c.key: c for c in db.scalars(select(ExposureCluster).where(ExposureCluster.company_id == company_id))}
        for key, entry in groups.items():
            if len(entry["urls"]) < 2:
                continue
            cluster = existing.get(key)
            if cluster is None:
                cluster = ExposureCluster(company_id=company_id, key=key, entity_type=entry["kind"],
                                          entity_masked=entry["masked"][:256])
                db.add(cluster)
                db.flush()
            members = set(db.scalars(select(ClusterMember.finding_id).where(ClusterMember.cluster_id == cluster.id)))
            for finding_id in sorted(entry["findings"] - members):
                db.add(ClusterMember(cluster_id=cluster.id, finding_id=finding_id))
                added += 1
    return added


def correlate_all():
    """Worker job: correlate every workspace; return the number of new memberships."""
    with get_session() as db:
        companies = list(db.scalars(select(Company.id)))
    return sum(correlate(company_id) for company_id in companies)


def confidence(kinds, source_types, locations):
    types = len(source_types)
    if types >= 3 or (types >= 2 and kinds & EXACT_PROOF):
        level = "High"
    elif types == 2:
        level = "Medium"
    else:
        level = "Low"
    return level


def explain(group, kinds, source_types, locations):
    sources = ", ".join(sorted(source_types))
    reasons = [f"The same {GROUP_WORDS[group]} appears at {locations} locations in {len(source_types)} "
               f"independent source type(s): {sources}."]
    if kinds & EXACT_PROOF:
        reasons.append("At least one observation is exact proof (credential pair, registered secret or document, "
                       "or canary address).")
    if len(source_types) == 1:
        reasons.append("All locations are in one source type, so they may be reposts of one leak.")
    return reasons


def display_id(cluster):
    year = (cluster.created_at or datetime.now(timezone.utc)).year
    return f"EX-{year}-{cluster.id:04d}"


def clusters(company_id):
    """Every cluster of the workspace with its members, sources, dates, confidence and business priority."""
    correlate(company_id)
    with get_session() as db:
        rows = db.execute(
            select(ExposureCluster, Finding, Asset.priority)
            .join(ClusterMember, ClusterMember.cluster_id == ExposureCluster.id)
            .join(Finding, Finding.id == ClusterMember.finding_id)
            .join(FindingAsset, FindingAsset.finding_id == Finding.id).join(Asset, Asset.id == FindingAsset.asset_id)
            .where(ExposureCluster.company_id == company_id, Asset.company_id == company_id)
            .order_by(ExposureCluster.id, Finding.created_at)).all()
        out = {}
        for cluster, finding, priority in rows:
            item = out.setdefault(cluster.id, {"cluster": cluster, "findings": {}, "priority": "Low"})
            item["findings"][finding.id] = finding
            if PRIORITY_ORDER.get(priority, 0) > PRIORITY_ORDER[item["priority"]]:
                item["priority"] = priority
        result = []
        for item in out.values():
            cluster, findings = item["cluster"], list(item["findings"].values())
            kinds = {f.entity_type for f in findings}
            source_types = {f.source_type for f in findings}
            locations = len({f.source_url for f in findings})
            group = GROUPS.get(cluster.entity_type, "account")
            seen = [f.created_at for f in findings]
            result.append({
                "id": cluster.id, "display_id": display_id(cluster), "indicator": cluster.entity_masked,
                "group": group, "status": cluster.status,
                "findings": len(findings), "sources": sorted(source_types), "locations": locations,
                "first_seen": min(seen), "last_seen": max(seen),
                "confidence": confidence(kinds, source_types, locations),
                "reasons": explain(group, kinds, source_types, locations),
                "exact_proof": bool(kinds & EXACT_PROOF),
                "business_priority": item["priority"],
                "highest_risk": max((f.risk_score for f in findings), default=0),
                "members": [{"finding_id": f.id, "source": f.source_type, "source_name": f.source_name,
                             "url": f.source_url, "indicator": f.entity_masked, "type": f.entity_type,
                             "risk": f.risk_level, "found": f.created_at} for f in findings],
            })
        return sorted(result, key=lambda c: (c["status"] != "Open", -PRIORITY_ORDER[c["business_priority"]],
                                             c["confidence"] != "High", -c["findings"]))


def decide(account_id, cluster_id, decision, note):
    """Confirm, reject or reopen a cluster. Returns how many member findings received a Confirmed review."""
    from app.assessment import record_review
    from app.workspaces import member
    note = " ".join((note or "").split())
    if decision not in STATES or not 1 <= len(note) <= 900:
        raise ValueError("Select a decision and enter a reason (1 to 900 characters).")
    with get_session() as db, db.begin():
        account = member(db, account_id)
        cluster = db.scalar(select(ExposureCluster).where(ExposureCluster.id == cluster_id,
                                                          ExposureCluster.company_id == account.company_id))
        if cluster is None:
            raise ValueError("Exposure cluster unavailable.")
        cluster.status, cluster.decided_by = decision, account.id
        cluster.decided_at = datetime.now(timezone.utc)
        label = display_id(cluster)
        finding_ids = list(db.scalars(select(ClusterMember.finding_id).where(ClusterMember.cluster_id == cluster.id)))
    confirmed = 0
    if decision != "Confirmed":
        return confirmed
    for finding_id in finding_ids:
        with get_session() as db:
            revision = db.scalar(select(func.max(AttributionReview.revision))
                                 .where(AttributionReview.finding_id == finding_id)) or 0
        if revision:
            continue   # an analyst already decided this finding; the cluster never overrides it
        try:
            record_review(account_id, finding_id, "Confirmed", f"Confirmed with exposure cluster {label}: {note}", 0)
            confirmed += 1
        except (ValueError, IntegrityError):
            continue   # decided concurrently: keep that decision
    return confirmed
