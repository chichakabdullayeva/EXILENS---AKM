"""Operations watch: tell the platform administrators when the worker stops or an automatic check keeps failing.

A stopped worker cannot report itself, so the web service runs this watch in a background thread (one instance acts
at a time, under a lease). The worker marks a heartbeat on every cycle; when the heartbeat is older than
STALE_AFTER, the administrators get one "worker stopped" alert, and one "running again" alert when it recovers.
A job that fails FAILING_AFTER times in a row is reported once, until it succeeds again.

Alerts go by email (Resend, to every platform administrator) and to the Telegram chat connected to each
administrator's own workspace. For an outage of the whole platform, set an external heartbeat URL (for example a
Healthchecks.io check): the worker requests it on every cycle and that service alerts when the requests stop.
"""
import logging
import os
import threading
import time
from datetime import datetime, timezone

import requests
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.db import get_session
from app.feature_models import JobError, OpsAlert
from app.leases import claim, release
from app.models import MonitorState

log = logging.getLogger("exilens.operations")
HEARTBEAT_KEY = "ops:worker-heartbeat"
WATCH_KEY = "ops:watch"
STOPPED_KEY = "worker-stopped"
STALE_AFTER = 30 * 60
FAILING_AFTER = 3
WATCH_INTERVAL = 300
SWITCH_ENV = "EXILENS_OPS_WATCH"


def ping_url():
    from app import platform_settings as ps
    url = ps.get("worker_ping_url").strip()
    return url if url.startswith("https://") and len(url) <= 300 else ""


def heartbeat(now=None, *, get=None):
    """Called by the worker on every cycle: record the heartbeat and request the external heartbeat URL."""
    now = int(now or time.time())
    with get_session() as db, db.begin():
        insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
        db.execute(insert(MonitorState).values(key=HEARTBEAT_KEY, last_run=now)
                   .on_conflict_do_update(index_elements=["key"], set_={"last_run": now}))
    url = ping_url()
    if url:
        try:
            (get or requests.get)(url, timeout=5, allow_redirects=False)
        except Exception as exc:  # noqa: BLE001 - a missed ping is reported by the external service itself
            log.warning("Heartbeat URL unreachable: %s", type(exc).__name__)


def last_seen(db):
    """Epoch seconds of the worker's last activity (heartbeat or any job), 0 when it never ran."""
    return int(db.scalar(select(func.max(MonitorState.last_run)).where(MonitorState.key != WATCH_KEY)) or 0)


def admin_recipients(db):
    """(emails, company ids) of every platform administrator."""
    from app.auto_monitoring import platform_admins
    from app.models import Account
    from app.platform_models import PlatformAdmin
    accounts = db.scalars(select(Account).where(Account.role != "Removed", (Account.email.in_(platform_admins())) | (
        Account.id.in_(select(PlatformAdmin.account_id))))).all()
    return sorted({a.email for a in accounts} | platform_admins()), sorted({a.company_id for a in accounts})


def telegram_route(db, company_id):
    """Telegram settings for a workspace's connected chat (its own bot or the paired EXILENS bot), or None."""
    from app.models import WorkspaceTelegram, WorkspaceTelegramBot
    from app.telegram_bot import bot_settings
    from app.workspace_monitoring import BOT_TOKEN_ENV
    bot = db.get(WorkspaceTelegramBot, company_id)
    if bot is not None and bot.chat and bot.credential:
        return bot_settings(bot)
    paired = db.get(WorkspaceTelegram, company_id)
    if paired is not None and os.getenv(BOT_TOKEN_ENV):
        return {"token_env": BOT_TOKEN_ENV, "chat": paired.chat}
    return None


def notify_admins(subject, text, *, mail=None, telegram=None):
    """Send one operations message to every administrator; return how many deliveries succeeded."""
    from app import mailer
    from app.dispatch import send
    with get_session() as db:
        emails, companies = admin_recipients(db)
        routes = [route for route in (telegram_route(db, company) for company in companies) if route]
    sent = 0
    for address in emails:
        try:
            (mail or mailer.send)(address, subject, text)
            sent += 1
        except ValueError:
            pass                                     # email not configured, or the send failed
    for route in routes:
        try:
            (telegram or send)("telegram", route, f"{subject}\n{text}", f"ops-{int(time.time())}")
            sent += 1
        except (OSError, ValueError, KeyError, requests.RequestException):
            pass
    return sent


def _alerted(db, key):
    return db.get(OpsAlert, key) is not None


def check(now=None, *, mail=None, telegram=None):
    """One watch cycle (under a lease). Returns the list of alerts sent, for logs and tests."""
    now = int(now or time.time())
    lease = claim(WATCH_KEY, WATCH_INTERVAL, now)
    if lease is None:
        return []
    sent = []
    try:
        with get_session() as db:
            seen = last_seen(db)
            stopped = _alerted(db, STOPPED_KEY)
            failing = {key: failures for key, failures in db.execute(
                select(MonitorState.key, MonitorState.failures).where(
                    MonitorState.failures >= FAILING_AFTER, MonitorState.key != WATCH_KEY)).all()}
            reasons = dict(db.execute(select(JobError.key, JobError.error).where(JobError.key.in_(failing))).all())
            reported = set(db.scalars(select(OpsAlert.key).where(OpsAlert.key.like("failing:%"))))
        stamp = datetime.fromtimestamp(seen, timezone.utc).strftime("%Y-%m-%d %H:%M UTC") if seen else "never"
        if seen and now - seen > STALE_AFTER and not stopped:
            minutes = (now - seen) // 60
            notify_admins("EXILENS worker stopped",
                          f"The worker has not run for {minutes} minutes (last activity {stamp}). Collection and "
                          "alert delivery are paused until it runs again. Check the worker service and its logs.",
                          mail=mail, telegram=telegram)
            _mark(STOPPED_KEY, True)
            sent.append("worker stopped")
        elif stopped and seen and now - seen <= STALE_AFTER:
            notify_admins("EXILENS worker is running again", f"The worker is active again (last activity {stamp}).",
                          mail=mail, telegram=telegram)
            _mark(STOPPED_KEY, False)
            sent.append("worker recovered")
        new = sorted(key for key in failing if f"failing:{key}" not in reported)
        if new:
            lines = "\n".join(f"- {key}: {failing[key]} failures in a row"
                               + (f" ({reasons[key]})" if reasons.get(key) else "") for key in new)
            notify_admins("EXILENS automatic check failing",
                          f"These automatic checks keep failing:\n{lines}\nThe admin console shows the latest reason; "
                          "the checks are retried with back-off.", mail=mail, telegram=telegram)
            for key in new:
                _mark(f"failing:{key}", True)
            sent.append(f"failing: {', '.join(new)}")
        for key in reported - {f"failing:{k}" for k in failing}:
            _mark(key, False)                        # recovered: report it again if it starts failing later
        sent += _overdue(now, mail=mail, telegram=telegram)
        from app.audit import prune
        prune()
        from app import source_health
        source_health.prune()
    finally:
        release(WATCH_KEY, lease, True, now)
    return sent


def _overdue(now, *, mail=None, telegram=None):
    """Alert once when a scheduled check stops producing successful runs (or runs far too long); clear on recovery."""
    from app import source_health
    try:
        late = {row["key"]: row for row in source_health.overdue_jobs(now)}
    except Exception as exc:  # noqa: BLE001 - the watch itself must keep running
        log.warning("Source health unavailable: %s", type(exc).__name__)
        return []
    with get_session() as db:
        reported = {key.removeprefix("overdue:") for key in db.scalars(
            select(OpsAlert.key).where(OpsAlert.key.like("overdue:%")))}
    new = sorted(set(late) - reported)
    sent = []
    if new:
        lines = "\n".join(f"- {late[key]['label']}: {late[key]['state'].lower()}" for key in new)
        notify_admins("EXILENS automatic check overdue",
                      f"These scheduled checks have not completed on time:\n{lines}\nThe admin console shows source "
                      "health; a running process alone does not mean a source works.", mail=mail, telegram=telegram)
        for key in new:
            _mark(f"overdue:{key}", True)
        sent.append(f"overdue: {', '.join(new)}")
    for key in reported - set(late):
        _mark(f"overdue:{key}", False)
    return sent


def _mark(key, on):
    with get_session() as db, db.begin():
        if on:
            db.merge(OpsAlert(key=key[:96]))
        else:
            db.execute(delete(OpsAlert).where(OpsAlert.key == key[:96]))


def start_watch(interval=WATCH_INTERVAL):
    """Start the background watch in the web process (EXILENS_OPS_WATCH=0 disables it). Returns a stop event."""
    if os.getenv(SWITCH_ENV, "1") == "0":
        return None
    stop = threading.Event()

    def loop():
        while not stop.wait(interval):
            try:
                for alert in check():
                    log.warning("Operations alert sent: %s", alert)
            except Exception:  # noqa: BLE001 - the watch must never stop the web service
                log.exception("Operations watch failed")

    threading.Thread(target=loop, name="exilens-ops-watch", daemon=True).start()
    return stop


def failing_jobs(db):
    """Automatic jobs that failed at least once in a row, with their latest reason (worst first)."""
    rows = db.execute(select(MonitorState.key, MonitorState.failures, JobError.error, JobError.failed_at)
                      .outerjoin(JobError, JobError.key == MonitorState.key)
                      .where(MonitorState.failures > 0, MonitorState.key != WATCH_KEY)
                      .order_by(MonitorState.failures.desc()).limit(20)).all()
    return [{"key": key, "failures": failures, "error": error,
             "failed_at": failed_at.isoformat(timespec="seconds") if failed_at else None}
            for key, failures, error, failed_at in rows]


def status():
    """What the admin console shows about operations alerts (no secrets)."""
    from app import mailer
    with get_session() as db:
        emails, companies = admin_recipients(db)
        chats = sum(1 for company in companies if telegram_route(db, company))
        seen = last_seen(db)
        stopped = _alerted(db, STOPPED_KEY)
        failing = len(set(db.scalars(select(OpsAlert.key).where(OpsAlert.key.like("failing:%")))))
        jobs = failing_jobs(db)
    return {"watch": os.getenv(SWITCH_ENV, "1") != "0", "email_recipients": len(emails) if mailer.configured() else 0,
            "telegram_chats": chats, "heartbeat_url": bool(ping_url()), "worker_stopped": stopped,
            "failing_checks": failing, "failing_jobs": jobs,
            "worker_last_seen": datetime.fromtimestamp(seen, timezone.utc).isoformat(timespec="seconds") if seen else None}
