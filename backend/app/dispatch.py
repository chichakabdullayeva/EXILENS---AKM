"""Durable, per-company delivery of masked alerts. Destinations come from operator configuration."""
import os
import smtplib
import ssl
import time
from email.message import EmailMessage

import requests
from sqlalchemy import select, update

from app.collectors.feeds import https_url
from app.context import notification_kind
from app.db import get_session
from app.models import Asset, Delivery, Finding, FindingAsset
from app.playbooks import steps
from app.team_alerts import team_of_finding
from app.telegram_bot import resolve_telegram_alert
from app.webhooks import alert as webhook_alert


def send(channel, settings, message, key):
    if channel == "email":
        mail = EmailMessage()
        mail["From"], mail["To"] = settings["from"], settings["to"]
        mail["Subject"] = "EXILENS high-risk finding"
        mail.set_content(message)
        with smtplib.SMTP_SSL(settings["host"], settings.get("port", 465), timeout=10,
                             context=ssl.create_default_context()) as smtp:
            if settings.get("user"):
                smtp.login(settings["user"], os.environ[settings["password_env"]])
            smtp.send_message(mail)
        return
    if channel == "telegram":
        token = settings.get("token") or os.environ[settings["token_env"]]
        url = "https://api.telegram.org/bot" + token + "/sendMessage"
        data = {"text": message, "chat_id": settings["chat"]}
    else:
        url = https_url(os.environ[settings["url_env"]])
        data = {"text": message, "id": key}
    response = requests.post(url, json=data, timeout=10, allow_redirects=False)
    if not 200 <= response.status_code < 300:
        raise ValueError(f"Delivery HTTP {response.status_code}")
    if channel == "telegram":
        payload = response.json()
        if not isinstance(payload, dict) or payload.get("ok") is not True:
            raise ValueError("Telegram did not accept the alert.")


def deliver(company_id, routes, now=None, *, finding_id=None):
    now = int(time.time()) if now is None else now
    with get_session() as db:
        query = (select(Delivery.finding_id, Delivery.channel, Finding.entity_masked, Finding.entity_type)
                 .join(Finding, Finding.id == Delivery.finding_id)
                 .join(FindingAsset, FindingAsset.finding_id == Finding.id)
                 .join(Asset, Asset.id == FindingAsset.asset_id)
                 .where(Asset.company_id == company_id, Delivery.channel.in_(list(routes)),
                        Delivery.status.in_(("Pending", "Sending")), Delivery.due <= now)
                 .order_by(Delivery.due, Delivery.finding_id).limit(100))
        if finding_id is not None:
            query = query.where(Delivery.finding_id == finding_id)
        items = db.execute(query).all()
    sent = 0
    for fid, channel, masked, entity_type in items:
        condition = (Delivery.finding_id == fid, Delivery.channel == channel)
        with get_session() as db, db.begin():
            claimed = db.execute(update(Delivery).where(*condition, Delivery.due <= now,
                                 Delivery.status.in_(("Pending", "Sending"))).values(
                                     status="Sending", due=now+120, attempts=Delivery.attempts+1)).rowcount
            if not claimed:
                continue
            finding = db.get(Finding, fid)
            asset = db.get(Asset, db.get(FindingAsset, fid).asset_id)
            kind = notification_kind(db, finding, asset)
            attempts = db.get(Delivery, (fid, channel)).attempts
        status, due = "Suppressed", 0
        if kind is not None:
            try:
                settings = routes[channel]
                if channel == "webhook" and settings.get("workspace_webhook"):
                    # The workspace's own webhook (Settings -> Integrations); findings older than it stay Suppressed.
                    delivered = webhook_alert(company_id, fid, kind)
                elif channel == "ntfy":
                    from app.ntfy import alert as ntfy_alert
                    delivered = ntfy_alert(company_id, fid, kind)
                elif channel == "team":
                    from app.team_alerts import alert as team_alert
                    delivered = team_alert(company_id, fid, kind)
                else:
                    if channel == "telegram":
                        settings = resolve_telegram_alert(company_id, settings)
                        if settings is None:
                            raise ValueError("Telegram connection is unavailable.")
                    first_step = steps(entity_type)[0]
                    team = team_of_finding(fid)
                    owner_line = f"\nOwner team: {team}" if team else ""
                    send(channel, settings, f"EXILENS {kind} finding #{fid}: {masked}{owner_line}\nFirst step: {first_step}",
                         f"{fid}-{channel}")
                    delivered = True
                if delivered:
                    status = "Sent"
                    sent += 1
            except (OSError, ValueError, KeyError, requests.RequestException):
                status, due = "Pending", now + min(3600, 30 * 2 ** min(7, attempts))
        with get_session() as db, db.begin():
            db.execute(update(Delivery).where(*condition, Delivery.attempts == attempts).values(status=status, due=due))
    return sent


def suppress_unrouted(notifications):
    """Settle waiting alerts on channels that have no destination for their workspace.

    Every eligible finding queues a delivery per channel, but a channel is only dispatched when the workspace (or the
    operator configuration) gives it a destination. Without this step such deliveries stayed Pending forever and
    showed as alerts waiting to be sent. They are recorded as Suppressed instead, the same state as findings detected
    before a workspace webhook was saved; a channel configured later receives alerts for new findings.
    Returns the number of deliveries settled.
    """
    settled = 0
    with get_session() as db, db.begin():
        pairs = db.execute(select(Asset.company_id, Delivery.channel).distinct()
                           .join(FindingAsset, FindingAsset.finding_id == Delivery.finding_id)
                           .join(Asset, Asset.id == FindingAsset.asset_id)
                           .where(Delivery.status == "Pending")).all()
        for company, channel in pairs:
            if channel in notifications.get(str(company), {}):
                continue
            findings = (select(FindingAsset.finding_id).join(Asset, Asset.id == FindingAsset.asset_id)
                        .where(Asset.company_id == company))
            settled += db.execute(update(Delivery).where(Delivery.channel == channel, Delivery.status == "Pending",
                                                         Delivery.finding_id.in_(findings))
                                  .values(status="Suppressed", due=0)).rowcount
    return settled
