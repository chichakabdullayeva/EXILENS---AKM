"""STIX 2.1 and MISP exports, Microsoft Teams cards, ntfy push notifications and response-time metrics."""
from datetime import datetime, timedelta, timezone

from cryptography.fernet import Fernet
from sqlalchemy import select

from test_api import api, sign_up  # noqa: F401
from test_response_intel import POST, findings_for, ingest, verify


def lookalike(asset_id):
    from app.collectors.typosquat import lookalike_scan
    from test_attack_surface import zone
    lookalike_scan(asset_id, lookup=zone({("northwind-login.example", "A"): ["198.51.100.8"],
                                          ("northwind-login.example", "MX"): ["10 mail.x.example"]}))


def test_stix_and_misp_exports_carry_masked_indicators_and_lookalike_iocs(api, monkeypatch):
    sign_up(api)
    asset_id = verify(api, monkeypatch)
    ingest(asset_id, POST)
    lookalike(asset_id)
    stix = api.get("/api/v1/reports/stix.json")
    assert stix.status_code == 200 and stix.headers["content-type"].startswith("application/stix+json")
    bundle = stix.json()
    kinds = [o["type"] for o in bundle["objects"]]
    assert bundle["type"] == "bundle" and kinds[0] == "identity" and kinds[-1] == "report"
    indicator = next(o for o in bundle["objects"] if o["type"] == "indicator")
    assert indicator["pattern"] == "[domain-name:value = 'northwind-login.example']"
    assert indicator["spec_version"] == "2.1" and indicator["valid_from"].endswith("Z")
    notes = [o for o in bundle["objects"] if o["type"] == "note"]
    assert notes and all(o["object_refs"] for o in notes)
    report = bundle["objects"][-1]
    assert set(report["object_refs"]) == {o["id"] for o in bundle["objects"][1:-1]}
    text = stix.text
    assert "NOT-REAL" not in text and "ops@northwind.example" not in text           # masked only, never the password
    misp = api.get("/api/v1/reports/misp.json").json()["Event"]
    domain = next(a for a in misp["Attribute"] if a["type"] == "domain")
    assert domain["value"] == "northwind-login.example" and domain["to_ids"] is True
    assert all(not a["to_ids"] for a in misp["Attribute"] if a["type"] != "domain")
    assert misp["distribution"] == "0" and {"name": "tlp:amber"} in misp["Tag"]
    actions = [item["action"] for item in api.get("/api/v1/audit").json()["items"]]
    assert "Exported findings (STIX 2.1)" in actions and "Exported findings (MISP)" in actions


def test_teams_webhooks_receive_an_adaptive_card():
    from app import webhooks
    card = webhooks.teams_card({"text": "EXILENS alert", "finding": {"risk": "HIGH", "type": "credential_pair",
                                                                     "indicator": "op***@northwind.example"}})
    content = card["attachments"][0]["content"]
    assert card["type"] == "message" and content["type"] == "AdaptiveCard"
    assert content["body"][1]["text"] == "EXILENS alert"
    assert {"title": "Risk", "value": "HIGH"} in content["body"][2]["facts"]
    # Teams Workflows (Power Automate) and incoming-webhook hosts get the card; Slack and Discord keep plain JSON.
    assert "prod-12.westeurope.logic.azure.com".endswith(webhooks.TEAMS_HOSTS)
    assert not "hooks.slack.com".endswith(webhooks.TEAMS_HOSTS)


def test_ntfy_push_topic_receives_new_alerts_only(api, monkeypatch):
    from app import dispatch, ntfy
    from app.db import get_session
    from app.models import Delivery
    monkeypatch.setenv("EXILENS_TELEGRAM_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setattr(ntfy, "destination", lambda url: (None, "ntfy.sh", []))
    sign_up(api)
    asset_id = verify(api, monkeypatch)
    ingest(asset_id, POST, url="https://t.me/leak_market_x/1")              # before the topic exists: not replayed
    assert api.put("/api/v1/integrations/ntfy", json={"url": "https://ntfy.sh/not a topic"}).status_code == 400
    saved = api.put("/api/v1/integrations/ntfy", json={"url": "https://ntfy.sh/exilens-k3Jd9xQ2pL"})
    assert saved.status_code == 200 and saved.json()["configured"] is True and "url" not in saved.json()
    pushed = []
    monkeypatch.setattr(ntfy, "post", lambda url, body, secret: pushed.append((url, body)))
    assert api.post("/api/v1/integrations/ntfy/test").json()["last_status"] == "Sent"
    assert pushed[-1][0] == "https://ntfy.sh/" and pushed[-1][1]["topic"] == "exilens-k3Jd9xQ2pL"
    ingest(asset_id, POST.replace("NOT-REAL-123", "NOT-REAL-789"), url="https://t.me/leak_market_x/2")
    with get_session() as db:
        queued = db.scalars(select(Delivery.finding_id).where(Delivery.channel == "ntfy")).all()
    assert queued                                                            # new findings get an ntfy delivery
    routes = {"ntfy": {"workspace_ntfy": True}}
    from app.db import get_session as session
    with session() as db:
        company = db.get(__import__("app.models", fromlist=["Asset"]).Asset, asset_id).company_id
    assert dispatch.deliver(company, routes, int(datetime.now(timezone.utc).timestamp()) + 5) >= 1
    titles = [body["title"] for _, body in pushed[1:]]
    assert titles and all(title.startswith("EXILENS: HIGH") for title in titles)
    assert all("NOT-REAL" not in body["message"] for _, body in pushed)
    assert api.delete("/api/v1/integrations/ntfy").json() == {"configured": False}


def test_response_metrics_report_median_times(api, monkeypatch):
    from app.db import get_session
    from app.models import Finding, Observation
    sign_up(api)
    asset_id = verify(api, monkeypatch)
    published = datetime.now(timezone.utc) - timedelta(minutes=90)
    from app.pipeline import ingest_text
    ingest_text("telegram", "@leak_market_x", "https://t.me/leak_market_x/7", POST, asset_id=asset_id,
                visibility="public", published=published)
    pair = next(f for f in findings_for(asset_id) if f.entity_type == "credential_pair")
    assert api.post(f"/api/v1/findings/{pair.id}/review", json={"decision": "Confirmed", "note": "Confirmed by IT.",
                                                               "expected_revision": 0}).status_code == 200
    response = api.get("/api/v1/analysis").json()["response"]
    assert response["detection"]["samples"] >= 1 and 85 <= response["detection"]["median_minutes"] <= 95
    assert response["triage"]["samples"] == 1 and response["triage"]["median_hours"] < 1
    assert response["resolution"] == {"median_hours": None, "resolved": 0, "open": 0}
    with get_session() as db:
        assert db.scalars(select(Observation.published)).first() is not None and db.get(Finding, pair.id)
