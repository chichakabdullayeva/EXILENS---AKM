from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app.assessment import BUSINESS_PRIORITY, score_evidence
from app.context_models import AIConsent, AssetRelation, Evidence, Policy
from app.db import get_session
from app.models import Asset, AttributionReview, Delivery, Finding, FindingAsset
from app.workspaces import member, owned_asset

CATEGORIES = {"project":"Project reference","brand":"Public mention","brand_variant":"Brand impersonation","cloud_tenant":"Infrastructure","domain": "Public mention", "email": "Employee email", "username": "Username",
              "credential_marker": "Credential", "credential_pair": "Credential","registered_secret": "Credential", "github_alert": "Credential",
              "local_secret": "Credential", "local_record": "Customer identifier",
              "document_fragment": "Source or document", "document_marker": "Source or document",
              "document_similar": "Source or document", "document_partial": "Source or document",
              "ip": "Infrastructure", "lookalike": "Brand impersonation",
              "ransomware_claim": "Ransomware claim", "canary_email": "Canary email", "api_token": "Credential",
              "email_security": "Email security", "subdomain": "Infrastructure", "subdomain_takeover": "Infrastructure",
              "darkweb_mention": "Dark web mention", "kev_vulnerability": "Vulnerability",
              "phishing_url": "Brand impersonation", "misp_indicator": "Threat intelligence",
              "crawl_exposure": "Infrastructure"}
RELATIONS = ("operates", "hosts", "depends on", "belongs to")
ALERT_MIN_BPS = BUSINESS_PRIORITY["Medium"]
EXACT = {"registered_secret", "document_fragment", "local_secret", "local_record"}


def latest(db, model, column, **where):
    return db.scalar(select(model).filter_by(**where).order_by(column.desc()).limit(1))


def classify(finding, asset, evidence, policy=None, review=None):
    category = CATEGORIES.get(finding.entity_type, "Other")
    priority = policy.priority if policy else asset.priority
    visibility = evidence.visibility if evidence else "unknown"
    validity = evidence.validity if evidence else "unknown"
    environment = evidence.environment if evidence else "unknown"
    tcs, reason = score_evidence(finding)
    exact = finding.entity_type in EXACT
    if exact and finding.entity_type.startswith("local_"):
        tcs, reason = 95, "Exact customer-side match"
    public = visibility == "public"
    canary = finding.entity_type == "canary_email"
    if review and review.decision == "Rejected":
        state = "False positive"
    elif canary:
        # A canary address is given to one party only, so seeing it anywhere proves that party leaked it.
        state = "Confirmed exposure"
    elif public and exact and finding.entity_type != "local_record" and environment != "test":
        state = "Confirmed exposure"
    elif public and finding.entity_type in {"github_alert", "registered_secret", "document_fragment", "ransomware_claim",
                                           "local_secret", "local_record"}:
        state = "Likely exposure"
    else:
        state = "Unverified finding"
    if not public and not canary:
        tcs = min(40, tcs)
        reason += "; public visibility unproven"
    if environment == "test":
        tcs = min(50, tcs)
        reason += "; test context"
    if state == "False positive":
        tcs, reason = 0, "Analyst rejected association"
    bps = BUSINESS_PRIORITY[priority]
    escalate = state in ("Confirmed exposure", "Likely exposure") and bps >= 75 and validity != "inactive"
    return {"Category":category, "Business priority":priority, "BPS":bps, "TCS":tcs, "TCS reason":reason,
            "Policy revision":policy.revision if policy else 0, "Exposure":state, "Visibility":visibility,
            "Validity":validity, "Environment":environment, "Escalate":escalate}


def decision(db, finding, asset):
    evidence = latest(db, Evidence, Evidence.id, finding_id=finding.id)
    policy = latest(db, Policy, Policy.revision, company_id=asset.company_id,
                    category=CATEGORIES.get(finding.entity_type, "Other"))
    review = latest(db, AttributionReview, AttributionReview.revision, finding_id=finding.id)
    affected = db.get(Asset,evidence.affected_id) if evidence and evidence.affected_id else None
    return classify(finding, affected or asset, evidence, None if affected else policy, review)


def notification_kind(db, finding, asset):
    if finding.source_url.startswith("demo://"):
        return None
    assessment = decision(db, finding, asset)
    if assessment["Escalate"]:
        return "exposure"
    # Medium (the default for a new domain) and above alert; only Low-priority assets stay quiet.
    if (assessment["BPS"] < ALERT_MIN_BPS or assessment["Validity"] == "inactive"
            or assessment["Environment"] == "test" or assessment["Exposure"] == "False positive"):
        return None
    if finding.entity_type == "canary_email":
        return "priority"
    if (assessment["Visibility"] == "public" and assessment["TCS"] >= 65
            and finding.risk_level == "HIGH" and finding.entity_type in {"email", "credential_marker", "credential_pair",
                                                                       "ransomware_claim", "api_token",
                                                                       "subdomain_takeover", "lookalike",
                                                                       "darkweb_mention"}):
        return "priority"
    review = latest(db, AttributionReview, AttributionReview.revision, finding_id=finding.id)
    return "priority" if review and review.decision == "Confirmed" else None


def queue_alert(db, finding, asset):
    kind = notification_kind(db, finding, asset)
    if kind is None:
        return
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    from sqlalchemy.dialects.sqlite import insert as sqlite_insert
    insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
    from app.context_models import CaseTrigger
    from app.models import Account, Case, CaseEvidence
    trigger = None
    if kind == "exposure":
        trigger = db.scalar(insert(CaseTrigger).values(finding_id=finding.id)
                            .on_conflict_do_nothing().returning(CaseTrigger.finding_id))
    if trigger is not None:
        owner = db.scalar(select(Account.id).where(Account.company_id == asset.company_id,
                          Account.role == "Owner").order_by(Account.id).limit(1))
        if owner is not None:
            case = Case(company_id=asset.company_id,title=f"Exposure review #{finding.id}",
                        status="Open",assignee=owner,revision=1)
            db.add(case)
            db.flush()
            db.get(CaseTrigger,finding.id).case_id = case.id
            db.add(CaseEvidence(case_id=case.id,finding_id=finding.id))
    from app.ntfy import configured as ntfy_configured
    from app.team_alerts import configured as team_configured
    channels = ("webhook", "telegram", "email") + (("ntfy",) if ntfy_configured(db, asset.company_id) else ())
    channels += ("team",) if team_configured(db, asset) else ()          # the asset's owner team, by email
    for channel in channels:
        db.execute(insert(Delivery).values(finding_id=finding.id, channel=channel).on_conflict_do_nothing())
        db.execute(update(Delivery).where(Delivery.finding_id == finding.id, Delivery.channel == channel,
                   Delivery.status == "Suppressed").values(status="Pending", due=0))


def persist_evidence(db, finding, asset, observation, visibility, validity, environment, origin, affected_id=None):
    current = latest(db, Evidence, Evidence.id, finding_id=finding.id)
    fields = dict(affected_id=affected_id, observation_id=observation, visibility=visibility, validity=validity,
                  environment=environment, origin=origin)
    if not current or any(getattr(current, key) != value for key, value in fields.items()):
        db.add(Evidence(finding_id=finding.id, **fields))
        db.flush()
    queue_alert(db, finding, asset)


def context_view(account_id):
    with get_session() as db:
        company = member(db, account_id).company_id
        entries = db.scalars(select(Evidence).join(FindingAsset, FindingAsset.finding_id == Evidence.finding_id)
                             .join(Asset).where(Asset.company_id == company).order_by(Evidence.id.desc())).all()
        history = {}
        for event in entries:
            history.setdefault(event.finding_id, []).append(event)
        policies = db.scalars(select(Policy).where(Policy.company_id == company).order_by(Policy.revision)).all()
        relations = db.scalars(select(AssetRelation).join(Asset, AssetRelation.parent == Asset.id)
                               .where(Asset.company_id == company, AssetRelation.expires > datetime.now(timezone.utc))).all()
        consent = db.get(AIConsent, company)
        return history, {p.category:p for p in policies}, relations, consent.daily_limit if consent else 0


def set_policy(account_id, category, priority):
    if category not in CATEGORIES.values() or priority not in BUSINESS_PRIORITY:
        raise ValueError("Invalid category or priority.")
    try:
        with get_session() as db, db.begin():
            company = member(db, account_id, owner=True).company_id
            last = latest(db, Policy, Policy.revision, company_id=company, category=category)
            if last and last.priority == priority:
                return
            db.add(Policy(company_id=company, category=category, priority=priority,
                          revision=1 if not last else last.revision+1, actor=account_id))
            db.flush()
            kinds = [k for k,v in CATEGORIES.items() if v == category]
            query = (select(Finding, Asset).join(FindingAsset, FindingAsset.finding_id == Finding.id)
                     .join(Asset, FindingAsset.asset_id == Asset.id)
                     .where(Asset.company_id == company, Finding.entity_type.in_(kinds)))
            for finding, asset in db.execute(query):
                queue_alert(db, finding, asset)
    except IntegrityError as exc:
        raise ValueError("Policy changed concurrently. Refresh and retry.") from exc


def link_assets(account_id, parent, child, relation, reference, days):
    if parent == child or relation not in RELATIONS or not 1 <= days <= 365 or not 1 <= len(reference.strip()) <= 200:
        raise ValueError("Choose distinct assets, a reference and a validity period (1–365 days).")
    with get_session() as db, db.begin():
        for asset_id in (parent, child):
            owned_asset(db, account_id, asset_id)
        obj = db.scalar(select(AssetRelation).filter_by(parent=parent,child=child,relation=relation))
        if obj is None:
            obj = AssetRelation(parent=parent,child=child,relation=relation)
            db.add(obj)
        obj.actor, obj.reference = account_id, reference.strip()
        obj.expires = datetime.now(timezone.utc) + timedelta(days=days)
