"""Phishing feeds (Phishing.Database, OpenPhish behind recorded consent) and the workspace's own MISP instance.
Fake HTTP and an injected resolver: nothing leaves the machine."""
import ipaddress
from urllib.parse import urlsplit

import pytest
from cryptography.fernet import Fernet

from test_api import api, ingest, sign_up, two_tenants, verified_domain  # noqa: F401  (fixtures/helpers)


class Reply:
    def __init__(self, status, body):
        self.status_code = status
        data = body.encode()

        class Raw:
            def read(self, n, decode_content=True):
                return data[:n]
        self.raw = Raw()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


FEED = "\n".join([
    "https://northwind-login.example-phish.com/secure/signin",     # brand label in the host
    "http://evil.example.net/northwind.example/owa/",              # verified domain in the path
    "https://www.northwind.example/real-page",                     # the verified domain itself: never a match
    "https://unrelated.example.org/login",
    "not a url",
])


def test_phishing_database_matches_brand_and_defangs(two_tenants):
    from app.collectors.phishing import phishing_watch
    owner_a, owner_b, *_ = two_tenants
    calls = []

    def get(url, **kwargs):
        calls.append((url, kwargs["allow_redirects"]))
        return Reply(200, FEED)
    assert phishing_watch("phishing_database", get=get) == 2
    assert calls == [("https://raw.githubusercontent.com/Phishing-Database/Phishing.Database/master/"
                      "phishing-links-NEW-today.txt", False)]
    found = [f for f in owner_a.get("/api/v1/findings").json()["items"] if f["type"] == "phishing_url"]
    assert len(found) == 2 and all("[.]" in f["indicator"] and f["indicator"].startswith("hxxp") for f in found)
    assert all(f["url"] is None for f in found)                        # never a clickable link to the phishing page
    assert not [f for f in owner_b.get("/api/v1/findings").json()["items"] if f["type"] == "phishing_url"]
    assert phishing_watch("phishing_database", get=get) == 0           # deduplicated


def test_openphish_stays_off_until_consent_is_recorded(api):
    from app import platform_settings as ps
    from app.collectors.phishing import phishing_watch, ready
    assert ready("phishing_database") and not ready("openphish")
    with pytest.raises(ValueError, match="not enabled"):
        phishing_watch("openphish", get=lambda *a, **k: pytest.fail("must not be fetched"))
    ps.save("openphish_approved", "1")
    assert ready("openphish")


def resolver(url):
    parts = urlsplit(url)
    if parts.hostname != "misp.northwind.example":
        raise ValueError("Use a public HTTPS address on port 443. All destination addresses must be public.")
    return parts, parts.hostname, (ipaddress.ip_address("203.0.113.10"),)


def test_misp_connection_reads_only_domain_indicators(two_tenants, monkeypatch):
    monkeypatch.setenv("EXILENS_PLATFORM_ENCRYPTION_KEY", Fernet.generate_key().decode())
    from app import misp_feed
    owner_a, owner_b, *_ = two_tenants
    # Saving validates the address (resolver injected); a private or http address is refused.
    monkeypatch.setattr(misp_feed, "destination", resolver)
    bad = owner_a.put("/api/v1/intel/misp", json={"url": "http://10.0.0.5", "api_key": "k" * 40})
    assert bad.status_code == 400
    reply = owner_a.put("/api/v1/intel/misp", json={"url": "https://misp.northwind.example/", "api_key": "K" * 40})
    assert reply.status_code == 200, reply.text
    state = owner_a.get("/api/v1/intel/misp").json()
    assert state["configured"] and state["has_key"] and "K" * 40 not in str(state)
    assert owner_b.get("/api/v1/intel/misp").json() == {"configured": False}
    sent = []

    def request(url, *, method, body, provider, headers):
        sent.append((url, body["value"], headers["Authorization"]))
        return {"response": {"Attribute": [
            {"type": "email-src", "value": "ceo@northwind.example", "event_id": "77", "timestamp": "2000000000",
             "Event": {"info": "Synthetic phishing campaign"}},
            {"type": "url", "value": "https://northwind.example.evil.test/login", "event_id": "77",
             "timestamp": "2000000001", "Event": {"info": "Synthetic phishing campaign"}},
            {"type": "text", "value": "password for northwind.example is NOT_A_REAL_SECRET", "event_id": "77"},
        ]}}
    from app.db import get_session
    from app.models import Account
    with get_session() as db:
        company = db.query(Account).filter_by(email="owner@northwind.example").one().company_id
    assert misp_feed.misp_watch(company, request=request) == 2
    assert sent == [("https://misp.northwind.example/attributes/restSearch", "%northwind.example%", "K" * 40)]
    items = owner_a.get("/api/v1/findings").json()["items"]
    kinds = {f["type"] for f in items if f["source"] == "misp"}
    assert kinds == {"email", "misp_indicator"}
    assert "NOT_A_REAL_SECRET" not in str(items)                    # free-text attributes are ignored
    assert owner_a.get("/api/v1/intel/misp").json()["last_status"] == "OK"
    assert owner_a.delete("/api/v1/intel/misp").json() == {"configured": False}


def test_misp_needs_the_owner(api):
    sign_up(api)
    assert api.get("/api/v1/intel/misp").json() == {"configured": False}


def test_the_real_destination_check_refuses_private_addresses():
    from app.collectors.pinned import destination
    for url in ("http://misp.example.com", "https://10.0.0.5/", "https://127.0.0.1/", "https://user:pw@misp.example.com/",
                "https://misp.example.com:8443/", "https://localhost/"):
        with pytest.raises(ValueError):
            destination(url)
