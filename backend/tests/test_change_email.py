"""Changing the account's email address: current password, confirmation link to the new address, notice to the old
one, single use, sessions end, and the address must be free. Resend is substituted."""
import re

from test_api import PASSWORD, api, sign_in, sign_up  # noqa: F401
from test_email_flows import outbox  # noqa: F401

OLD = "owner@northwind.example"
NEW = "security.lead@northwind.example"


def confirmed_owner(client, box):
    sign_up(client)
    assert client.post("/api/v1/auth/email/verify", json={"token": box.token("/verify-email")}).status_code == 200


def change_token(box):
    message = next(m for m in reversed(box.messages) if m["subject"] == "Confirm your new EXILENS email address")
    return re.findall(r"/confirm-email-change\?token=([\w-]+)", message["text"])[0]


def test_change_email_with_confirmation(api, outbox):
    confirmed_owner(api, outbox)
    outbox.messages.clear()
    started = api.post("/api/v1/auth/email/change", json={"password": PASSWORD, "new_email": NEW})
    assert started.status_code == 200, started.text
    assert started.json()["pending"]["new_email"] == NEW
    to = {message["subject"]: message["to"] for message in outbox.messages}
    assert to["Confirm your new EXILENS email address"] == [NEW]
    assert to["Your EXILENS email address is changing"] == [OLD]
    notice = next(m for m in outbox.messages if m["to"] == [OLD])
    assert "se***@northwind.example" in notice["text"] and NEW not in notice["text"]   # the old inbox sees it masked
    assert api.get("/api/v1/auth/session").json()["account"]["email"] == OLD             # nothing changed yet

    token = change_token(outbox)
    confirmed = api.new().post("/api/v1/auth/email/change/confirm", json={"token": token})
    assert confirmed.json() == {"email": NEW}
    assert api.get("/api/v1/auth/session").status_code == 401                          # every session ended
    assert api.new().post("/api/v1/auth/email/change/confirm", json={"token": token}).status_code == 400
    assert sign_in(api.new(), OLD).status_code == 401
    session = sign_in(api.new(), NEW)
    assert session.status_code == 200 and session.json()["email_verified"] is True


def test_change_email_rules(api, outbox):
    confirmed_owner(api, outbox)
    wrong = api.post("/api/v1/auth/email/change", json={"password": "x" * 13, "new_email": NEW})
    assert wrong.json()["error"]["message"] == "The current password is incorrect."
    same = api.post("/api/v1/auth/email/change", json={"password": PASSWORD, "new_email": OLD.upper()})
    assert same.json()["error"]["message"] == "Enter a different address from the current one."
    other = api.new()
    sign_up(other, "Contoso", "owner@contoso.example")
    taken = api.post("/api/v1/auth/email/change", json={"password": PASSWORD, "new_email": "owner@contoso.example"})
    assert taken.json()["error"]["message"] == "This address already has an EXILENS account."
    assert api.post("/api/v1/auth/email/change", json={"password": PASSWORD, "new_email": NEW}).status_code == 200
    assert api.post("/api/v1/auth/email/change", json={"password": PASSWORD, "new_email": NEW}).json()["error"][
        "message"] == "Wait a minute before requesting another email."
    assert api.get("/api/v1/auth/email/change").json()["pending"]["new_email"] == NEW
    assert api.post("/api/v1/auth/email/change/confirm", json={"token": "x" * 40}).status_code == 400


def test_change_email_needs_email(api, monkeypatch):
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    sign_up(api)
    refused = api.post("/api/v1/auth/email/change", json={"password": PASSWORD, "new_email": NEW})
    assert refused.json()["error"]["message"] == "Email is not configured on this server."
