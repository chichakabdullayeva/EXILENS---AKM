"""Phase 1: richer registration, onboarding checklist, bulk asset import, password breach checks and forced
password changes. Pwned Passwords is always substituted; no test contacts it."""
import hashlib

import pytest

from test_api import PASSWORD, api, ingest, sign_in, sign_up, verified_domain  # noqa: F401  (fixtures/helpers)

BREACHED = "correct-horse-battery-staple"


@pytest.fixture
def pwned(monkeypatch):
    """Substitute the Pwned Passwords range API: BREACHED is reported 42 times, everything else never."""
    from api import account_security
    breached = hashlib.sha1(BREACHED.encode()).hexdigest().upper()
    requested = []

    def fake_range(prefix):
        requested.append(prefix)
        body = "0018A45C4D1DEF81644B54AB7F969B88D65:1\r\n"
        if prefix.upper() == breached[:5]:
            body += f"{breached[5:]}:42\r\n"
        return body

    monkeypatch.setattr(account_security, "fetch_range", fake_range)
    return requested


# -- registration and profile ---------------------------------------------------------------------------------

def test_registration_with_profile_and_primary_domain(api):
    response = api.post("/api/v1/auth/register", json={"accept_terms": True,
        "company": "Northwind", "email": "owner@northwind.example", "password": PASSWORD,
        "domain": "Northwind.Example", "industry": "Finance", "country": "AZ", "size": "51-250"})
    assert response.status_code == 201, response.text
    api.headers["X-CSRF-Token"] = response.json()["csrf"]
    assets = api.get("/api/v1/assets").json()["items"]
    assert [(a["kind"], a["value"], a["priority"], a["verified"]) for a in assets] == [
        ("Domain", "northwind.example", "Critical", False)]
    profile = api.get("/api/v1/settings/profile").json()
    assert (profile["industry"], profile["country"], profile["size"]) == ("Finance", "AZ", "51-250")


def test_invalid_primary_domain_creates_nothing(api):
    bad = api.post("/api/v1/auth/register", json={"accept_terms": True, "company": "X", "email": "o@x.example", "password": PASSWORD,
                                                  "domain": "not a domain"})
    assert bad.status_code == 400
    retry = api.post("/api/v1/auth/register", json={"accept_terms": True, "company": "X", "email": "o@x.example", "password": PASSWORD})
    assert retry.status_code == 201  # the email was not consumed by the failed attempt


def test_registration_rejects_breached_password(api, pwned):
    response = api.post("/api/v1/auth/register", json={"accept_terms": True, "company": "X", "email": "o@x.example", "password": BREACHED})
    assert response.status_code == 400
    assert "known data breaches" in response.json()["error"]["message"]
    # Only a 5-character prefix of the SHA-1 was sent, never the password or the full hash.
    assert pwned and all(len(prefix) == 5 for prefix in pwned)


def test_breach_check_fails_open_when_unavailable(api, monkeypatch):
    from api import account_security
    monkeypatch.setattr(account_security, "fetch_range", lambda prefix: None)
    assert api.post("/api/v1/auth/register", json={"accept_terms": True, "company": "X", "email": "o@x.example",
                                                   "password": BREACHED}).status_code == 201


def test_profile_update_is_owner_only_and_validated(api):
    sign_up(api)
    assert api.put("/api/v1/settings/profile", json={"company": "Northwind Security", "industry": "Energy",
                                                     "country": "AZ", "size": "1-10",
                                                     "website": "https://northwind.example"}).status_code == 200
    assert api.get("/api/v1/workspace").json()["company"] == "Northwind Security"
    assert api.put("/api/v1/settings/profile", json={"company": "N", "website": "javascript:alert(1)"}).status_code == 422
    assert api.put("/api/v1/settings/profile", json={"company": "N", "country": "Azerbaijan"}).status_code == 422
    api.post("/api/v1/settings/analysts", json={"email": "analyst@northwind.example", "password": PASSWORD})
    analyst = api.new()
    sign_in(analyst, "analyst@northwind.example")
    assert analyst.put("/api/v1/settings/profile", json={"company": "Hijack"}).status_code == 403
    assert analyst.get("/api/v1/settings/profile").json()["can_manage"] is False


# -- onboarding -----------------------------------------------------------------------------------------------

def test_onboarding_reflects_real_state(api, monkeypatch):
    sign_up(api)
    checklist = api.get("/api/v1/onboarding").json()
    assert checklist["total"] == 10 and checklist["done"] == 0 and checklist["complete"] is False
    verified_domain(api, monkeypatch)
    api.put("/api/v1/settings/profile", json={"company": "Northwind", "industry": "Finance", "country": "AZ"})
    api.post("/api/v1/assets/bulk/apply", json={"items": [{"kind": "Secret SHA-256", "value": "a" * 64}]})
    state = {s["id"]: s["done"] for s in api.get("/api/v1/onboarding").json()["steps"]}
    assert state["profile"] and state["domain"] and state["verify"] and state["secrets"]
    assert not state["alerts"] and not state["team"]
    # A verified domain is monitored automatically, so the monitoring step is done without saving a source...
    assert state["source"]
    # ...and with automatic monitoring switched off by the operator it again requires a saved source.
    monkeypatch.setenv("EXILENS_AUTO_MONITORING", "0")
    state = {s["id"]: s["done"] for s in api.get("/api/v1/onboarding").json()["steps"]}
    assert not state["source"]


# -- bulk import ----------------------------------------------------------------------------------------------

def test_bulk_preview_detects_types_duplicates_and_errors(api):
    sign_up(api)
    api.post("/api/v1/assets", json={"kind": "Domain", "value": "existing.example"})
    text = "\n".join([
        "# comment lines are ignored",
        "northwind.example", "ceo@northwind.example", "203.0.113.7", "AS64500", "northwind/infra",
        "b" * 64, "existing.example", "northwind.example", "Acme Corp", "Brand,Acme Corp,High",
        "Email,not-an-email",
    ])
    preview = api.post("/api/v1/assets/bulk/preview", json={"text": text, "default_priority": "High"}).json()
    rows = {row["line"]: row for row in preview["rows"]}
    kinds = [rows[n]["kind"] for n in range(2, 8)]
    assert kinds == ["Domain", "Email", "IP", "ASN", "Repository", "Secret SHA-256"]
    assert rows[8]["status"] == "exists" and rows[9]["status"] == "duplicate"
    assert rows[10]["status"] == "invalid" and "asset type" in rows[10]["message"]
    assert rows[11]["kind"] == "Brand" and rows[11]["priority"] == "High" and rows[11]["status"] == "new"
    assert rows[12]["status"] == "invalid"
    assert rows[7]["display"].endswith("bbbb") and "…" in rows[7]["display"]
    assert preview["counts"] == {"new": 7, "exists": 1, "duplicate": 1, "invalid": 2, "created": 0}
    # Preview does not create anything.
    assert len(api.get("/api/v1/assets").json()["items"]) == 1


def test_bulk_apply_with_csv_header_and_hashed_items(api):
    sign_up(api)
    csv_text = "type;value;priority\nDomain;shop.northwind.example;Critical\nEmail;it@northwind.example;low\n"
    applied = api.post("/api/v1/assets/bulk/apply", json={"text": csv_text}).json()
    assert applied["counts"]["created"] == 2
    secret = "AKIAEXAMPLESECRETVALUE1234"
    digest = hashlib.sha256(secret.encode()).hexdigest()
    hashed = api.post("/api/v1/assets/bulk/apply", json={"items": [{"kind": "Secret SHA-256", "value": digest}]}).json()
    assert hashed["counts"]["created"] == 1
    items = api.get("/api/v1/assets").json()["items"]
    assert {(a["kind"], a["priority"]) for a in items} == {("Domain", "Critical"), ("Email", "Low"),
                                                           ("Secret SHA-256", "Medium")}
    assert secret not in str(items)
    # Applying the same list again creates nothing.
    assert api.post("/api/v1/assets/bulk/apply", json={"text": csv_text}).json()["counts"]["exists"] == 2


def test_hashed_secret_import_detects_a_leak(api, monkeypatch):
    sign_up(api)
    asset_id = verified_domain(api, monkeypatch)
    secret = "sk_live_EXAMPLE_ONLY_0123456789"
    api.post("/api/v1/assets/bulk/apply", json={"items": [
        {"kind": "Secret SHA-256", "value": hashlib.sha256(secret.encode()).hexdigest()}]})
    ingest(asset_id, f"config for northwind.example\napi_key={secret}")
    findings = api.get("/api/v1/findings").json()["items"]
    assert any(f["type"] == "registered_secret" for f in findings)
    assert secret not in str(findings)


def test_bulk_import_limits_and_permissions(api):
    sign_up(api)
    too_many = "\n".join(f"host{i}.northwind.example" for i in range(501))
    assert api.post("/api/v1/assets/bulk/preview", json={"text": too_many}).status_code == 422
    assert api.post("/api/v1/assets/bulk/preview", json={"text": "  "}).status_code == 422
    assert api.post("/api/v1/assets/bulk/preview", json={"text": "x" * 64_001}).status_code == 422
    api.post("/api/v1/settings/analysts", json={"email": "analyst@northwind.example", "password": PASSWORD})
    analyst = api.new()
    sign_in(analyst, "analyst@northwind.example")
    assert analyst.post("/api/v1/assets/bulk/apply", json={"text": "a.example"}).status_code == 403


# -- passwords ------------------------------------------------------------------------------------------------

def test_password_range_proxy(api, pwned):
    sign_up(api)
    breached = hashlib.sha1(BREACHED.encode()).hexdigest().upper()
    body = api.get(f"/api/v1/exposure/password-range/{breached[:5]}").text
    assert breached[5:] in body
    assert api.get("/api/v1/exposure/password-range/XYZ12").status_code == 422
    assert api.new().get(f"/api/v1/exposure/password-range/{breached[:5]}").status_code == 401


def test_password_range_unavailable(api, monkeypatch):
    from api import account_security
    monkeypatch.setattr(account_security, "fetch_range", lambda prefix: None)
    sign_up(api)
    assert api.get("/api/v1/exposure/password-range/ABCDE").status_code == 503


def test_breached_login_forces_password_change(api, monkeypatch):
    from api import account_security
    breached = hashlib.sha1(BREACHED.encode()).hexdigest().upper()
    service = {"up": False}   # unavailable during registration (fails open), available at sign-in

    def fake_range(prefix):
        if not service["up"]:
            return None
        return f"{breached[5:]}:42\r\n" if prefix == breached[:5] else ""

    monkeypatch.setattr(account_security, "fetch_range", fake_range)
    assert api.post("/api/v1/auth/register", json={"accept_terms": True, "company": "N", "email": "o@n.example",
                                                   "password": BREACHED}).status_code == 201
    service["up"] = True
    other = api.new()
    session = other.post("/api/v1/auth/login", json={"email": "o@n.example", "password": BREACHED}).json()
    assert session["must_change_password"] is True
    other.headers["X-CSRF-Token"] = session["csrf"]
    blocked = other.get("/api/v1/workspace")
    assert blocked.status_code == 403 and blocked.json()["error"]["message"] == "Change your password to continue."
    assert other.get("/api/v1/auth/session").status_code == 200
    wrong = other.post("/api/v1/auth/password", json={"current": "wrong-password-x", "new": "a-new-safe-password"})
    assert wrong.status_code == 400 and wrong.json()["error"]["message"] == "The current password is incorrect."
    same = other.post("/api/v1/auth/password", json={"current": BREACHED, "new": BREACHED})
    assert same.status_code == 400
    changed = other.post("/api/v1/auth/password", json={"current": BREACHED, "new": "a-new-safe-password"})
    assert changed.status_code == 200 and changed.json()["must_change_password"] is False
    assert other.get("/api/v1/workspace").status_code == 200
    # The registration session was revoked; the old password no longer works; the new one does.
    assert api.get("/api/v1/workspace").status_code == 401
    assert api.new().post("/api/v1/auth/login", json={"email": "o@n.example", "password": BREACHED}).status_code == 401
    assert sign_in(api.new(), "o@n.example", "a-new-safe-password").status_code == 200


def test_new_password_must_not_be_breached(api, pwned):
    sign_up(api)
    response = api.post("/api/v1/auth/password", json={"current": PASSWORD, "new": BREACHED})
    assert response.status_code == 400 and "known data breaches" in response.json()["error"]["message"]
    assert api.post("/api/v1/settings/analysts", json={"email": "a@northwind.example",
                                                       "password": BREACHED}).status_code == 400


def test_owner_can_require_password_change_within_workspace_only(api):
    sign_up(api)
    api.post("/api/v1/settings/analysts", json={"email": "analyst@northwind.example", "password": PASSWORD})
    members = api.get("/api/v1/settings/members").json()["items"]
    analyst_id = next(m["id"] for m in members if m["role"] == "Analyst")
    analyst = api.new()
    sign_in(analyst, "analyst@northwind.example")
    owner_id = next(m["id"] for m in members if m["role"] == "Owner")
    assert analyst.post(f"/api/v1/settings/members/{owner_id}/require-password-change").status_code == 403
    assert api.post(f"/api/v1/settings/members/{analyst_id}/require-password-change").status_code == 200
    assert analyst.get("/api/v1/findings").status_code == 403
    other = api.new()
    sign_up(other, "Contoso", "owner@contoso.example")
    assert other.post(f"/api/v1/settings/members/{analyst_id}/require-password-change").status_code == 404
    flagged = {m["email"]: m["must_change_password"] for m in api.get("/api/v1/settings/members").json()["items"]}
    assert flagged == {"owner@northwind.example": False, "analyst@northwind.example": True}


def test_confirmed_exposure_of_a_member_email_requires_password_change(api, monkeypatch):
    sign_up(api)
    asset_id = verified_domain(api, monkeypatch)
    api.post("/api/v1/settings/analysts", json={"email": "analyst@northwind.example", "password": PASSWORD})
    ingest(asset_id, "dump: analyst@northwind.example and someone@northwind.example")
    findings = api.get("/api/v1/findings", params={"page_size": 100}).json()["items"]
    target = next(f for f in findings if f["type"] == "email" and f["indicator"].startswith("an"))
    unrelated = next(f for f in findings if f["type"] == "email" and f["indicator"].startswith("so"))
    first = api.post(f"/api/v1/findings/{unrelated['id']}/review", json={
        "decision": "Confirmed", "note": "real", "expected_revision": 0}).json()
    assert first["members_required_to_change_password"] == 0
    second = api.post(f"/api/v1/findings/{target['id']}/review", json={
        "decision": "Confirmed", "note": "real", "expected_revision": 0}).json()
    assert second["members_required_to_change_password"] == 1
    analyst = api.new()
    session = sign_in(analyst, "analyst@northwind.example").json()
    assert session["must_change_password"] is True
