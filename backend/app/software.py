"""Software inventory of a workspace: the products it runs, entered by the Owner, with their CISA KEV matches and
FIRST EPSS scores (app.collectors.kev). Nothing is scanned; matches are re-read from the cached public catalog."""
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.collectors.kev import key, matches_for
from app.db import get_session
from app.expansion_models import EpssScore, KevEntry, SoftwareItem
from app.workspaces import member, owned_asset

MAX_ITEMS = 500


def _clean(value, limit):
    return " ".join((value or "").split())[:limit + 1]


def add_item(account_id, vendor, product, version="", asset_id=None):
    vendor, product, version = _clean(vendor, 80), _clean(product, 120), _clean(version, 40)
    if not 1 <= len(vendor) <= 80 or not 1 <= len(product) <= 120 or len(version) > 40:
        raise ValueError("Enter a vendor (up to 80 characters), a product (up to 120) and optionally a version (up to 40).")
    if len(key(vendor)) < 2 or len(key(product)) < 2:
        raise ValueError("Vendor and product names need at least two letters or digits.")
    try:
        with get_session() as db, db.begin():
            account = member(db, account_id, owner=True)
            if asset_id is not None:
                owned_asset(db, account_id, asset_id)
            count = db.scalar(select(SoftwareItem.id).where(SoftwareItem.company_id == account.company_id)
                              .offset(MAX_ITEMS - 1).limit(1))
            if count is not None:
                raise ValueError(f"The inventory holds at most {MAX_ITEMS} products.")
            item = SoftwareItem(company_id=account.company_id, asset_id=asset_id, vendor=vendor, product=product,
                                version=version, vendor_key=key(vendor), product_key=key(product))
            db.add(item)
            db.flush()
            return item.id
    except IntegrityError as exc:
        raise ValueError("This product is already in the inventory.") from exc


def delete_item(account_id, item_id):
    with get_session() as db, db.begin():
        account = member(db, account_id, owner=True)
        item = db.scalar(select(SoftwareItem).where(SoftwareItem.id == item_id,
                                                    SoftwareItem.company_id == account.company_id))
        if item is None:
            raise ValueError("Software item unavailable.")
        db.delete(item)


def inventory(account_id):
    with get_session() as db:
        company = member(db, account_id).company_id
        items = db.scalars(select(SoftwareItem).where(SoftwareItem.company_id == company)
                           .order_by(SoftwareItem.vendor, SoftwareItem.product, SoftwareItem.version)).all()
        vendor_keys = {i.vendor_key for i in items}
        catalog = db.scalars(select(KevEntry)).all() if vendor_keys else []
        catalog_size = db.scalar(select(KevEntry.cve).limit(1)) is not None
        found = matches_for(items, catalog)
        scores = {s.cve: s for s in db.scalars(select(EpssScore).where(
            EpssScore.cve.in_({e.cve for _, e in found})))} if found else {}
        by_item = {}
        for item, entry in found:
            score = scores.get(entry.cve)
            by_item.setdefault(item.id, []).append({
                "cve": entry.cve, "name": entry.name, "vendor": entry.vendor, "product": entry.product,
                "date_added": entry.date_added, "due_date": entry.due_date, "ransomware": entry.ransomware,
                "action": entry.action, "epss": score.epss if score else None,
                "epss_percentile": score.percentile if score else None,
                "url": f"https://nvd.nist.gov/vuln/detail/{entry.cve}"})
        out = [{"id": i.id, "vendor": i.vendor, "product": i.product, "version": i.version, "asset_id": i.asset_id,
                "matches": sorted(by_item.get(i.id, []), key=lambda m: (-(m["epss"] or 0), m["cve"]))} for i in items]
    return {"items": out, "catalog_loaded": catalog_size,
            "matched": sum(1 for i in out if i["matches"]),
            "attribution": "Known exploited vulnerabilities: CISA KEV catalog. Exploit probability: EPSS scores from FIRST.org."}
