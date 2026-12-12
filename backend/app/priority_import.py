"""Bulk business-priority updates from a reviewed CSV or a text-based PDF policy.

Ported from the jamil branch. The file must name explicit workspace asset IDs;
nothing is inferred from asset names. Owners preview the changes first and the
apply step re-validates the same file inside one transaction.
"""
import csv
import re
from io import BytesIO, StringIO

from sqlalchemy import select

from app.db import get_session
from app.models import Asset
from app.workspaces import PRIORITIES, member

MAX_CSV_BYTES = 64_000
MAX_PDF_BYTES = 1_000_000
MAX_PDF_PAGES = 20
MAX_RULES = 500
CANONICAL = {priority.upper(): priority for priority in PRIORITIES}
PDF_RULE = re.compile(
    r"^[ \t]*(?:asset[ _]+id[ \t]*[:#]?[ \t]*)?([1-9][0-9]{0,9})"
    r"(?:[ \t]*[|,;:][ \t]*|[ \t]+)"
    r"(?:priority[ \t]*[:=][ \t]*)?(CRITICAL|HIGH|MEDIUM|LOW)[ \t]*$",
    re.IGNORECASE | re.MULTILINE | re.ASCII,
)


def parse_csv(content):
    """Return {asset_id: Priority} from a file with the header asset_id,priority."""
    if not content or len(content) > MAX_CSV_BYTES:
        raise ValueError("Upload a CSV file of up to 64 KB.")
    try:
        rows = csv.reader(StringIO(content.decode("utf-8-sig"), newline=""), strict=True)
        header = next(rows, None)
        if [cell.strip().lower() for cell in header or []] != ["asset_id", "priority"]:
            raise ValueError("The first CSV row must be: asset_id,priority")
        rules = {}
        for line, row in enumerate(rows, start=2):
            if not row or not any(cell.strip() for cell in row):
                continue
            if len(row) != 2:
                raise ValueError(f"Invalid or duplicate CSV row {line}.")
            asset, priority = row[0].strip(), row[1].strip().upper()
            if (not asset.isascii() or not asset.isdecimal() or len(asset) > 10
                    or priority not in CANONICAL or int(asset) in rules):
                raise ValueError(f"Invalid or duplicate CSV row {line}.")
            rules[int(asset)] = CANONICAL[priority]
            if len(rules) > MAX_RULES:
                raise ValueError("A policy can change up to 500 assets.")
    except (UnicodeDecodeError, csv.Error):
        raise ValueError("The file is not a valid UTF-8 CSV.") from None
    if not rules:
        raise ValueError("The policy contains no asset priorities.")
    return rules


def parse_pdf(content):
    """Return {asset_id: Priority} from lines such as 'Asset ID 12: Critical'."""
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    if not content.startswith(b"%PDF-") or len(content) > MAX_PDF_BYTES:
        raise ValueError("Upload a text-based PDF of up to 1 MB.")
    rules = {}
    try:
        reader = PdfReader(BytesIO(content), strict=True)
        if reader.is_encrypted or not 1 <= len(reader.pages) <= MAX_PDF_PAGES:
            raise ValueError("The PDF must be unencrypted and have 1 to 20 pages.")
        for page in reader.pages:
            for asset, priority in PDF_RULE.findall(page.extract_text() or ""):
                if int(asset) in rules or len(rules) >= MAX_RULES:
                    raise ValueError("The PDF repeats an asset ID or exceeds 500 rules.")
                rules[int(asset)] = CANONICAL[priority.upper()]
    except (PyPdfError, RecursionError, OverflowError, NotImplementedError):
        raise ValueError("The PDF could not be read.") from None
    if not rules:
        raise ValueError("No 'asset ID: priority' lines were found in the PDF.")
    return rules


def parse_policy(filename, content):
    return parse_pdf(content) if filename.lower().endswith(".pdf") else parse_csv(content)


def _changes(db, company_id, rules, lock=False):
    query = select(Asset).where(Asset.company_id == company_id, Asset.id.in_(rules),
                                Asset.kind != "Demo").order_by(Asset.id)
    assets = db.scalars(query.with_for_update() if lock else query).all()
    missing = sorted(set(rules) - {asset.id for asset in assets})
    if missing:
        raise ValueError("Asset IDs not in this workspace: {ids}".format(ids=", ".join(map(str, missing[:10]))))
    return [(asset, rules[asset.id]) for asset in assets if asset.priority != rules[asset.id]]


def preview_priorities(account_id, filename, content):
    """Return [(asset_id, kind, value, old, new)] without changing anything."""
    rules = parse_policy(filename, content)
    with get_session() as db:
        company = member(db, account_id, owner=True).company_id
        return [(a.id, a.kind, a.value, a.priority, new) for a, new in _changes(db, company, rules)]


def apply_priorities(account_id, filename, content):
    rules = parse_policy(filename, content)
    with get_session() as db, db.begin():
        company = member(db, account_id, owner=True).company_id
        changes = _changes(db, company, rules, lock=True)
        for asset, priority in changes:
            asset.priority = priority
        return len(changes)
