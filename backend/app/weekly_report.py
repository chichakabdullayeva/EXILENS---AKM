"""Weekly exposure report: a masked summary of the last seven days, sent every Monday 06:00 UTC to the workspace's
webhook and/or Telegram destination. Built from the same findings as the dashboard; demo findings are excluded."""
import os
import time
from collections import Counter
from datetime import datetime, timedelta, timezone

import requests
from sqlalchemy import func, select, update

from app import webhooks
from app.db import get_session
from app.models import Asset, Case, Company, Finding, FindingAsset
from app.notification_models import WeeklyReport, WorkspaceWebhook
from app.workspaces import member

WEEK = 7 * 86400
SEND_HOUR = 6  # Monday 06:00 UTC
NO_CHANNEL = "Connect a webhook or Telegram to receive the weekly report."
CHANNELS = ("webhook", "telegram")


def next_due(after):
    """The first Monday 06:00 UTC strictly after the epoch second `after`."""
    moment = datetime.fromtimestamp(after, timezone.utc)
    monday = (moment - timedelta(days=moment.weekday())).replace(hour=SEND_HOUR, minute=0, second=0, microsecond=0)
    if monday <= moment:
        monday += timedelta(days=7)
    return int(monday.timestamp())


def summary(company_id, now=None):
    """Masked figures for the seven days before `now`."""
    now = time.time() if now is None else now  # not rounded: findings of the current second count
    start = datetime.fromtimestamp(now - WEEK, timezone.utc)
    end = datetime.fromtimestamp(now, timezone.utc)
    with get_session() as db:
        company = db.get(Company, company_id).name
        rows = db.execute(
            select(Finding.id, Finding.risk_level, Finding.risk_score, Finding.entity_type, Finding.entity_masked,
                   Finding.source_type)
            .join(FindingAsset, FindingAsset.finding_id == Finding.id).join(Asset, Asset.id == FindingAsset.asset_id)
            .where(Asset.company_id == company_id, Finding.created_at >= start, Finding.created_at < end,
                   ~Finding.source_url.startswith("demo://"))
            .order_by(Finding.risk_score.desc(), Finding.id.desc())).all()
        domains = db.scalar(select(func.count()).select_from(Asset).where(
            Asset.company_id == company_id, Asset.kind == "Domain", Asset.verified_at.is_not(None)))
        cases = db.scalar(select(func.count()).select_from(Case).where(
            Case.company_id == company_id, Case.status.in_(("Open", "Investigating"))))
    risks = Counter(row.risk_level for row in rows)
    return {
        "workspace": company,
        "period_start": start.date().isoformat(),
        "period_end": end.date().isoformat(),
        "new_findings": len(rows),
        "risk": {level: risks.get(level, 0) for level in ("HIGH", "MEDIUM", "LOW")},
        "credentials": sum(1 for row in rows if row.entity_type in ("credential_pair", "registered_secret")),
        "sources": dict(Counter(row.source_type for row in rows).most_common(5)),
        "top": [{"id": row.id, "type": row.entity_type, "indicator": row.entity_masked, "risk": row.risk_level,
                 "score": row.risk_score, "source": row.source_type} for row in rows if row.risk_level == "HIGH"][:5],
        "verified_domains": domains,
        "open_investigations": cases,
    }


def render(report):
    lines = [
        f"EXILENS weekly exposure report · {report['workspace']}",
        f"{report['period_start']} – {report['period_end']} (UTC)",
        "",
        f"New findings: {report['new_findings']} (HIGH {report['risk']['HIGH']}, MEDIUM {report['risk']['MEDIUM']}, "
        f"LOW {report['risk']['LOW']})",
        f"Leaked credentials: {report['credentials']}",
        f"Open investigations: {report['open_investigations']} · Verified domains: {report['verified_domains']}",
    ]
    if report["sources"]:
        lines.append("Sources: " + ", ".join(f"{name} {count}" for name, count in report["sources"].items()))
    if report["top"]:
        lines += ["", "Highest risk:"]
        lines += [f"• #{item['id']} {item['type']} {item['indicator']} ({item['source']}, {item['score']}/100)"
                  for item in report["top"]]
    elif not report["new_findings"]:
        lines += ["", "No new findings this week."]
    return "\n".join(lines)


def _telegram_route(company_id):
    from app.telegram_bot import resolve_telegram_alert
    from app.workspace_monitoring import BOT_TOKEN_ENV, with_workspace_monitoring
    routes = with_workspace_monitoring({}, telegram_enabled=bool(os.getenv(BOT_TOKEN_ENV)))["notifications"]
    settings = routes.get(str(company_id), {}).get("telegram")
    return resolve_telegram_alert(company_id, settings) if settings else None


def channels_for(company_id, report_settings):
    available = []
    if report_settings.webhook and webhooks.credentials(company_id) is not None:
        available.append("webhook")
    if report_settings.telegram and _telegram_route(company_id) is not None:
        available.append("telegram")
    return available


def deliver(company_id, report_settings, now, *, sender=None, telegram=None):
    """Send the report to every available channel; return (status, error)."""
    from app.dispatch import send
    telegram = telegram or (lambda settings, text: send("telegram", settings, text, f"weekly-{company_id}-{now}"))
    report = summary(company_id, now)
    text = render(report)
    channels = channels_for(company_id, report_settings)
    if not channels:
        return "Failed", NO_CHANNEL
    errors = []
    for channel in channels:
        try:
            if channel == "webhook":
                webhooks.deliver(company_id, {"event": "weekly_report", "text": text, "content": text[:2000],
                                              "workspace": report["workspace"], "report": report}, sender=sender)
            else:
                telegram(_telegram_route(company_id), text)
        except (OSError, ValueError, KeyError, requests.RequestException) as exc:
            errors.append(f"{channel}: {exc if isinstance(exc, ValueError) else type(exc).__name__}")
    if not errors:
        return "Sent", None
    return ("Partial" if len(errors) < len(channels) else "Failed"), "; ".join(errors)[:160]


def _record(company_id, status, error):
    with get_session() as db, db.begin():
        row = db.get(WeeklyReport, company_id)
        row.last_status, row.last_error = status, error


def run_weekly_reports(now=None, **senders):
    """Worker job: send every report that is due. A conditional update makes one worker own each send."""
    now = int(time.time()) if now is None else now
    with get_session() as db:
        due = [(row.company_id, row.last_sent) for row in db.scalars(select(WeeklyReport).where(
            WeeklyReport.enabled.is_(True))).all()
            if now >= next_due(max(row.last_sent, row.enabled_at))]
    results = []
    for company_id, last_sent in due:
        with get_session() as db, db.begin():
            claimed = db.execute(update(WeeklyReport).where(
                WeeklyReport.company_id == company_id, WeeklyReport.last_sent == last_sent)
                .values(last_sent=now)).rowcount
        if not claimed:
            continue
        with get_session() as db:
            settings = db.get(WeeklyReport, company_id)
        status, error = deliver(company_id, settings, now, **senders)
        _record(company_id, status, error)
        results.append((company_id, "weekly_report", status, error or 0))
    return results


# -- API helpers ---------------------------------------------------------------------------------------------

def report_state(account_id, now=None):
    now = int(time.time()) if now is None else now
    with get_session() as db:
        company = member(db, account_id).company_id
        row = db.get(WeeklyReport, company)
        hook = db.get(WorkspaceWebhook, company)
    settings = row or WeeklyReport(company_id=company, enabled=False, webhook=True, telegram=True, enabled_at=0,
                                   last_sent=0)
    return {
        "enabled": bool(settings.enabled),
        "webhook": bool(settings.webhook),
        "telegram": bool(settings.telegram),
        "available": {"webhook": bool(hook and hook.enabled), "telegram": _telegram_route(company) is not None},
        "last_sent": settings.last_sent or None,
        "last_status": settings.last_status,
        "last_error": settings.last_error,
        "next_due": next_due(max(settings.last_sent or 0, settings.enabled_at or 0, now)) if settings.enabled else None,
        "preview": summary(company),
    }


def save_report(account_id, enabled, webhook, telegram, now=None):
    now = int(time.time()) if now is None else now
    with get_session() as db, db.begin():
        company = member(db, account_id, owner=True).company_id
        row = db.get(WeeklyReport, company) or WeeklyReport(company_id=company, last_sent=0, enabled_at=0)
        if enabled and not row.enabled:
            row.enabled_at = now
        row.enabled, row.webhook, row.telegram = bool(enabled), bool(webhook), bool(telegram)
        db.add(row)


def send_now(account_id, now=None, **senders):
    """Send the report immediately (Owner). The next scheduled one follows the next Monday."""
    now = int(time.time()) if now is None else now
    with get_session() as db, db.begin():
        company = member(db, account_id, owner=True).company_id
        row = db.get(WeeklyReport, company)
        if row is None:
            row = WeeklyReport(company_id=company, enabled=False, webhook=True, telegram=True, enabled_at=0,
                               last_sent=0)
            db.add(row)
            db.flush()
        settings = WeeklyReport(company_id=company, webhook=row.webhook, telegram=row.telegram)
    status, error = deliver(company, settings, now, **senders)
    with get_session() as db, db.begin():
        row = db.get(WeeklyReport, company)
        row.last_status, row.last_error = status, error
        if status != "Failed":
            row.last_sent = now
    if status == "Failed":
        raise ValueError(error if error == NO_CHANNEL else "The weekly report could not be delivered.")
    return status
