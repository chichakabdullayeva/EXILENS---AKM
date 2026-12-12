import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
import requests
import telethon

from app import workspaces as ws
from app.collection import collection_history
from app.collectors.pastes import scan_configured_pastes
from app.collectors.telegram import scan_telegram
from app.config import get_settings


def test_two_company_source_intake(database, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TELEGRAM_API_ID", "123")
    monkeypatch.setenv("TELEGRAM_API_HASH", "test")
    get_settings.cache_clear()
    body = "Contact operations@east.example and support@west.example"
    url = "https://pastebin.com/raw/Test0001"
    channel = "sample_channel"
    date = datetime.now(timezone.utc)
    message = SimpleNamespace(id=17, message=body, date=date, edit_date=None)
    inbox = [message]
    paste = {"text": body}
    queries = []

    class Client:
        def __init__(self, *args):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def get_entity(self, channel):
            return SimpleNamespace(username=channel, broadcast=True)

        async def iter_messages(self, name, *, search=None, limit):
            assert name == channel
            if search is not None:
                queries.append(search)
            for item in inbox[:limit]:
                if isinstance(item, Exception):
                    raise item
                yield item

    def fetch(location, **options):
        assert location == url and options["allow_redirects"] is False
        if paste["text"] is None:
            raise requests.Timeout("test")
        return SimpleNamespace(status_code=200, headers={"Content-Type": "text/plain"},
                               iter_content=lambda **kw: [paste["text"].encode()], close=lambda: None)

    monkeypatch.setattr(telethon, "TelegramClient", Client)
    monkeypatch.setattr(requests, "get", fetch)
    tenants = []
    for name in ("east", "west"):
        domain = f"{name}.example"
        user = ws.register(name, f"owner@{domain}", "sample-test-password")
        asset = ws.add_asset(user, "Domain", domain, "High")
        with pytest.raises(ValueError):
            asyncio.run(scan_telegram(asset_id=asset, channels=[channel]))
        assert domain not in queries
        token = ws.workspace_view(user)[2][0].challenge
        monkeypatch.setattr(ws, "txt_records", lambda _: [f"exilens={token}".encode()])
        ws.verify_domain(user, asset)
        for first in (True, False):
            n, errors = scan_configured_pastes(asset_id=asset, urls=[url])
            assert not errors and (n > 0) == first
            n = asyncio.run(scan_telegram(asset_id=asset, channels=[channel]))
            assert (n > 0) == first
        runs, observations = collection_history(user)
        assert len(runs) == 4 and len(observations) == 2
        assert {r.asset_id for r in runs} == {asset}
        assert {o.asset_id for o in observations} == {asset}
        assert {f.matched_domain for f in ws.workspace_view(user)[3]} == {domain}
        assert all(r.status == "OK" for r in runs)
        tenants.append((user, asset))
    east, asset = tenants[0]
    paste["text"] = body + " revision"
    assert scan_configured_pastes(asset_id=asset, urls=[url]) == (0, [])
    assert len(collection_history(east)[1]) == 3
    paste["text"] = None
    count, errors = scan_configured_pastes(asset_id=asset, urls=[url])
    assert count == 0 and errors
    assert collection_history(east)[0][0].status == "Failed"
    paste["text"] = "unrelated text"
    assert scan_configured_pastes(asset_id=asset, urls=[url]) == (0, [])
    assert collection_history(east)[0][0].status == "OK"
    inbox[:] = [SimpleNamespace(id=i, message=body, date=date, edit_date=None)
                for i in range(72, 17, -1)] + [message]
    assert asyncio.run(scan_telegram(asset_id=asset, channels=[channel])) > 0
    runs, observations = collection_history(east)
    assert runs[0].cursor == 72 and len(observations) == 58
    edited = SimpleNamespace(id=72, message=body + " edited", date=date, edit_date=date)
    inbox[:] = [edited, ConnectionError("interrupted")]
    with pytest.raises(RuntimeError, match="Telegram checks failed"):
        asyncio.run(scan_telegram(asset_id=asset, channels=[channel]))
    runs, observations = collection_history(east)
    assert runs[0].status == "Failed" and runs[0].cursor is None
    assert len(observations) == 59
    inbox[:] = [edited]
    assert asyncio.run(scan_telegram(asset_id=asset, channels=[channel])) == 0
    runs, observations = collection_history(east)
    assert runs[0].status == "OK" and runs[0].cursor == 72 and len(observations) == 59
    west_runs, west_obs = collection_history(tenants[1][0])
    assert len(west_runs) == 4 and len(west_obs) == 2
    assert set(queries) == {"east.example", "west.example"}

def test_telegram_finds_domain_inside_email_missed_by_server_search(database, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TELEGRAM_API_ID", "123")
    monkeypatch.setenv("TELEGRAM_API_HASH", "test")
    get_settings.cache_clear()
    date = datetime.now(timezone.utc)
    history = [
        SimpleNamespace(id=9, message="test-user@leak.example password=NOT_A_REAL_SECRET", date=date, edit_date=None),
        SimpleNamespace(id=8, message="unrelated chatter about other.example", date=date, edit_date=None),
        SimpleNamespace(id=7, message=None, date=date, edit_date=None),
    ]
    calls = []

    class Client:
        def __init__(self, *args):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def get_entity(self, channel):
            return SimpleNamespace(username=channel, megagroup=True)

        async def iter_messages(self, name, *, search=None, limit):
            calls.append((search, limit))
            # Telegram's search treats the address as one word, so the domain query returns nothing.
            for item in ([] if search else history[:limit]):
                yield item

    monkeypatch.setattr(telethon, "TelegramClient", Client)
    user = ws.register("leak", "owner@leak.example", "sample-test-password")
    asset = ws.add_asset(user, "Domain", "leak.example", "High")
    token = ws.workspace_view(user)[2][0].challenge
    monkeypatch.setattr(ws, "txt_records", lambda _: [f"exilens={token}".encode()])
    ws.verify_domain(user, asset)

    assert asyncio.run(scan_telegram(asset_id=asset, channels=["leak_channel"])) > 0
    findings = ws.workspace_view(user)[3]
    assert {f.entity_type for f in findings} >= {"email", "credential_marker"}
    assert all("leak_channel/9" in f.source_url for f in findings)
    assert "NOT_A_REAL_SECRET" not in " ".join(f.entity_masked for f in findings)
    runs, observations = collection_history(user)
    assert runs[0].status == "OK" and runs[0].cursor == 9 and len(observations) == 1
    assert calls[0] == ("leak.example", 50) and calls[1] == (None, 200)
    assert asyncio.run(scan_telegram(asset_id=asset, channels=["leak_channel"])) == 0


@pytest.mark.parametrize("authorized", [True, False])
def test_cloud_telegram_session_uses_noninteractive_connection(authorized):
    from app.collectors.telegram import telegram_connection

    steps = []

    class Client:
        async def connect(self):
            steps.append("connect")

        async def is_user_authorized(self):
            return authorized

        async def disconnect(self):
            steps.append("disconnect")

    async def check():
        async with telegram_connection(Client(), preauthorized=True):
            steps.append("scan")

    if authorized:
        asyncio.run(check())
        assert steps == ["connect", "scan", "disconnect"]
    else:
        with pytest.raises(ValueError, match="cloud Telegram session is invalid"):
            asyncio.run(check())
        assert steps == ["connect", "disconnect"]
