"""Leak dump checks: lines of an uploaded dump matched against the workspace's verified domains.

The browser reads the dump locally and sends only the lines that mention one of the workspace's verified domains,
in batches. The server checks each line again, runs the same extraction and scoring as every other source and keeps
only masked findings: the lines themselves, and any password in them, are never stored (an observation records a
SHA-256 digest of the matched text only).
"""
import re

from sqlalchemy import func, select

from app.collection import source_check
from app.db import get_session
from app.models import Asset, Finding, FindingAsset
from app.pipeline import ingest_text
from app.signals import mentions_domain
from app.workspaces import member

SOURCE = "leak_dump"
MAX_LINES = 5000
MAX_LINE = 2000
CHUNK = 150_000
UPLOAD_ID = re.compile(r"[0-9a-f]{64}")
VISIBILITY = ("public", "unknown")


def location_for(upload_id):
    return f"upload://leak-dump/{upload_id[:16]}"


def chunks(lines, size=CHUNK):
    batch, length = [], 0
    for line in lines:
        if batch and length + len(line) + 1 > size:
            yield "\n".join(batch)
            batch, length = [], 0
        batch.append(line)
        length += len(line) + 1
    if batch:
        yield "\n".join(batch)


def check_leak_dump(account_id, upload_id, label, visibility, lines):
    """Scan one batch of dump lines for every verified domain of the account's workspace."""
    if not UPLOAD_ID.fullmatch(upload_id or ""):
        raise ValueError("This upload could not be identified. Choose the file again.")
    if visibility not in VISIBILITY:
        raise ValueError("Choose where the dump was found.")
    label = " ".join(str(label or "").split())[:120]
    if not label:
        raise ValueError("Enter a name for this dump.")
    if not lines or len(lines) > MAX_LINES:
        raise ValueError("Send between 1 and 5000 lines at a time.")
    lines = [line[:MAX_LINE] for line in lines if line and line.strip()]
    with get_session() as db:
        company = member(db, account_id, owner=True).company_id
        domains = db.execute(select(Asset.id, Asset.value).where(
            Asset.company_id == company, Asset.kind == "Domain", Asset.verified_at.is_not(None))
            .order_by(Asset.id)).all()
    if not domains:
        raise ValueError("Verify a domain before checking a leak dump.")

    location = location_for(upload_id)
    relevant, results = set(), []
    for asset_id, domain in domains:
        matched = [index for index, line in enumerate(lines) if mentions_domain(line, domain)]
        relevant.update(matched)
        found = 0
        if matched:
            with source_check(asset_id, SOURCE, location) as run:
                for text in chunks(lines[index] for index in matched):
                    run.findings += ingest_text(SOURCE, label, location, text, asset_id=asset_id,
                                                visibility=visibility)
                found = run.findings
        results.append({"domain": domain, "lines": len(matched), "new_findings": found})

    with get_session() as db:
        kinds = dict(db.execute(
            select(Finding.entity_type, func.count(func.distinct(Finding.id)))
            .join(FindingAsset, FindingAsset.finding_id == Finding.id)
            .where(FindingAsset.asset_id.in_([asset_id for asset_id, _ in domains]),
                   Finding.source_url == location)
            .group_by(Finding.entity_type)).all())
    return {
        "received": len(lines),
        "matched": len(relevant),
        "ignored": len(lines) - len(relevant),
        "new_findings": sum(item["new_findings"] for item in results),
        "domains": results,
        "kinds": kinds,
    }
