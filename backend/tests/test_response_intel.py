"""Response playbooks, canary addresses, new-versus-recycled passwords and provider token formats."""
import hashlib

from sqlalchemy import select

from test_api import api, sign_up  # noqa: F401

POST = "\n".join(["Fresh dump, portal.northwind.example",
                  "ops@northwind.example:NOT-REAL-123",
                  "ceo@northwind.example:NOT-REAL-456"])


def verify(client, monkeypatch, value="northwind.example", priority="Medium"):
    from app import workspaces as ws
    asset_id = client.post("/api/v1/assets", json={"kind": "Domain", "value": value, "priority": priority}).json()["id"]
    record = next(a for a in client.get("/api/v1/assets").json()["items"] if a["id"] == asset_id)["dns_record"]
    monkeypatch.setattr(ws, "txt_records", lambda name: [record["value"].encode()] if name == record["name"] else [])
    assert client.post(f"/api/v1/assets/{asset_id}/verify").json() == {"verified": True}
    return asset_id


def findings_for(asset_id):
    from app.db import get_session
    from app.models import Finding, FindingAsset
    with get_session() as db:
        return db.scalars(select(Finding).join(FindingAsset).where(FindingAsset.asset_id == asset_id)
                          .order_by(Finding.id)).all()


def ingest(asset_id, text, *, visibility="public", url="https://t.me/leak_market_x/42"):
    from app.pipeline import ingest_text
    return ingest_text("telegram", "@leak_market_x", url, text, asset_id=asset_id, visibility=visibility)


def test_every_finding_comes_with_response_steps_and_alerts_carry_the_first(api, monkeypatch):
    from app.webhooks import finding_payload
    sign_up(api)
    asset_id = verify(api, monkeypatch)
    assert ingest(asset_id, POST) >= 2
    pair = next(f for f in findings_for(asset_id) if f.entity_type == "credential_pair")
    detail = api.get(f"/api/v1/findings/{pair.id}").json()
    assert detail["playbook"][0] == "Reset the password of the affected account now."
    assert len(detail["playbook"]) >= 3 and detail["canary_given_to"] is None
    _, payload = finding_payload(pair.id, "priority")
    assert payload["finding"]["next_steps"] == detail["playbook"]
    assert payload["text"].endswith("First step: Reset the password of the affected account now.")


def test_a_canary_address_proves_which_party_leaked(api, monkeypatch):
    from app.db import get_session
    from app.models import Case, Delivery
    sign_up(api)
    asset_id = verify(api, monkeypatch)
    # Only addresses on the workspace's own domains, and only with the party they were given to.
    refused = api.post("/api/v1/assets", json={"kind": "Canary email", "value": "crm@elsewhere.example",
                                               "given_to": "CRM vendor"})
    assert refused.status_code == 400 and "registered domains" in refused.json()["error"]["message"]
    assert api.post("/api/v1/assets", json={"kind": "Canary email", "value": "crm-x@northwind.example"}).status_code == 400
    canary = api.post("/api/v1/assets", json={"kind": "Canary email", "value": "CRM-X@northwind.example",
                                              "priority": "Critical", "given_to": "CRM vendor X"})
    assert canary.status_code == 201
    listed = next(a for a in api.get("/api/v1/assets").json()["items"] if a["kind"] == "Canary email")
    assert listed["given_to"] == "CRM vendor X"
    # Found in a private dump (visibility unknown): still proof, because the address went to one party only.
    assert ingest(asset_id, "customers export for northwind.example\ncrm-x@northwind.example, Jane, +1 555 0100",
                  visibility="unknown", url="https://paste.example/raw/abc") >= 1
    found = next(f for f in findings_for(asset_id) if f.entity_type == "canary_email")
    assert found.entity_masked == "cr***@northwind.example" and found.risk_level == "HIGH"
    detail = api.get(f"/api/v1/findings/{found.id}").json()
    assert detail["finding"]["exposure"] == "Confirmed exposure" and detail["finding"]["tcs"] == 100
    assert detail["canary_given_to"] == "CRM vendor X"
    assert detail["playbook"][0] == "Identify the vendor or system this canary address was given to."
    with get_session() as db:
        assert set(db.scalars(select(Delivery.channel).where(Delivery.finding_id == found.id))) == {
            "webhook", "telegram", "email"}
        assert db.scalars(select(Case).where(Case.title == f"Exposure review #{found.id}")).one()


def test_a_new_password_scores_higher_than_a_recycled_one(api, monkeypatch):
    from app import pwned
    sign_up(api)
    asset_id = verify(api, monkeypatch)
    recycled = hashlib.sha1(b"NOT-REAL-123").hexdigest().upper()
    asked = []

    def range_body(prefix):
        asked.append(prefix)
        # The recycled password's suffix is listed; padding rows (count 0) never count as a match.
        return "\n".join([f"{recycled[5:]}:1234", "0" * 35 + ":0"]) if prefix == recycled[:5] else "1" * 35 + ":0"

    monkeypatch.setenv("EXILENS_PWNED_PASSWORDS", "1")
    monkeypatch.setattr(pwned, "range_body", range_body)
    assert ingest(asset_id, POST) >= 2
    assert all(len(prefix) == 5 for prefix in asked) and len(asked) == 2      # never the password or full hash
    pairs = {f.entity_masked: f for f in findings_for(asset_id) if f.entity_type == "credential_pair"}
    assert "password in known breaches (1,234 times)" in pairs["op***@northwind.example"].reason
    assert "password not in known breach corpora" in pairs["ce***@northwind.example"].reason
    rows = {r["indicator"]: r for r in api.get("/api/v1/findings", params={"page_size": 100}).json()["items"]
            if r["type"] == "credential_pair"}
    fresh, old = rows["ce***@northwind.example"], rows["op***@northwind.example"]
    assert fresh["tcs"] == old["tcs"] + 15 and "likely a new leak" in fresh["tcs_reason"]
    assert "likely a recycled list" in old["tcs_reason"]
    for finding in findings_for(asset_id):                                    # the passwords are never stored
        assert "NOT-REAL" not in " ".join(str(v) for v in vars(finding).values())


def test_the_password_check_can_be_switched_off(api, monkeypatch):
    from app import pwned
    sign_up(api)
    asset_id = verify(api, monkeypatch)
    monkeypatch.setenv("EXILENS_PWNED_PASSWORDS", "0")
    monkeypatch.setattr(pwned, "range_body", lambda prefix: (_ for _ in ()).throw(AssertionError("contacted")))
    assert ingest(asset_id, POST) >= 2
    assert all("breach" not in f.reason for f in findings_for(asset_id) if f.entity_type == "credential_pair")


def test_tokens_in_documented_formats_are_findings_without_storing_the_token(api, monkeypatch):
    sign_up(api)
    asset_id = verify(api, monkeypatch, priority="High")
    aws, github = "AKIA" + "Q" * 16, "ghp_" + "b" * 36
    assert ingest(asset_id, f"deploy notes for northwind.example\naws {aws}\ngit {github}") >= 2
    tokens = [f for f in findings_for(asset_id) if f.entity_type == "api_token"]
    assert sorted(f.entity_masked.split(" · ")[0] for f in tokens) == ["AWS access key", "GitHub token"]
    for finding in tokens:
        assert aws not in finding.entity_masked and github not in finding.entity_masked and finding.risk_level == "HIGH"
    detail = api.get(f"/api/v1/findings/{tokens[0].id}").json()
    assert detail["finding"]["category"] == "Credential"
    assert detail["playbook"][0] == "Revoke or rotate the exposed key or token now."
    # Without the domain in the post, a token is not attributed to the workspace.
    other = verify(api, monkeypatch, "northwind-labs.example")
    assert ingest(other, f"random paste\n{aws}", url="https://t.me/leak_market_x/43") == 0
