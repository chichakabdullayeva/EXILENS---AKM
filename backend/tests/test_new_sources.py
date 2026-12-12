"""Release 1.26 sources with a fake HTTP router (no network): Bluesky, GitLab snippets, Mastodon, Matrix,
Common Crawl and the workspace's own Discord bot. Each stays off until its credential or consent is configured."""
import json
from datetime import datetime, timezone

import pytest
from cryptography.fernet import Fernet

from test_api import api, ingest, sign_up, two_tenants, verified_domain  # noqa: F401  (fixtures/helpers)

NOW = datetime(2099, 1, 5, 12, 0, tzinfo=timezone.utc)
LEAK = "config dump: admin@northwind.example password=NOT_A_REAL_SECRET"


class Reply:
    def __init__(self, status, body):
        self.status_code = status
        data = body if isinstance(body, bytes) else (body if isinstance(body, str) else json.dumps(body)).encode()

        class Raw:
            def read(self, n, decode_content=True):
                return data[:n]
        self.raw = Raw()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def router(routes, calls):
    def get(url, **kwargs):
        calls.append((url, kwargs.get("params"), kwargs.get("headers", {}), kwargs.get("allow_redirects")))
        for prefix, answer in routes:
            if url.startswith(prefix):
                status, body = answer(url, kwargs) if callable(answer) else answer
                return Reply(status, body)
        return Reply(404, "{}")
    return get


@pytest.fixture
def operator(monkeypatch):
    monkeypatch.setenv("EXILENS_PLATFORM_ENCRYPTION_KEY", Fernet.generate_key().decode())
    from app import platform_settings as ps
    return ps


def findings(client, source):
    return [f for f in client.get("/api/v1/findings", params={"page_size": 100}).json()["items"] if f["source"] == source]


def test_social_sources_are_off_without_credentials(api):
    from app.collectors import social
    assert not any(social.ready(s) for s in ("bluesky", "gitlab_snippets", "mastodon", "matrix"))


def test_bluesky_search_with_an_app_password(two_tenants, operator):
    from app.collectors import social
    owner_a, owner_b, *_ = two_tenants
    operator.save("bluesky_handle", "exilens-monitor.bsky.social")
    operator.save("bluesky_app_password", "abcd-efgh-ijkl-mnop")
    assert social.ready("bluesky")
    calls = []
    post = router([("https://bsky.social/xrpc/com.atproto.server.createSession", (200, {"accessJwt": "jwt-1"}))], calls)
    posts = {"posts": [
        {"uri": "at://did:plc:abc/app.bsky.feed.post/3kxyz", "author": {"handle": "leaker.bsky.social"},
         "record": {"text": LEAK, "createdAt": "2099-01-05T11:00:00Z"}},
        {"uri": "not-a-post", "author": {"handle": "x"}, "record": {"text": LEAK}},
    ]}
    get = router([("https://bsky.social/xrpc/app.bsky.feed.searchPosts", (200, posts))], calls)
    assert social.bluesky_watch(get=get, post=post, now=NOW) >= 1
    _session, search = calls[0], calls[1]
    assert search[2]["Authorization"] == "Bearer jwt-1" and search[3] is False
    found = findings(owner_a, "bluesky")
    assert found and found[0]["url"] == "https://bsky.app/profile/leaker.bsky.social/post/3kxyz"
    assert not findings(owner_b, "bluesky")
    assert operator.get("bluesky_since") == "2099-01-05T12:00:00Z"


def test_gitlab_public_snippets(two_tenants, operator):
    from app.collectors import social
    owner_a, *_ = two_tenants
    operator.save("gitlab_token", "glpat-not-a-real-token-123")
    calls = []
    snippets = [{"web_url": "https://gitlab.com/-/snippets/101", "visibility": "public", "created_at": "2099-01-05T10:00:00Z",
                 "author": {"username": "dev"}, "files": [{"raw_url": "https://gitlab.com/-/snippets/101/raw/main/.env"},
                                                          {"raw_url": "https://evil.example/raw/x"}]}]
    get = router([("https://gitlab.com/api/v4/snippets/public", (200, snippets)),
                  ("https://gitlab.com/-/snippets/101/raw", (200, LEAK))], calls)
    assert social.gitlab_watch(get=get, now=NOW) >= 1
    assert not any(url.startswith("https://evil.example") for url, *_ in calls)     # raw files only from gitlab.com
    assert calls[0][2]["PRIVATE-TOKEN"] == "glpat-not-a-real-token-123"
    assert findings(owner_a, "gitlab_snippets")[0]["url"] == "https://gitlab.com/-/snippets/101"


def test_mastodon_search_keeps_public_posts(two_tenants, operator):
    from app.collectors import social
    owner_a, *_ = two_tenants
    operator.save("mastodon_instance", "infosec.example")
    operator.save("mastodon_token", "masto-token-not-real")
    statuses = {"statuses": [
        {"url": "https://infosec.example/@a/1", "visibility": "public", "created_at": "2099-01-05T11:30:00Z",
         "account": {"acct": "a"}, "content": f"<p>{LEAK}</p>"},
        {"url": "https://infosec.example/@b/2", "visibility": "direct", "created_at": "2099-01-05T11:30:00Z",
         "account": {"acct": "b"}, "content": LEAK},
    ]}
    calls = []
    get = router([("https://infosec.example/api/v2/search", (200, statuses))], calls)
    assert social.mastodon_watch(get=get, now=NOW) >= 1
    urls = {f["url"] for f in findings(owner_a, "mastodon")}
    assert urls == {"https://infosec.example/@a/1"}                                 # direct messages are never kept


def test_matrix_reads_listed_rooms_and_never_joins(two_tenants, operator):
    from app.collectors import social
    owner_a, *_ = two_tenants
    operator.save("matrix_homeserver", "matrix.example.org")
    operator.save("matrix_token", "syt_not_real")
    operator.save("matrix_rooms", "!open:example.org\n!closed:example.org\nnot-a-room")
    stamp = int(NOW.timestamp() * 1000) - 60_000
    messages = {"chunk": [{"type": "m.room.message", "event_id": "$ev1", "origin_server_ts": stamp,
                           "content": {"body": LEAK}}]}
    calls = []
    get = router([("https://matrix.example.org/_matrix/client/v3/rooms/%21open", (200, messages)),
                  ("https://matrix.example.org/_matrix/client/v3/rooms/%21closed", (403, {"errcode": "M_FORBIDDEN"}))],
                 calls)
    assert social.matrix_watch(get=get, now=NOW) >= 1
    assert not any("/join" in url for url, *_ in calls)
    assert findings(owner_a, "matrix")[0]["url"].startswith("https://matrix.to/#/!open:example.org/")


def test_common_crawl_records_index_entries_only(two_tenants):
    from app.collectors.common_crawl import crawl_check, sensitive
    owner_a, _, asset_a, _ = two_tenants
    index = "\n".join(json.dumps(e) for e in [
        {"url": "https://www.northwind.example/.env", "timestamp": "20990101000000", "status": "200"},
        {"url": "https://northwind.example/backup/db_backup_2098.zip", "timestamp": "20990101000000", "status": "200"},
        {"url": "https://northwind.example/about", "timestamp": "20990101000000", "status": "200"},
        {"url": "https://northwind.example/old.sql", "timestamp": "20990101000000", "status": "404"},
    ])
    calls = []
    get = router([("https://index.commoncrawl.org/collinfo.json", (200, [{"id": "CC-MAIN-2098-51"}])),
                  ("https://index.commoncrawl.org/CC-MAIN-2098-51-index", (200, index))], calls)
    assert crawl_check(asset_a, get=get) == 2
    assert all(url.startswith("https://index.commoncrawl.org/") for url, *_ in calls)  # never the customer's site
    assert calls[1][1]["url"] == "*.northwind.example"
    found = findings(owner_a, "common_crawl")
    assert {f["type"] for f in found} == {"crawl_exposure"} and found[0]["category"] == "Infrastructure"
    assert sensitive("https://evil.example/.env", "northwind.example") is False


def test_common_crawl_can_be_switched_off(two_tenants, operator):
    from app.collectors.common_crawl import crawl_check
    _, _, asset_a, _ = two_tenants
    operator.save("common_crawl_off", "1")
    assert crawl_check(asset_a, get=lambda *a, **k: pytest.fail("must not query")) == 0


def test_discord_reads_only_the_workspace_own_channels(two_tenants, operator):
    from app import discord_connector
    from app.db import get_session
    from app.models import Account
    owner_a, owner_b, *_ = two_tenants
    token = "MTIzNDU2Nzg5MDEyMzQ1Njc4OQ.GhIjKl.abcdefghijklmnopqrstuvwxyz0123"
    bad = owner_a.put("/api/v1/intel/discord", json={"token": token, "channels": "1234567890123456x"})
    assert bad.status_code == 400
    ok = owner_a.put("/api/v1/intel/discord", json={"token": f"Bot {token}", "channels": "112233445566778899"})
    assert ok.status_code == 200, ok.text
    assert token not in ok.text and ok.json()["channels"] == ["112233445566778899"]
    assert owner_b.get("/api/v1/intel/discord").json() == {"configured": False}
    calls = []
    messages = [{"id": "212233445566778899", "content": LEAK, "timestamp": "2099-01-05T11:00:00+00:00",
                 "author": {"username": "staff"}},
                {"id": "212233445566778800", "content": "lunch?", "author": {"username": "staff"}}]
    get = router([("https://discord.com/api/v10/channels/112233445566778899/messages", (200, messages)),
                  ("https://discord.com/api/v10/channels/112233445566778899", (200, {"guild_id": "998877665544332211"}))],
                 calls)
    with get_session() as db:
        company = db.query(Account).filter_by(email="owner@northwind.example").one().company_id
    assert discord_connector.discord_watch(company, get=get) >= 1
    assert calls[0][2]["Authorization"] == f"Bot {token}"
    found = findings(owner_a, "discord")
    assert found[0]["url"] == "https://discord.com/channels/998877665544332211/112233445566778899/212233445566778899"
    assert not findings(owner_b, "discord")
    # The next run continues after the newest message read.
    discord_connector.discord_watch(company, get=get)
    assert calls[-1][1] == {"limit": 100, "after": "212233445566778899"}
    assert owner_a.get("/api/v1/intel/discord").json()["last_status"] == "OK"
    assert owner_a.delete("/api/v1/intel/discord").json() == {"configured": False}


def test_platform_intel_sources_are_admin_only_and_never_return_keys(api, monkeypatch, operator):
    admin = "admin@northwind.example"
    monkeypatch.setenv("EXILENS_PLATFORM_ADMINS", admin)
    sign_up(api, "Northwind", admin)
    state = api.get("/api/v1/platform/intel-sources").json()
    assert state["ready"]["phishing_database"] is True and state["ready"]["openphish"] is False
    assert state["ready"]["bluesky"] is False
    reply = api.put("/api/v1/platform/intel-sources", json={
        "openphish_approved": True, "bluesky_handle": "@exilens.bsky.social", "bluesky_app_password": "abcd-efgh-ijkl-mnop",
        "mastodon_instance": "https://Infosec.Exchange/", "mastodon_token": "masto_token_not_real_123",
        "matrix_homeserver": "matrix.org", "matrix_token": "syt_token_not_real_12", "matrix_rooms": ["#public:matrix.org"]})
    assert reply.status_code == 200, reply.text
    body = reply.json()
    assert body["ready"]["openphish"] and body["ready"]["bluesky"] and body["ready"]["mastodon"] and body["ready"]["matrix"]
    assert body["mastodon_instance"] == "https://infosec.exchange" and body["bluesky_handle"] == "exilens.bsky.social"
    assert "abcd-efgh" not in reply.text and "masto_token" not in reply.text and "syt_token" not in reply.text
    assert body["bluesky_app_password"] == {"configured": True, "origin": "saved"}
    assert api.put("/api/v1/platform/intel-sources", json={"bluesky_app_password": "my-real-password"}).status_code == 400
    assert api.put("/api/v1/platform/intel-sources", json={"matrix_rooms": ["general"]}).status_code == 400
    other = api.new()
    with other:
        sign_up(other, "Contoso", "owner@contoso.example")
        assert other.get("/api/v1/platform/intel-sources").status_code == 404
