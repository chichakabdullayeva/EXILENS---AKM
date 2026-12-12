from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
import requests

from app import dispatch, workspaces as ws
from app.workspace_monitoring import (
    BOT_TOKEN_ENV, disconnect_telegram, poll_telegram_pairings,
    save_workspace_source, set_workspace_source_enabled, telegram_pairing_link,
    with_workspace_monitoring, workspace_monitoring,
)
from monitor import tick


def test_new_workspaces_schedule_sources_and_deliver_to_their_own_chats(database, monkeypatch):
    import hashlib

    monkeypatch.setenv("EXILENS_WORKSPACE_TELEGRAM_BOT", "exilens_test_bot")
    monkeypatch.setenv(BOT_TOKEN_ENV, "fixture-token")
    groups = []
    content = {}
    updates = []
    for index, region in enumerate(("east-pilot", "west-pilot"), start=1):
        domain = f"{region}.example"
        owner = ws.register(region, f"owner@{domain}", "test-workspace-password")
        asset = ws.add_asset(owner, "Domain", domain, "High")
        url = f"https://pastebin.com/raw/Test{index:04}"
        with pytest.raises(ValueError, match="verified"):
            save_workspace_source(owner, asset, "paste", url)
        challenge = ws.workspace_view(owner)[2][0].challenge
        monkeypatch.setattr(ws, "txt_records", lambda _: [f"exilens={challenge}".encode()])
        ws.verify_domain(owner, asset)
        line = f"{domain} pilot exposure simulation".encode()
        content[url] = line
        ws.add_asset(owner, "Document SHA-256", hashlib.sha256(line).hexdigest(), "High")
        save_workspace_source(owner, asset, "paste", url)
        # Re-saving the same source is idempotent.
        save_workspace_source(owner, asset, "paste", url)
        token = parse_qs(urlsplit(telegram_pairing_link(owner)).query)["start"][0]
        chat = 2000 + index
        updates.append({"update_id": index,
                        "message": {"text": f"/start {token}", "chat": {"id": chat, "type": "private"}}})
        groups.append((owner, asset, chat))

    east, west = groups
    east_source = workspace_monitoring(east[0])[0][0]
    with pytest.raises(ValueError, match="unavailable"):
        set_workspace_source_enabled(west[0], east_source.id, False)
    with pytest.raises(ValueError):
        save_workspace_source(west[0], east[1], "paste", "https://pastebin.com/raw/NoScope")

    telegram_offsets = []

    def bot_api(url, *, json, **kwargs):
        assert url.endswith("/getUpdates")
        telegram_offsets.append(json["offset"])
        return SimpleNamespace(status_code=200, json=lambda: {
            "ok": True, "result": [update for update in updates if update["update_id"] >= json["offset"]],
        })

    def fetch(url, **kwargs):
        assert kwargs["allow_redirects"] is False
        return SimpleNamespace(status_code=200, headers={"Content-Type": "text/plain"},
                               iter_content=lambda **_: [content[url]], close=lambda: None)

    sent = []

    def deliver(channel, settings, message, key):
        assert channel == "telegram" and settings["token_env"] == BOT_TOKEN_ENV
        sent.append((settings["chat"], int(message.split("#")[1].split(":")[0])))

    monkeypatch.setattr(requests, "post", bot_api)
    monkeypatch.setattr(requests, "get", fetch)
    monkeypatch.setattr(dispatch, "send", deliver)
    poll_telegram_pairings()
    poll_telegram_pairings()
    assert telegram_offsets == [0, 3]
    active = with_workspace_monitoring({}, telegram_enabled=True)
    assert {job["asset"] for job in active["monitors"]} == {east[1], west[1]}
    first = tick(active, now=2_000_000_000)
    assert len(first) == 2 and all(result[2] == "OK" for result in first)
    assert len(sent) == 2
    for owner, _, chat in groups:
        sources, paired = workspace_monitoring(owner)
        assert len(sources) == 1 and paired
        findings = {finding.id for finding in ws.workspace_view(owner)[3]}
        assert all((destination == str(chat)) == (finding_id in findings) for destination, finding_id in sent)
    assert tick(active, now=2_000_000_001) == []  # Domain priority and deduplication still apply.
    assert len(sent) == 2

    set_workspace_source_enabled(east[0], east_source.id, False)
    disconnect_telegram(east[0])
    next_config = with_workspace_monitoring({}, telegram_enabled=True)
    assert [job["asset"] for job in next_config["monitors"]] == [west[1]]
    assert len(next_config["notifications"]) == 1
    assert not workspace_monitoring(east[0])[1]
