"""FastAPI layer: authentication, sessions, CSRF, roles, tenant isolation (IDOR/BOLA), masking, search,
reports and fail-closed integrations. Uses the shared database fixture (SQLite offline, or PostgreSQL 17)."""
import csv
import io
import re

import pytest

PASSWORD = "sample-test-password"
SECRET_FRAGMENT = "FAKE_ONLY"   # appears only in the raw synthetic demo text, never in masked output


@pytest.fixture
def api(database, monkeypatch):
    monkeypatch.setenv("EXILENS_SECURE_COOKIES", "0")
    monkeypatch.delenv("EXILENS_ALLOWED_ORIGINS", raising=False)
    from fastapi.testclient import TestClient

    from api.config import api_settings
    from api.main import create_app

    api_settings.cache_clear()
    app = create_app()

    def client():
        return TestClient(app, base_url="http://testserver")

    with client() as first:
        first.new = client
        yield first
    api_settings.cache_clear()


def sign_up(client, company="Northwind", email="owner@northwind.example"):
    response = client.post("/api/v1/auth/register", json={"accept_terms": True, "company": company, "email": email, "password": PASSWORD})
    assert response.status_code == 201, response.text
    body = response.json()
    client.headers["X-CSRF-Token"] = body["csrf"]
    return body


def sign_in(client, email, password=PASSWORD):
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    if response.status_code == 200:
        client.headers["X-CSRF-Token"] = response.json()["csrf"]
    return response


def verified_domain(client, monkeypatch, domain="northwind.example"):
    from app import workspaces as ws
    created = client.post("/api/v1/assets", json={"kind": "Domain", "value": domain, "priority": "High"})
    assert created.status_code == 201, created.text
    asset_id = created.json()["id"]
    record = next(a for a in client.get("/api/v1/assets").json()["items"] if a["id"] == asset_id)["dns_record"]
    monkeypatch.setattr(ws, "txt_records", lambda name: [record["value"].encode()] if name == record["name"] else [])
    assert client.post(f"/api/v1/assets/{asset_id}/verify").json() == {"verified": True}
    return asset_id


def ingest(asset_id, text, url="https://pastebin.com/raw/abc12345", source="pastebin"):
    from app.pipeline import ingest_text
    return ingest_text(source, "Synthetic " + source, url, text, asset_id=asset_id)


@pytest.fixture
def two_tenants(api, monkeypatch):
    owner_a = api
    sign_up(owner_a, "Northwind", "owner@northwind.example")
    asset_a = verified_domain(owner_a, monkeypatch, "northwind.example")
    ingest(asset_a, "leak: admin@northwind.example password=hunter2-not-real")
    owner_b = api.new()
    owner_b.__enter__()
    sign_up(owner_b, "Contoso", "owner@contoso.example")
    asset_b = verified_domain(owner_b, monkeypatch, "contoso.example")
    ingest(asset_b, "dump: finance@contoso.example", url="https://pastebin.com/raw/xyz98765")
    yield owner_a, owner_b, asset_a, asset_b
    owner_b.__exit__(None, None, None)


# -- authentication and sessions -----------------------------------------------------------------------

def test_health_and_openapi(api):
    assert api.get("/api/v1/health").json() == {"status": "ok", "database": "ok"}
    paths = api.get("/api/v1/openapi.json").json()["paths"]
    assert "/api/v1/findings" in paths and "/api/v1/search" in paths


def test_register_login_session_logout(api):
    body = sign_up(api)
    assert body["account"]["role"] == "Owner" and body["account"]["company"] == "Northwind"
    cookie = api.cookies.get("exilens-dev-session")
    assert cookie and re.fullmatch(r"[A-Za-z0-9_-]{43}", cookie)
    session = api.get("/api/v1/auth/session").json()
    assert session["csrf"] == body["csrf"] and session["account"]["email"] == "owner@northwind.example"
    assert api.post("/api/v1/auth/logout").status_code == 204
    assert api.get("/api/v1/auth/session").status_code == 401
    # The revoked token cannot be replayed.
    replay = api.new()
    replay.cookies.set("exilens-dev-session", cookie)
    assert replay.get("/api/v1/workspace").status_code == 401


def test_session_cookie_flags(api):
    response = api.post("/api/v1/auth/register", json={"accept_terms": True, "company": "Flags", "email": "o@flags.example",
                                                       "password": PASSWORD})
    header = response.headers["set-cookie"].lower()
    assert "httponly" in header and "samesite=strict" in header and "path=/" in header
    assert "csrf" not in header  # the CSRF value is never a cookie


def test_secure_cookie_name_in_production(api, monkeypatch):
    monkeypatch.setenv("EXILENS_SECURE_COOKIES", "1")
    response = api.post("/api/v1/auth/register", json={"accept_terms": True, "company": "Prod", "email": "o@prod.example",
                                                       "password": PASSWORD})
    header = response.headers["set-cookie"]
    assert header.startswith("__Host-exilens-session=") and "Secure" in header


def test_login_errors_are_uniform_and_throttled(api):
    sign_up(api)
    other = api.new()
    wrong = other.post("/api/v1/auth/login", json={"email": "owner@northwind.example", "password": "x" * 13})
    unknown = other.post("/api/v1/auth/login", json={"email": "nobody@northwind.example", "password": "x" * 13})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    for _ in range(4):
        other.post("/api/v1/auth/login", json={"email": "owner@northwind.example", "password": "y" * 13})
    # Throttled: even the correct password is refused for this identity now.
    assert sign_in(other, "owner@northwind.example").status_code == 401


def test_registration_validation(api):
    short = api.post("/api/v1/auth/register", json={"accept_terms": True, "company": "A", "email": "a@a.example", "password": "short"})
    assert short.status_code == 422
    sign_up(api)
    duplicate = api.new().post("/api/v1/auth/register", json={"accept_terms": True, "company": "B", "email": "owner@northwind.example",
                                                              "password": PASSWORD})
    assert duplicate.status_code == 400
    assert duplicate.json()["error"]["message"] == "Registration could not be completed with this email."


def test_login_rotates_session(api):
    sign_up(api)
    first = api.cookies.get("exilens-dev-session")
    assert sign_in(api, "owner@northwind.example").status_code == 200
    second = api.cookies.get("exilens-dev-session")
    assert first != second
    stale = api.new()
    stale.cookies.set("exilens-dev-session", first)
    assert stale.get("/api/v1/auth/session").status_code == 401


def test_unauthenticated_requests_are_refused(api):
    for path in ("/api/v1/workspace", "/api/v1/findings", "/api/v1/assets", "/api/v1/search?q=ab",
                 "/api/v1/reports/export.csv", "/api/v1/investigations", "/api/v1/alerts", "/api/v1/settings"):
        assert api.get(path).status_code == 401, path


# -- CSRF and origin --------------------------------------------------------------------------------------

def test_state_changes_require_csrf_token(api):
    sign_up(api)
    token = api.headers.pop("X-CSRF-Token")
    refused = api.post("/api/v1/assets", json={"kind": "Domain", "value": "csrf.example", "priority": "Low"})
    assert refused.status_code == 403
    api.headers["X-CSRF-Token"] = "0" * 64
    assert api.post("/api/v1/assets", json={"kind": "Domain", "value": "csrf.example"}).status_code == 403
    api.headers["X-CSRF-Token"] = token
    assert api.post("/api/v1/assets", json={"kind": "Domain", "value": "csrf.example"}).status_code == 201


def test_cross_origin_state_change_is_refused(api):
    sign_up(api)
    evil = api.post("/api/v1/assets", json={"kind": "Domain", "value": "evil.example"},
                    headers={"Origin": "https://attacker.example"})
    assert evil.status_code == 403
    login = api.new().post("/api/v1/auth/login", json={"email": "owner@northwind.example", "password": PASSWORD},
                           headers={"Origin": "https://attacker.example"})
    assert login.status_code == 403
    cross_site = api.post("/api/v1/assets", json={"kind": "Domain", "value": "evil.example"},
                          headers={"Sec-Fetch-Site": "cross-site"})
    assert cross_site.status_code == 403
    same = api.post("/api/v1/assets", json={"kind": "Domain", "value": "same.example"},
                    headers={"Origin": "http://testserver"})
    assert same.status_code == 201


def test_form_encoded_bodies_are_refused(api):
    sign_up(api)
    response = api.post("/api/v1/auth/login", content="email=a&password=b",
                        headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert response.status_code == 415


def test_security_headers(api):
    response = api.get("/api/v1/health")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["cache-control"] == "no-store"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]


def test_hsts_is_sent_only_when_served_over_https(api, monkeypatch):
    monkeypatch.setenv("EXILENS_SECURE_COOKIES", "1")                    # production default
    assert api.get("/api/v1/health").headers["strict-transport-security"] == "max-age=31536000"
    assert api.get("/").headers["strict-transport-security"] == "max-age=31536000"
    monkeypatch.setenv("EXILENS_SECURE_COOKIES", "0")                    # local http://127.0.0.1 development
    assert "strict-transport-security" not in api.get("/api/v1/health").headers


# -- roles -------------------------------------------------------------------------------------------------

def test_analyst_cannot_use_owner_endpoints(api, monkeypatch):
    sign_up(api)
    asset_id = verified_domain(api, monkeypatch)
    assert api.post("/api/v1/settings/analysts", json={"email": "analyst@northwind.example",
                                                       "password": PASSWORD}).status_code == 201
    analyst = api.new()
    assert sign_in(analyst, "analyst@northwind.example").status_code == 200
    assert analyst.get("/api/v1/auth/session").json()["account"]["role"] == "Analyst"
    denied = [
        analyst.post("/api/v1/assets", json={"kind": "Domain", "value": "x.example"}),
        analyst.patch(f"/api/v1/assets/{asset_id}", json={"priority": "Low"}),
        analyst.post(f"/api/v1/assets/{asset_id}/verify"),
        analyst.post("/api/v1/sources", json={"asset_id": asset_id, "source": "reddit", "location": "netsec"}),
        analyst.post("/api/v1/settings/analysts", json={"email": "x@northwind.example", "password": PASSWORD}),
        analyst.put("/api/v1/settings/policies", json={"category": "Credential", "priority": "High"}),
        analyst.post("/api/v1/settings/demo"),
        analyst.get("/api/v1/integrations/telegram"),
        analyst.get("/api/v1/integrations/jira"),
        analyst.put("/api/v1/integrations/jira", json={"site": "https://x.atlassian.net", "project": "SEC",
                                                       "email": "a@b.example", "token": "t"}),
        analyst.post("/api/v1/integrations/telegram/test"),
    ]
    assert [r.status_code for r in denied] == [403] * len(denied)
    # Analysts still read the workspace, without the DNS challenge.
    assets = analyst.get("/api/v1/assets").json()
    assert assets["can_manage"] is False and all("dns_record" not in a for a in assets["items"])
    # Only Telegram status is visible to analysts; Jira details stay owner-only.
    names = [row["name"] for row in analyst.get("/api/v1/integrations").json()["items"]]
    assert names == ["Telegram"]


# -- tenant isolation (IDOR / BOLA) --------------------------------------------------------------------------

def test_tenants_see_only_their_own_records(two_tenants):
    owner_a, owner_b, asset_a, asset_b = two_tenants
    a_findings = owner_a.get("/api/v1/findings").json()["items"]
    b_findings = owner_b.get("/api/v1/findings").json()["items"]
    assert a_findings and b_findings
    assert all("northwind" in f["indicator"] or "northwind" in f["asset"] for f in a_findings)
    assert not {f["id"] for f in a_findings} & {f["id"] for f in b_findings}
    assert [a["id"] for a in owner_a.get("/api/v1/assets").json()["items"]] == [asset_a]


def test_cross_tenant_object_access_is_refused(two_tenants, monkeypatch):
    owner_a, owner_b, asset_a, asset_b = two_tenants
    b_finding = owner_b.get("/api/v1/findings").json()["items"][0]["id"]
    a_finding = owner_a.get("/api/v1/findings").json()["items"][0]["id"]
    owner_b.post("/api/v1/sources", json={"asset_id": asset_b, "source": "reddit", "location": "netsec"})
    b_source = owner_b.get("/api/v1/sources").json()["items"][0]["id"]
    b_case = owner_b.post("/api/v1/investigations", json={
        "title": "B case", "note": "note", "status": "Open",
        "assignee_id": owner_b.get("/api/v1/investigations").json()["members"][0]["id"],
        "finding_ids": [b_finding]}).json()["id"]
    a_member = owner_a.get("/api/v1/investigations").json()["members"][0]["id"]

    assert owner_a.get(f"/api/v1/findings/{b_finding}").status_code == 404
    assert owner_a.post(f"/api/v1/findings/{b_finding}/review", json={
        "decision": "Rejected", "note": "x", "expected_revision": 0}).status_code == 404
    assert owner_a.post(f"/api/v1/findings/{b_finding}/suppression", json={"enabled": False}).status_code == 404
    assert owner_a.get(f"/api/v1/assets/{asset_b}").status_code == 404
    assert owner_a.patch(f"/api/v1/assets/{asset_b}", json={"priority": "Low"}).status_code == 404
    assert owner_a.post(f"/api/v1/assets/{asset_b}/verify").status_code == 404
    assert owner_a.post("/api/v1/sources", json={"asset_id": asset_b, "source": "reddit",
                                                 "location": "security"}).status_code == 404
    assert owner_a.patch(f"/api/v1/sources/{b_source}", json={"enabled": False}).status_code == 404
    assert owner_a.post(f"/api/v1/sources/{b_source}/check").status_code == 404
    assert owner_a.post("/api/v1/sources/paste-check", json={
        "asset_id": asset_b, "url": "https://pastebin.com/raw/abc12345"}).status_code == 404
    assert owner_a.get(f"/api/v1/investigations/{b_case}").status_code == 404
    assert owner_a.put(f"/api/v1/investigations/{b_case}", json={
        "title": "hijack", "note": "x", "status": "Closed", "assignee_id": a_member, "revision": 1}).status_code == 404
    assert owner_a.post(f"/api/v1/investigations/{b_case}/jira").status_code in (404, 409)
    # Evidence from another tenant cannot be attached to one's own case.
    smuggle = owner_a.post("/api/v1/investigations", json={
        "title": "A case", "note": "n", "status": "Open", "assignee_id": a_member,
        "finding_ids": [a_finding, b_finding]})
    assert smuggle.status_code == 404
    # Another tenant's member cannot be assigned.
    b_member = owner_b.get("/api/v1/investigations").json()["members"][0]["id"]
    assert owner_a.post("/api/v1/investigations", json={
        "title": "A case", "note": "n", "status": "Open", "assignee_id": b_member,
        "finding_ids": [a_finding]}).status_code == 404
    # B's records are unchanged.
    detail = owner_b.get(f"/api/v1/investigations/{b_case}").json()
    assert detail["case"]["title"] == "B case" and detail["case"]["status"] == "Open"
    assert owner_b.get("/api/v1/findings/" + str(b_finding)).json()["reviews"] == []


def test_client_supplied_workspace_ids_are_ignored(two_tenants):
    owner_a, owner_b, _, _ = two_tenants
    b_company = owner_b.get("/api/v1/workspace").json()["company"]
    for params in ({"company_id": 2}, {"company": b_company}, {"workspace_id": 2}):
        assert owner_a.get("/api/v1/workspace", params=params).json()["company"] == "Northwind"
        assert all("contoso" not in f["indicator"] for f in
                   owner_a.get("/api/v1/findings", params=params).json()["items"])


def test_global_search_is_tenant_scoped_and_masked(two_tenants):
    owner_a, owner_b, _, _ = two_tenants
    assert owner_a.get("/api/v1/search", params={"q": "contoso"}).json()["groups"] == []
    assert owner_a.get("/api/v1/search", params={"q": "finance"}).json()["groups"] == []
    own = owner_a.get("/api/v1/search", params={"q": "northwind"}).json()
    assert own["total"] > 0
    text = str(own)
    assert "hunter2" not in text and "admin@northwind.example" not in text
    assert owner_a.get("/api/v1/search", params={"q": "hunter2"}).json()["groups"] == []
    # Raw digests and secrets are never searchable.
    assert owner_a.get("/api/v1/search", params={"q": "x" * 200}).status_code == 200
    assert owner_a.get("/api/v1/search", params={"q": "x" * 201}).status_code == 422


def test_exports_are_tenant_scoped_and_masked(two_tenants):
    owner_a, _, _, _ = two_tenants
    response = owner_a.get("/api/v1/reports/export.csv")
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/csv")
    assert "attachment" in response.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(response.content.decode())))
    assert rows and all("contoso" not in str(row).lower() for row in rows)
    assert "hunter2" not in response.text and "admin@northwind.example" not in response.text
    assert "Indicator (masked)" in rows[0] and "Asset ID" not in rows[0]
    pdf = owner_a.get("/api/v1/reports/export.pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")


def test_findings_never_return_raw_values(api, monkeypatch):
    sign_up(api)
    owner_id_load = api.post("/api/v1/settings/demo")
    assert owner_id_load.status_code == 201
    findings = api.get("/api/v1/findings", params={"page_size": 100}).json()
    blob = str(findings)
    assert findings["total"] > 0 and SECRET_FRAGMENT not in blob
    assert "entity_sha256" not in blob and "sha256" not in blob.lower().replace("secret sha-256", "")
    detail = api.get(f"/api/v1/findings/{findings['items'][0]['id']}").json()
    assert SECRET_FRAGMENT not in str(detail)
    assert all(item["origin"] == "Synthetic demo" for item in findings["items"])
    hidden = api.get("/api/v1/findings", params={"include_demo": "false"}).json()
    assert hidden["total"] == 0


# -- workflows ------------------------------------------------------------------------------------------------

def test_finding_filters_search_and_pagination(api):
    sign_up(api)
    api.post("/api/v1/settings/demo")
    every = api.get("/api/v1/findings", params={"page_size": 100}).json()
    total = every["total"]
    assert total >= 5
    high = api.get("/api/v1/findings", params={"risk": "HIGH"}).json()
    assert all(item["risk"] == "HIGH" for item in high["items"])
    telegram = api.get("/api/v1/findings", params={"source": "telegram"}).json()
    assert telegram["items"] and all(item["source"] == "telegram" for item in telegram["items"])
    page = api.get("/api/v1/findings", params={"page_size": 2, "page": 2}).json()
    assert len(page["items"]) == 2 and page["total"] == total
    exact = every["items"][0]["id"]
    assert [i["id"] for i in api.get("/api/v1/findings", params={"search": f"#{exact}"}).json()["items"]] == [exact]
    assert api.get("/api/v1/findings", params={"date_from": "2099-01-01"}).json()["total"] == 0
    assert api.get("/api/v1/findings", params={"date_from": "2030-01-02", "date_to": "2030-01-01"}).status_code == 422
    assert api.get("/api/v1/findings", params={"risk": "CRITICAL"}).status_code == 422
    assert api.get("/api/v1/findings", params={"page_size": 1000}).status_code == 422
    assert api.get("/api/v1/findings", params={"attribution": "Pending"}).json()["total"] == total


def test_review_and_investigation_workflow(api):
    sign_up(api)
    api.post("/api/v1/settings/demo")
    finding = api.get("/api/v1/findings").json()["items"][0]["id"]
    review = api.post(f"/api/v1/findings/{finding}/review", json={
        "decision": "Rejected", "note": "Training data", "expected_revision": 0})
    assert review.status_code == 200
    stale = api.post(f"/api/v1/findings/{finding}/review", json={
        "decision": "Confirmed", "note": "x", "expected_revision": 0})
    assert stale.status_code == 409
    detail = api.get(f"/api/v1/findings/{finding}").json()
    assert detail["reviews"][0]["decision"] == "Rejected" and detail["finding"]["attribution"] == "Rejected"
    assert api.post(f"/api/v1/findings/{finding}/suppression", json={"enabled": True}).status_code == 200
    assert api.get(f"/api/v1/findings/{finding}").json()["suppressed"] is True

    members = api.get("/api/v1/investigations").json()["members"]
    created = api.post("/api/v1/investigations", json={
        "title": "Credential review", "note": "Opened from finding", "status": "Open",
        "assignee_id": members[0]["id"], "finding_ids": [finding]})
    assert created.status_code == 201
    case_id = created.json()["id"]
    case = api.get(f"/api/v1/investigations/{case_id}").json()
    assert case["case"]["revision"] == 1 and case["evidence"][0]["id"] == finding
    assert case["jira"] == {"state": "Not configured", "configured": False, "key": None, "label": None, "url": None}
    updated = api.put(f"/api/v1/investigations/{case_id}", json={
        "title": "Credential review", "note": "Investigating", "status": "Investigating",
        "assignee_id": members[0]["id"], "revision": 1})
    assert updated.status_code == 200
    conflict = api.put(f"/api/v1/investigations/{case_id}", json={
        "title": "Credential review", "note": "stale", "status": "Closed",
        "assignee_id": members[0]["id"], "revision": 1})
    assert conflict.status_code == 409
    events = api.get(f"/api/v1/investigations/{case_id}").json()["events"]
    assert [e["status"] for e in events] == ["Investigating", "Open"]
    # Jira is not configured: creation fails closed and nothing is reported as linked.
    jira = api.post(f"/api/v1/investigations/{case_id}/jira")
    assert jira.status_code in (400, 404)
    assert api.get(f"/api/v1/investigations/{case_id}").json()["jira"]["key"] is None


def test_overview_and_analysis_are_computed_from_rows(api):
    sign_up(api)
    empty = api.get("/api/v1/overview").json()
    assert empty["metrics"]["total"] == 0 and empty["has_demo"] is False
    assert empty["automatic_monitoring"] is False  # no verified domain yet
    assert sum(point["HIGH"] + point["MEDIUM"] + point["LOW"] for point in empty["timeline"]["points"]) == 0
    api.post("/api/v1/settings/demo")
    overview = api.get("/api/v1/overview").json()
    metrics = overview["metrics"]
    total = api.get("/api/v1/findings").json()["total"]
    assert metrics["total"] == total == overview["demo_rows"]
    assert sum(s["count"] for s in overview["severity"]) == total
    assert sum(p["HIGH"] + p["MEDIUM"] + p["LOW"] for p in overview["timeline"]["points"]) == total
    assert metrics["high"] == api.get("/api/v1/findings", params={"risk": "HIGH"}).json()["total"]
    assert overview["integrations"][0]["state"] == "Not configured"
    analysis = api.get("/api/v1/analysis").json()
    assert sum(item["count"] for item in analysis["sources"]) == total


def test_assets_sources_and_dns_verification(api, monkeypatch):
    sign_up(api)
    created = api.post("/api/v1/assets", json={"kind": "Domain", "value": "Example-Corp.example", "priority": "High"})
    asset_id = created.json()["id"]
    item = api.get("/api/v1/assets").json()["items"][0]
    assert item["value"] == "example-corp.example" and item["verified"] is False
    assert item["dns_record"]["name"] == "_exilens.example-corp.example"
    from app import workspaces as ws
    monkeypatch.setattr(ws, "txt_records", lambda _: [b"exilens=wrong"])
    failed = api.post(f"/api/v1/assets/{asset_id}/verify")
    assert failed.status_code == 400 and failed.json()["error"]["message"] == "TXT challenge does not match."
    assert api.get("/api/v1/assets").json()["items"][0]["verified"] is False
    # A source can only be saved for a verified domain.
    early = api.post("/api/v1/sources", json={"asset_id": asset_id, "source": "reddit", "location": "netsec"})
    assert early.status_code == 400
    monkeypatch.setattr(ws, "txt_records", lambda _: [item["dns_record"]["value"].encode()])
    assert api.post(f"/api/v1/assets/{asset_id}/verify").status_code == 200
    assert api.post("/api/v1/sources", json={"asset_id": asset_id, "source": "reddit",
                                             "location": "netsec"}).status_code == 201
    sources = api.get("/api/v1/sources").json()
    assert sources["items"][0]["state"] == "Awaiting first check"
    source_id = sources["items"][0]["id"]
    assert api.patch(f"/api/v1/sources/{source_id}", json={"enabled": False}).json()["enabled"] is False
    assert api.get("/api/v1/sources").json()["items"][0]["state"] == "Paused"
    # With every workspace source paused, automatic monitoring still covers the verified domain.
    overview = api.get("/api/v1/overview").json()
    assert overview["source_counts"]["active"] == 0 and overview["automatic_monitoring"] is True
    monkeypatch.setenv("EXILENS_AUTO_MONITORING", "0")
    assert api.get("/api/v1/overview").json()["automatic_monitoring"] is False
    monkeypatch.delenv("EXILENS_AUTO_MONITORING")
    # Unsupported source types and SSRF-style paste URLs are refused by the existing validators.
    assert api.post("/api/v1/sources", json={"asset_id": asset_id, "source": "http",
                                             "location": "x"}).status_code == 422
    bad = api.post("/api/v1/sources/paste-check", json={"asset_id": asset_id, "url": "http://127.0.0.1/raw/x"})
    assert bad.status_code == 400
    duplicate = api.post("/api/v1/assets", json={"kind": "Domain", "value": "example-corp.example"})
    assert duplicate.status_code == 400
    assert api.patch(f"/api/v1/assets/{asset_id}", json={"priority": "Critical"}).status_code == 200
    assert api.post("/api/v1/assets", json={"kind": "IP", "value": "not-an-ip"}).status_code == 400


def test_priority_import_preview_and_apply(api):
    sign_up(api)
    asset_id = api.post("/api/v1/assets", json={"kind": "Domain", "value": "prio.example", "priority": "Low"}).json()["id"]
    body = f"asset_id,priority\n{asset_id},Critical\n"
    preview = api.post("/api/v1/assets/priority-import/preview", files={"csv": (None, body)})
    assert preview.status_code == 200, preview.text
    assert preview.json()["changes"][0]["new"] == "Critical"
    assert api.post("/api/v1/assets/priority-import/apply", files={"csv": (None, body)}).json() == {"updated": 1}
    assert api.get("/api/v1/assets").json()["items"][0]["priority"] == "Critical"


def test_integrations_fail_closed_without_configuration(api, monkeypatch):
    monkeypatch.delenv("EXILENS_TELEGRAM_ENCRYPTION_KEY", raising=False)
    monkeypatch.delenv("EXILENS_JIRA_ENCRYPTION_KEY", raising=False)
    monkeypatch.delenv("EXILENS_WORKSPACE_TELEGRAM_BOT", raising=False)
    sign_up(api)
    telegram = api.get("/api/v1/integrations/telegram").json()
    assert telegram["state"] == "Not configured" and telegram["bot"] is None and telegram["pairing_available"] is False
    assert api.post("/api/v1/integrations/telegram/test").status_code == 400
    assert api.post("/api/v1/integrations/telegram/pairing").status_code == 400
    jira = api.get("/api/v1/integrations/jira").json()
    assert jira["state"] == "Not configured" and jira["test_key"] is None
    saved = api.put("/api/v1/integrations/jira", json={"site": "https://example.atlassian.net", "project": "SEC",
                                                       "email": "o@northwind.example", "token": "tok"})
    assert saved.status_code == 400  # encryption key unavailable: nothing is stored
    assert api.get("/api/v1/integrations/jira").json()["state"] == "Not configured"
    alerts = api.get("/api/v1/alerts").json()
    assert alerts["counts"]["Sent"] == 0 and alerts["items"] == []


def test_telegram_token_is_never_returned(api, monkeypatch):
    from cryptography.fernet import Fernet

    from app import telegram_bot
    monkeypatch.setenv("EXILENS_TELEGRAM_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setattr(telegram_bot, "verify_group", lambda token, chat: ("exilens_test_bot", "SOC group"))
    sign_up(api)
    token = "123456789:" + "A" * 35
    saved = api.put("/api/v1/integrations/telegram/bot", json={"token": token, "group": "-1001234567890"})
    assert saved.status_code == 200, saved.text
    status = api.get("/api/v1/integrations/telegram")
    assert token not in status.text and "A" * 35 not in status.text
    assert status.json()["state"] == "Configured" and status.json()["bot"]["ready"] is True
    queued = api.post("/api/v1/integrations/telegram/test")
    assert queued.status_code == 202 and queued.json()["status"] == "Pending"
    # Pending is not success: the state reflects the queue until the worker records Sent.
    assert api.get("/api/v1/integrations/telegram").json()["state"] == "Test pending"
    assert api.post("/api/v1/integrations/telegram/test").status_code == 400  # cooldown


def test_settings_team_policy_and_relations(api):
    sign_up(api)
    a = api.post("/api/v1/assets", json={"kind": "Domain", "value": "one.example"}).json()["id"]
    b = api.post("/api/v1/assets", json={"kind": "Brand", "value": "Northwind"}).json()["id"]
    assert api.put("/api/v1/settings/policies", json={"category": "Credential", "priority": "Critical"}).status_code == 200
    assert api.put("/api/v1/settings/policies", json={"category": "Bogus", "priority": "Critical"}).status_code == 400
    assert api.post("/api/v1/settings/relations", json={"parent": a, "child": b, "relation": "operates",
                                                        "reference": "Annual report", "days": 30}).status_code == 201
    assert api.put("/api/v1/settings/ai-budget", json={"limit": 101}).status_code == 422
    settings = api.get("/api/v1/settings").json()
    assert settings["policies"] == [{"category": "Credential", "priority": "Critical", "revision": 1}]
    assert settings["relations"][0]["relation"] == "operates"
    assert settings["members"] == [{"email": "owner@northwind.example", "role": "Owner"}]


def test_validation_errors_are_consistent(api):
    sign_up(api)
    response = api.post("/api/v1/assets", json={"kind": "Nope", "value": ""})
    body = response.json()
    assert response.status_code == 422 and body["error"]["status"] == 422 and body["error"]["fields"]
    missing = api.get("/api/v1/findings/999999")
    assert missing.status_code == 404 and missing.json() == {"error": {"status": 404, "message": "Finding unavailable."}}


def test_alert_deliveries_are_scoped_and_retries_are_counted(two_tenants):
    from app.db import get_session
    from app.models import Delivery
    owner_a, owner_b, _, _ = two_tenants
    a_finding = owner_a.get("/api/v1/findings").json()["items"][0]["id"]
    b_finding = owner_b.get("/api/v1/findings").json()["items"][0]["id"]
    with get_session() as db, db.begin():
        db.add(Delivery(finding_id=a_finding, channel="telegram", status="Pending", attempts=2, due=0))
        db.add(Delivery(finding_id=a_finding, channel="webhook", status="Sent", attempts=1, due=0))
        db.add(Delivery(finding_id=b_finding, channel="telegram", status="Sent", attempts=1, due=0))
    alerts = owner_a.get("/api/v1/alerts").json()
    assert alerts["counts"] == {"Pending": 1, "Sending": 0, "Sent": 1, "Suppressed": 0}
    assert alerts["retrying"] == 1
    assert {item["finding_id"] for item in alerts["items"]} == {a_finding}
    assert "hunter2" not in str(alerts)
    only_sent = owner_a.get("/api/v1/alerts", params={"status": "Sent"}).json()["items"]
    assert [item["channel"] for item in only_sent] == ["webhook"]
    assert owner_a.get("/api/v1/alerts", params={"status": "Failed"}).status_code == 422
    assert owner_a.get("/api/v1/workspace").json()["counters"]["pending_alerts"] == 1
    assert owner_b.get("/api/v1/alerts").json()["counts"]["Sent"] == 1


def test_chunked_bodies_without_length_are_refused(api):
    sign_up(api)

    def chunks():
        yield b'{"kind": "Domain", '
        yield b'"value": "chunked.example"}'
    response = api.post("/api/v1/assets", content=chunks(), headers={"Content-Type": "application/json"})
    assert response.status_code == 411


def test_spa_serving_does_not_escape_the_build_directory(database, monkeypatch, tmp_path):
    (tmp_path / "dist" / "assets").mkdir(parents=True)
    (tmp_path / "dist" / "index.html").write_text("<!doctype html><title>EXILENS</title>")
    (tmp_path / "secret.txt").write_text("outside")
    monkeypatch.setenv("EXILENS_FRONTEND_DIST", str(tmp_path / "dist"))
    monkeypatch.setenv("EXILENS_SECURE_COOKIES", "0")
    from fastapi.testclient import TestClient

    from api.config import api_settings
    from api.main import create_app
    api_settings.cache_clear()
    try:
        with TestClient(create_app()) as client:
            page = client.get("/findings?id=3")
            assert page.status_code == 200 and "EXILENS" in page.text
            assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
            for path in ("/../secret.txt", "/%2e%2e/secret.txt", "/..%2fsecret.txt"):
                assert "outside" not in client.get(path).text
            assert client.get("/api/v1/unknown").status_code == 404
    finally:
        api_settings.cache_clear()
