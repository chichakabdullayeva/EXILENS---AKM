"""Bulk catalog import and Telegram discovery by exact username (Telegram and DNS are substituted)."""
import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace

import dns.resolver
import pytest

from test_api import api, sign_up  # noqa: F401
from test_forum_http import V4, answers

ADMIN = "owner@northwind.example"


@pytest.fixture
def admin(api, monkeypatch):
    monkeypatch.setenv("EXILENS_PLATFORM_ADMINS", ADMIN)
    monkeypatch.setattr(dns.resolver, "resolve_name", lambda *a, **kw: answers(V4))
    sign_up(api)
    return api


def test_bulk_catalog_import(admin):
    text = "\n".join([
        "# leak channels",
        "@leak_market_one",
        "https://t.me/second_leaks, Second leaks",
        "t.me/third_leaks, Third leaks",          # link without https://
        "forum_dumps | Forum dumps (Telegram)",
        "https://forum.example/feed.xml\tExample forum",
        "http://plain.example/feed.xml",          # not HTTPS
        "t.me/+PrivateInvite",                    # private invite link
        "@leak_market_one",                        # duplicate
        "",
    ])
    response = admin.post("/api/v1/platform/catalog/bulk", json={"text": text})
    assert response.status_code == 200, response.text
    body = response.json()
    statuses = [(item["line"], item["source"], item["status"]) for item in body["items"]]
    assert statuses == [
        ("@leak_market_one", "telegram", "added"),
        ("https://t.me/second_leaks, Second leaks", "telegram", "added"),
        ("t.me/third_leaks, Third leaks", "telegram", "added"),
        ("forum_dumps | Forum dumps (Telegram)", "telegram", "added"),
        ("https://forum.example/feed.xml\tExample forum", "forum", "added"),
        ("http://plain.example/feed.xml", "forum", "invalid"),
        ("t.me/+PrivateInvite", "telegram", "invalid"),
        ("@leak_market_one", "telegram", "exists"),
    ]
    assert body["added"] == 5
    labels = {item["location"]: item["label"] for item in admin.get("/api/v1/platform/catalog").json()["items"]}
    assert labels["third_leaks"] == "Third leaks" and labels["second_leaks"] == "Second leaks" and labels["leak_market_one"] == "leak_market_one"
    assert admin.post("/api/v1/platform/catalog/bulk", json={"text": "\n".join(f"chan_{i:05d}" for i in range(201))}
                      ).json()["error"]["message"] == "Add at most 200 sources at a time."


def test_a_pasted_numbered_list_is_understood(admin):
    # The shape an operator actually pastes: a numbered list mixing channels, Discord invites and tool websites.
    text = "\n".join([
        "1) https://t.me/Osint_latest_news",
        "2) https://discord.gg/projectowl",
        "3. https://epieos.com/",
        "- https://t.me/breach_detect_demo",
        "• https://forum.example/feed.xml, Example forum",
        "16) https://t.me/Osint_latest_news",                 # duplicate further down the list
    ])
    items = admin.post("/api/v1/platform/catalog/bulk", json={"text": text}).json()["items"]
    assert [(item["line"], item["status"]) for item in items] == [
        ("https://t.me/Osint_latest_news", "added"),
        ("https://discord.gg/projectowl", "invalid"),
        ("https://epieos.com/", "invalid"),
        ("https://t.me/breach_detect_demo", "added"),
        ("https://forum.example/feed.xml, Example forum", "added"),
        ("https://t.me/Osint_latest_news", "exists"),
    ]
    assert items[1]["message"].startswith("Discord servers cannot be monitored")
    assert items[2]["message"].startswith("Enter the site's RSS or Atom feed address")


def test_common_forum_feed_addresses_are_accepted():
    from app.auto_monitoring import looks_like_feed
    for url in ("https://forum.example/feed.php", "https://forum.example/app.php/feed", "https://forum.example/latest.rss",
                "https://forum.example/forums/-/index.rss", "https://forum.example/syndication.php",
                "https://forum.example/external.php?type=RSS2", "https://blog.example/feeds/posts/default",
                "https://forum.example/feed.xml"):
        assert looks_like_feed(url), url
    for url in ("https://epieos.com/", "https://www.skymem.info/", "https://forum.example/t/1"):
        assert not looks_like_feed(url), url


def test_bulk_catalog_is_admin_only(api):
    sign_up(api)
    assert api.post("/api/v1/platform/catalog/bulk", json={"text": "@leak_market_one"}).status_code == 404


def test_usernames_are_recognised():
    from app.collectors.telegram_discovery import as_username, username_of
    assert as_username("@Leak_Market") == "Leak_Market"
    assert as_username("https://t.me/leak_market") == "leak_market"
    assert as_username("t.me/s/leak_market?before=3") == "leak_market"
    assert as_username("data breach") is None and as_username("@abc") is None
    collectible = SimpleNamespace(username=None, usernames=[SimpleNamespace(username="old_name", active=False),
                                                            SimpleNamespace(username="new_name", active=True)])
    assert username_of(collectible) == "new_name"


def test_discovery_resolves_an_exact_username(monkeypatch):
    from telethon.tl.functions.contacts import ResolveUsernameRequest, SearchRequest
    from app.collectors import telegram, telegram_discovery
    channel = SimpleNamespace(username=None, usernames=[SimpleNamespace(username="Quiet_Leaks", active=True)],
                              broadcast=True, title="Quiet leaks", participants_count=42)
    requests = []

    async def client(request):
        requests.append(type(request).__name__)
        if isinstance(request, ResolveUsernameRequest):
            assert request.username == "Quiet_Leaks"
            return SimpleNamespace(chats=[channel])
        assert isinstance(request, SearchRequest)
        return SimpleNamespace(chats=[])                     # keyword search alone would miss it

    @asynccontextmanager
    async def connection(_client, _pre):
        yield

    monkeypatch.setattr(telegram, "telegram_client", lambda: (client, True))
    monkeypatch.setattr(telegram, "telegram_connection", connection)
    found = asyncio.run(telegram_discovery.search_public_chats(["https://t.me/Quiet_Leaks"]))
    assert found == [("quiet_leaks", "Quiet leaks", 42, "https://t.me/Quiet_Leaks")]
    assert requests == ["ResolveUsernameRequest", "SearchRequest"]
