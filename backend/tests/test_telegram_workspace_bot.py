from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet

from app import telegram_bot, workspaces


def settings_page(owner):
    from app.monitoring_ui import telegram_settings

    telegram_settings(owner, "Owner")


def telegram_result(result):
    return SimpleNamespace(status_code=200, json=lambda: {"ok": True, "result": result})


def test_private_destinations_and_non_owner_rejected(database, monkeypatch):
    owner = workspaces.register("Alpha", "owner@alpha.example", "a-local-test-password")
    workspaces.add_analyst(owner, "analyst@alpha.example", "analyst-test-password")
    analyst = workspaces.login("analyst@alpha.example", "analyst-test-password")
    monkeypatch.setenv(telegram_bot.KEY_ENV, Fernet.generate_key().decode("ascii"))
    monkeypatch.setattr(telegram_bot.requests, "post", lambda *a, **kw: pytest.fail("Unexpected API call"))
    for destination in ("10012345", "https://t.me/+invite", "https://example.net/c/1234/42"):
        with pytest.raises(ValueError, match="group ID"):
            telegram_bot.save_workspace_bot(owner, "123:testing-telegram-fixture-alpha", destination)
    with pytest.raises(ValueError, match="Access denied"):
        telegram_bot.save_workspace_bot(analyst, "123:testing-telegram-fixture-alpha", "-10012345")
