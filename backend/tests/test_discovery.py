import json
from urllib.parse import urlsplit

import pytest

from app import workspaces
from app.collection import collection_history
from app.collectors import discovery
from app.discovery import discovery_jobs
from monitor import tick


def test_scheduled_discovery_scopes_results_and_repeats_without_duplicates(database, monkeypatch):
    def workspace(name):
        owner = workspaces.register(name, f"owner@{name}.example", "discovery-test-password")
        asset = workspaces.add_asset(owner, "Domain", f"{name}.example", "Critical")
        return owner, asset, workspaces.workspace_view(owner)[2][0]

    def verify(owner, asset, record):
        monkeypatch.setattr(workspaces, "txt_records", lambda _: [f"exilens={record.challenge}".encode()])
        workspaces.verify_domain(owner, asset)

    owner, asset, record = workspace("discovery-east")
    other, other_asset, other_record = workspace("discovery-west")
    unverified = workspaces.add_asset(owner, "Domain", "discovery-pending.example", "High")
    verify(owner, asset, record)
    verify(other, other_asset, other_record)
    monkeypatch.setenv("BRAVE_SEARCH_API_KEY", "synthetic-key")
    monkeypatch.setenv(discovery.BRAVE_STORAGE_ENV, "1")
    monkeypatch.setenv("EXILENS_INTELLIGENCE_FEED_TOKEN", "synthetic-feed-key")
    forum = "forum.example"
    feed = "https://provider.example/feed"
    domain = record.value
    calls = []

    def fetch(url, *, headers, params):
        calls.append((url, params))
        if url == feed:
            assert params == {"domain": domain}
            assert headers["Authorization"] == "Bearer synthetic-feed-key"
            payload = {"items": [
                {"domain": domain, "id": "report-1", "url": "http://private.example"},
                {"domain": other_record.value, "id": "foreign"},
            ]}
        else:
            assert url == discovery.BRAVE_ENDPOINT
            assert headers["X-Subscription-Token"] == "synthetic-key"
            host = params["q"].split("site:", 1)[1]
            assert params["q"] == f'"{domain}" site:{host}'
            assert params["count"] == 10
            link = f"https://{forum}/viewtopic.php?t=17&utm_source=test" if host == forum else "https://t.me/s/PublicFeed/12"
            payload = {"web": {"results": [
                {"url": link, "description": f"Mentions <strong>{domain}</strong>."},
                {"url": "https://wrong.example/17", "title": domain},
                {"url": f"https://{host}/another/15", "title": f"Mentions {other_record.value}"},
            ]}}
        return json.dumps(payload).encode(), {}

    monkeypatch.setattr(discovery, "fetch", fetch)
    config = {"discovery": {
        "companies": [record.company_id], "forum_hosts": [forum, forum.upper()], "telegram": True,
        "darkweb_feed": {"url": feed, "token_env": "EXILENS_INTELLIGENCE_FEED_TOKEN"},
    }}
    assert not tick({}, now=1_900_000_000)
    jobs = discovery_jobs(config["discovery"])
    assert {job["asset"] for job in jobs} == {asset}
    assert {other_asset, unverified}.isdisjoint(job["asset"] for job in jobs)
    assert tick(config, now=1_900_000_000) == [
        (asset, "forum_search", "OK", 1), (asset, "telegram_search", "OK", 1),
        (asset, "darkweb_feed", "OK", 1),
    ]
    assert tick(config, now=1_900_000_300) == []
    assert len(calls) == 3
    assert [run[3] for run in tick(config, now=1_900_003_600)] == [0, 0, 0]
    findings = {finding.source_type: finding for finding in workspaces.workspace_view(owner)[3]}
    assert findings["forum_search"].source_url == f"https://{forum}/viewtopic.php?t=17"
    assert findings["telegram_search"].source_url == "https://t.me/publicfeed/12"
    assert urlsplit(findings["darkweb_feed"].source_url).netloc == "provider.example"
    assert all(finding.entity_masked == domain for finding in findings.values())
    assert not workspaces.workspace_view(other)[3]
    assert {run.status for run in collection_history(owner)[0]} == {"OK"}

    def empty_search(url, **kwargs):
        if url == discovery.BRAVE_ENDPOINT:
            return b'{"web":null}', {}
        return fetch(url, **kwargs)

    monkeypatch.setattr(discovery, "fetch", empty_search)
    assert tick(config, now=1_900_007_200) == [
        (asset, "forum_search", "OK", 0), (asset, "telegram_search", "OK", 0),
        (asset, "darkweb_feed", "OK", 0),
    ]

    monkeypatch.delenv(discovery.BRAVE_STORAGE_ENV)
    monkeypatch.setattr(discovery, "fetch", lambda *args, **kwargs: pytest.fail("Unexpected Brave API call"))
    with pytest.raises(ValueError, match="storage rights"):
        discovery.search_public_index(asset, "telegram_search", "t.me")


@pytest.mark.parametrize("config", [
    {"companies": [True]},
    {"companies": [1], "forum_hosts": ["https://forum.example"]},
    {"companies": [1], "forum_hosts": ["internal.onion"]},
    {"companies": [1], "telegram": "true"},
    {"companies": [1], "darkweb_feed": {"url": "https://provider.example/feed?key=secret"}},
])
def test_invalid_discovery_scope_is_rejected(config):
    with pytest.raises(ValueError):
        discovery_jobs(config)
