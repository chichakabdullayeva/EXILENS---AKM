"""Sign in with Google. Google's token endpoint and keys are substituted; ID tokens are real RS256 JWTs signed with a
test key, so signature, issuer, audience, expiry, nonce and email_verified checks all run for real."""
import time
from urllib.parse import parse_qs, urlsplit

import pytest
from cryptography.fernet import Fernet
from joserfc import jwt
from joserfc.jwk import KeySet, RSAKey

from test_api import PASSWORD, api, sign_in, sign_up  # noqa: F401

CLIENT_ID = "123456789-abcdefghij0123456789.apps.googleusercontent.com"
KEY = RSAKey.generate_key(2048, parameters={"kid": "test-key", "alg": "RS256", "use": "sig"})
OTHER_KEY = RSAKey.generate_key(2048, parameters={"kid": "test-key", "alg": "RS256", "use": "sig"})


@pytest.fixture
def google(monkeypatch):
    from app import google_auth
    monkeypatch.setenv("GOOGLE_CLIENT_ID", CLIENT_ID)
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "test-client-secret-123")
    monkeypatch.setenv("EXILENS_PUBLIC_URL", "https://exilens.example")
    monkeypatch.setattr(google_auth, "_keys", lambda: KeySet([KEY]).as_dict(private=False))
    issued = {"claims": {}, "key": KEY}

    def exchange(code, verifier):
        assert code == "auth-code" and len(verifier) >= 43
        claims = {"iss": "https://accounts.google.com", "aud": CLIENT_ID, "iat": int(time.time()),
                  "exp": int(time.time()) + 300, "email_verified": True, **issued["claims"]}
        return jwt.encode({"alg": "RS256", "kid": "test-key"}, claims, issued["key"])
    monkeypatch.setattr(google_auth, "_exchange", exchange)
    return issued


def begin(client):
    response = client.get("/api/v1/auth/google/start", follow_redirects=False)
    assert response.status_code == 303
    location = urlsplit(response.headers["location"])
    assert location.netloc == "accounts.google.com"
    query = {k: v[0] for k, v in parse_qs(location.query).items()}
    assert query["redirect_uri"] == "https://exilens.example/api/v1/auth/google/callback"
    assert query["code_challenge_method"] == "S256" and query["client_id"] == CLIENT_ID
    return query["state"], query["nonce"]


def callback(client, state, google, email, **claims):
    google["claims"] = {"email": email, **claims}
    return client.get("/api/v1/auth/google/callback", params={"code": "auth-code", "state": state},
                      follow_redirects=False)


def test_new_google_user_creates_a_workspace(api, google):
    assert api.get("/api/v1/auth/options").json()["google"] is True
    state, nonce = begin(api)
    landed = callback(api, state, google, "Founder@Startup.example", nonce=nonce)
    assert landed.status_code == 303 and landed.headers["location"].startswith("/register/google#token=")
    token = landed.headers["location"].split("#token=")[1]
    assert api.get("/api/v1/auth/google/signup", params={"token": token}).json() == {"email": "founder@startup.example"}
    refused = api.post("/api/v1/auth/google/signup", json={"token": token, "company": "Startup"})
    assert refused.json()["error"]["message"] == "Accept the Terms of Service and Privacy Policy to continue."
    created = api.post("/api/v1/auth/google/signup", json={"token": token, "company": "Startup", "accept_terms": True})
    assert created.status_code == 201, created.text
    session = created.json()
    assert session["account"]["role"] == "Owner" and session["email_verified"] is True
    assert api.post("/api/v1/auth/google/signup", json={"token": token, "company": "Again",
                                                        "accept_terms": True}).status_code == 400   # single use
    again = callback(api, state, google, "founder@startup.example", nonce=nonce)
    assert again.headers["location"] == "/login?error=google"                                      # state reused


def test_existing_account_signs_in_and_two_factor_still_applies(api, google, monkeypatch):
    monkeypatch.setenv("EXILENS_PLATFORM_ENCRYPTION_KEY", Fernet.generate_key().decode())
    sign_up(api)
    browser = api.new()
    state, nonce = begin(browser)
    landed = callback(browser, state, google, "owner@northwind.example", nonce=nonce)
    assert landed.headers["location"] == "/overview" and browser.cookies.get("exilens-dev-session")
    assert browser.get("/api/v1/auth/session").json()["account"]["email"] == "owner@northwind.example"

    from app.mfa import STEP, totp
    setup = api.post("/api/v1/auth/mfa/setup").json()
    api.post("/api/v1/auth/mfa/enable", json={"code": totp(setup["secret"], int(time.time() // STEP))})
    second = api.new()
    state, nonce = begin(second)
    landed = callback(second, state, google, "owner@northwind.example", nonce=nonce)
    assert landed.headers["location"].startswith("/login#mfa=") and not second.cookies.get("exilens-dev-session")
    challenge = landed.headers["location"].split("#mfa=")[1]
    done = second.post("/api/v1/auth/login/mfa", json={"challenge": challenge,
                                                       "code": totp(setup["secret"], int(time.time() // STEP) + 1)})
    assert done.status_code == 200


@pytest.mark.parametrize("claims", [
    {"aud": "someone-else.apps.googleusercontent.com"},
    {"iss": "https://evil.example"},
    {"email_verified": False},
    {"exp": int(time.time()) - 3600},
    {"nonce": "not-the-nonce"},
])
def test_invalid_id_tokens_are_refused(api, google, claims):
    state, nonce = begin(api)
    landed = callback(api, state, google, "owner@northwind.example", **{"nonce": nonce, **claims})
    assert landed.headers["location"] == "/login?error=google"
    assert not api.cookies.get("exilens-dev-session")


def test_wrong_signature_and_other_browser_are_refused(api, google):
    state, nonce = begin(api)
    google["key"] = OTHER_KEY                                         # signed with a key Google did not publish
    assert callback(api, state, google, "a@b.example", nonce=nonce).headers["location"] == "/login?error=google"
    google["key"] = KEY
    state, nonce = begin(api)
    stranger = api.new()                                               # the browser that started is not this one
    assert callback(stranger, state, google, "a@b.example", nonce=nonce).headers["location"] == "/login?error=google"


def test_removed_members_and_missing_configuration(api, google, monkeypatch):
    sign_up(api)
    assert api.post("/api/v1/settings/analysts", json={"email": "gone@northwind.example",
                                                       "password": PASSWORD}).status_code == 201
    gone = next(m["id"] for m in api.get("/api/v1/settings/members").json()["items"] if m["email"].startswith("gone"))
    api.delete(f"/api/v1/settings/members/{gone}")
    browser = api.new()
    state, nonce = begin(browser)
    assert callback(browser, state, google, "gone@northwind.example", nonce=nonce).headers["location"] == (
        "/login?error=google")
    monkeypatch.delenv("GOOGLE_CLIENT_SECRET")
    assert api.get("/api/v1/auth/options").json()["google"] is False
    assert api.get("/api/v1/auth/google/start", follow_redirects=False).headers["location"] == (
        "/login?error=google_unavailable")


def test_platform_google_settings(api, monkeypatch):
    monkeypatch.setenv("EXILENS_PLATFORM_ADMINS", "owner@northwind.example")
    monkeypatch.setenv("EXILENS_PLATFORM_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("EXILENS_PUBLIC_URL", "https://exilens.example")
    sign_up(api)
    assert api.put("/api/v1/platform/settings", json={"google_client_id": "not-a-client-id"}).status_code == 400
    saved = api.put("/api/v1/platform/settings", json={"google_client_id": CLIENT_ID,
                                                       "google_client_secret": "test-client-secret-123"}).json()
    assert saved["google_ready"] is True and saved["google_client_secret"]["configured"] is True
    assert saved["google_redirect_uri"] == "https://exilens.example/api/v1/auth/google/callback"
    assert "test-client-secret" not in str(saved)
