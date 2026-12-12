"""Workspace-scoped finding attribution and explainable first-sighting scores."""
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.db import get_session
from app.models import Account, Asset, AttributionReview, Finding, FindingAsset
from app.workspaces import member

BUSINESS_PRIORITY = {"Low": 25, "Medium": 50, "High": 75, "Critical": 100}
DECISIONS = ("Confirmed", "Rejected", "Needs evidence")
PENDING = "Pending"


def score_evidence(finding):
    # Historical findings retain the detector reasons from their first sighting.
    signals = set(finding.reason.split("; "))
    evidence = {
        "project": (30, ["30: registered project reference"]),
        "brand": (10, ["10: registered brand mention"]),
        "brand_variant": (10, ["10: registered brand written in another script, spacing or with look-alike letters"]),
        "cloud_tenant": (35, ["35: registered tenant reference"]),
        "credential_marker": (30, ["30: credential assignment near a scoped domain"]),
        "credential_pair": (60, ["60: address and password pair on the monitored domain"]),
        "registered_secret": (95, ["95: registered secret fingerprint match"]),
        "document_fragment": (85, ["85: registered document fragment match"]),
        "document_similar": (75, ["75: near-exact or highly similar copy of a registered document (keyed fingerprints)"]),
        "document_partial": (50, ["50: passages shared with a registered document (keyed fingerprints)"]),
        "github_alert": (85, ["85: provider-reported repository alert"]),
        "lookalike": (25, ["25: similar hostname in source text"]),
        "ransomware_claim": (80, ["80: named on a ransomware leak site (the group's claim, not verified)"]),
        "ip": (40, ["40: registered IP address"]),
        "canary_email": (100, ["100: canary address that was given to one party only"]),
        "email_security": (90, ["90: public DNS record checked directly"]),
        "subdomain": (40, ["40: new certificate for a subdomain (Certificate Transparency)"]),
        "subdomain_takeover": (80, ["80: CNAME points to a hostname that does not exist (checked in DNS)"]),
        "darkweb_mention": (55, ["55: named on a reviewed dark-web page (unverified mention)"]),
        "api_token": (70, ["70: access token in a documented provider format in a post naming the domain"]),
        "kev_vulnerability": (70, ["70: product in your inventory is in the CISA Known Exploited Vulnerabilities catalog"]),
        "phishing_url": (65, ["65: address listed on a public phishing feed and naming your domain or brand"]),
        "misp_indicator": (60, ["60: indicator shared on your own MISP threat-intelligence platform"]),
        "crawl_exposure": (45, ["45: sensitive-looking file address archived by a public web crawl (not downloaded)"]),
    }
    if finding.entity_type in evidence:
        points, reasons = evidence[finding.entity_type]
    elif finding.entity_type == "email":
        points, reasons = 40, ["40: address on the monitored domain"]
    else:
        points, reasons = 10, ["10: monitored domain mentioned"]
    if finding.entity_type == "document_marker" or "document-related marker in same post" in signals:
        points += 20
        reasons.append("+20: document marker")
    if "credential-related keyword (not validated)" in signals:
        points += 15
        reasons.append("+15: credential-related wording")
    if "multiple indicator types" in signals:
        points += 10
        reasons.append("+10: multiple indicator types")
    if "registered look-alike domain" in signals:
        points += 25
        reasons.append("+25: registered in DNS (checked directly)")
    if "domain named on the page" in signals:
        points += 20
        reasons.append("+20: the verified domain itself is named on the page")
    if "can receive email (MX record)" in signals:
        points += 20
        reasons.append("+20: can send and receive email (MX record)")
    from app.pwned import FRESH, RECYCLED
    if FRESH in signals:
        points += 15
        reasons.append("+15: password not in known breach corpora (likely a new leak)")
    elif any(signal.startswith(RECYCLED) for signal in signals):
        reasons.append("+0: password already in known breach corpora (likely a recycled list)")
    return min(points, 100), ", ".join(reasons)


def scoped_links(company_id):
    return select(FindingAsset.finding_id, Asset).join(
        Asset, Asset.id == FindingAsset.asset_id).where(Asset.company_id == company_id)


def assessment_index(account_id):
    with get_session() as db:
        company_id = member(db, account_id).company_id
        assets = dict(db.execute(scoped_links(company_id)).all())
        query = (select(AttributionReview, Account.email)
                 .join(FindingAsset, FindingAsset.finding_id == AttributionReview.finding_id)
                 .join(Asset, Asset.id == FindingAsset.asset_id)
                 .join(Account, Account.id == AttributionReview.reviewer_id)
                 .where(Asset.company_id == company_id)
                 .order_by(AttributionReview.revision.desc()))
        histories = {}
        for review, reviewer in db.execute(query):
            histories.setdefault(review.finding_id, []).append((review, reviewer))
        return assets, histories


def record_review(account_id, finding_id, decision, note, expected_revision):
    note = note.strip()
    if decision not in DECISIONS or not 1 <= len(note) <= 1000:
        raise ValueError("Select a decision and enter a reason (1 to 1000 characters).")
    conflict = "This review changed. Refresh and read the latest decision before submitting."
    try:
        with get_session() as db, db.begin():
            account = member(db, account_id)
            scope = db.execute(scoped_links(account.company_id).where(
                FindingAsset.finding_id == finding_id)).first()
            if scope is None:
                raise ValueError("Finding unavailable.")
            revision = db.scalar(select(func.max(AttributionReview.revision)).where(
                AttributionReview.finding_id == finding_id)) or 0
            if revision != expected_revision:
                raise ValueError(conflict)
            db.add(AttributionReview(finding_id=finding_id, revision=revision + 1,
                                     reviewer_id=account.id, decision=decision, note=note))
            if decision == "Confirmed":
                from app.context import queue_alert
                db.flush()
                queue_alert(db, db.get(Finding, finding_id), scope[1])
    except IntegrityError as exc:
        raise ValueError(conflict) from exc


def dismiss_recurrence(account_id, finding_id, enabled):
    import time
    from app.context_models import DismissalExpiry
    from app.models import DismissalRule, Finding
    with get_session() as db, db.begin():
        account = member(db, account_id)
        row = db.execute(scoped_links(account.company_id).where(FindingAsset.finding_id == finding_id)).first()
        if row is None:
            raise ValueError("Finding unavailable.")
        finding = db.get(Finding, finding_id)
        key = (row[1].id, finding.entity_type, finding.entity_sha256, finding.source_type)
        rule = db.get(DismissalRule, key)
        if enabled:
            latest = db.scalar(select(AttributionReview.decision).where(
                AttributionReview.finding_id == finding_id).order_by(AttributionReview.revision.desc()).limit(1))
            if latest != "Rejected":
                raise ValueError("Reject this finding with a reason first.")
            db.merge(DismissalExpiry(asset_id=key[0], kind=key[1], digest=key[2], source=key[3],
                                     expires_epoch=int(time.time())+30*86400))
            db.merge(DismissalRule(asset_id=key[0], kind=key[1], digest=key[2], source=key[3]))
        elif rule:
            db.delete(rule)
