"""First layer of the EXILENS risk-scoring engine: the per-finding score and level.

Each finding starts from a base score for its indicator type (a canary address or a registered secret fingerprint
scores far above a bare domain mention) and gains points for context in the same post: document markers, several
indicator types together and credential wording. Facts a collector checked directly (SIGNAL_POINTS, for example an
MX record on a look-alike domain) raise it further in app.pipeline. Every point is recorded as a written reason, so
the score is explainable.

The second layer turns this evidence into a technical confidence score (TCS, app.assessment.score_evidence, which
also uses Pwned Passwords k-anonymity checks) and combines it with the asset's business priority (BPS) and the
analyst's attribution decision to give the exposure state and decide escalation (app.context.classify). Scores are
rules-based and explainable, not a statistical model or verified threat intelligence.
"""
from app.detector import Entity

BASE = {"domain": 25, "username": 40, "email": 60, "document_marker": 70,
        "project": 40, "brand": 15, "brand_variant": 20, "cloud_tenant": 35, "credential_marker": 55, "credential_pair": 85, "registered_secret": 95, "document_fragment": 80, "document_similar": 80, "document_partial": 60, "github_alert": 90,
        "lookalike": 50, "ip": 45, "ransomware_claim": 95, "canary_email": 100, "api_token": 90,
        "email_security": 55, "subdomain": 30, "subdomain_takeover": 85, "darkweb_mention": 70,
        "kev_vulnerability": 80, "phishing_url": 75, "misp_indicator": 60, "crawl_exposure": 55}
# Risk added by facts a collector checked directly (see app.collectors.typosquat).
SIGNAL_POINTS = {"can receive email (MX record)": 25, "domain named on the page": 15, "known ransomware use (CISA)": 10}


def level_for(score):
    return "HIGH" if score >= 75 else "MEDIUM" if score >= 45 else "LOW"


def score_finding(entity: Entity, text: str, all_entities: list[Entity]) -> tuple[int, str, str]:
    score = BASE[entity.kind]
    reasons = [f"{entity.kind} indicator"]
    kinds = {e.kind for e in all_entities}
    if "document_marker" in kinds and entity.kind != "document_marker":
        score += 15
        reasons.append("document-related marker in same post")
    if len(kinds) >= 3:
        score += 10
        reasons.append("multiple indicator types")
    if any(word in text.lower() for word in ("password", "passwd", "api_key", "secret=")):
        score += 15
        reasons.append("credential-related keyword (not validated)")
    score = min(score, 100)
    return score, level_for(score), "; ".join(reasons)
