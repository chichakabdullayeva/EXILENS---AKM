"""CISA Known Exploited Vulnerabilities (KEV) catalog and FIRST EPSS scores, matched against each workspace's software
inventory.

* **KEV**: CISA's public JSON catalog of vulnerabilities known to be exploited in the wild (public domain, no key).
  Read once a day for every workspace.
* **EPSS**: FIRST's free API gives the probability that a CVE is exploited in the next 30 days. Only the CVEs that
  match some workspace's inventory are scored (at most BATCH per request), so the request count stays small.
  FIRST asks for attribution: "EPSS scores from FIRST.org" is shown wherever a score appears.
* **Matching**: by normalised vendor and product name. The catalog names no versions, so a match means "this product
  has a known exploited vulnerability; check whether your version is affected" and the finding says so.

No system is scanned or contacted: the inventory is what the workspace Owner entered.
"""
import re

from sqlalchemy import select

from app.collectors.http import read_json
from app.db import get_session
from app.expansion_models import EpssScore, KevEntry, SoftwareItem
from app.models import Asset

SOURCE = "cisa_kev"
LOCATION = "cisa.gov/kev"
KEV_URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
EPSS_URL = "https://api.first.org/data/v1/epss"
BATCH = 100
CVE = re.compile(r"^CVE-\d{4}-\d{4,7}$")
MIN_PARTIAL = 4


def key(name):
    return re.sub(r"[^a-z0-9]+", "", (name or "").casefold())[:160]


def _close(a, b):
    """Same name, or one contains the other when both are long enough to be meaningful."""
    if not a or not b:
        return False
    if a == b:
        return True
    shorter, longer = sorted((a, b), key=len)
    return len(shorter) >= MIN_PARTIAL and shorter in longer


def parse_catalog(payload):
    """Validated catalog entries from CISA's JSON (unknown or malformed entries are skipped)."""
    if not isinstance(payload, dict) or not isinstance(payload.get("vulnerabilities"), list):
        raise ValueError("The CISA KEV catalog has an unexpected format.")
    out = []
    for item in payload["vulnerabilities"]:
        if not isinstance(item, dict) or not CVE.match(str(item.get("cveID", ""))):
            continue
        vendor, product = str(item.get("vendorProject", ""))[:120], str(item.get("product", ""))[:160]
        out.append({"cve": item["cveID"], "vendor": vendor, "product": product, "vendor_key": key(vendor),
                    "product_key": key(product), "name": str(item.get("vulnerabilityName", ""))[:250],
                    "date_added": str(item.get("dateAdded", ""))[:10], "due_date": str(item.get("dueDate") or "")[:10] or None,
                    "ransomware": str(item.get("knownRansomwareCampaignUse", "Unknown"))[:16],
                    "action": str(item.get("requiredAction", ""))[:500]})
    if not out:
        raise ValueError("The CISA KEV catalog is empty.")
    return out


def refresh_catalog(get=None):
    entries = parse_catalog(read_json(KEV_URL, provider="CISA KEV", limit=15_000_000, timeout=30, get=get))
    with get_session() as db, db.begin():
        known = {row.cve: row for row in db.scalars(select(KevEntry))}
        for entry in entries:
            row = known.get(entry["cve"]) or KevEntry(cve=entry["cve"])
            for name, value in entry.items():
                setattr(row, name, value)
            db.add(row)
    return len(entries)


def matches_for(items, catalog):
    """[(item, kev entry)] for inventory items whose vendor and product match a catalog entry."""
    out = []
    for item in items:
        for entry in catalog:
            if _close(item.vendor_key, entry.vendor_key) and _close(item.product_key, entry.product_key):
                out.append((item, entry))
    return out


def refresh_epss(cves, get=None):
    """Store EPSS scores for the given CVEs (batched). Returns how many were scored."""
    cves = sorted({c for c in cves if CVE.match(c)})
    scored = 0
    for start in range(0, len(cves), BATCH):
        payload = read_json(EPSS_URL, provider="FIRST EPSS", params={"cve": ",".join(cves[start:start + BATCH])},
                            limit=2_000_000, get=get)
        rows = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            raise ValueError("FIRST EPSS returned an unexpected format.")
        with get_session() as db, db.begin():
            for row in rows:
                try:
                    cve, epss, pct = str(row["cve"]), float(row["epss"]), float(row["percentile"])
                except (KeyError, TypeError, ValueError):
                    continue
                if not CVE.match(cve) or not (0 <= epss <= 1 and 0 <= pct <= 1):
                    continue
                score = db.get(EpssScore, cve) or EpssScore(cve=cve)
                score.epss, score.percentile, score.scored_on = epss, pct, str(row.get("date", ""))[:10]
                db.add(score)
                scored += 1
    return scored


def workspace_target(db, company_id, asset_id):
    """The verified domain a software finding is recorded under: the item's own asset when it is one, else the
    workspace's first verified domain (findings need a verified domain; without one, matches show only in the
    inventory)."""
    if asset_id:
        asset = db.get(Asset, asset_id)
        if asset and asset.company_id == company_id and asset.kind == "Domain" and asset.verified_at:
            return asset.id
    return db.scalar(select(Asset.id).where(Asset.company_id == company_id, Asset.kind == "Domain",
                                            Asset.verified_at.is_not(None)).order_by(Asset.id).limit(1))


def finding_text(item, entry, score):
    epss = (f" EPSS (FIRST.org): {score.epss:.1%} chance of exploitation in the next 30 days, percentile "
            f"{score.percentile:.0%}." if score else "")
    due = f" CISA due date: {entry.due_date}." if entry.due_date else ""
    ransomware = " Known use in ransomware campaigns." if entry.ransomware == "Known" else ""
    return (f"{entry.cve} ({entry.name}) is in the CISA Known Exploited Vulnerabilities catalog and affects "
            f"{entry.vendor} {entry.product}. Your inventory lists {item.vendor} {item.product} {item.version}".rstrip()
            + f". Check whether your version is affected.{due}{ransomware}{epss} Required action: {entry.action}")


def kev_watch(get=None, epss_get=None):
    """Daily: refresh the catalog, score matched CVEs, record a finding per workspace match. Returns new findings."""
    from app.collection import source_check
    from app.detector import Entity
    from app.pipeline import ingest_text
    refresh_catalog(get=get)
    with get_session() as db:
        items = db.scalars(select(SoftwareItem).order_by(SoftwareItem.company_id, SoftwareItem.id)).all()
        catalog = db.scalars(select(KevEntry)).all()
        db.expunge_all()
    found = matches_for(items, catalog)
    if found:
        try:
            refresh_epss({entry.cve for _, entry in found}, get=epss_get)
        except ValueError:
            pass   # EPSS is enrichment: a failure must not hide the KEV matches
    with get_session() as db:
        scores = {s.cve: s for s in db.scalars(select(EpssScore).where(
            EpssScore.cve.in_({entry.cve for _, entry in found})))} if found else {}
        targets = {}
        for item, _ in found:
            targets.setdefault((item.company_id, item.asset_id), workspace_target(db, item.company_id, item.asset_id))
        db.expunge_all()
    total = 0
    by_target = {}
    for item, entry in found:
        target = targets[(item.company_id, item.asset_id)]
        if target is not None:
            by_target.setdefault(target, []).append((item, entry))
    for asset_id, pairs in by_target.items():
        with source_check(asset_id, SOURCE, LOCATION) as run:
            for item, entry in pairs:
                score = scores.get(entry.cve)
                signals = ("known ransomware use (CISA)",) if entry.ransomware == "Known" else ()
                run.findings += ingest_text(
                    SOURCE, "CISA KEV catalog", f"https://nvd.nist.gov/vuln/detail/{entry.cve}#inventory-{item.id}",
                    finding_text(item, entry, score), asset_id=asset_id, visibility="public",
                    provider_indicator=Entity("kev_vulnerability", f"{entry.cve} · {item.vendor} {item.product}"[:200]),
                    signals=signals)
        total += run.findings
    return total

