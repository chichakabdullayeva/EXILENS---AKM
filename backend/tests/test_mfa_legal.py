"""Two-factor sign-in (TOTP, recovery codes, challenge limits) and Terms/Privacy consent at registration."""
import time

import pytest
from cryptography.fernet import Fernet

from test_api import PASSWORD, api, sign_in, sign_up  # noqa: F401

EMAIL = "owner@northwind.example"


@pytest.fixture
def encryption(monkeypatch):
    monkeypatch.setenv("EXILENS_PLATFORM_ENCRYPTION_KEY", Fernet.generate_key().decode())


def code_for(secret, offset=0):
    from app.mfa import STEP, totp
    return totp(secret, int(time.time() // STEP) + offset)


def enable(client):
    setup = client.post("/api/v1/auth/mfa/setup")
    assert setup.status_code == 200, setup.text
    body = setup.json()
    enabled = client.post("/api/v1/auth/mfa/enable", json={"code": code_for(body["secret"])})
    assert enabled.status_code == 200, enabled.text
    return body, enabled.json()


def test_totp_matches_the_rfc_6238_reference():
    from app.mfa import matching_step, totp
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # RFC 6238 SHA-1 seed "12345678901234567890"
    assert totp(secret, 59 // 30) == "287082"[-6:]
    assert totp(secret, 1111111109 // 30) == "081804"
    assert totp(secret, 1234567890 // 30) == "005924"
    assert matching_step(secret, "081804", 1111111109, 0) == 1111111109 // 30
    assert matching_step(secret, "081804", 1111111109, 1111111109 // 30) is None     # a code is accepted once
    assert matching_step(secret, "081804", 1111111109 + 120, 0) is None             # too old
    assert matching_step(secret, "abc", 1111111109, 0) is None


def test_setup_enable_and_two_step_sign_in(api, encryption):
    sign_up(api)
    assert api.get("/api/v1/auth/mfa").json()["enabled"] is False
    setup = api.post("/api/v1/auth/mfa/setup").json()
    assert setup["uri"].startswith("otpauth://totp/EXILENS%3Aowner%40northwind.example?secret=")
    assert setup["qr_svg"].startswith("<svg") and "<script" not in setup["qr_svg"]
    assert api.post("/api/v1/auth/mfa/enable", json={"code": "000000"}).json()["error"]["message"] == "Invalid code."
    enabled = api.post("/api/v1/auth/mfa/enable", json={"code": code_for(setup["secret"])}).json()
    assert enabled["enabled"] and enabled["recovery_remaining"] == 10 and len(enabled["recovery_codes"]) == 10
    assert api.post("/api/v1/auth/mfa/setup").json()["error"]["message"] == "Two-factor sign-in is already on."

    from app.account_models import AccountMfa
    from app.db import get_session
    with get_session() as db:
        stored = db.get(AccountMfa, 1)
        assert setup["secret"] not in stored.secret and enabled["recovery_codes"][0] not in stored.recovery

    other = api.new()
    first = other.post("/api/v1/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert first.status_code == 202 and first.json()["mfa_required"] is True
    assert not other.cookies.get("exilens-dev-session")                    # no session before the code
    assert other.get("/api/v1/auth/session").status_code == 401
    challenge = first.json()["challenge"]
    wrong = other.post("/api/v1/auth/login/mfa", json={"challenge": challenge, "code": "000000"})
    assert wrong.status_code == 401 and wrong.json()["error"]["message"] == "Invalid code."
    # The code that enabled two-factor sign-in cannot be replayed; the next time step's code works.
    done = other.post("/api/v1/auth/login/mfa", json={"challenge": challenge, "code": code_for(setup["secret"], 1)})
    assert done.status_code == 200, done.text
    assert done.json()["account"]["email"] == EMAIL and other.get("/api/v1/auth/session").status_code == 200
    again = other.post("/api/v1/auth/login/mfa", json={"challenge": challenge, "code": code_for(setup["secret"], 1)})
    assert again.status_code == 401 and again.json()["error"]["message"] == "The sign-in step expired. Sign in again."


def test_recovery_codes_are_single_use_and_challenges_end_after_five_attempts(api, encryption):
    sign_up(api)
    _, enabled = enable(api)
    recovery = enabled["recovery_codes"][0]

    other = api.new()
    challenge = other.post("/api/v1/auth/login", json={"email": EMAIL, "password": PASSWORD}).json()["challenge"]
    assert other.post("/api/v1/auth/login/mfa", json={"challenge": challenge, "code": recovery.upper()}).status_code == 200
    assert api.get("/api/v1/auth/mfa").json()["recovery_remaining"] == 9

    third = api.new()
    challenge = third.post("/api/v1/auth/login", json={"email": EMAIL, "password": PASSWORD}).json()["challenge"]
    assert third.post("/api/v1/auth/login/mfa", json={"challenge": challenge, "code": recovery}).status_code == 401
    for _ in range(4):
        third.post("/api/v1/auth/login/mfa", json={"challenge": challenge, "code": "111111"})
    final = third.post("/api/v1/auth/login/mfa", json={"challenge": challenge,
                                                       "code": enabled["recovery_codes"][1]})
    assert final.status_code == 401 and final.json()["error"]["message"] == "The sign-in step expired. Sign in again."


def test_disable_needs_password_and_code_and_codes_can_be_replaced(api, encryption):
    sign_up(api)
    setup, enabled = enable(api)
    replaced = api.post("/api/v1/auth/mfa/recovery-codes", json={"code": enabled["recovery_codes"][2]}).json()
    assert len(replaced["recovery_codes"]) == 10 and set(replaced["recovery_codes"]).isdisjoint(enabled["recovery_codes"])
    wrong_password = api.post("/api/v1/auth/mfa/disable", json={"password": "x" * 13, "code": replaced["recovery_codes"][0]})
    assert wrong_password.json()["error"]["message"] == "The current password is incorrect."
    assert api.post("/api/v1/auth/mfa/disable", json={"password": PASSWORD, "code": "123456"}).status_code == 400
    off = api.post("/api/v1/auth/mfa/disable", json={"password": PASSWORD, "code": replaced["recovery_codes"][0]})
    assert off.status_code == 200 and off.json()["enabled"] is False
    assert sign_in(api.new(), EMAIL).status_code == 200                       # back to one step


def test_wrong_password_never_reaches_the_code_step(api, encryption):
    sign_up(api)
    enable(api)
    response = api.new().post("/api/v1/auth/login", json={"email": EMAIL, "password": "wrong-password-1"})
    assert response.status_code == 401 and "challenge" not in response.text


def test_registration_requires_and_records_terms_acceptance(api):
    refused = api.post("/api/v1/auth/register", json={"company": "N", "email": EMAIL, "password": PASSWORD})
    assert refused.status_code == 400
    assert refused.json()["error"]["message"] == "Accept the Terms of Service and Privacy Policy to continue."
    from app.db import get_session
    from app.models import Account
    with get_session() as db:
        assert db.query(Account).count() == 0                               # nothing was created
    sign_up(api)
    from app import legal
    assert legal.accepted(1)["version"] == legal.VERSION
