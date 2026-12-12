"""Public GitHub Gists: read the stream of new public gists and match them against every verified domain.

Gists are where many people paste configuration files, logs and dumps, which makes them a free, official alternative
to Pastebin's paid scraping API. GitHub lists new public gists (`GET /gists/public?since=…`); each run reads what
arrived since the previous run, fetches the raw text of small files from gist.githubusercontent.com only, and keeps
only the files that name a verified domain. Like the catalog, one read serves every workspace (app.auto_monitoring
.fan_out), so the cost does not grow with the number of customers. Nothing is stored unless it matches.

Limits per run: PAGES x PER_PAGE gists, MAX_FILES_PER_GIST files of at most MAX_FILE bytes each, MAX_RUN_BYTES in total
and RUN_SECONDS of fetching. A run that hits a limit reads the newest gists first, so a long worker outage can leave a
gap; the next runs continue from the current time.
"""
import json
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

import requests

from app.signals import mentions_domain

SOURCE = "gist_watch"
LOCATION = "gist.github.com"
ENDPOINT = "https://api.github.com/gists/public"
RAW_HOST = "gist.githubusercontent.com"
SINCE_SETTING = "gist_since"
PAGES, PER_PAGE = 3, 100
MAX_FILES_PER_GIST = 10
MAX_FILE = 1_000_000
MAX_RUN_BYTES = 30_000_000
RUN_SECONDS = 120
TEXT_LIMIT = 200_000            # the pipeline ignores longer texts
FIRST_WINDOW = timedelta(minutes=15)
OVERLAP = timedelta(minutes=2)  # re-read a little; findings are deduplicated
USER_AGENT = "EXILENS-gist-watch"


def list_public(token, since, page):
    """One page of public gists updated after `since` (ISO 8601)."""
    headers = {"Accept": "application/vnd.github+json", "Authorization": f"Bearer {token}",
               "X-GitHub-Api-Version": "2022-11-28", "User-Agent": USER_AGENT}
    with requests.get(ENDPOINT, headers=headers, params={"since": since, "per_page": PER_PAGE, "page": page},
                      timeout=(5, 20), allow_redirects=False, stream=True) as reply:
        if reply.status_code in (401, 403) and "rate limit" not in reply.text.lower():
            raise ValueError("The GitHub token was rejected.")
        if reply.status_code in (403, 429):
            raise ValueError("GitHub rate limit reached. The next check retries later.")
        if reply.status_code != 200:
            raise ValueError(f"GitHub returned HTTP {reply.status_code}")
        data = bytearray()
        for chunk in reply.iter_content(65536):
            data.extend(chunk)
            if len(data) > 8_000_000:
                raise ValueError("GitHub response exceeds the size limit.")
    payload = json.loads(data)
    if not isinstance(payload, list):
        raise ValueError("Unexpected GitHub response.")
    return payload


def raw_url_allowed(url):
    """Only HTTPS raw gist files on GitHub's raw host: the fetcher can never be pointed anywhere else."""
    if not isinstance(url, str) or len(url) > 1024:
        return False
    parts = urlsplit(url)
    return (parts.scheme == "https" and parts.hostname == RAW_HOST and parts.port is None and not parts.username
            and not parts.password and "/raw/" in parts.path)


def fetch_raw(session, url, limit):
    """The text of one raw gist file, or None when it is unavailable, too large or binary."""
    if not raw_url_allowed(url):
        return None
    with session.get(url, timeout=(4, 10), allow_redirects=False, stream=True,
                     headers={"User-Agent": USER_AGENT}) as reply:
        if reply.status_code != 200:
            return None
        data = bytearray()
        for chunk in reply.iter_content(65536):
            data.extend(chunk)
            if len(data) > limit:
                return None
    if b"\x00" in data[:8192]:
        return None
    return bytes(data).decode("utf-8", errors="replace")


def relevant(text, domains):
    """The text the pipeline may read: whole when short, otherwise only the lines that name a domain."""
    if len(text) <= TEXT_LIMIT:
        return text
    wanted = [d.casefold() for d in domains]
    lines = [line for line in text.splitlines() if any(d in line.casefold() for d in wanted)]
    return "\n".join(lines)[:TEXT_LIMIT]


def _published(value):
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")) if isinstance(value, str) else None
    except ValueError:
        return None


def gist_items(token, domains, since, *, lister=list_public, fetcher=None, clock=time.monotonic):
    """[(url, name, text, published)] for public gist files that mention any of `domains`."""
    session = requests.Session()
    fetcher = fetcher or (lambda url, limit: fetch_raw(session, url, limit))
    items, spent, started = [], 0, clock()
    try:
        for page in range(1, PAGES + 1):
            gists = lister(token, since, page)
            for gist in gists:
                if not isinstance(gist, dict) or gist.get("public") is False:
                    continue
                url = gist.get("html_url")
                files = gist.get("files")
                if not (isinstance(url, str) and url.startswith("https://gist.github.com/") and isinstance(files, dict)):
                    continue
                owner = (gist.get("owner") or {}).get("login") if isinstance(gist.get("owner"), dict) else None
                name = f"gist:{owner}"[:128] if isinstance(owner, str) else "gist:anonymous"
                for meta in list(files.values())[:MAX_FILES_PER_GIST]:
                    if not isinstance(meta, dict):
                        continue
                    size = meta.get("size")
                    if not isinstance(size, int) or not 0 < size <= MAX_FILE or spent + size > MAX_RUN_BYTES:
                        continue
                    if clock() - started > RUN_SECONDS:
                        return items
                    try:
                        text = fetcher(meta.get("raw_url"), MAX_FILE)
                    except requests.RequestException:
                        continue  # one unavailable file must not stop the run
                    spent += size
                    if text and any(mentions_domain(text, domain) for domain in domains):
                        items.append((url[:1024], name, relevant(text, domains), _published(gist.get("updated_at"))))
            if len(gists) < PER_PAGE:
                break
    finally:
        session.close()
    return items


def gist_watch(token, *, lister=list_public, fetcher=None, now=None):
    """Read new public gists once, match them for every workspace and return the new findings."""
    from app import platform_settings as ps
    from app.auto_monitoring import fan_out, verified_domains
    started = now or datetime.now(timezone.utc)
    previous = _published(ps.get(SINCE_SETTING)) or started - FIRST_WINDOW
    since = (min(previous, started) - OVERLAP).strftime("%Y-%m-%dT%H:%M:%SZ")
    domains = [domain for _, domain in verified_domains()]
    count = 0
    if domains:
        items = gist_items(token, domains, since, lister=lister, fetcher=fetcher)
        count = fan_out(SOURCE, LOCATION, items)
    ps.save(SINCE_SETTING, started.strftime("%Y-%m-%dT%H:%M:%SZ"))
    return count
