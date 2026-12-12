"""The early-warning workflow end to end: a verified domain with an owner team, a public leak, risk scoring and an
alert that reaches the owner team by email (and names the team on the other channels)."""
from sqlalchemy import select

from test_alert_policy import LEAK, domain, queued
from test_api import api, sign_up  # noqa: F401


def configure_email(monkeypatch):
    from app import mailer
    monkeypatch.setattr(mailer, "configured", lambda: True)
    monkeypatch.setattr(mailer, "public_url", lambda: "https://exilens.example")


def test_a_leak_on_an_owned_domain_alerts_the_owner_team(api, monkeypatch):
    from app import dispatch, team_alerts, webhooks
    from app.db import get_session
    from app.models import Asset, Delivery, Finding, FindingAsset
    sign_up(api)
    configure_email(monkeypatch)
    asset_id = domain(api, monkeypatch, "High")
    owner = api.put(f"/api/v1/assets/{asset_id}/owner", json={"team": "Security Operations", "contact": "soc@northwind.example"})
    assert owner.status_code == 200

    assert queued(asset_id, LEAK) == {"webhook", "telegram", "email", "team"}
    with get_session() as db:
        finding_id = db.scalar(select(Delivery.finding_id).join(FindingAsset, FindingAsset.finding_id == Delivery.finding_id)
                               .where(FindingAsset.asset_id == asset_id, Delivery.channel == "team"))
        finding = db.get(Finding, finding_id)
        company_id = db.get(Asset, asset_id).company_id

    sent = []
    monkeypatch.setattr(team_alerts.mailer, "send", lambda to, subject, text: sent.append((to, subject, text)))
    assert dispatch.deliver(company_id, {"team": {"asset_owner": True}}, finding_id=finding_id) == 1
    to, subject, text = sent[0]
    assert to == "soc@northwind.example"
    assert "Security Operations" in subject and finding.risk_level in subject
    assert "Urgency:" in text and "Evidence to keep:" in text and "Done when:" in text
    assert f"https://exilens.example/findings?id={finding_id}" in text
    assert "Summer2026!" not in text and "NOT-REAL-123" not in text          # only the masked indicator is sent
    assert finding.entity_masked in text

    # The other channels name the owner team too.
    _, payload = webhooks.finding_payload(finding_id, "priority")
    assert payload["finding"]["owner_team"] == "Security Operations" and "Owner team: Security Operations" in payload["text"]
    with get_session() as db:
        assert db.get(Delivery, (finding_id, "team")).status == "Sent"


def test_an_address_without_its_own_owner_uses_its_domain_owner(api, monkeypatch):
    from app import team_alerts
    from app.db import get_session
    from app.models import Asset
    sign_up(api)
    asset_id = domain(api, monkeypatch, "Medium")
    api.put(f"/api/v1/assets/{asset_id}/owner", json={"team": "IT", "contact": "it@northwind.example"})
    email = api.post("/api/v1/assets", json={"kind": "Email", "value": "ceo@northwind.example"}).json()["id"]
    with get_session() as db:
        assert team_alerts.owner_of(db, db.get(Asset, email)) == ("IT", "it@northwind.example")


def test_no_owner_contact_or_no_email_means_no_team_channel(api, monkeypatch):
    from app.workspace_monitoring import with_workspace_monitoring
    sign_up(api)
    asset_id = domain(api, monkeypatch, "High")
    api.put(f"/api/v1/assets/{asset_id}/owner", json={"team": "Security Operations", "contact": "soc@northwind.example"})
    # Email is not configured on this server: the alert still goes to the workspace channels.
    assert queued(asset_id, LEAK) == {"webhook", "telegram", "email"}
    # The worker routes the team channel for the workspace once an owner contact exists.
    routes = with_workspace_monitoring({}, telegram_enabled=False)["notifications"]
    assert any(r.get("team") == {"asset_owner": True} for r in routes.values())


def test_alerts_page_lists_and_filters_the_team_channel(api):
    sign_up(api)
    body = api.get("/api/v1/alerts?channel=team").json()
    assert "team" in body["channels"] and body["items"] == []
