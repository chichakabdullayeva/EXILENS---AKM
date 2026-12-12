"""Automatic monitoring: platform catalog fan-out, Certificate Transparency watch, admin API and coverage.

Telegram, forum feeds and crt.sh are always substituted; no test contacts a provider.
"""
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
import telethon
from sqlalchemy import select

from test_api import PASSWORD, api, ingest, sign_up, two_tenants, verified_domain  # noqa: F401  (fixtures/helpers)

ADMIN = "owner@northwind.example"


def findings_for(asset_id, source):
    from app.db import get_session
    from app.models import Finding, FindingAsset
    with get_session() as db:
        return db.execute(select(Finding.entity_type, Finding.entity_masked, Finding.source_url)
                          .join(FindingAsset, FindingAsset.finding_id == Finding.id)
                          .where(FindingAsset.asset_id == asset_id, Finding.source_type == source)).all()


def runs_for(asset_id, source):
    from app.db import get_session
    from app.models import SourceRun
    with get_session() as db:
        return db.scalars(select(SourceRun).where(SourceRun.asset_id == asset_id, SourceRun.source == source)).all()


@pytest.fixture
def telegram(monkeypatch):
    """A fake Telegram account that can read one public group; records resolutions and history reads."""
    monkeypatch.setenv("TELEGRAM_API_ID", "123")
    monkeypatch.setenv("TELEGRAM_API_HASH", "test")
    monkeypatch.delenv("TELEGRAM_SESSION_STRING", raising=False)
    from app.config import get_settings
    get_settings.cache_clear()
    date = datetime.now(timezone.utc)
    state = SimpleNamespace(resolved=[], reads=[], fail=False, history=[
        SimpleNamespace(id=12, message="dump: admin@northwind.example password=NOT_A_REAL_SECRET", date=date,
                        edit_date=None),
        SimpleNamespace(id=11, message="combo finance@contoso.example:NOT_A_REAL_SECRET", date=date, edit_date=None),
        SimpleNamespace(id=10, message="nothing relevant here", date=date, edit_date=None),
        SimpleNamespace(id=9, message=None, date=date, edit_date=None),
    ])

    class Client:
        def __init__(self, *args):
            pass

        async def connect(self):
            pass

        async def disconnect(self):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def get_entity(self, name):
            state.resolved.append(name)
            return SimpleNamespace(username=name, megagroup=True, id=777, access_hash=4242)

        async def iter_messages(self, peer, *, limit, min_id=0, max_id=0, search=None):
            state.reads.append((type(peer).__name__, limit, min_id))
            if state.fail:
                raise ConnectionError("interrupted")
            for item in [m for m in state.history if m.id > min_id and (not max_id or m.id < max_id)][:limit]:
                yield item

    monkeypatch.setattr(telethon, "TelegramClient", Client)
    yield state
    get_settings.cache_clear()


def add_catalog(source="telegram", location="leak_market_demo", label="Leak market (demo)"):
    from app import auto_monitoring as auto
    return auto.add_catalog_source(source, location, label)


def test_catalog_telegram_fans_out_to_each_workspace_once(two_tenants, telegram):
    from app import auto_monitoring as auto
    _, _, asset_a, asset_b = two_tenants
    entry = add_catalog()

    assert auto.scan_catalog_source(entry) > 0
    north = findings_for(asset_a, "telegram")
    contoso = findings_for(asset_b, "telegram")
    # Each workspace receives only its own domain's entities, linked to the message that mentioned it.
    assert {kind for kind, _, _ in north} >= {"email", "credential_marker"}
    assert all(url == "https://t.me/leak_market_demo/12" for _, _, url in north)
    assert {kind for kind, _, _ in contoso} >= {"email"}
    assert all(url == "https://t.me/leak_market_demo/11" for _, _, url in contoso)
    assert not any("contoso" in masked for _, masked, _ in north)
    assert "NOT_A_REAL_SECRET" not in " ".join(masked for _, masked, _ in north + contoso)
    # One read served both workspaces, and each got one recorded run.
    assert telegram.resolved == ["leak_market_demo"] and len(telegram.reads) == 1
    assert [r.status for r in runs_for(asset_a, "telegram")] == ["OK"]
    assert [r.status for r in runs_for(asset_b, "telegram")] == ["OK"]

    stored = auto.catalog()[0]
    assert (stored.cursor, stored.peer_id, stored.peer_hash) == (12, 777, 4242)
    assert stored.last_status == "OK" and stored.last_findings > 0

    # The next read uses the cached peer (no username resolution) and creates no duplicates.
    assert auto.scan_catalog_source(entry) == 0
    assert telegram.resolved == ["leak_market_demo"] and telegram.reads[-1][0] == "InputPeerChannel"
    assert len(findings_for(asset_a, "telegram")) == len(north)


def test_catalog_failure_is_recorded_and_peer_is_resolved_again(two_tenants, telegram):
    from app import auto_monitoring as auto
    entry = add_catalog()
    auto.scan_catalog_source(entry)
    telegram.fail = True
    with pytest.raises(ConnectionError):
        auto.scan_catalog_source(entry)
    stored = auto.catalog()[0]
    assert stored.last_status == "Failed" and stored.last_error == "ConnectionError"
    assert stored.peer_id is None and stored.cursor == 12  # the checkpoint survives the failure
    telegram.fail = False
    assert auto.scan_catalog_source(entry) == 0
    assert telegram.resolved == ["leak_market_demo", "leak_market_demo"]


def test_workspace_without_a_match_gets_no_run(api, monkeypatch, telegram):
    from app import auto_monitoring as auto
    sign_up(api, "Fabrikam", "owner@fabrikam.example")
    asset = verified_domain(api, monkeypatch, "fabrikam.example")
    auto.scan_catalog_source(add_catalog())
    assert runs_for(asset, "telegram") == [] and findings_for(asset, "telegram") == []


def test_catalog_forum_feed_fans_out(two_tenants, monkeypatch):
    from app import auto_monitoring as auto
    from app.collectors import feeds
    _, _, asset_a, asset_b = two_tenants
    feed = b"""<?xml version="1.0"?><rss version="2.0"><channel>
      <item><title>New dump</title><link>https://forum.example/t/1</link>
        <description>ops@northwind.example api_key=NOT_A_REAL_SECRET</description></item>
      <item><title>Other</title><link>https://forum.example/t/2</link><description>nothing</description></item>
    </channel></rss>"""
    monkeypatch.setattr(feeds, "fetch_forum", lambda location: feed)
    monkeypatch.setattr("app.collectors.forum_http.forum_destination", lambda location: None)
    entry = add_catalog("forum", "https://forum.example/feed.xml", "Example forum")
    assert auto.scan_catalog_source(entry) > 0
    assert {url for _, _, url in findings_for(asset_a, "forum")} == {"https://forum.example/t/1"}
    assert findings_for(asset_b, "forum") == [] and runs_for(asset_b, "forum") == []


def test_certificate_watch_flags_lookalikes_but_not_owned_domains(api, monkeypatch):
    from app.collectors.certificates import certificate_watch, imitating_hosts
    sign_up(api, "Northwind", ADMIN)
    asset = verified_domain(api, monkeypatch, "northwind.example")
    api.post("/api/v1/assets", json={"kind": "Domain", "value": "northwind-cdn.example", "priority": "Low"})
    rows = [
        {"name_value": "northwind.example\nwww.northwind.example"},          # the domain itself
        {"name_value": "img.northwind-cdn.example"},                         # another registered company domain
        {"name_value": "*.northwind-login.example"},                         # brand combosquatting
        {"name_value": "n0rthwind.example"},                                 # one character away
        {"name_value": "unrelated.example\nbad host!"},                      # noise
        "not-a-row",
    ]
    requested = []

    def fetch(label):
        requested.append(label)
        return rows

    assert certificate_watch(asset, fetch=fetch) == 2
    assert requested == ["northwind"]
    found = findings_for(asset, "certificate")
    assert {kind for kind, _, _ in found} == {"lookalike"}
    assert {url for _, _, url in found} == {"https://crt.sh/?q=northwind-login.example",
                                             "https://crt.sh/?q=n0rthwind.example"}
    assert [r.status for r in runs_for(asset, "certificate")] == ["OK"]
    assert certificate_watch(asset, fetch=fetch) == 0          # no duplicates on the next day
    assert imitating_hosts(rows, "abc.example", set()) == []  # labels under 4 characters are not searched


def test_automatic_jobs_run_once_per_interval_and_can_be_disabled(two_tenants, telegram, monkeypatch):
    from app import auto_monitoring as auto
    from app.collectors import breaches, certificates
    monkeypatch.setattr(certificates, "fetch_certificates", lambda label: [])
    monkeypatch.setattr(breaches, "lookup", lambda email: [])
    from app.collectors import ransomware
    monkeypatch.setattr(ransomware, "recent_posts", lambda: [])
    monkeypatch.setattr(ransomware, "search_posts", lambda term: [])
    from app.collectors import email_security, subdomains, typosquat
    monkeypatch.setattr(email_security, "email_security_check", lambda asset_id: 0)
    monkeypatch.setattr(subdomains, "subdomain_inventory", lambda asset_id: 0)
    monkeypatch.setattr(typosquat, "lookalike_scan", lambda asset_id: 0)
    from app.collectors import common_crawl, phishing
    monkeypatch.setattr(phishing, "phishing_watch", lambda feed: 0)
    monkeypatch.setattr(common_crawl, "crawl_check", lambda asset_id: 0)
    add_catalog()
    first = auto.run_automatic(now=1_000_000)
    # Catalog + one CT, breach, ransomware leak-site, email security, subdomain, look-alike and Common Crawl index
    # job per domain, the exposure correlation pass and the Phishing.Database feed; GitHub/Brave, the gist stream,
    # the operator-credentialed social sources and OpenPhish (no recorded consent) are skipped.
    assert sorted(status for _, status, _ in first) == ["OK"] * 17
    assert "phishing database feed" in {label for label, _, _ in first}
    assert not any(label.startswith(("openphish", "bluesky", "mastodon", "matrix", "gitlab", "cisa kev"))
                   for label, _, _ in first)
    assert "exposure correlation" in {label for label, _, _ in first}
    assert not any(label.startswith(("github", "telegram_search", "paste_search")) for label, _, _ in first)
    assert auto.run_automatic(now=1_000_100) == []                         # not due yet
    assert auto.run_automatic(now=1_000_000 + 540) == []                    # 9 minutes: Telegram not due yet
    due = auto.run_automatic(now=1_000_000 + 600)                          # 10 minutes: Telegram and correlation due
    assert len(due) == 2 and "exposure correlation" in {label for label, _, _ in due}
    monkeypatch.setenv("EXILENS_AUTO_MONITORING", "0")
    assert auto.run_automatic(now=2_000_000) == []


def test_platform_catalog_api_is_admin_only(api, monkeypatch, telegram):
    monkeypatch.setenv("EXILENS_PLATFORM_ADMINS", "someone@else.example, " + ADMIN.upper())
    body = sign_up(api, "Northwind", ADMIN)
    assert api.get("/api/v1/auth/session").json()["platform_admin"] is True
    verified_domain(api, monkeypatch, "northwind.example")

    created = api.post("/api/v1/platform/catalog", json={"source": "telegram", "location": "https://t.me/Leak_Market_Demo",
                                                          "label": "  Leak   market  "})
    assert created.status_code == 201, created.text
    entry = created.json()["id"]
    assert api.post("/api/v1/platform/catalog", json={"source": "telegram", "location": "@leak_market_demo",
                                                      "label": "Duplicate"}).status_code == 400
    assert api.post("/api/v1/platform/catalog", json={"source": "paste", "location": "x", "label": "x"}).status_code == 422
    assert api.post("/api/v1/platform/catalog", json={"source": "telegram", "location": "t.me/+invite",
                                                      "label": "Private"}).status_code == 400
    listed = api.get("/api/v1/platform/catalog").json()
    assert [(i["location"], i["label"], i["enabled"]) for i in listed["items"]] == [("leak_market_demo", "Leak market", True)]

    checked = api.post(f"/api/v1/platform/catalog/{entry}/check")
    assert checked.status_code == 200 and checked.json()["new_findings"] > 0

    # Customers see coverage by label only, never the catalog location.
    coverage = api.get("/api/v1/sources").json()["automatic"]
    assert coverage["enabled"] is True and coverage["verified_domains"] == 1
    assert [(s["source"], s["label"], s["status"]) for s in coverage["sources"]] == [("telegram", "Leak market", "OK")]
    assert "leak_market_demo" not in str(coverage)

    analyst = api.new()
    analyst.__enter__()
    try:
        assert sign_up(analyst, "Contoso", "owner@contoso.example")["platform_admin"] is False
        assert analyst.get("/api/v1/platform/catalog").status_code == 404
        assert analyst.post(f"/api/v1/platform/catalog/{entry}/check").status_code == 404
        assert analyst.delete(f"/api/v1/platform/catalog/{entry}").status_code == 404
    finally:
        analyst.__exit__(None, None, None)

    assert api.patch(f"/api/v1/platform/catalog/{entry}", json={"enabled": False}).json() == {"ok": True, "enabled": False}
    assert api.get("/api/v1/sources").json()["automatic"]["sources"] == []
    assert api.delete(f"/api/v1/platform/catalog/{entry}").status_code == 200
    assert api.delete(f"/api/v1/platform/catalog/{entry}").status_code == 404
    assert body["platform_admin"] is True
