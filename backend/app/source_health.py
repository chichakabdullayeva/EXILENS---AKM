"""Source health: is every automatic check actually producing successful runs on schedule?

A running process is not evidence that a source works. Health is computed from what each scheduled job did:

* every finished run is recorded (`source_health_events`: job, outcome, duration, error class), kept RETENTION_DAYS;
* `monitor_state` gives the last success, the consecutive failures, the retry back-off and the active lease.

Per job the state is, in order of precedence: **Failing** (FAILING_AFTER or more failures in a row), **Overdue** (no
success for more than twice its interval plus a grace period, and not merely backing off), **Long-running** (its lease
has been held for more than LONG_RUNNING seconds), **Degraded** (failed recently or hit a provider rate limit in the
last 24 hours), **Waiting** (scheduled but never run yet) and **Healthy**. A source (a group of jobs, for example every
catalog channel) takes its worst job's state. Alert deliveries that keep failing are reported as the dead-letter
backlog. The operations watch (app.operations) alerts administrators about failing and overdue checks.
"""
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select

from app.db import get_session
from app.intel_models import SourceHealthEvent
from app.models import Delivery, MonitorState

RETENTION_DAYS = 14
FAILING_AFTER = 3
GRACE = 600
LONG_RUNNING = 1800
LEASE_SECONDS = 3600
DEAD_AFTER = 8          # delivery attempts after which an alert counts as dead-lettered
ORDER = ("Failing", "Overdue", "Long-running", "Degraded", "Waiting", "Healthy")
SOURCE_NAMES = {"catalog": "Platform catalog (Telegram, forums)", "certificate": "Certificate Transparency",
                "breach": "Known data breaches", "ransomware": "Ransomware leak sites (RansomLook)",
                "email-security": "Email security", "subdomains": "Subdomain inventory", "typosquat": "Look-alike domains",
                "github": "GitHub code search", "gists": "Public GitHub gists", "brave": "Brave site search",
                "telegram-discovery": "Telegram discovery", "telegram-global": "Telegram global search",
                "ransomware-live": "Ransomware.live", "onion-pages": "Reviewed onion pages", "backup": "Off-site backup",
                "correlation": "Exposure correlation"}


def source_of(key):
    """'auto:catalog:12' → 'catalog', 'auto:gists' → 'gists'."""
    parts = key.split(":")
    return parts[1] if len(parts) > 1 and parts[0] == "auto" else parts[0]


def record(key, ok, duration_ms, error=None, at=None):
    """Store one finished run (`at`: epoch seconds, default now); bookkeeping failures never affect the job itself."""
    finished = datetime.fromtimestamp(at, timezone.utc) if at else datetime.now(timezone.utc)
    try:
        with get_session() as db, db.begin():
            db.add(SourceHealthEvent(job=key[:96], source=source_of(key)[:40], ok=ok, duration_ms=int(duration_ms),
                                     error=(error or None) and str(error)[:200], finished_at=finished))
    except Exception:  # noqa: BLE001
        pass


def prune(now=None):
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=RETENTION_DAYS)
    with get_session() as db, db.begin():
        db.execute(delete(SourceHealthEvent).where(SourceHealthEvent.finished_at < cutoff))


def _percentile(values, share):
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(share * (len(ordered) - 1))))]


def job_state(*, interval, last_run, failures, lease, retry_at, recent_failures, rate_limited, now):
    if failures >= FAILING_AFTER:
        return "Failing"
    backing_off = retry_at > now
    if last_run and now - last_run > 2 * interval + GRACE and not backing_off and lease <= now:
        return "Overdue"
    if lease > now and now - (lease - LEASE_SECONDS) > LONG_RUNNING:
        return "Long-running"
    if failures or recent_failures or rate_limited:
        return "Degraded"
    if not last_run:
        return "Waiting"
    return "Healthy"


def job_health(now=None, jobs=None):
    """[{key, source, label, interval, state, last_success, last_failure, last_error, failures, runs_24h, ...}]."""
    from app.auto_monitoring import automatic_jobs
    now = int(now or time.time())
    jobs = automatic_jobs() if jobs is None else jobs
    keys = [key for key, *_ in jobs]
    since = datetime.fromtimestamp(now - 86400, timezone.utc)
    with get_session() as db:
        states = {s.key: s for s in db.scalars(select(MonitorState).where(MonitorState.key.in_(keys)))} if keys else {}
        events = db.execute(select(SourceHealthEvent.job, SourceHealthEvent.ok, SourceHealthEvent.duration_ms,
                                   SourceHealthEvent.error, SourceHealthEvent.finished_at)
                            .where(SourceHealthEvent.finished_at >= since)
                            .order_by(SourceHealthEvent.finished_at)).all()
    by_job = {}
    for job, ok, duration, error, finished in events:
        by_job.setdefault(job, []).append((ok, duration, error, finished))
    out = []
    for key, interval, label, *_ in jobs:
        state = states.get(key)
        last_run, failures = (state.last_run, state.failures) if state else (0, 0)
        lease, retry_at = (state.lease, state.retry_at) if state else (0, 0)
        runs = by_job.get(key, [])
        failed = [r for r in runs if not r[0]]
        rate_limited = sum(1 for r in failed if r[2] and "rate limit" in r[2].lower())
        durations = [r[1] for r in runs]
        out.append({
            "key": key, "source": source_of(key), "label": label, "interval": interval,
            "state": job_state(interval=interval, last_run=last_run, failures=failures, lease=lease, retry_at=retry_at,
                               recent_failures=len(failed), rate_limited=rate_limited, now=now),
            "last_success": datetime.fromtimestamp(last_run, timezone.utc) if last_run else None,
            "last_failure": failed[-1][3] if failed else None, "last_error": failed[-1][2] if failed else None,
            "failures": failures, "runs_24h": len(runs), "failed_24h": len(failed), "rate_limited_24h": rate_limited,
            "median_ms": _percentile(durations, 0.5), "p95_ms": _percentile(durations, 0.95),
            "retry_at": datetime.fromtimestamp(retry_at, timezone.utc) if retry_at > now else None,
        })
    return out


def summary(now=None, jobs=None):
    """Per-source health (worst job wins), the worker heartbeat and the alert delivery backlog."""
    from app.operations import STALE_AFTER, last_seen
    now = int(now or time.time())
    rows = job_health(now, jobs)
    sources = {}
    for row in rows:
        item = sources.setdefault(row["source"], {"source": row["source"],
                                                  "name": SOURCE_NAMES.get(row["source"], row["source"]),
                                                  "jobs": 0, "states": {}, "state": "Healthy", "last_success": None,
                                                  "failed_24h": 0, "runs_24h": 0, "rate_limited_24h": 0, "p95_ms": None})
        item["jobs"] += 1
        item["states"][row["state"]] = item["states"].get(row["state"], 0) + 1
        if ORDER.index(row["state"]) < ORDER.index(item["state"]):
            item["state"] = row["state"]
        if row["last_success"] and (item["last_success"] is None or row["last_success"] > item["last_success"]):
            item["last_success"] = row["last_success"]
        for field in ("failed_24h", "runs_24h", "rate_limited_24h"):
            item[field] += row[field]
        if row["p95_ms"] is not None:
            item["p95_ms"] = max(item["p95_ms"] or 0, row["p95_ms"])
    with get_session() as db:
        seen = last_seen(db)
        pending = db.scalar(select(func.count()).select_from(Delivery).where(Delivery.status == "Pending")) or 0
        dead = db.scalar(select(func.count()).select_from(Delivery).where(
            Delivery.status == "Pending", Delivery.attempts >= DEAD_AFTER)) or 0
    return {
        "worker": {"last_seen": datetime.fromtimestamp(seen, timezone.utc) if seen else None,
                   "stale": not seen or now - seen > STALE_AFTER},
        "deliveries": {"pending": pending, "dead_letter": dead},
        "sources": sorted(sources.values(), key=lambda s: (ORDER.index(s["state"]), s["name"])),
        "jobs": sorted(rows, key=lambda r: (ORDER.index(r["state"]), r["key"])),
    }


def overdue_jobs(now=None, jobs=None):
    return [row for row in job_health(now, jobs) if row["state"] in ("Overdue", "Long-running")]
