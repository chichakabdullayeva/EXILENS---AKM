"""Ransomware leak-site watch (RansomLook is substituted; no network)."""
from sqlalchemy import select

from test_api import api, sign_up  # noqa: F401
from test_alert_policy import domain


def post(title, group="lockbit", description="Manufacturer of things.", link="/blog/post/x/"):
    return (group, title, "2026-11-29 10:00:00", description, link)


def test_titles_match_only_this_workspace():
    from app.collectors.ransomware import matches, normalize_name
    names = {normalize_name("Northwind Security"), normalize_name("Northwind Labs")}
    assert matches("northwind.example", "northwind.example", names)
    assert matches("MAIL.Northwind.Example", "northwind.example", names)                 # subdomain, any case
    assert matches("Northwind Security LLC", "northwind.example", names)                # legal suffix ignored
    assert matches("Northwind Labs, Inc.", "northwind.example", names)                  # registered brand
    assert not matches("northwind.example.evil.test", "northwind.example", names)
    assert not matches("xnorthwind.example", "northwind.example", names)
    assert not matches("Northwind Traders", "northwind.example", names)                 # another organisation
    assert not matches("Contoso", "northwind.example", names)


def test_malformed_posts_are_ignored():
    from app.collectors.ransomware import _posts
    payload = {"posts": [{"group_name": "akira", "post_title": "acme.example", "discovered": "2026-11-29",
                          "link": "https://evil.test/x"}, {"post_title": "no group"}, "junk",
                         {"group_name": "play", "post_title": "  ", "discovered": None}]}
    assert _posts(payload) == [("akira", "acme.example", "2026-11-29", "", "")]           # absolute links dropped


def test_a_leak_site_claim_becomes_a_high_risk_alerted_finding(api, monkeypatch):
    from app.collectors import ransomware
    from app.db import get_session
    from app.models import Delivery, Finding, FindingAsset, SourceRun
    sign_up(api)                                                    # workspace "Northwind"
    asset_id = domain(api, monkeypatch, "Medium")                   # the default priority
    searched = []
    recent = lambda: [post("Contoso Ltd"), post("northwind.example", group="akira")]        # noqa: E731
    search = lambda term: searched.append(term) or [post("northwind.example", group="akira"),
                                                    post("Northwind GmbH", group="play"),
                                                    post("Northwind Security GmbH", group="qilin")]  # another company
    assert ransomware.ransomware_watch(asset_id, recent=recent, search=search) == 2
    assert searched == ["northwind.example"]
    with get_session() as db:
        findings = db.scalars(select(Finding).join(FindingAsset).where(FindingAsset.asset_id == asset_id)).all()
        assert {(f.entity_type, f.risk_level, f.source_type) for f in findings} == {("ransomware_claim", "HIGH",
                                                                                     "ransomware_watch")}
        assert {f.source_name for f in findings} == {"Ransomware leak site: akira", "Ransomware leak site: play"}
        assert all(f.source_url.startswith("https://www.ransomlook.io/blog/post/") for f in findings)
        pending = set(db.scalars(select(Delivery.channel).where(Delivery.finding_id.in_([f.id for f in findings]),
                                                                Delivery.status == "Pending")))
        assert pending == {"webhook", "telegram", "email"}         # alerted without any setup
        run = db.scalars(select(SourceRun).where(SourceRun.source == "ransomware_watch")).one()
        assert (run.status, run.location, run.findings) == ("OK", "ransomlook.io", 2)
    # The same claims seen again are not new findings.
    assert ransomware.ransomware_watch(asset_id, recent=recent, search=search) == 0


def test_ransomware_watch_is_automatic_and_listed_for_customers(api, monkeypatch):
    from app import auto_monitoring as auto
    sign_up(api)
    domain(api, monkeypatch, "Medium")
    labels = [label for _, _, label, _ in auto.automatic_jobs()]
    assert any(label.startswith("ransomware leak sites asset ") for label in labels)
    checks = {c["source"]: c for c in api.get("/api/v1/sources").json()["automatic"]["checks"]}
    assert checks["ransomware_watch"]["configured"] is True
