"""Audit log: who changed what, and when, in a workspace and on the platform.

The API middleware records every successful state-changing request made by a signed-in account (and report
downloads), with the route and its path parameters, for example "Recorded an attribution decision · Finding #12".
Request bodies are never recorded, so no passwords, keys or evidence reach the log. Requests to /platform/... are
platform events (no workspace) and appear in the admin console. Events older than RETENTION_DAYS are pruned.
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select

from app.db import get_session
from app.feature_models import AuditEvent
from app.models import Account

RETENTION_DAYS = 400
# Report downloads are GET requests but are recorded too (who exported workspace data).
AUDITED_DOWNLOADS = ("/reports/export.csv", "/reports/export.pdf", "/reports/stix.json", "/reports/misp.json",
                     "/platform/backup")
LABELS = {
    "POST /assets": "Registered an asset",
    "POST /assets/bulk/apply": "Imported assets",
    "POST /assets/priority-import/apply": "Applied a priority import",
    "PATCH /assets/{asset_id}": "Changed an asset's priority",
    "PUT /assets/{asset_id}/owner": "Changed an asset's owner team",
    "POST /intel/software": "Added a product to the software inventory",
    "DELETE /intel/software/{item_id}": "Removed a product from the software inventory",
    "PUT /intel/misp": "Connected a MISP feed",
    "DELETE /intel/misp": "Disconnected the MISP feed",
    "PUT /intel/discord": "Connected a Discord server",
    "DELETE /intel/discord": "Disconnected the Discord server",
    "POST /assets/{asset_id}/verify": "Verified a domain",
    "DELETE /assets/{asset_id}": "Deleted an asset and its findings",
    "POST /auth/login": "Signed in",
    "POST /auth/login/mfa": "Signed in",
    "POST /auth/google/signup": "Signed in",
    "POST /auth/logout": "Signed out",
    "POST /auth/password": "Changed the password",
    "POST /auth/email/change": "Requested an email change",
    "POST /auth/email/change/confirm": "Changed the email address",
    "POST /auth/mfa/enable": "Turned on two-factor sign-in",
    "POST /auth/mfa/disable": "Turned off two-factor sign-in",
    "POST /auth/mfa/recovery-codes": "Created new recovery codes",
    "POST /findings/{finding_id}/review": "Recorded an attribution decision",
    "POST /findings/{finding_id}/suppression": "Changed recurrence suppression",
    "POST /findings/{finding_id}/advisory": "Requested an advisory analysis",
    "PUT /integrations/jira": "Connected Jira",
    "DELETE /integrations/jira": "Disconnected Jira",
    "DELETE /integrations/telegram": "Disconnected Telegram",
    "PUT /integrations/telegram/bot": "Connected a Telegram bot",
    "POST /integrations/telegram/pairing": "Started Telegram pairing",
    "PUT /integrations/webhook": "Saved the webhook",
    "PATCH /integrations/webhook": "Paused or resumed the webhook",
    "DELETE /integrations/webhook": "Removed the webhook",
    "PUT /integrations/ntfy": "Saved the push notification topic",
    "DELETE /integrations/ntfy": "Removed the push notification topic",
    "POST /investigations": "Opened an investigation",
    "PUT /investigations/{case_id}": "Updated an investigation",
    "POST /investigations/{case_id}/jira": "Sent an investigation to Jira",
    "PUT /reports/weekly": "Changed the weekly report",
    "POST /reports/weekly/send": "Sent the weekly report",
    "GET /reports/export.csv": "Exported findings (CSV)",
    "GET /reports/export.pdf": "Exported a PDF report",
    "GET /reports/stix.json": "Exported findings (STIX 2.1)",
    "GET /reports/misp.json": "Exported findings (MISP)",
    "PUT /settings/ai-budget": "Changed the advisory budget",
    "POST /settings/analysts": "Added an analyst",
    "POST /settings/invitations": "Invited a member",
    "DELETE /settings/invitations/{invitation_id}": "Withdrew an invitation",
    "POST /settings/invitations/{invitation_id}/resend": "Resent an invitation",
    "DELETE /settings/members/{account_id}": "Removed a member",
    "POST /settings/members/{account_id}/require-password-change": "Required a password change",
    "PUT /settings/policies": "Changed a category policy",
    "PUT /settings/profile": "Changed the workspace profile",
    "POST /settings/relations": "Linked assets",
    "PUT /settings/security-policy": "Changed the sign-in security policy",
    "POST /sources": "Saved a scheduled source",
    "POST /sources/leak-dump": "Checked a leak dump",
    "POST /sources/paste-check": "Checked a paste",
    "PATCH /sources/{source_id}": "Paused or resumed a source",
    "POST /sources/{source_id}/check": "Checked a source now",
    "POST /platform/admins": "Added a platform administrator",
    "DELETE /platform/admins/{account_id}": "Removed a platform administrator",
    "DELETE /platform/workspaces/{company_id}": "Deleted a workspace",
    "POST /platform/catalog": "Added a catalog source",
    "POST /platform/catalog/bulk": "Added catalog sources in bulk",
    "PATCH /platform/catalog/{entry_id}": "Paused or resumed a catalog source",
    "DELETE /platform/catalog/{entry_id}": "Removed a catalog source",
    "POST /platform/catalog/{entry_id}/check": "Checked a catalog source now",
    "POST /platform/discovery/run": "Ran Telegram discovery",
    "PUT /platform/settings": "Changed provider settings",
    "POST /platform/settings/test/{provider}": "Tested a provider key",
    "POST /platform/suggestions/{suggestion_id}": "Decided on a discovered channel",
    "GET /platform/backup": "Downloaded an encrypted backup",
    "POST /platform/backup/offsite": "Uploaded a backup to off-site storage",
    "PUT /platform/darkweb": "Changed dark-web sources",
    "PUT /platform/intel-sources": "Changed intelligence sources",
    "POST /platform/darkweb/run/{source}": "Requested a dark-web collection",
    "POST /auth/register": "Created the workspace",
    "POST /auth/invitation/accept": "Joined the workspace",
    "POST /auth/email/verify": "Verified the email address",
    "POST /auth/mfa/setup": "Started two-factor setup",
    "POST /settings/demo": "Changed the demo data",
    "POST /integrations/jira/test": "Sent a Jira test issue",
    "POST /integrations/telegram/test": "Sent a Telegram test message",
    "POST /integrations/webhook/test": "Sent a webhook test message",
    "POST /integrations/ntfy/test": "Sent a push notification test",
    "POST /attack-surface/lookalikes/{lookalike_id}/takedown": "Prepared a takedown request",
    "POST /findings/{finding_id}/takedown": "Prepared a takedown request",
}
# Requests that change nothing (previews, resends) are not recorded.
SKIPPED = {"POST /assets/bulk/preview", "POST /assets/priority-import/preview", "POST /auth/email/resend",
           "POST /integrations/jira/test/verify", "POST /investigations/{case_id}/jira/verify"}
TARGETS = {"finding_id": "Finding #{}", "asset_id": "Asset #{}", "case_id": "Investigation #{}",
           "account_id": "Account #{}", "invitation_id": "Invitation #{}", "source_id": "Source #{}",
           "entry_id": "Catalog source #{}", "suggestion_id": "Suggestion #{}", "provider": "{}",
           "lookalike_id": "Look-alike #{}", "item_id": "Software #{}", "company_id": "Workspace #{}"}


def describe(method, route, params):
    """(action, target) for an API request; unknown routes keep their method and path template."""
    route = route.removeprefix("/api/v1")
    key = f"{method} {route}"
    action = LABELS.get(key, key)
    target = ", ".join(TARGETS[name].format(value) for name, value in sorted((params or {}).items()) if name in TARGETS)
    return action[:80], target[:160]


def record(company_id, actor_id, action, target=""):
    with get_session() as db, db.begin():
        db.add(AuditEvent(company_id=company_id, actor_id=actor_id, action=action[:80], target=target[:160]))


def record_request(principal, method, route, params):
    if f"{method} {route.removeprefix('/api/v1')}" in SKIPPED:
        return
    action, target = describe(method, route, params)
    platform = route.removeprefix("/api/v1").startswith("/platform/")
    record(None if platform else principal.company_id, principal.account_id, action, target)


def failed_sign_in(email):
    """Record a failed password sign-in for an existing account (unknown addresses are not recorded)."""
    with get_session() as db:
        account = db.scalar(select(Account).where(Account.email == (email or "").strip().lower()))
        if account is None or account.role == "Removed":
            return
        company_id, account_id = account.company_id, account.id
    record(company_id, account_id, "Failed sign-in attempt")


def events(company_id, *, limit=200):
    """Newest first: [{id, at, actor, action, target}] for a workspace, or platform events when company_id is None."""
    with get_session() as db:
        where = AuditEvent.company_id.is_(None) if company_id is None else AuditEvent.company_id == company_id
        rows = db.execute(select(AuditEvent, Account.email).outerjoin(Account, Account.id == AuditEvent.actor_id)
                          .where(where).order_by(AuditEvent.id.desc()).limit(limit)).all()
    return [{"id": event.id, "at": event.created_at.isoformat(timespec="seconds"), "actor": email,
             "action": event.action, "target": event.target} for event, email in rows]


def prune(now=None):
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=RETENTION_DAYS)
    with get_session() as db, db.begin():
        return db.execute(delete(AuditEvent).where(AuditEvent.created_at < cutoff)).rowcount
