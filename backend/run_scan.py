"""CLI: python run_scan.py --demo | --pastes | --telegram | --all"""
import argparse
import asyncio
import sys

from app.collectors.demo import seed_demo
from app.collectors.pastes import scan_configured_pastes
from app.collectors.telegram import scan_telegram
from app.config import get_settings
from app.db import init_db
from app.scope import scan_domain


def main() -> int:
    parser = argparse.ArgumentParser(description="Exilens scoped collectors")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--demo", action="store_true", help="Insert fictional test indicators")
    group.add_argument("--pastes", action="store_true", help="Fetch explicitly configured paste URLs")
    group.add_argument("--telegram", action="store_true", help="Search configured public Telegram channels")
    group.add_argument("--all", action="store_true", help="Run demo + configured live collectors")
    parser.add_argument("--asset-id", type=int, help="Verified workspace domain asset ID (operator only)")
    parser.add_argument("--paste-url", action="append", help="Raw paste URL for this run (repeatable)")
    parser.add_argument("--channel", action="append", help="Public Telegram channel for this run (repeatable)")
    args = parser.parse_args()
    if args.paste_url and not (args.pastes or args.all):
        parser.error("--paste-url requires --pastes or --all")
    if args.channel and not (args.telegram or args.all):
        parser.error("--channel requires --telegram or --all")
    settings = get_settings()
    init_db()
    try:
        print(f"Target: {scan_domain(args.asset_id)}")
    except ValueError as exc:
        parser.error(str(exc))
    total = 0
    failed = False
    if args.demo or args.all:
        new = seed_demo(asset_id=args.asset_id)
        print(f"Synthetic demo: {new} new findings")
        total += new
    if args.pastes or args.all:
        new, errors = scan_configured_pastes(asset_id=args.asset_id, urls=args.paste_url)
        print(f"Pastes: {new} new findings")
        failed = bool(errors)
        for error in errors:
            print(f"WARN: {error}", file=sys.stderr)
        total += new
    if args.telegram or args.all:
        if args.channel or settings.telegram_channels:
            try:
                new = asyncio.run(scan_telegram(asset_id=args.asset_id, channels=args.channel))
            except (ValueError, RuntimeError) as exc:
                print(f"WARN: {exc}", file=sys.stderr)
                return 1
            print(f"Telegram: {new} new findings")
            total += new
        else:
            print("Telegram skipped: no TELEGRAM_CHANNELS configured")
    print(f"TOTAL: {total} new findings; existing findings deduplicated")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
