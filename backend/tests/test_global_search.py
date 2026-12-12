"""Global Search: server-side authorization, tenant isolation, masking, navigation and the header UI."""
import hashlib
from pathlib import Path

import pytest
from sqlalchemy import select

from app import workspaces as ws
from app.cases import save_case
from app.collectors.demo import load_workspace_demo
from app.db import get_session
from app.global_search import (CATEGORIES, MAX_QUERY, PER_CATEGORY, clean_query, safe_location, search_workspace)
from app.models import (Asset, Finding, WorkspaceJira, WorkspaceSource, WorkspaceTelegramBot)
from app.pipeline import ingest_text

ROOT = Path(__file__).resolve().parents[1]
def populate(workspace, name):
    for index, text in enumerate([f"security@{name}.example", f"{name}.example password=hunter2-{name}-secret"]):
        ingest_text("pastebin", f"{name} source", f"https://pastebin.com/raw/{name}{index}", text,
                    asset_id=workspace.asset)
    return [f.id for f in ws.workspace_view(workspace.owner)[3]]


@pytest.fixture
def two(verified_workspace):
    north = verified_workspace("north")
    north_findings = populate(north, "north")
    south = verified_workspace("south")
    south_findings = populate(south, "south")
    return north, north_findings, south, south_findings


def keys(results):
    return {item.key for items in results.groups.values() for item in items}


def everything(results):
    return " ".join(f"{i.title} {i.detail} {i.source} {i.state}" for items in results.groups.values() for i in items)


# -- query handling -------------------------------------------------------------------------------
def test_query_is_trimmed_capped_and_short_queries_are_ignored():
    assert clean_query("  north   example ") == "north example"
    assert clean_query("a") == "" and clean_query("") == "" and clean_query(None) == ""
    assert clean_query("#7") == "#7"  # a finding number is allowed to be short
    assert len(clean_query("x" * 500)) == MAX_QUERY


def test_unknown_account_is_denied_server_side(database):
    with pytest.raises(ValueError, match="Access denied"):
        search_workspace(9999, "north", None)


# -- tenant isolation -----------------------------------------------------------------------------
def test_each_workspace_finds_only_its_own_records(two):
    north, north_findings, south, south_findings = two
    save_case(south.owner, "South only incident", "Private note", "Open", south.owner, south_findings[:1])
    save_case(north.owner, "North only incident", "Private note", "Open", north.owner, north_findings[:1])
    for account, own, foreign, own_ids, foreign_ids in [
            (north.owner, "north", "south", north_findings, south_findings),
            (south.owner, "south", "north", south_findings, north_findings)]:
        for term in (own, f"{own}.example", "example", "incident", "source", "paste"):
            for item_key in keys(search_workspace(account, term, None)):
                assert not item_key.startswith("finding:") or int(item_key.split(":")[1]) in own_ids, (term, item_key)
        assert keys(search_workspace(account, own, None))  # it does find its own data
        for term in (foreign, f"{foreign}.example", f"security@{foreign}.example", f"{foreign} source",
                     f"{foreign} only incident"):
            assert not search_workspace(account, term, None).groups, term
        for foreign_id in foreign_ids:  # a guessed record number never reaches another tenant
            assert not search_workspace(account, f"#{foreign_id}", None).groups.get("findings")
            assert not search_workspace(account, f"#{foreign_id}", None).groups.get("indicators")


def test_owner_and_analyst_of_a_workspace_get_the_same_results(two):
    north, north_findings, south, _ = two
    ws.add_analyst(north.owner, "analyst@north.example", "analyst-test-password")
    analyst = ws.login("analyst@north.example", "analyst-test-password")
    save_case(north.owner, "North incident", "Note", "Open", north.owner, north_findings[:1])
    for term in ("north", "example", "#" + str(north_findings[0]), "incident", "over"):
        owner_view = search_workspace(north.owner, term, None)
        assert keys(owner_view) == keys(search_workspace(analyst, term, None)), term
    assert not search_workspace(analyst, "south", None).groups


# -- masked, non-secret data only -----------------------------------------------------------------
def test_raw_secrets_and_hashes_are_never_searched_or_returned(two):
    north, north_findings, *_ = two
    assert not search_workspace(north.owner, "hunter2", None).groups  # the raw password
    assert not search_workspace(north.owner, "security@north.example", None).groups  # raw email: only masked is stored
    masked = search_workspace(north.owner, "se***@north", None)
    assert masked.groups.get("indicators"), "masked indicators are searchable"
    with get_session() as db:
        digest = db.scalar(select(Finding.entity_sha256).where(Finding.id == north_findings[0]))
    assert not search_workspace(north.owner, digest[:12], None).groups  # the indicator hash is not searchable
    for query in ("north", "se***", "#" + str(north_findings[0])):
        text = everything(search_workspace(north.owner, query, None))
        assert "hunter2" not in text and digest not in text and "security@north.example" not in text


def test_integration_credentials_are_never_searched(two):
    north, *_ = two
    with get_session() as db, db.begin():
        db.add(WorkspaceJira(company_id=north.company, revision="r1", site="https://credsite.atlassian.net",
                             project="SEC", credential="jira-credential-ZZ91", test_label="lbl", test_key="SEC-1"))
        db.add(WorkspaceTelegramBot(company_id=north.company, revision="r1", chat="-100777", username="north_bot",
                                    title="north chat", credential="telegram-token-QQ42"))
    for term in ("jira-credential-ZZ91", "telegram-token-QQ42", "credsite", "north_bot", "-100777"):
        assert not search_workspace(north.owner, term, None).groups, term


def test_source_locations_are_redacted_before_matching_and_display(two):
    north, *_ = two
    with get_session() as db, db.begin():
        db.add(WorkspaceSource(asset_id=north.asset, source="forum", enabled=True,
                               location="https://user:pw@feeds.example/feed?token=SECRET123#frag"))
    assert not search_workspace(north.owner, "SECRET123", None).groups
    assert not search_workspace(north.owner, "user:pw", None).groups
    found = search_workspace(north.owner, "feeds.example", None).groups["sources"][0]
    assert found.title == "feeds.example/feed" and found.detail == "north.example" and found.source == "forum"
    assert safe_location("https://u:p@h.example:8443/a/b?x=1#y") == "h.example:8443/a/b"
    assert safe_location("@publicchannel") == "@publicchannel"


def test_digest_assets_are_shortened_and_only_prefix_matched(two):
    north, *_ = two
    digest = hashlib.sha256(b"north-secret-fixture").hexdigest()
    ws.add_asset(north.owner, "Secret SHA-256", digest, "High")
    shown = search_workspace(north.owner, digest[:8], None).groups["assets"][0]
    assert shown.title == f"{digest[:8]}…{digest[-4:]}" and digest not in everything(search_workspace(north.owner, digest[:8], None))
    assert not search_workspace(north.owner, digest[10:30], None).groups.get("assets")  # not a prefix
    assert not search_workspace(north.owner, digest[:4], None).groups.get("assets")  # too short to prefix-match a digest


def test_like_wildcards_in_a_query_are_literal(two):
    north, *_ = two
    for query in ("%%", "__", "%x%", "\\"):
        assert not search_workspace(north.owner, query, None).groups, query


# -- results ---------------------------------------------------------------------------------------
def test_results_are_grouped_and_carry_severity_and_source(two):
    north, north_findings, *_ = two
    save_case(north.owner, "North exposure review", "Note", "Open", north.owner, north_findings)
    ws.add_asset(north.owner, "Brand", "North Brand", "Low")
    results = search_workspace(north.owner, "north", None)
    assert [c for c in CATEGORIES if c in results.groups] == list(results.groups)  # fixed category order
    assert {"findings", "indicators", "assets", "investigations"} <= set(results.groups)
    assert not results.groups.get("pages")  # no page is called "north"
    for item in (*results.groups["findings"], *results.groups["indicators"]):
        assert item.severity in {"HIGH", "MEDIUM", "LOW"} and item.source == "pastebin"
        assert item.page == "findings" and item.record_id in north_findings
    case = results.groups["investigations"][0]
    assert case.page == "investigations" and case.state == "Open" and case.severity in {"HIGH", "MEDIUM", "LOW"}
    domain = next(a for a in results.groups["assets"] if a.title == "north.example")
    assert domain.state == "Verified" and domain.page == "assets"


def test_exact_finding_number_and_per_category_limit(two):
    north, north_findings, *_ = two
    exact = search_workspace(north.owner, f"#{north_findings[0]}", None)
    assert f"finding:{north_findings[0]}:findings" in keys(exact)
    for index in range(PER_CATEGORY + 2):
        ws.add_asset(north.owner, "Domain", f"extra{index}.north.example", "Low")
    many = search_workspace(north.owner, "extra", None)
    assert len(many.groups["assets"]) == PER_CATEGORY and "assets" in many.more
    assert "assets" not in search_workspace(north.owner, "extra0", None).more


def test_demo_findings_follow_the_demo_toggle(two):
    north, *_ = two
    load_workspace_demo(north.owner)
    shown = search_workspace(north.owner, "training.example", None, include_demo=True)
    assert shown.groups.get("findings") or shown.groups.get("indicators")
    hidden = search_workspace(north.owner, "training.example", None, include_demo=False)
    assert not hidden.groups.get("findings") and not hidden.groups.get("indicators")
    with get_session() as db:
        assert not db.scalar(select(Asset.id).where(Asset.company_id == north.company, Asset.kind == "Demo")) is None
    assert not [a for a in search_workspace(north.owner, "training", None).groups.get("assets", [])]  # demo asset hidden

