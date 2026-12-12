"""Push notifications through ntfy (https://ntfy.sh or a self-hosted server): alerts on phones and desktops.

An Owner saves a topic URL such as https://ntfy.sh/exilens-k3Jd9…; anyone who knows the topic can read it, so the UI
suggests a long random topic and the URL is stored encrypted and never returned. Messages carry masked indicators
only. Delivery uses the webhook destination policy: public HTTPS on port 443, the connection pinned to a validated
address, no redirects. Findings detected before the topic was saved are not replayed.
"""
import re
from datetime import datetime, timezone
from urllib.parse import urlsplit

from app.db import get_session
from app.feature_models import WorkspaceNtfy
from app.platform_settings import cipher
from app.webhooks import destination, post
from app.workspaces import member

TOPIC = re.compile(r"[A-Za-z0-9_-]{6,64}")
POLICY = "Enter an ntfy topic address such as https://ntfy.sh/your-private-topic (letters, digits, - and _)."
UNAVAILABLE = "No push notification topic is configured for this workspace."


def parse(url):
    """(server origin, topic) of a valid topic URL, else ValueError."""
    url = (url or "").strip()
    parts = urlsplit(url)
    topic = parts.path.strip("/")
    if parts.scheme != "https" or not parts.hostname or parts.query or parts.fragment or not TOPIC.fullmatch(topic):
        raise ValueError(POLICY)
    destination(f"https://{parts.hostname}/")             # public HTTPS destination (the webhook policy)
    return f"https://{parts.hostname}", topic


def status(account_id):
    with get_session() as db:
        row = db.get(WorkspaceNtfy, member(db, account_id).company_id)
        if row is None:
            return {"configured": False}
        return {"configured": True, "host": row.host, "enabled": row.enabled, "last_status": row.last_status,
                "last_error": row.last_error, "last_sent": row.last_sent, "created_at": row.created_at}


def save(account_id, url):
    origin, _ = parse(url)
    with get_session() as db, db.begin():
        company = member(db, account_id, owner=True).company_id
        row = db.get(WorkspaceNtfy, company) or WorkspaceNtfy(company_id=company)
        row.url = cipher().encrypt(url.strip().encode()).decode()
        row.host = urlsplit(origin).hostname[:253]
        row.enabled, row.created_at = True, datetime.now(timezone.utc)
        row.last_status = row.last_error = row.last_sent = None
        db.add(row)


def remove(account_id):
    with get_session() as db, db.begin():
        row = db.get(WorkspaceNtfy, member(db, account_id, owner=True).company_id)
        if row is not None:
            db.delete(row)


def configured(db, company_id):
    row = db.get(WorkspaceNtfy, company_id)
    return row is not None and row.enabled


def _credentials(company_id):
    with get_session() as db:
        row = db.get(WorkspaceNtfy, company_id)
        if row is None or not row.enabled:
            return None
        return cipher().decrypt(row.url.encode()).decode(), row.created_at


def _record(company_id, error=None):
    with get_session() as db, db.begin():
        row = db.get(WorkspaceNtfy, company_id)
        if row is not None:
            row.last_status, row.last_error = ("Failed", error[:160]) if error else ("Sent", None)
            if not error:
                row.last_sent = datetime.now(timezone.utc)


def publish(company_id, title, message, *, priority=4, click=None, sender=None):
    """Send one notification; raises ValueError when it was not accepted."""
    found = _credentials(company_id)
    if found is None:
        raise ValueError(UNAVAILABLE)
    origin, topic = parse(found[0])
    body = {"topic": topic, "title": title[:120], "message": message[:3000], "priority": priority,
            "tags": ["rotating_light" if priority >= 4 else "information_source"]}
    if click:
        body["click"] = click
    try:
        (sender or post)(origin + "/", body, "ntfy")
    except (OSError, ValueError) as exc:
        _record(company_id, str(exc) if isinstance(exc, ValueError) else "Could not connect to the ntfy server.")
        raise ValueError(str(exc) if isinstance(exc, ValueError) else "Could not connect to the ntfy server.") from None
    _record(company_id)


def send_test(account_id, *, sender=None):
    with get_session() as db:
        company = member(db, account_id, owner=True).company_id
    publish(company, "EXILENS test", "Alerts for this workspace will arrive here.", priority=3, sender=sender)


def _utc(value):
    return value.replace(tzinfo=timezone.utc) if value is not None and value.tzinfo is None else value


def alert(company_id, finding_id, kind, *, sender=None):
    """Push one finding alert; False when the finding predates the topic (history is never replayed)."""
    from app import mailer
    from app.webhooks import finding_payload
    found = _credentials(company_id)
    if found is None:
        raise ValueError(UNAVAILABLE)
    created, payload = finding_payload(finding_id, kind)
    if _utc(created) < _utc(found[1]):
        return False
    site = mailer.public_url()
    publish(company_id, f"EXILENS: {payload['finding']['risk']} {payload['finding']['type']}", payload["text"],
            priority=5 if kind == "exposure" else 4,
            click=f"{site}/findings?id={finding_id}" if site else None, sender=sender)
    return True
