"""Workspace webhooks: masked alerts and weekly reports POSTed to a customer's own HTTPS endpoint.

Destination policy is the forum feed policy (EXI-002): HTTPS on port 443, every resolved address public, the TCP
connection pinned to a validated address, no redirects. The URL (which often embeds a token, e.g. Slack or Discord)
and the signing secret are stored encrypted and never returned. Every request carries
`X-EXILENS-Signature: sha256=HMAC(secret, "<timestamp>.<body>")` and `X-EXILENS-Timestamp`.
Payloads hold masked indicators only, never raw source text or credentials.
"""
import hashlib
import hmac
import http.client
import ipaddress
import json
import secrets
import socket
import ssl
import time
from contextlib import closing
from datetime import datetime, timezone
from urllib.parse import quote

import requests

from app.collectors.forum_http import forum_destination
from app.db import get_session
from app.models import Asset, Company, Finding, FindingAsset
from app.notification_models import WorkspaceWebhook
from app.platform_settings import cipher
from app.workspaces import member

POLICY = "Use a public HTTPS webhook URL on port 443. All destination addresses must be public."
UNRESOLVED = "Could not resolve the webhook address to a public destination."
UNREACHABLE = "Could not connect to the webhook address."
UNAVAILABLE = "No webhook is configured for this workspace."
RESPONSE_LIMIT = 65_536


def destination(url):
    """Validate a webhook URL against the public-HTTPS policy; return (parsed, host, addresses)."""
    url = (url or "").strip()
    if len(url) > 1000:
        raise ValueError(POLICY)
    try:
        return forum_destination(url)
    except ValueError as exc:
        raise ValueError(UNRESOLVED if str(exc).startswith("Could not resolve") else POLICY) from None


TEAMS_HOSTS = (".logic.azure.com", ".powerplatform.com", ".webhook.office.com")


def teams_card(payload):
    """The same alert as a Microsoft Teams Adaptive Card (Teams Workflows and incoming webhooks)."""
    finding = payload.get("finding") or {}
    facts = [{"title": title, "value": str(finding[key])} for title, key in (
        ("Risk", "risk"), ("Type", "type"), ("Indicator", "indicator"), ("Source", "source"), ("Domain", "domain"))
        if finding.get(key) is not None]
    body = [{"type": "TextBlock", "text": "EXILENS", "weight": "Bolder", "size": "Medium"},
            {"type": "TextBlock", "text": payload.get("text", ""), "wrap": True}]
    if facts:
        body.append({"type": "FactSet", "facts": facts})
    return {"type": "message", "attachments": [{
        "contentType": "application/vnd.microsoft.card.adaptive", "contentUrl": None,
        "content": {"$schema": "http://adaptivecards.io/schemas/adaptive-card.json", "type": "AdaptiveCard",
                    "version": "1.4", "body": body}}]}


def post(url, payload, secret, *, resolve=destination):
    """POST JSON to the validated, pinned address. Raises ValueError unless the endpoint answers 2xx."""
    parsed, host, addresses = resolve(url)
    if host.lower().endswith(TEAMS_HOSTS):
        payload = teams_card(payload)       # Teams accepts Adaptive Cards only
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
    stamp = str(int(time.time()))
    signature = hmac.new(secret.encode(), stamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    headers = {"Content-Type": "application/json", "User-Agent": "EXILENS-Webhook/1.0",
               "X-EXILENS-Timestamp": stamp, "X-EXILENS-Signature": "sha256=" + signature,
               "Content-Length": str(len(body))}
    target = quote(parsed.path or "/", safe="/%:@!$&'()*+,;=-._~")
    if parsed.query:
        target += "?" + quote(parsed.query, safe="/?%:@!$&'()*+,;=-._~")
    context = ssl.create_default_context(cafile=requests.certs.where())
    deadline = time.monotonic() + 5
    for address in addresses:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        family = socket.AF_INET6 if address.version == 6 else socket.AF_INET
        with socket.socket(family, socket.SOCK_STREAM) as raw:
            raw.settimeout(remaining)
            try:
                raw.connect((str(address), 443))
            except OSError:
                continue
            if ipaddress.ip_address(raw.getpeername()[0]) != address:
                raise ValueError(POLICY)
            with context.wrap_socket(raw, server_hostname=host) as tls:
                tls.settimeout(10)
                # The verified socket is supplied directly; http.client never reconnects by hostname.
                with closing(http.client.HTTPSConnection(host, port=443, context=context)) as conn:
                    conn.auto_open = False
                    conn.sock = tls
                    conn.request("POST", target, body=body, headers=headers)
                    with conn.getresponse() as reply:
                        reply.read(RESPONSE_LIMIT)
                        if not 200 <= reply.status < 300:
                            raise ValueError(f"The webhook answered HTTP {reply.status}.")
                        return reply.status
    raise ValueError(UNREACHABLE)


# -- configuration (Owner) -------------------------------------------------------------------------------

def _company(db, account_id, owner=False):
    return member(db, account_id, owner=owner).company_id


def webhook_status(account_id):
    with get_session() as db:
        hook = db.get(WorkspaceWebhook, _company(db, account_id))
        if hook is None:
            return {"configured": False}
        return {"configured": True, "host": hook.host, "enabled": hook.enabled, "last_status": hook.last_status,
                "last_error": hook.last_error, "last_sent": hook.last_sent, "created_at": hook.created_at}


def save_webhook(account_id, url):
    """Store a validated webhook; returns the new signing secret (shown once)."""
    _, host, _ = destination(url)
    box = cipher()
    secret = secrets.token_urlsafe(32)
    with get_session() as db, db.begin():
        company = _company(db, account_id, owner=True)
        hook = db.get(WorkspaceWebhook, company) or WorkspaceWebhook(company_id=company)
        hook.url = box.encrypt(url.strip().encode()).decode()
        hook.secret = box.encrypt(secret.encode()).decode()
        hook.host = host[:253]
        hook.enabled = True
        hook.created_at = datetime.now(timezone.utc)
        hook.last_status = hook.last_error = hook.last_sent = None
        db.add(hook)
    return secret


def set_webhook_enabled(account_id, enabled):
    with get_session() as db, db.begin():
        hook = db.get(WorkspaceWebhook, _company(db, account_id, owner=True))
        if hook is None:
            raise ValueError(UNAVAILABLE)
        hook.enabled = bool(enabled)


def delete_webhook(account_id):
    with get_session() as db, db.begin():
        hook = db.get(WorkspaceWebhook, _company(db, account_id, owner=True))
        if hook is not None:
            db.delete(hook)


def credentials(company_id):
    """(url, secret, created_at) of an enabled webhook, or None."""
    with get_session() as db:
        hook = db.get(WorkspaceWebhook, company_id)
        if hook is None or not hook.enabled:
            return None
        box = cipher()
        return box.decrypt(hook.url.encode()).decode(), box.decrypt(hook.secret.encode()).decode(), hook.created_at


def record(company_id, error=None):
    with get_session() as db, db.begin():
        hook = db.get(WorkspaceWebhook, company_id)
        if hook is not None:
            hook.last_status = "Failed" if error else "Sent"
            hook.last_error = error[:160] if error else None
            if not error:
                hook.last_sent = datetime.now(timezone.utc)


def deliver(company_id, payload, *, sender=None):
    """Send one payload to the workspace webhook and record the outcome; raises ValueError on failure."""
    found = credentials(company_id)
    if found is None:
        raise ValueError(UNAVAILABLE)
    url, secret, _ = found
    try:
        (sender or post)(url, payload, secret)
    except (OSError, ValueError, requests.RequestException) as exc:
        message = str(exc) if isinstance(exc, ValueError) else UNREACHABLE
        record(company_id, message)
        raise ValueError(message) from None
    record(company_id)


def send_test(account_id, *, sender=None):
    with get_session() as db:
        company = _company(db, account_id, owner=True)
        name = db.get(Company, company).name
    text = f"EXILENS test message for {name}. Alerts for this workspace will arrive at this webhook."
    deliver(company, {"event": "test", "text": text, "content": text, "workspace": name}, sender=sender)


def finding_payload(finding_id, kind):
    """Masked description of one finding for an alert."""
    with get_session() as db:
        finding = db.get(Finding, finding_id)
        asset = db.get(Asset, db.get(FindingAsset, finding_id).asset_id)
        company = db.get(Company, asset.company_id).name
    from app.playbooks import steps
    from app.team_alerts import team_of_finding
    next_steps = steps(finding.entity_type)
    team = team_of_finding(finding_id)
    label = {"exposure": "Confirmed or likely exposure", "priority": "High-priority finding"}.get(kind, "Finding")
    text = (f"EXILENS · {company}: {label} #{finding.id} — {finding.risk_level} ({finding.risk_score}/100) "
            f"{finding.entity_type} {finding.entity_masked} via {finding.source_type} on {asset.value}. "
            + (f"Owner team: {team}. " if team else "") + f"First step: {next_steps[0]}")
    return finding.created_at, {
        "event": "finding", "text": text, "content": text, "workspace": company,
        "finding": {"id": finding.id, "kind": kind, "type": finding.entity_type, "indicator": finding.entity_masked,
                    "risk": finding.risk_level, "score": finding.risk_score, "source": finding.source_type,
                    "domain": asset.value, "detected_at": finding.created_at.isoformat(timespec="seconds"),
                    "owner_team": team, "next_steps": next_steps},
    }


def _utc(value):
    return value.replace(tzinfo=timezone.utc) if value is not None and value.tzinfo is None else value


def alert(company_id, finding_id, kind, *, sender=None):
    """Send one finding alert. False (nothing sent) when the finding predates the webhook: adding a webhook never
    replays the workspace's whole history."""
    found = credentials(company_id)
    if found is None:
        raise ValueError(UNAVAILABLE)
    created, payload = finding_payload(finding_id, kind)
    if _utc(created) < _utc(found[2]):
        return False
    deliver(company_id, payload, sender=sender)
    return True
