"""Early warning for the team that owns the exposed asset.

When an Owner records the team responsible for an asset (Assets page → ownership graph) with a contact address, an
alert for a finding on that asset is also emailed to that team, through the platform's transactional email (Resend).
The message carries what the other alert channels carry: the masked indicator, risk, source and first step, plus the
playbook's urgency, the evidence to keep and when the response is done, and a link to the finding. It never contains
the unmasked value.

The owner of a finding is the owner recorded on the asset the finding is attached to; for an address or subdomain
without its own owner, the owner of the registered domain it belongs to.
"""
from sqlalchemy import select

from app import mailer
from app.db import get_session
from app.expansion_models import AssetOwner
from app.models import Asset, FindingAsset


def owner_of(db, asset):
    """(team, contact) responsible for `asset`, or None."""
    row = db.get(AssetOwner, asset.id)
    if row is None and asset.kind != "Domain":
        from app.asset_graph import _host, _parent_domain
        host = _host(asset)
        domains = [(a.id, a.value.strip().lower()) for a in db.scalars(
            select(Asset).where(Asset.company_id == asset.company_id, Asset.kind == "Domain"))]
        parent = _parent_domain(host, domains, own_id=asset.id) if host else None
        row = db.get(AssetOwner, parent[0]) if parent else None
    return (row.team, row.contact) if row is not None else None


def configured(db, asset):
    """True when an alert for `asset` can be emailed to its owner team."""
    owner = owner_of(db, asset)
    return bool(owner and owner[1]) and mailer.configured()


def team_of_finding(finding_id):
    with get_session() as db:
        link = db.get(FindingAsset, finding_id)
        asset = db.get(Asset, link.asset_id) if link else None
        owner = owner_of(db, asset) if asset is not None else None
    return owner[0] if owner else None


def message(finding_id, kind, team, payload):
    from app.playbooks import guide
    found = payload["finding"]
    playbook = guide(found["type"])
    site = mailer.public_url()
    lines = [
        f"EXILENS early warning for {team}",
        payload["text"],
        f"Urgency: {playbook['urgency']}\nOwner of the response: {playbook['owner']}",
        "Evidence to keep:\n" + "\n".join(f"- {item}" for item in playbook["evidence"]),
        f"Done when: {playbook['done_when']}",
    ]
    if site:
        lines.append(f"Open the finding: {site}/findings?id={finding_id}")
    lines.append(f"You receive this because {team} is recorded in EXILENS as the owner of {found['domain']}. "
                 "The indicator is masked; the full value is only in EXILENS.")
    label = "Confirmed or likely exposure" if kind == "exposure" else "High-priority finding"
    return f"EXILENS: {label} for {team} ({found['risk']})", "\n\n".join(lines)


def alert(company_id, finding_id, kind, *, sender=None):
    """Email one finding alert to the owner team. False (nothing sent, the delivery is suppressed) when the asset no
    longer has an owner contact; a send failure raises ValueError, so the delivery is retried."""
    from app.webhooks import finding_payload
    with get_session() as db:
        link = db.get(FindingAsset, finding_id)
        asset = db.get(Asset, link.asset_id) if link else None
        if asset is None or asset.company_id != company_id:
            return False
        owner = owner_of(db, asset)
    if not owner or not owner[1]:
        return False
    team, contact = owner
    _, payload = finding_payload(finding_id, kind)
    subject, text = message(finding_id, kind, team, payload)
    (sender or mailer.send)(contact, subject, text)
    return True
