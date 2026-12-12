"""Alert history plus Telegram and Jira Cloud configuration.

Secrets (bot tokens, Jira API tokens) are accepted write-only, encrypted by the existing services and
never returned. A Telegram test is "Sent" only after the worker records it; a Jira test ticket is
"linked" only when Jira returned or the owner verified its key.
"""
from __future__ import annotations

import os
import re
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from api.deps import service
from api.queries import CHANNELS, DELIVERY_STATES, delivery_counts, delivery_list, retrying_count
from api.security import Principal, require_owner, require_principal
from app import jira, telegram_bot
from app.integration_status import describe_jira, integration_rows, telegram_state
from app.telegram_test_delivery import ACTIVE, queue_telegram_test, telegram_test_status
from app.workspace_monitoring import disconnect_telegram, telegram_pairing_link, workspace_monitoring

router = APIRouter(tags=["alerts", "integrations"])


@router.get("/alerts", summary="Alert delivery history and counts")
def alerts(
    channel: Annotated[list[Literal["telegram", "email", "webhook", "ntfy", "team"]] | None, Query(max_length=5)] = None,
    status: Annotated[list[Literal["Pending", "Sending", "Sent", "Suppressed"]] | None,
                      Query(max_length=5)] = None,
    include_demo: bool = True,
    principal: Principal = Depends(require_principal),
):
    with service():
        counts = delivery_counts(principal.account_id)
        items = delivery_list(principal.account_id, channel or (), status or (), include_demo)
        retrying = retrying_count(principal.account_id)
        telegram = telegram_state(principal.account_id, principal.role)
    return {
        "counts": {state: counts.get(state, 0) for state in DELIVERY_STATES},
        "retrying": retrying,
        "items": items,
        "channels": list(CHANNELS),
        "states": list(DELIVERY_STATES),
        "telegram": telegram,
        "limit": 100,
    }


@router.get("/integrations", summary="Role-aware integration status")
def integrations(principal: Principal = Depends(require_principal)):
    with service():
        return {"items": integration_rows(principal.account_id, principal.role)}


# -- Telegram ------------------------------------------------------------------------------------------

def pairing_available() -> bool:
    username = os.getenv("EXILENS_WORKSPACE_TELEGRAM_BOT", "").strip().lstrip("@")
    return bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{4,31}", username))


@router.get("/integrations/telegram", summary="Telegram destination status (Owner)")
def telegram_status(principal: Principal = Depends(require_owner)):
    with service():
        state = telegram_state(principal.account_id, principal.role)
        bot = telegram_bot.workspace_bot_status(principal.account_id)
        _, paired = workspace_monitoring(principal.account_id)
        test = telegram_test_status(principal.account_id) if (bot or paired) else None
    return {
        **state,
        "bot": bot,
        "paired": paired,
        "test_status": test,
        "test_active": test in ACTIVE,
        "pairing_available": pairing_available(),
    }


class TelegramBotIn(BaseModel):
    token: str = Field(min_length=10, max_length=121, repr=False)
    group: str = Field(min_length=3, max_length=256)


@router.put("/integrations/telegram/bot", summary="Save a company-owned bot and verified group (Owner)")
def telegram_save(payload: TelegramBotIn, principal: Principal = Depends(require_owner)):
    with service():
        telegram_bot.save_workspace_bot(principal.account_id, payload.token, payload.group)
    return {"ok": True}


@router.post("/integrations/telegram/pairing", summary="Create a 15-minute private pairing link (Owner)")
def telegram_pairing(principal: Principal = Depends(require_owner)):
    with service():
        return {"link": telegram_pairing_link(principal.account_id), "expires_in": 900}


@router.post("/integrations/telegram/test", status_code=202, summary="Queue a Telegram test for the worker (Owner)")
def telegram_test(principal: Principal = Depends(require_owner)):
    with service():
        queue_telegram_test(principal.account_id)
        return {"status": telegram_test_status(principal.account_id)}


@router.delete("/integrations/telegram", summary="Disconnect Telegram (Owner)")
def telegram_disconnect(principal: Principal = Depends(require_owner)):
    with service():
        disconnect_telegram(principal.account_id)
    return {"ok": True}


# -- Jira Cloud ----------------------------------------------------------------------------------------

@router.get("/integrations/jira", summary="Jira Cloud connection status (Owner)")
def jira_status(principal: Principal = Depends(require_owner)):
    with service():
        status = jira.workspace_connection(principal.account_id)
    return {**describe_jira(status), "site": status.get("site"), "project": status.get("project"),
            "managed": bool(status.get("managed")), "ready": status.get("ready"),
            "test_label": status.get("test_label") if not status.get("test_key") else None,
            "test_key": status.get("test_key"),
            "test_url": f"{status['site']}/browse/{status['test_key']}" if status.get("test_key") else None}


class JiraIn(BaseModel):
    site: str = Field(min_length=10, max_length=100)
    project: str = Field(min_length=2, max_length=32)
    email: str = Field(min_length=3, max_length=254)
    token: str = Field(min_length=1, max_length=2048, repr=False)
    scoped: bool = True


@router.put("/integrations/jira", summary="Save and verify a Jira Cloud connection (Owner)")
def jira_save(payload: JiraIn, principal: Principal = Depends(require_owner)):
    with service():
        jira.save_workspace_connection(principal.account_id, payload.site, payload.project, payload.email,
                                       payload.token, scoped=payload.scoped)
    return {"ok": True}


@router.delete("/integrations/jira", summary="Disconnect Jira (Owner)")
def jira_disconnect(principal: Principal = Depends(require_owner)):
    with service():
        jira.disconnect_workspace(principal.account_id)
    return {"ok": True}


@router.post("/integrations/jira/test", summary="Create a Jira test ticket (Owner)")
def jira_test(principal: Principal = Depends(require_owner)):
    with service():
        return {"key": jira.create_workspace_test_issue(principal.account_id)}


class KeyIn(BaseModel):
    key: str = Field(min_length=3, max_length=64)


@router.post("/integrations/jira/test/verify", summary="Link a Jira test ticket by key after verification (Owner)")
def jira_test_verify(payload: KeyIn, principal: Principal = Depends(require_owner)):
    with service():
        jira.verify_workspace_test_issue(principal.account_id, payload.key)
    return {"ok": True}
