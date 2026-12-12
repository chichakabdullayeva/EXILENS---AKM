"""Zero-configuration discovery: encrypted platform settings, GitHub code search, breach lookups, Telegram channel
discovery and the admin API. GitHub, XposedOrNot, Brave and Telegram are always substituted."""
import asyncio
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select

from test_api import PASSWORD, api, ingest, sign_up, two_tenants, verified_domain  # noqa: F401  (fixtures/helpers)
from test_auto_monitoring import findings_for, runs_for, telegram  # noqa: F401  (fixtures/helpers)

ADMIN = "owner@northwind.example"


@pytest.fixture
def encryption(monkeypatch):
    monkeypatch.delenv("EXILENS_TELEGRAM_ENCRYPTION_KEY", raising=False)
    monkeypatch.setenv("EXILENS_PLATFORM_ENCRYPTION_KEY", Fernet.generate_key().decode())


def test_saved_keys_are_encrypted_and_override_the_environment(database, encryption, monkeypatch):
    from app import platform_settings as ps
    from app.db import get_session
    from app.platform_models import PlatformSetting
    monkeypatch.setenv("GITHUB_TOKEN", "from-environment-123")
    assert ps.get("github_token") == "from-environment-123" and ps.origin("github_token") == "environment"
    ps.save("github_token", "ghp_saved_in_the_ui_456")
    assert ps.get("github_token") == "ghp_saved_in_the_ui_456" and ps.origin("github_token") == "saved"
    with get_session() as db:
        stored = db.get(PlatformSetting, "github_token")
        assert stored.secret and "ghp_saved" not in stored.value
    ps.save("github_token", "")  # removing the saved key falls back to the environment again
    assert ps.get("github_token") == "from-environment-123"
    assert ps.keywords() == list(ps.DEFAULT_KEYWORDS)
    ps.save("telegram_keywords", "leak, combo ,")
    assert ps.keywords() == ["leak", "combo"]


def test_encryption_falls_back_to_the_telegram_key_and_refuses_without_one(database, monkeypatch):
    from app import platform_settings as ps
    monkeypatch.delenv("EXILENS_PLATFORM_ENCRYPTION_KEY", raising=False)
    monkeypatch.delenv("EXILENS_TELEGRAM_ENCRYPTION_KEY", raising=False)
    with pytest.raises(ValueError, match="encryption is not configured"):
        ps.save("brave_api_key", "brave-key-123456")
    monkeypatch.setenv("EXILENS_TELEGRAM_ENCRYPTION_KEY", Fernet.generate_key().decode())
    ps.save("brave_api_key", "brave-key-123456")
    assert ps.get("brave_api_key") == "brave-key-123456"


def test_github_code_search_records_fragments_for_each_workspace(two_tenants):
    from app.collectors.github_search import github_code_search
    _, _, asset_a, asset_b = two_tenants
    queries = []

    def search(query, token):
        queries.append((query, token))
        return [
            {"repository": {"full_name": "someone/app"}, "html_url": "https://github.com/someone/app/blob/main/.env",
             "text_matches": [{"fragment": "SMTP_USER=ops@northwind.example\npassword=NOT_A_REAL_SECRET"}]},
            {"repository": {"full_name": "someone/app"}, "html_url": "https://evil.example/redirect",
             "text_matches": [{"fragment": "ops@northwind.example"}]},                  # URL outside the repository
            {"repository": {"full_name": "bad name"}, "html_url": "https://github.com/x/y/blob/z"},
            "not-an-item",
        ]

    assert github_code_search(asset_a, "token-1", search=search) > 0
    assert queries == [('"northwind.example"', "token-1")]
    found = findings_for(asset_a, "github_search")
    assert {kind for kind, _, _ in found} >= {"email", "credential_marker"}
    assert {url for _, _, url in found} == {"https://github.com/someone/app/blob/main/.env"}
    assert "NOT_A_REAL_SECRET" not in " ".join(masked for _, masked, _ in found)
    assert github_code_search(asset_a, "token-1", search=search) == 0
    assert findings_for(asset_b, "github_search") == []


def test_breach_check_only_looks_up_the_workspace_own_addresses(api, monkeypatch):
    from app.collectors import breaches
    sign_up(api, "Northwind", ADMIN)
    asset = verified_domain(api, monkeypatch, "northwind.example")
    for email in ("ceo@northwind.example", "it@mail.northwind.example", "someone@gmail.example"):
        assert api.post("/api/v1/assets", json={"kind": "Email", "value": email}).status_code == 201
    looked_up = []

    def find(email):
        looked_up.append(email)
        return ["Adobe", "LinkedIn"] if email.startswith("ceo") else []

    assert breaches.breach_check(asset, find=find, pause=0) == 2
    assert looked_up == ["ceo@northwind.example", "it@mail.northwind.example"]  # never the foreign address
    found = findings_for(asset, "breach_check")
    assert {url for _, _, url in found} == {"https://xposedornot.com/xposed#Adobe", "https://xposedornot.com/xposed#LinkedIn"}
    assert {kind for kind, _, _ in found} == {"email"} and all("ceo@" not in masked for _, masked, _ in found)
    assert breaches.breach_check(asset, find=find, pause=0) == 0
    assert [r.status for r in runs_for(asset, "breach_check")] == ["OK", "OK"]


@pytest.mark.parametrize("body, expected", [
    (b'{"breaches": [["Adobe", "LinkedIn", "<script>"]], "email": "x"}', ["Adobe", "LinkedIn"]),
    (b'{"breaches": ["Canva"]}', ["Canva"]),
    (b'{"Error": "Not found"}', []),
])
def test_breach_lookup_parses_both_documented_shapes(monkeypatch, body, expected):
    from app.collectors import breaches

    class Reply:
        status_code = 200
        raw = SimpleNamespace(read=lambda size, decode_content: body)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    monkeypatch.setattr(breaches.requests, "get", lambda url, **kwargs: Reply())
    assert breaches.lookup("a@b.example") == expected


def test_telegram_discovery_suggests_or_adds_public_chats(database, telegram, monkeypatch):
    from app import auto_monitoring as auto
    from app import platform_settings as ps
    from app.collectors import telegram_discovery as discovery
    from app.platform_models import CatalogSuggestion
    chats = [SimpleNamespace(username="Leak_Hub_One", title="Leak  Hub", broadcast=True, participants_count=900),
             SimpleNamespace(username="combo_group", title="Combo group", megagroup=True),
             SimpleNamespace(username=None, title="Private chat", broadcast=True),
             SimpleNamespace(username="some_person", title="A person")]
    searched = []

    async def fake_search(keywords):
        searched.append(list(keywords))
        found = []
        for chat in chats:
            public = getattr(chat, "broadcast", False) or getattr(chat, "megagroup", False)
            if public and chat.username:
                found.append((chat.username.lower(), chat.title, getattr(chat, "participants_count", None), keywords[0]))
        return found

    monkeypatch.setattr(discovery, "search_public_chats", fake_search)
    ps.save("telegram_keywords", "leak,combo")
    assert discovery.discover_channels() == {"new": 2, "known": 0} and searched == [["leak", "combo"]]
    pending = auto.suggestions()
    assert [(s.location, s.status) for s in pending] == [("combo_group", "Pending"), ("leak_hub_one", "Pending")]
    assert auto.catalog() == []
    assert discovery.discover_channels() == {"new": 0, "known": 2}  # already known, and reported as such

    auto.decide_suggestion(pending[1].id, True)
    auto.decide_suggestion(pending[0].id, False)
    assert [(c.location, c.label) for c in auto.catalog()] == [("leak_hub_one", "Leak Hub")]
    with pytest.raises(ValueError, match="suggestion is unavailable"):
        auto.decide_suggestion(pending[0].id, True)

    # With auto-add, new public chats join the catalog directly.
    chats.append(SimpleNamespace(username="dump_channel", title="Dumps", broadcast=True))
    ps.save("telegram_auto_add", "1")
    assert discovery.discover_channels() == {"new": 1, "known": 2}
    assert "dump_channel" in {c.location for c in auto.catalog()}
    from app.db import get_session
    with get_session() as db:
        assert db.scalar(select(CatalogSuggestion.status).filter_by(location="dump_channel")) == "Added"


def test_search_public_chats_keeps_only_public_usernames(database, telegram, monkeypatch):
    from app.collectors import telegram_discovery as discovery
    import telethon

    class Client(telethon.TelegramClient):
        async def __call__(self, request):
            return SimpleNamespace(chats=[
                SimpleNamespace(username="Leak_Hub_One", title="Leak Hub", broadcast=True, participants_count=5),
                SimpleNamespace(username="x", title="Too short", broadcast=True),
                SimpleNamespace(username="a_person", title="Person"),
            ])

    monkeypatch.setattr(telethon, "TelegramClient", Client)
    assert asyncio.run(discovery.search_public_chats(["leak"])) == [("leak_hub_one", "Leak Hub", 5, "leak")]


def test_platform_settings_api(api, monkeypatch, encryption):
    monkeypatch.setenv("EXILENS_PLATFORM_ADMINS", ADMIN)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    sign_up(api, "Northwind", ADMIN)
    settings = api.get("/api/v1/platform/settings").json()
    assert settings["encryption_ready"] is True and settings["github_token"] == {"configured": False, "origin": None}
    assert settings["providers"]["github_search"] is False and settings["providers"]["breach_check"] is True

    saved = api.put("/api/v1/platform/settings", json={"github_token": "ghp_" + "a" * 36, "telegram_keywords": ["leak", "leak", "dump"],
                                                       "telegram_auto_add": True, "brave_storage_rights": True})
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["github_token"] == {"configured": True, "origin": "saved"} and "ghp_" not in saved.text
    assert body["telegram_keywords"] == ["leak", "dump"] and body["telegram_auto_add"] is True
    assert body["providers"]["github_search"] is True and body["providers"]["brave_search"] is False  # no key yet
    assert api.put("/api/v1/platform/settings", json={"github_token": "not a token!"}).status_code == 400
    assert api.put("/api/v1/platform/settings", json={"telegram_keywords": ["a,b"]}).status_code == 400

    # Customers see the GitHub check as configured on the Sources page.
    checks = {c["source"]: c for c in api.get("/api/v1/sources").json()["automatic"]["checks"]}
    assert checks["github_search"]["configured"] is True and checks["paste_search"]["configured"] is False

    from app.collectors import github_search
    calls = []
    monkeypatch.setattr(github_search, "search_code", lambda query, token, page_size=50: calls.append(token) or [])
    assert api.post("/api/v1/platform/settings/test/github").json() == {"ok": True}
    assert calls == ["ghp_" + "a" * 36]
    assert api.post("/api/v1/platform/settings/test/brave").status_code == 400  # no Brave key saved

    other = api.new()
    other.__enter__()
    try:
        sign_up(other, "Contoso", "owner@contoso.example")
        assert other.get("/api/v1/platform/settings").status_code == 404
        assert other.put("/api/v1/platform/settings", json={"github_token": ""}).status_code == 404
        assert other.get("/api/v1/platform/suggestions").status_code == 404
    finally:
        other.__exit__(None, None, None)

    assert api.put("/api/v1/platform/settings", json={"github_token": ""}).json()["github_token"]["configured"] is False
    assert api.get("/api/v1/platform/suggestions").json() == {"items": []}
    assert api.post("/api/v1/platform/suggestions/999", json={"accept": True}).status_code == 404
    assert api.post("/api/v1/platform/discovery/run").status_code == 400  # Telegram is not configured in tests
