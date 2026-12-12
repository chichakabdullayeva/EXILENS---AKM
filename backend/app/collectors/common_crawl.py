"""Common Crawl index: sensitive-looking files of a verified domain that a public web crawl archived.

Common Crawl publishes a URL index of every crawl (index.commoncrawl.org, CDX API). Once a week per verified domain,
EXILENS asks the newest crawl's index for the domain's archived addresses and keeps those whose path looks like a
file that should not be public (environment files, database dumps, backups, private keys, exposed .git folders,
logs). Only the index entry is read: neither the archived copy nor the live file is ever downloaded, so this is not a
scan and sends nothing to the customer's servers.

The index server is shared and rate-limited, and Common Crawl blocks clients that query it too fast, so the checks
run one at a time, at most one query per domain per week, with a single page of results; a 429 or 503 answer backs
off. An administrator can switch the check off (`common_crawl_off` = "1").
"""
import json
import re
from urllib.parse import quote, urlsplit

from app.collectors.http import RateLimited, read_json, read_text

SOURCE = "common_crawl"
COLLINFO = "https://index.commoncrawl.org/collinfo.json"
INDEX = "https://index.commoncrawl.org/{}-index"
LIMIT = 3000
SENSITIVE = re.compile(
    r"(?:^|/)(?:\.env(?:\.[a-z]+)?|\.git/(?:config|HEAD)|\.svn/entries|\.htpasswd|wp-config\.php(?:\.bak|\.old|~)?|"
    r"id_rsa|id_dsa|[^/]+\.(?:sql|sql\.gz|dump|bak|backup|old|pem|key|p12|pfx|kdbx|log|sqlite3?|db)|"
    r"(?:backup|db_backup|database)[^/]*\.(?:zip|tar|tar\.gz|tgz|7z|rar)|phpinfo\.php|config\.(?:json|ya?ml)\.bak)$",
    re.I)


def ready():
    from app import platform_settings as ps
    return not ps.flag("common_crawl_off")


def latest_index(get=None):
    data = read_json(COLLINFO, provider="Common Crawl", get=get, limit=500_000)
    if not isinstance(data, list) or not data or not isinstance(data[0], dict):
        raise ValueError("Common Crawl returned an unexpected index list.")
    name = str(data[0].get("id", ""))
    if not re.fullmatch(r"CC-MAIN-\d{4}-\d{2}", name):
        raise ValueError("Common Crawl returned an unexpected index name.")
    return name


def sensitive(url, domain):
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    if not (host == domain or host.endswith("." + domain)):
        return False
    return bool(SENSITIVE.search(parts.path))


def index_entries(index, domain, get=None):
    """Archived addresses of the domain and its subdomains in one crawl (one page, newest crawl only)."""
    try:
        text = read_text(INDEX.format(index), provider="Common Crawl", get=get, limit=8_000_000, timeout=60,
                         params={"url": f"*.{domain}", "output": "json", "limit": LIMIT, "fl": "url,timestamp,status,mime"})
    except ValueError as exc:
        if "HTTP 404" in str(exc):
            return []          # the index has no capture of this domain
        if "HTTP 503" in str(exc):
            raise RateLimited("Common Crawl is busy. The next check retries later.") from None
        raise
    out = []
    for line in text.splitlines():
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(entry, dict) and isinstance(entry.get("url"), str):
            out.append(entry)
    return out


def crawl_check(asset_id, *, get=None):
    """Weekly, per verified domain: record archived sensitive-looking file addresses. Returns new findings."""
    from app.collection import source_check
    from app.detector import Entity
    from app.pipeline import ingest_text
    from app.scope import scan_domain
    if not ready():
        return 0
    domain = scan_domain(asset_id).lower()
    with source_check(asset_id, SOURCE, "index.commoncrawl.org") as run:
        index = latest_index(get=get)
        seen = set()
        for entry in index_entries(index, domain, get=get):
            url = entry["url"][:900]
            if url in seen or not sensitive(url, domain) or str(entry.get("status", "200")) not in ("200", "206"):
                continue
            seen.add(url)
            stamp = str(entry.get("timestamp", ""))[:14]
            run.findings += ingest_text(
                SOURCE, f"Common Crawl {index}", f"https://index.commoncrawl.org/{index}-index?url={quote(url, safe='')}&output=json",
                f"The public web crawl {index} archived {url} (captured {stamp}, HTTP {entry.get('status')}). "
                f"The address looks like a file that should not be public on {domain}. EXILENS did not download it.",
                asset_id=asset_id, visibility="public", provider_indicator=Entity("crawl_exposure", url))
            if len(seen) >= 100:
                break
        return run.findings
