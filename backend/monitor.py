"""Run configured, workspace-specific passive monitors and deliver pending alerts."""
import argparse
import hashlib
import json
import os
import time
from pathlib import Path

from app.auto_monitoring import run_automatic
from app.collectors.discovery import DISCOVERY_TYPES, SEARCH_TYPES, read_intelligence_feed, search_public_index
from app.collectors.feeds import github
from app.db import get_session, init_db
from app.discovery import discovery_jobs
from app.dispatch import deliver, suppress_unrouted
from app.leases import claim, release
from app.models import Asset
from app.source_runner import run_source as run_workspace_source
from app.telegram_test_delivery import deliver_telegram_tests
from app.weekly_report import run_weekly_reports
from app.workspace_monitoring import BOT_TOKEN_ENV, poll_telegram_pairings, with_workspace_monitoring

INTERVAL = {"Critical": 300, "High": 900, "Medium": 3600, "Low": 21600}


def run_source(job):
    asset, source, location = job["asset"], job["source"], job["location"]
    if source in SEARCH_TYPES:
        return search_public_index(asset, source, location)
    if source == "darkweb_feed":
        return read_intelligence_feed(asset, location, job.get("token_env"))
    if source == "github":
        return github(asset, location, job["token_env"], job.get("files", []))
    return run_workspace_source(asset, source, location)


def tick(config, now=None):
    clock = time.time if now is None else lambda: now
    jobs = []
    for job in [*config.get("monitors", []), *discovery_jobs(config.get("discovery"))]:
        with get_session() as db:
            asset = db.get(Asset, job["asset"])
            if not asset or asset.company_id != job["company"] or asset.kind != "Domain" or not asset.verified_at:
                raise ValueError("Monitor requires a verified domain belonging to its configured company.")
            priority = asset.priority
            if job.get("category"):
                from app.context import CATEGORIES, Policy, latest
                if job["category"] not in CATEGORIES.values():
                    raise ValueError("Unknown monitoring policy category.")
                policy = latest(db, Policy, Policy.revision, company_id=asset.company_id, category=job["category"])
                if policy:
                    priority = policy.priority
            interval = INTERVAL[priority]
            if job["source"] in DISCOVERY_TYPES:
                interval = max(interval, 3600)
            jobs.append((interval, job))
    results = []
    for interval, job in sorted(jobs, key=lambda pair: pair[0]):
        key = hashlib.sha256(json.dumps(job, sort_keys=True).encode()).hexdigest()
        lease = claim(key, interval, int(clock()), session=get_session)
        if lease is None:
            continue
        try:
            count = run_source(job)
            success = True
            results.append((job["asset"], job["source"], "OK", count))
        except Exception as exc:
            success = False
            results.append((job["asset"], job["source"], "Failed", type(exc).__name__))
        release(key, lease, success, int(clock()), session=get_session)
    for company, routes in config.get("notifications", {}).items():
        if set(routes) - {"email", "telegram", "webhook", "ntfy", "team"}:
            raise ValueError("Unknown notification channel.")
        deliver(int(company), routes, int(clock()))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    config_source = parser.add_mutually_exclusive_group(required=True)
    config_source.add_argument("--config", type=Path)
    config_source.add_argument("--config-env", action="store_true",
                               help="Read configuration from EXILENS_MONITOR_CONFIG")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--allow-source-failures", action="store_true",
                        help="With --once, report failed sources as warnings and exit 0")
    args = parser.parse_args()
    if args.config_env and not os.getenv("EXILENS_MONITOR_CONFIG"):
        parser.error("EXILENS_MONITOR_CONFIG is required with --config-env")
    init_db()
    if not args.once:
        from app.tor_process import start_if_enabled
        start_if_enabled()  # reviewed onion pages only (off by default); Tor listens on 127.0.0.1 inside this container
    while True:
        raw_config = (os.environ["EXILENS_MONITOR_CONFIG"] if args.config_env
                      else args.config.read_text(encoding="utf-8-sig"))
        try:
            config = json.loads(raw_config)
        except json.JSONDecodeError:
            parser.error("Monitor configuration must be valid JSON")
        if not isinstance(config, dict):
            parser.error("Monitor configuration must be a JSON object")
        from app.operations import heartbeat
        heartbeat()  # the web service alerts the administrators when this stops (and an optional external check)
        poll_telegram_pairings()
        deliver_telegram_tests()
        active_config = with_workspace_monitoring(config, telegram_enabled=bool(os.getenv(BOT_TOKEN_ENV)))
        results = tick(active_config)
        if not args.once:
            # The continuous worker holds every route; alerts no channel can carry are settled, not left Pending.
            suppress_unrouted(active_config["notifications"])
        for result in results:
            print(*result, flush=True)
        if not args.once:
            # Platform catalog and Certificate Transparency for every verified domain (continuous worker only).
            for result in run_automatic():
                print(*result, flush=True)
            # Weekly exposure reports (Monday 06:00 UTC) for workspaces that switched them on.
            for result in run_weekly_reports():
                print(*result, flush=True)
        if args.once:
            failed = [r for r in results if r[2] == "Failed"]
            if failed and args.allow_source_failures:
                for asset, source, _, reason in failed:
                    print(f"::warning::Source check failed: asset {asset} {source} ({reason})", flush=True)
                return 0
            return int(bool(failed))
        time.sleep(30)


if __name__ == "__main__":
    raise SystemExit(main())
