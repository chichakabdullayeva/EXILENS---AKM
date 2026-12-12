"""Ingest metadata and redacted indicators; deduplicate by source/event/entity."""
import hashlib
import time

from app.context_models import DismissalExpiry

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.alerts import notify_high_risk
from app.scope import scan_domain
from app.db import get_session
from app.detector import extract_entities, mask_entity
from app.models import Finding, FindingAsset, Observation
from app.signals import workspace_entities
from app.models import Asset, DismissalRule
from app.context import persist_evidence
from app.pwned import breach_counts, reason_for
from app.risk import SIGNAL_POINTS, level_for, score_finding


def finding_fingerprint(asset_id, source_type, source_url, kind, value):
    """The deduplication key of a finding (the same observation is never stored twice)."""
    raw = f"{source_type}|{source_url}|{kind}|{value.casefold()}"
    if asset_id is not None:
        raw = f"asset:{asset_id}|{raw}"
    return hashlib.sha256(raw.encode()).hexdigest()


def ingest_text(source_type: str, source_name: str, source_url: str, text: str, *, asset_id: int | None = None, published=None, provider_indicator=None,
                visibility="unknown", validity="unknown", environment="unknown", signals=()) -> int:
    """Record the entities found in `text` for a verified asset (masked), score them and queue alerts.

    `signals` are facts a collector checked itself (for example "can receive email (MX record)"); they are added to
    the detector reasons and can raise the risk score (app.risk.SIGNAL_POINTS)."""
    if not text or len(text) > 200_000:
        return 0
    domain = scan_domain(asset_id, synthetic=source_url.startswith("demo://"))
    inserted: list[Finding] = []
    with get_session() as session:
        passwords: dict[str, str] = {}
        if asset_id is None:
            entities = extract_entities(text, domain)
        else:
            asset = session.get(Asset, asset_id)
            registry = set(session.execute(select(Asset.kind, Asset.value).where(
                Asset.company_id == asset.company_id)).all())
            entities = workspace_entities(text, domain, registry, passwords=passwords)
            try:
                from app.doc_fingerprint import document_entities
                similar = document_entities(text, asset.company_id, session)
            except ValueError:
                similar = []   # no fingerprint key on this server: exact Document SHA-256 matching still applies
            if similar:
                entities = sorted(set(entities) | set(similar), key=lambda item: (item.kind, item.value))
            if provider_indicator is not None:
                entities, passwords = [provider_indicator], {}
        counts = {}
        if passwords:
            session.commit()  # end the read transaction before asking Pwned Passwords
            counts = breach_counts(list(passwords.values()))
        insert = sqlite_insert if session.get_bind().dialect.name == "sqlite" else postgres_insert
        observe = asset_id is not None and not source_url.startswith("demo://") and bool(entities)
        obs_id = None
        if observe:
            version = insert(Observation).values(
                asset_id=asset_id, source=source_type, url=source_url,
                digest=hashlib.sha256(text.encode()).hexdigest(), published=published)
            session.execute(version.on_conflict_do_nothing(
                index_elements=["asset_id", "source", "url", "digest"]))
            obs_id = session.scalar(select(Observation.id).filter_by(asset_id=asset_id, source=source_type,
                                    url=source_url, digest=hashlib.sha256(text.encode()).hexdigest()))
        for entity in entities:
            digest = hashlib.sha256(entity.value.casefold().encode()).hexdigest()
            if asset_id is not None and session.get(DismissalRule, (asset_id, entity.kind, digest, source_type)):
                expiry = session.get(DismissalExpiry, (asset_id, entity.kind, digest, source_type))
                if expiry and expiry.expires_epoch > time.time() and entity.kind not in (
                        "registered_secret", "document_fragment", "github_alert"):
                    continue
            fingerprint = finding_fingerprint(asset_id, source_type, source_url, entity.kind, entity.value)
            score, level, reason = score_finding(entity, text, entities)
            if entity.kind == "credential_pair" and passwords.get(entity.value) in counts:
                reason = f"{reason}; {reason_for(counts[passwords[entity.value]])}"[:250]
            for signal in signals:
                score = min(100, score + SIGNAL_POINTS.get(signal, 0))
                reason = f"{reason}; {signal}"[:250]
            level = level_for(score) if signals else level
            statement = insert(Finding).values(
                fingerprint=fingerprint,
                source_type=source_type,
                source_name=source_name,
                source_url=source_url,
                entity_type=entity.kind,
                entity_masked=mask_entity(entity),
                entity_sha256=digest,
                matched_domain=domain,
                risk_score=score,
                risk_level=level,
                reason=reason,
            )
            finding = session.scalar(statement.on_conflict_do_nothing(
                index_elements=[Finding.fingerprint]).returning(Finding))
            if finding is None:
                if asset_id is None:
                    continue
                finding = session.scalar(select(Finding).filter_by(fingerprint=fingerprint).with_for_update())
            else:
                inserted.append(finding)
                if asset_id is not None:
                    session.add(FindingAsset(finding_id=finding.id, asset_id=asset_id))
            if observe:
                registry_kind = {"registered_secret":"Secret SHA-256","document_fragment":"Document SHA-256",
                                 "email":"Email","ip":"IP","project":"Project reference",
                                 "canary_email":"Canary email"}.get(entity.kind)
                affected_id = None
                if registry_kind and (registry_kind, entity.value) in registry:
                    affected_id = session.scalar(select(Asset.id).filter_by(company_id=asset.company_id,
                                                 kind=registry_kind,value=entity.value))
                persist_evidence(session, finding, asset, obs_id, visibility, validity, environment,
                                 source_type, affected_id)
        session.commit()
        if asset_id is None and not source_url.startswith("demo://"):
            for finding in inserted:
                notify_high_risk(finding)
    return len(inserted)
