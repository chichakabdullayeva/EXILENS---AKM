"""Subdomain inventory from Certificate Transparency, with a check for dangling DNS records (subdomain takeover).

Every public TLS certificate is logged, so crt.sh lists the hostnames under a domain that ever had one: this is what
the internet can see of the company. After the first inventory, a hostname that appears for the first time becomes a
finding (an unexpected certificate can mean forgotten infrastructure or an attacker). A CNAME that points to a
hostname which no longer exists is a takeover risk: whoever registers or claims the target can serve content on the
company's own subdomain. Only public DNS is queried.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from sqlalchemy import select

from app import dnsutil
from app.collection import source_check
from app.collectors.certificates import HOSTNAME, fetch_query
from app.db import get_session
from app.detector import Entity
from app.feature_models import Subdomain
from app.pipeline import ingest_text
from app.scope import scan_domain

SOURCE = "subdomains"
MAX_NAMES = 300
# Services whose customer hostnames can be claimed by anyone once the original account is gone.
TAKEOVER_SERVICES = {
    "herokuapp.com": "Heroku", "herokudns.com": "Heroku", "github.io": "GitHub Pages",
    "azurewebsites.net": "Azure App Service", "cloudapp.net": "Azure", "cloudapp.azure.com": "Azure",
    "trafficmanager.net": "Azure Traffic Manager", "blob.core.windows.net": "Azure Storage",
    "azureedge.net": "Azure CDN", "elasticbeanstalk.com": "AWS Elastic Beanstalk", "s3.amazonaws.com": "AWS S3",
    "cloudfront.net": "AWS CloudFront", "bitbucket.io": "Bitbucket", "ghost.io": "Ghost", "netlify.app": "Netlify",
    "surge.sh": "Surge", "pantheonsite.io": "Pantheon", "readthedocs.io": "Read the Docs",
    "wordpress.com": "WordPress.com", "zendesk.com": "Zendesk", "fly.dev": "Fly.io", "vercel.app": "Vercel",
    "shopify.com": "Shopify", "webflow.io": "Webflow",
}


def service_for(target):
    target = target.lower().rstrip(".")
    return next((name for suffix, name in TAKEOVER_SERVICES.items()
                 if target == suffix or target.endswith("." + suffix)), None)


def subdomain_names(rows, domain):
    """Hostnames under `domain` (not the domain itself) in crt.sh rows."""
    names = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        for name in str(row.get("name_value", "")).lower().splitlines():
            name = name.strip().removeprefix("*.").rstrip(".")
            if name != domain and name.endswith("." + domain) and HOSTNAME.fullmatch(name):
                names.add(name)
    return names


def resolve(name, lookup):
    """(cname target, addresses, takeover service or None) for one hostname."""
    status, cnames = lookup(name, "CNAME")
    target = cnames[0] if status == dnsutil.OK and cnames else None
    _, addresses = lookup(name, "A")
    takeover = None
    if target and lookup(target, "A")[0] == dnsutil.NXDOMAIN:
        takeover = service_for(target) or "unregistered target"
    return target, addresses[:5], takeover


def subdomain_inventory(asset_id, *, fetch=None, lookup=None):
    """Refresh the inventory of one verified domain; record new hostnames and dangling CNAMEs as findings."""
    domain = scan_domain(asset_id)
    lookup = lookup or dnsutil.lookup
    with source_check(asset_id, SOURCE, "crt.sh") as run:
        rows = (fetch or (lambda d: fetch_query(f"%.{d}", exclude_expired=False)))(domain)
        names = sorted(subdomain_names(rows, domain))[:MAX_NAMES]
        with get_session() as db:
            known = set(db.scalars(select(Subdomain.name).where(Subdomain.asset_id == asset_id)))
        baseline = not known                       # the first inventory is recorded without findings
        with ThreadPoolExecutor(max_workers=16) as pool:
            resolved = dict(zip(names, pool.map(lambda name: resolve(name, lookup), names)))
        now = datetime.now(timezone.utc)
        with get_session() as db, db.begin():
            for name in names:
                target, addresses, takeover = resolved[name]
                row = db.scalar(select(Subdomain).filter_by(asset_id=asset_id, name=name))
                if row is None:
                    row = Subdomain(asset_id=asset_id, name=name, first_seen=now)
                    db.add(row)
                row.last_seen, row.resolved_at = now, now
                row.cname, row.takeover = target, takeover
                row.addresses = ",".join(addresses)[:300] or None
        for name in names:
            target, _, takeover = resolved[name]
            if takeover:
                run.findings += ingest_text(
                    SOURCE, "Public DNS", f"dns://{name}/cname",
                    f"{name} is a CNAME for {target}, which does not exist ({takeover}). Whoever claims {target} "
                    f"can serve content on {name}.", asset_id=asset_id,
                    provider_indicator=Entity("subdomain_takeover", f"{name} -> {target}"), visibility="public")
            elif not baseline and name not in known:
                run.findings += ingest_text(
                    SOURCE, "Certificate Transparency", f"https://crt.sh/?q={name}",
                    f"A TLS certificate names a new subdomain of {domain}: {name}.", asset_id=asset_id,
                    provider_indicator=Entity("subdomain", name), visibility="public")
        return run.findings
