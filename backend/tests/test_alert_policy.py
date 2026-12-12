"""Which public leaks queue an alert, for every business priority (the default for a new domain is Medium)."""
import pytest
from sqlalchemy import select

from test_api import api, sign_up  # noqa: F401

LEAK = "leaked staff list\nops@northwind.example:Summer2026!\nceo@northwind.example password=NOT-REAL-123"


def domain(client, monkeypatch, priority):
    from app import workspaces as ws
    created = client.post("/api/v1/assets", json={"kind": "Domain", "value": "northwind.example", "priority": priority})
    asset_id = created.json()["id"]
    record = next(a for a in client.get("/api/v1/assets").json()["items"] if a["id"] == asset_id)["dns_record"]
    monkeypatch.setattr(ws, "txt_records", lambda name: [record["value"].encode()] if name == record["name"] else [])
    assert client.post(f"/api/v1/assets/{asset_id}/verify").json() == {"verified": True}
    return asset_id


def queued(asset_id, text, url="https://t.me/leak_channel/42"):
    from app.db import get_session
    from app.models import Delivery, FindingAsset
    from app.pipeline import ingest_text
    assert ingest_text("telegram", "@leak_channel", url, text, asset_id=asset_id, visibility="public") > 0
    with get_session() as db:
        return set(db.scalars(select(Delivery.channel).join(FindingAsset, FindingAsset.finding_id == Delivery.finding_id)
                              .where(FindingAsset.asset_id == asset_id, Delivery.status == "Pending")))


@pytest.mark.parametrize("priority", ["Medium", "High", "Critical"])
def test_a_public_credential_leak_alerts_at_the_default_priority_and_above(api, monkeypatch, priority):
    # Regression: Medium is the default for a new domain and used to queue no alert at all.
    sign_up(api)
    assert queued(domain(api, monkeypatch, priority), LEAK) == {"webhook", "telegram", "email"}


def test_low_priority_assets_stay_quiet(api, monkeypatch):
    sign_up(api)
    assert queued(domain(api, monkeypatch, "Low"), LEAK) == set()


def test_a_new_domain_defaults_to_medium(api):
    sign_up(api)
    created = api.post("/api/v1/assets", json={"kind": "Domain", "value": "northwind.example"})
    assert next(a for a in api.get("/api/v1/assets").json()["items"] if a["id"] == created.json()["id"])["priority"] == "Medium"
