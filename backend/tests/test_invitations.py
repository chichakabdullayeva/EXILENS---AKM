"""Email invitations (substituted Resend) and the workspace two-factor requirement."""
import time

import pytest
from cryptography.fernet import Fernet

from test_api import PASSWORD, api, sign_in, sign_up  # noqa: F401
from test_email_flows import outbox  # noqa: F401

INVITEE = "analyst@northwind.example"
INVITEE_PASSWORD = "invitee-own-passphrase-2026"


@pytest.fixture
def encryption(monkeypatch):
    monkeypatch.setenv("EXILENS_PLATFORM_ENCRYPTION_KEY", Fernet.generate_key().decode())


def owner(client, box, company="Northwind", email="owner@northwind.example"):
    """Register and confirm the address (email is configured in these tests, so confirmation is required)."""
    sign_up(client, company, email)
    assert client.post("/api/v1/auth/email/verify", json={"token": box.token("/verify-email")}).status_code == 200


def invite(client, email=INVITEE, role="Analyst"):
    return client.post("/api/v1/settings/invitations", json={"email": email, "role": role})


def accept(client, token, password=INVITEE_PASSWORD, terms=True):
    response = client.post("/api/v1/auth/invitation/accept",
                           json={"token": token, "password": password, "accept_terms": terms})
    if response.status_code == 201:
        client.headers["X-CSRF-Token"] = response.json()["csrf"]
    return response


def test_invited_member_chooses_their_own_password(api, outbox):
    owner(api, outbox)
    outbox.messages.clear()
    created = invite(api)
    assert created.status_code == 201, created.text
    [item] = created.json()["items"]
    assert item["email"] == INVITEE and item["role"] == "Analyst" and item["invited_by"] == "owner@northwind.example"
    message = outbox.messages[-1]
    assert message["to"] == [INVITEE] and "Northwind" in message["subject"]
    token = outbox.token("/accept-invite")

    guest = api.new()
    assert guest.get("/api/v1/auth/invitation", params={"token": token}).json() == {
        "company": "Northwind", "email": INVITEE, "role": "Analyst"}
    assert accept(guest, token, terms=False).json()["error"]["message"] == (
        "Accept the Terms of Service and Privacy Policy to continue.")
    joined = accept(guest, token)
    assert joined.status_code == 201, joined.text
    session = joined.json()
    assert session["account"]["role"] == "Analyst" and session["account"]["company"] == "Northwind"
    assert session["email_verified"] is True                   # the link proved the inbox
    assert guest.get("/api/v1/workspace").status_code == 200
    assert accept(api.new(), token).json()["error"]["message"].startswith("This invitation is invalid")
    assert api.get("/api/v1/settings/invitations").json() == {"items": []}
    assert sign_in(api.new(), INVITEE, INVITEE_PASSWORD).status_code == 200


def test_invitation_rules_and_owner_only(api, outbox):
    owner(api, outbox)
    assert invite(api, "owner@northwind.example").json()["error"]["message"] == (
        "This address already has an EXILENS account.")
    assert invite(api, "Not An Email").status_code == 400
    first = invite(api, role="Owner").json()["items"][0]
    assert first["role"] == "Owner"
    assert len(invite(api).json()["items"]) == 1                # a new invitation replaces the pending one
    pending = api.get("/api/v1/settings/invitations").json()["items"][0]
    assert api.post(f"/api/v1/settings/invitations/{pending['id']}/resend").json()["error"]["message"] == (
        "Wait a minute before requesting another email.")
    stale_token = outbox.token("/accept-invite")
    assert api.delete(f"/api/v1/settings/invitations/{pending['id']}").json() == {"items": []}
    assert accept(api.new(), stale_token).status_code == 400   # a revoked invitation no longer works
    assert api.delete(f"/api/v1/settings/invitations/{pending['id']}").status_code == 404

    other = api.new()
    owner(other, outbox, "Contoso", "owner@contoso.example")
    invite(api, "second@northwind.example")
    [mine] = api.get("/api/v1/settings/invitations").json()["items"]
    assert other.delete(f"/api/v1/settings/invitations/{mine['id']}").status_code == 404     # tenant isolation
    assert other.get("/api/v1/settings/invitations").json() == {"items": []}

    assert api.post("/api/v1/settings/analysts", json={"email": "plain@northwind.example",
                                                       "password": PASSWORD}).status_code == 201
    analyst = api.new()
    assert sign_in(analyst, "plain@northwind.example").status_code == 200
    assert invite(analyst).status_code == 403


def test_invitations_need_email(api, monkeypatch):
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    sign_up(api)
    assert invite(api).json()["error"]["message"] == "Email is not configured on this server."


def test_workspace_two_factor_requirement(api, outbox, encryption):
    from app.mfa import STEP, totp
    owner(api, outbox)
    refused = api.put("/api/v1/settings/security-policy", json={"require_mfa": True})
    assert refused.json()["error"]["message"] == "Turn on two-factor sign-in for your own account first."
    setup = api.post("/api/v1/auth/mfa/setup").json()
    assert api.post("/api/v1/auth/mfa/enable", json={"code": totp(setup["secret"], int(time.time() // STEP))}).status_code == 200
    assert api.put("/api/v1/settings/security-policy", json={"require_mfa": True}).json() == {"require_mfa": True}

    invite(api)
    member = api.new()
    session = accept(member, outbox.token("/accept-invite")).json()
    assert session["mfa_setup_required"] is True
    gated = member.get("/api/v1/workspace")
    assert gated.status_code == 403
    assert gated.json()["error"]["message"] == "Your workspace requires two-factor sign-in. Set it up to continue."
    own = member.post("/api/v1/auth/mfa/setup").json()               # setting it up stays possible
    member.post("/api/v1/auth/mfa/enable", json={"code": totp(own["secret"], int(time.time() // STEP))})
    assert member.get("/api/v1/workspace").status_code == 200
    members = {m["email"]: m for m in api.get("/api/v1/settings/members").json()["items"]}
    assert members[INVITEE]["mfa_enabled"] is True and api.get("/api/v1/settings/members").json()["require_mfa"]
    assert member.put("/api/v1/settings/security-policy", json={"require_mfa": False}).status_code == 403
    assert api.put("/api/v1/settings/security-policy", json={"require_mfa": False}).json() == {"require_mfa": False}
