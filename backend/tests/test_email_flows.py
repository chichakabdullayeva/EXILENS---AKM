"""Email verification and password reset through Resend (always substituted): links use the configured public URL,
tokens are single use, reset never reveals whether an address exists, and unverified accounts are gated."""
import re

import pytest
from cryptography.fernet import Fernet

from test_api import PASSWORD, api, sign_in, sign_up  # noqa: F401

EMAIL = "owner@northwind.example"
NEW_PASSWORD = "a-brand-new-passphrase-2026"


class Outbox:
    def __init__(self):
        self.messages, self.status = [], 200

    def __call__(self, url, *, json, headers, timeout, allow_redirects):
        assert url == "https://api.resend.com/emails" and headers["Authorization"] == "Bearer re_test_key_123456"
        assert allow_redirects is False
        self.messages.append(json)
        return type("Reply", (), {"status_code": self.status})()

    def token(self, path):
        [match] = re.findall(rf"https://exilens\.example{path}\?token=([\w-]+)", self.messages[-1]["text"])
        return match


@pytest.fixture
def outbox(monkeypatch):
    from app import mailer
    box = Outbox()
    monkeypatch.setattr(mailer.requests, "post", box)
    monkeypatch.setenv("RESEND_API_KEY", "re_test_key_123456")
    monkeypatch.setenv("EXILENS_EMAIL_FROM", "EXILENS <no-reply@exilens.example>")
    monkeypatch.setenv("EXILENS_PUBLIC_URL", "https://exilens.example")
    return box


def test_without_email_configuration_accounts_are_not_gated(api, monkeypatch):
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    body = sign_up(api)
    assert body["email_verified"] is True
    assert api.get("/api/v1/auth/options").json() == {"email": False, "google": False, "turnstile_site_key": None}
    assert api.get("/api/v1/workspace").status_code == 200
    refused = api.new().post("/api/v1/auth/password/forgot", json={"email": EMAIL})
    assert refused.json()["error"]["message"] == "Password reset by email is not available on this server."


def test_registration_requires_email_verification(api, outbox):
    body = sign_up(api)
    assert body["email_verified"] is False
    [message] = outbox.messages
    assert message["to"] == [EMAIL] and message["from"] == "EXILENS <no-reply@exilens.example>"
    token = outbox.token("/verify-email")
    gated = api.get("/api/v1/workspace")
    assert gated.status_code == 403 and gated.json()["error"]["message"] == "Verify your email address to continue."
    assert api.get("/api/v1/auth/session").status_code == 200
    assert api.post("/api/v1/auth/email/resend").json()["error"]["message"] == (
        "Wait a minute before requesting another email.")

    anonymous = api.new()                                         # the link may be opened in another browser
    assert anonymous.post("/api/v1/auth/email/verify", json={"token": token}).json() == {"verified": True}
    assert anonymous.post("/api/v1/auth/email/verify", json={"token": token}).status_code == 400
    assert api.get("/api/v1/auth/session").json()["email_verified"] is True
    assert api.get("/api/v1/workspace").status_code == 200


def test_links_ignore_a_forged_host_header(api, outbox):
    response = api.post("/api/v1/auth/register", headers={"Host": "attacker.example"}, json={
        "accept_terms": True, "company": "N", "email": EMAIL, "password": PASSWORD})
    assert response.status_code in (201, 403)          # the origin guard may refuse it; no link may point elsewhere
    assert all("attacker.example" not in message["text"] for message in outbox.messages)


def test_failed_send_still_creates_the_account_and_can_be_retried(api, outbox, monkeypatch):
    outbox.status = 422
    assert sign_up(api)["email_verified"] is False
    outbox.status = 200
    from app import email_flows
    monkeypatch.setattr(email_flows, "RESEND_SECONDS", 0)
    assert api.post("/api/v1/auth/email/resend").json() == {"sent": True}
    assert outbox.token("/verify-email")


def test_password_reset_by_email(api, outbox):
    sign_up(api)
    outbox.messages.clear()
    stranger = api.new()
    assert stranger.post("/api/v1/auth/password/forgot", json={"email": "nobody@northwind.example"}).status_code == 202
    assert outbox.messages == []                                     # same answer, no email
    assert stranger.post("/api/v1/auth/password/forgot", json={"email": EMAIL}).json() == {"sent": True}
    token = outbox.token("/reset-password")
    assert stranger.post("/api/v1/auth/password/forgot", json={"email": EMAIL}).status_code == 202
    assert len(outbox.messages) == 1                                  # at most one email a minute

    assert stranger.post("/api/v1/auth/password/reset", json={"token": "x" * 40, "new": NEW_PASSWORD}).json()[
        "error"]["message"] == "This link is invalid or has expired. Request a new one."
    done = stranger.post("/api/v1/auth/password/reset", json={"token": token, "new": NEW_PASSWORD})
    assert done.status_code == 200, done.text
    assert api.get("/api/v1/auth/session").status_code == 401        # every session ended
    assert stranger.post("/api/v1/auth/password/reset", json={"token": token, "new": NEW_PASSWORD}).status_code == 400
    assert sign_in(api.new(), EMAIL).status_code == 401              # old password no longer works
    signed = sign_in(api.new(), EMAIL, NEW_PASSWORD)
    assert signed.status_code == 200 and signed.json()["email_verified"] is True   # the reset proved the inbox


def test_platform_email_settings_and_test_message(api, outbox, monkeypatch):
    monkeypatch.setenv("EXILENS_PLATFORM_ADMINS", EMAIL)
    monkeypatch.setenv("EXILENS_PLATFORM_ENCRYPTION_KEY", Fernet.generate_key().decode())
    for name in ("RESEND_API_KEY", "EXILENS_EMAIL_FROM", "EXILENS_PUBLIC_URL"):
        monkeypatch.delenv(name)
    sign_up(api)
    state = api.get("/api/v1/platform/settings").json()
    assert state["email_ready"] is False and state["resend_api_key"]["configured"] is False
    assert api.post("/api/v1/platform/settings/test/email").status_code == 400
    assert api.put("/api/v1/platform/settings", json={"email_from": "not an address"}).status_code == 400
    assert api.put("/api/v1/platform/settings", json={"public_url": "http://exilens.example"}).status_code == 400
    saved = api.put("/api/v1/platform/settings", json={
        "resend_api_key": "re_test_key_123456", "email_from": "EXILENS <no-reply@exilens.example>",
        "public_url": "https://exilens.example/"}).json()
    assert saved["email_ready"] is True and saved["public_url"] == "https://exilens.example"
    assert "re_test_key" not in str(saved)
    assert api.post("/api/v1/platform/settings/test/email").json() == {"ok": True}
    assert outbox.messages[-1]["to"] == [EMAIL] and outbox.messages[-1]["subject"] == "EXILENS test email"
