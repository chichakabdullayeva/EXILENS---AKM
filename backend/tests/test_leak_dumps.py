"""Leak dump checks: only lines of the workspace's verified domains are scanned, only masked findings are kept,
passwords never reach the database, registered secrets confirm a match, and tenants stay isolated."""
import hashlib

from sqlalchemy import select

from test_api import PASSWORD, api, ingest, sign_in, sign_up, two_tenants, verified_domain  # noqa: F401
from test_auto_monitoring import findings_for, runs_for

UPLOAD = "a" * 64
DUMP = [
    "id,email,password",
    "ops@northwind.example:Summer2024!x",          # combolist line on the verified domain
    "finance@northwind.example;NotReal-123",
    "someone@unrelated.example:another-secret",     # another company: ignored
    "random noise line",
    "finance@contoso.example:contoso-pass-1",       # the other tenant's domain: ignored for Northwind
]


def post(client, lines, upload=UPLOAD, label="Forum dump 2026", visibility="public"):
    return client.post("/api/v1/sources/leak-dump", json={
        "upload_id": upload, "label": label, "visibility": visibility, "lines": lines})


def stored_text():
    """Every text column that could hold dump content, joined, to prove secrets are never stored."""
    from app.db import get_session
    from app.models import Finding, Observation
    with get_session() as db:
        findings = db.execute(select(Finding.source_name, Finding.source_url, Finding.entity_masked,
                                     Finding.reason)).all()
        observations = db.execute(select(Observation.url, Observation.digest)).all()
    return " ".join(str(value) for row in [*findings, *observations] for value in row)


def test_dump_lines_become_masked_findings_for_the_own_domain_only(two_tenants):
    owner_a, owner_b, asset_a, asset_b = two_tenants
    response = post(owner_a, DUMP)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["received"] == 6 and body["matched"] == 2 and body["ignored"] == 4
    assert body["domains"] == [{"domain": "northwind.example", "lines": 2, "new_findings": body["new_findings"]}]
    assert body["kinds"]["credential_pair"] == 2 and body["kinds"]["email"] == 2

    found = findings_for(asset_a, "leak_dump")
    assert {(kind, masked) for kind, masked, _ in found} >= {
        ("credential_pair", "op***@northwind.example"), ("credential_pair", "fi***@northwind.example")}
    assert {url for _, _, url in found} == {"upload://leak-dump/" + "a" * 16}
    assert findings_for(asset_b, "leak_dump") == []          # Contoso's line was not scanned for Northwind
    text = stored_text()
    for secret in ("Summer2024!x", "NotReal-123", "contoso-pass-1", "another-secret", "unrelated.example"):
        assert secret not in text
    assert [run.status for run in runs_for(asset_a, "leak_dump")] == ["OK"]

    # The same dump again adds nothing new; Contoso scanning the same file only sees its own address.
    assert post(owner_a, DUMP).json()["new_findings"] == 0
    other = post(owner_b, DUMP).json()
    assert other["matched"] == 1 and other["kinds"].get("credential_pair") == 1
    assert {masked for kind, masked, _ in findings_for(asset_b, "leak_dump") if kind == "credential_pair"} == {
        "fi***@contoso.example"}


def test_credential_pairs_are_high_risk_and_registered_secrets_confirm(api, monkeypatch):
    sign_up(api)
    asset_id = verified_domain(api, monkeypatch)
    secret = "Registered-Secret-42"
    digest = hashlib.sha256(secret.encode()).hexdigest()
    imported = api.post("/api/v1/assets/bulk/apply", json={"items": [{"kind": "Secret SHA-256", "value": digest}]})
    assert imported.status_code == 200, imported.text
    body = post(api, [f"ceo@northwind.example:{secret}", "dev@northwind.example:other-pass-9"]).json()
    assert body["kinds"]["registered_secret"] == 1 and body["kinds"]["credential_pair"] == 1

    rows = {row["type"]: row for row in api.get("/api/v1/findings?page_size=100").json()["items"]
            if row["source"] == "leak_dump"}
    assert rows["credential_pair"]["risk"] == "HIGH" and rows["credential_pair"]["category"] == "Credential"
    assert rows["registered_secret"]["exposure"] == "Confirmed exposure"   # public dump + exact secret match
    assert rows["credential_pair"]["url"] is None                           # upload:// is never offered as a link
    assert secret not in stored_text()
    history = api.get("/api/v1/sources").json()
    assert any(run["source"] == "leak_dump" and run["asset_id"] == asset_id for run in history["runs"])


def test_dump_checks_validate_input_and_require_an_owner_with_a_verified_domain(api, monkeypatch):
    sign_up(api)
    assert post(api, ["ops@northwind.example:pass-1234"]).status_code == 400   # no verified domain yet
    assert post(api, ["ops@northwind.example:pass-1234"]).json()["error"]["message"] == (
        "Verify a domain before checking a leak dump.")
    verified_domain(api, monkeypatch)
    assert post(api, []).status_code == 422
    assert post(api, ["x"] * 5001).status_code == 422
    assert post(api, ["x" * 2001]).status_code == 422
    assert post(api, ["a"], upload="not-a-digest").status_code == 422
    assert post(api, ["a"], visibility="private").status_code == 422
    assert post(api, ["a"], label="   ").status_code == 400
    unrelated = post(api, ["nothing to see here"]).json()
    assert unrelated["matched"] == 0 and unrelated["new_findings"] == 0 and unrelated["kinds"] == {}

    assert api.post("/api/v1/settings/analysts", json={"email": "analyst@northwind.example",
                                                       "password": PASSWORD}).status_code == 201
    analyst = api.new()
    assert sign_in(analyst, "analyst@northwind.example").status_code == 200
    assert post(analyst, ["ops@northwind.example:pass-1234"]).status_code == 403


def test_combolist_detection_ignores_prose_and_other_domains():
    from app.signals import workspace_entities
    kinds = lambda text: {e.kind for e in workspace_entities(text, "northwind.example", set())}  # noqa: E731
    assert "credential_pair" in kinds("ops@northwind.example:Pa55word")
    assert "credential_pair" in kinds("  ops@northwind.example|Pa55word  ")
    assert "credential_pair" not in kinds("Contact: ops@northwind.example; for help")   # prose, spaces
    assert "credential_pair" not in kinds("ops@northwind.example.evil.example:Pa55word")
    assert "credential_pair" not in kinds("ops@contoso.example:Pa55word")
