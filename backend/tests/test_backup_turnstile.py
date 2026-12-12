"""Encrypted backups (download, restore, off-site upload with AWS SigV4) and Cloudflare Turnstile."""
import hashlib
from datetime import datetime, timezone

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import create_engine, func, select

from test_api import PASSWORD, api, ingest, sign_up, verified_domain  # noqa: F401

ADMIN = "owner@northwind.example"


@pytest.fixture
def backup_key(monkeypatch):
    monkeypatch.setenv("EXILENS_BACKUP_KEY", Fernet.generate_key().decode())


def test_a_backup_is_encrypted_and_restores_every_row(api, monkeypatch, tmp_path, backup_key):
    from app.backup import export_bytes, restore
    from app.db import get_session
    from app.models import Account, Asset, Company, Finding
    sign_up(api)
    asset_id = verified_domain(api, monkeypatch)
    ingest(asset_id, "leak: admin@northwind.example password=hunter2-not-real")
    blob = export_bytes()
    assert b"Northwind" not in blob and b"northwind.example" not in blob            # encrypted, not just compressed
    target = create_engine(f"sqlite:///{tmp_path / 'restored.db'}")
    counts = restore(blob, target)
    with get_session() as db:
        expected = {model.__tablename__: db.scalar(select(func.count()).select_from(model))
                    for model in (Company, Account, Asset, Finding)}
    assert {name: counts[name] for name in expected} == expected and expected["findings"] >= 1
    with target.connect() as connection:
        assert connection.execute(select(Company.name)).scalar() == "Northwind"
    with pytest.raises(ValueError, match="not empty"):
        restore(blob, target)                                                     # never overwrites data


def test_only_platform_administrators_download_backups(api, monkeypatch, backup_key):
    from app.backup import read_backup
    sign_up(api)
    assert api.get("/api/v1/platform/backup").status_code == 404
    monkeypatch.setenv("EXILENS_PLATFORM_ADMINS", ADMIN)
    response = api.get("/api/v1/platform/backup")
    assert response.status_code == 200 and response.headers["content-type"] == "application/octet-stream"
    assert response.headers["content-disposition"].startswith('attachment; filename="exilens-backup-')
    assert read_backup(response.content)["tables"]["companies"][0]["name"] == "Northwind"
    actions = [item["action"] for item in api.get("/api/v1/audit/platform").json()["items"]]
    assert "Downloaded an encrypted backup" in actions


def test_sigv4_signature_matches_the_aws_documentation_example():
    from app.backup import sigv4_authorization
    payload = hashlib.sha256(b"Welcome to Amazon S3.").hexdigest()
    headers = {"Date": "Fri, 24 May 2013 00:00:00 GMT", "x-amz-date": "20130524T000000Z",
               "x-amz-storage-class": "REDUCED_REDUNDANCY", "x-amz-content-sha256": payload}
    authorization = sigv4_authorization("PUT", "https://examplebucket.s3.amazonaws.com/test$file.text", headers, payload,
                                        "AKIAIOSFODNN7EXAMPLE", "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY", "us-east-1",
                                        datetime(2013, 5, 24, tzinfo=timezone.utc))
    assert authorization.endswith("Signature=98ad721746da40c64f1a55b78f14c238d841ea1380cd77a1b5971af0ece108bd")


def test_offsite_backups_upload_a_signed_encrypted_copy_daily(api, monkeypatch, backup_key):
    from app import auto_monitoring as auto
    from app.backup import offsite_backup
    sign_up(api)
    assert "off-site backup" not in [label for _, _, label, _ in auto.automatic_jobs()]    # not configured: no job
    for name, value in {"ENDPOINT": "https://s3.us-west-004.backblazeb2.com", "REGION": "us-west-004",
                        "BUCKET": "exilens-backups", "ACCESS_KEY": "0041a2b3c4d5e6f0000000001",
                        "SECRET_KEY": "K004abcdefghijklmnopqrstuvwxyz0"}.items():
        monkeypatch.setenv(f"EXILENS_BACKUP_S3_{name}", value)
    assert "off-site backup" in [label for _, _, label, _ in auto.automatic_jobs()]
    sent = {}

    class Reply:
        status_code = 200

    def put(url, data, headers, timeout, allow_redirects):
        sent.update(url=url, data=data, headers=headers)
        return Reply()

    size = offsite_backup(put=put, now=datetime(2026, 12, 1, 6, 0, tzinfo=timezone.utc))
    assert size == len(sent["data"]) > 0
    assert sent["url"] == "https://s3.us-west-004.backblazeb2.com/exilens-backups/exilens-backup-20261201-0600.json.gz.enc"
    assert sent["headers"]["x-amz-content-sha256"] == hashlib.sha256(sent["data"]).hexdigest()
    assert sent["headers"]["Authorization"].startswith(
        "AWS4-HMAC-SHA256 Credential=0041a2b3c4d5e6f0000000001/20261201/us-west-004/s3/aws4_request")
    assert b"Northwind" not in sent["data"]


def test_turnstile_protects_registration_and_password_reset_when_configured(api, monkeypatch, tmp_path):
    from app import turnstile
    monkeypatch.setenv("EXILENS_TURNSTILE_SITE_KEY", "0x4AAAAAAAexilensSiteKey")
    monkeypatch.setenv("EXILENS_TURNSTILE_SECRET_KEY", "0x4AAAAAAAexilensSecretKey")
    turnstile.reset_cache()
    answers = []

    class Reply:
        status_code = 200

        def __init__(self, ok):
            self.ok = ok

        def json(self):
            return {"success": self.ok}

    def post(url, data, timeout, allow_redirects):
        answers.append(data["response"])
        return Reply(data["response"] == "valid-token")

    monkeypatch.setattr(turnstile.requests, "post", post)
    try:
        assert api.get("/api/v1/auth/options").json()["turnstile_site_key"] == "0x4AAAAAAAexilensSiteKey"
        body = {"accept_terms": True, "company": "Northwind", "email": ADMIN, "password": PASSWORD}
        refused = api.post("/api/v1/auth/register", json=body)
        assert refused.status_code == 400 and refused.json()["error"]["message"] == turnstile.FAILED
        assert api.post("/api/v1/auth/register", json={**body, "turnstile_token": "forged"}).status_code == 400
        created = api.post("/api/v1/auth/register", json={**body, "turnstile_token": "valid-token"})
        assert created.status_code == 201 and answers == ["forged", "valid-token"]
        assert api.post("/api/v1/auth/password/forgot", json={"email": ADMIN}).status_code == 400
        from api.main import page_csp
        assert "script-src 'self' https://challenges.cloudflare.com" in page_csp()
        assert "frame-src https://challenges.cloudflare.com" in page_csp()
    finally:
        monkeypatch.delenv("EXILENS_TURNSTILE_SITE_KEY")
        monkeypatch.delenv("EXILENS_TURNSTILE_SECRET_KEY")
        turnstile.reset_cache()
    from api.main import CSP, page_csp
    assert page_csp() == CSP                                                      # off: the strict policy again
