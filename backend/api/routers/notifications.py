"""Workspace webhook (Owner) and the weekly exposure report.

The webhook URL is accepted write-only and stored encrypted; responses show only its host. The signing secret is
returned once, when the webhook is saved. A webhook test and "send now" call the endpoint immediately and report the
real outcome; nothing is shown as sent unless the endpoint answered 2xx.
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from api.deps import service
from api.errors import ApiError
from api.security import Principal, require_owner, require_principal
from app import webhooks, weekly_report

router = APIRouter(tags=["integrations", "reports"])


def iso(value):
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds")
    if isinstance(value, int) and value:
        return datetime.fromtimestamp(value, timezone.utc).isoformat(timespec="seconds")
    return None


def webhook_out(state):
    return {**state, "last_sent": iso(state.get("last_sent")), "created_at": iso(state.get("created_at"))}


class WebhookIn(BaseModel):
    url: str = Field(min_length=12, max_length=1000)


class WebhookToggle(BaseModel):
    enabled: bool


@router.get("/integrations/webhook", summary="Workspace webhook status; the URL is never returned (Owner)")
def webhook_status(principal: Principal = Depends(require_owner)):
    with service():
        return webhook_out(webhooks.webhook_status(principal.account_id))


@router.put("/integrations/webhook", summary="Save the workspace webhook; returns the signing secret once (Owner)")
def save_webhook(payload: WebhookIn, principal: Principal = Depends(require_owner)):
    with service():
        secret = webhooks.save_webhook(principal.account_id, payload.url)
        return {**webhook_out(webhooks.webhook_status(principal.account_id)), "signing_secret": secret}


@router.patch("/integrations/webhook", summary="Pause or resume the workspace webhook (Owner)")
def toggle_webhook(payload: WebhookToggle, principal: Principal = Depends(require_owner)):
    with service():
        webhooks.set_webhook_enabled(principal.account_id, payload.enabled)
        return webhook_out(webhooks.webhook_status(principal.account_id))


@router.delete("/integrations/webhook", summary="Remove the workspace webhook (Owner)")
def delete_webhook(principal: Principal = Depends(require_owner)):
    with service():
        webhooks.delete_webhook(principal.account_id)
        return {"configured": False}


class NtfyIn(BaseModel):
    url: str = Field(min_length=10, max_length=300)


def ntfy_out(state):
    out = dict(state)
    for key in ("last_sent", "created_at"):
        if out.get(key):
            out[key] = out[key].isoformat(timespec="seconds")
    return out


@router.get("/integrations/ntfy", summary="Push notification topic status; the topic is never returned (Owner)")
def ntfy_status(principal: Principal = Depends(require_owner)):
    from app import ntfy
    with service():
        return ntfy_out(ntfy.status(principal.account_id))


@router.put("/integrations/ntfy", summary="Save the ntfy push topic for alerts (Owner)")
def save_ntfy(payload: NtfyIn, principal: Principal = Depends(require_owner)):
    from app import ntfy
    with service():
        ntfy.save(principal.account_id, payload.url)
        return ntfy_out(ntfy.status(principal.account_id))


@router.delete("/integrations/ntfy", summary="Remove the ntfy push topic (Owner)")
def delete_ntfy(principal: Principal = Depends(require_owner)):
    from app import ntfy
    with service():
        ntfy.remove(principal.account_id)
        return ntfy_out(ntfy.status(principal.account_id))


@router.post("/integrations/ntfy/test", summary="Send a test push notification now (Owner)")
def test_ntfy(principal: Principal = Depends(require_owner)):
    from app import ntfy
    with service():
        ntfy.send_test(principal.account_id)
        return ntfy_out(ntfy.status(principal.account_id))


@router.post("/integrations/webhook/test", summary="Send a test message to the workspace webhook now (Owner)")
def test_webhook(principal: Principal = Depends(require_owner)):
    try:
        with service():
            webhooks.send_test(principal.account_id)
    except ApiError as exc:
        if exc.status != 400:
            raise
        raise ApiError(502, exc.message) from None
    return webhook_out(webhooks.webhook_status(principal.account_id))


class WeeklyIn(BaseModel):
    enabled: bool
    webhook: bool = True
    telegram: bool = True


def report_out(state):
    return {**state, "last_sent": iso(state["last_sent"]), "next_due": iso(state["next_due"])}


@router.get("/reports/weekly", summary="Weekly exposure report settings and a preview of the last seven days")
def weekly(principal: Principal = Depends(require_principal)):
    with service():
        return report_out(weekly_report.report_state(principal.account_id))


@router.put("/reports/weekly", summary="Switch the weekly report on or off and choose its channels (Owner)")
def save_weekly(payload: WeeklyIn, principal: Principal = Depends(require_owner)):
    with service():
        weekly_report.save_report(principal.account_id, payload.enabled, payload.webhook, payload.telegram)
        return report_out(weekly_report.report_state(principal.account_id))


@router.post("/reports/weekly/send", summary="Send the weekly report now (Owner)")
def send_weekly(principal: Principal = Depends(require_owner)):
    try:
        with service():
            weekly_report.send_now(principal.account_id)
    except ApiError as exc:
        if exc.status != 400 or exc.message == weekly_report.NO_CHANNEL:
            raise
        raise ApiError(502, exc.message) from None
    return report_out(weekly_report.report_state(principal.account_id))
