"""Passive discovery from an indexed web search and a redacted intelligence feed."""
import hashlib
import json
import os
import re
from html import unescape
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from app.collection import source_check
from app.collectors.feeds import fetch, https_url
from app.detector import Entity, extract_entities
from app.pipeline import ingest_text
from app.scope import scan_domain

SEARCH_TYPES = {"forum_search": "Forum search", "telegram_search": "Telegram search", "paste_search": "Paste search"}
# Hosts searched automatically for every verified domain when Brave Search is configured.
AUTOMATIC_SEARCHES = (("telegram_search", "t.me"), ("paste_search", "pastebin.com"), ("paste_search", "rentry.co"))
DISCOVERY_TYPES = (*SEARCH_TYPES, "darkweb_feed")
BRAVE_ENDPOINT = "https://api.search.brave.com/res/v1/web/search"
BRAVE_STORAGE_ENV = "BRAVE_SEARCH_STORAGE_ALLOWED"
SEARCH_LIMIT = 10
TELEGRAM_POST = re.compile(r"/(?:s/)?([A-Za-z][A-Za-z0-9_]{4,31})/([1-9][0-9]{0,18})/?")
FORUM_ENTRY_PARAMS = {"id", "p", "t", "tid", "threadid", "topic"}


def public_result_url(value, host, *, telegram):
    if not isinstance(value, str) or len(value) > 1024 or any(char.isspace() for char in value):
        return None
    try:
        parsed = urlsplit(https_url(value))
        if parsed.hostname != host or parsed.port not in (None, 443):
            return None
    except ValueError:
        return None
    if telegram:
        post = TELEGRAM_POST.fullmatch(parsed.path)
        return f"https://t.me/{post[1].lower()}/{post[2]}" if post else None
    identifiers = sorted((name, number) for name, number in parse_qsl(parsed.query)
                         if name in FORUM_ENTRY_PARAMS and re.fullmatch(r"[0-9]{1,20}(?:\.[0-9]{1,10})?", number))
    return urlunsplit(("https", host, parsed.path or "/", urlencode(identifiers), ""))


def search_public_index(asset_id, source, host):
    domain = scan_domain(asset_id)
    with source_check(asset_id, source, host) as run:
        from app import platform_settings
        if not platform_settings.flag("brave_storage_rights"):
            raise ValueError("Brave discovery requires a plan with search result storage rights.")
        token = platform_settings.get("brave_api_key")
        if not token:
            raise ValueError("Brave Search is not configured on this server.")
        data, _ = fetch(BRAVE_ENDPOINT, headers={"X-Subscription-Token": token, "Accept": "application/json"},
                        params={"q": f'"{domain}" site:{host}', "count": SEARCH_LIMIT,
                                "result_filter": "web", "text_decorations": "false"})
        payload = json.loads(data)
        if not isinstance(payload, dict):
            raise ValueError("Invalid search response.")
        web = payload.get("web")
        if web is None:
            return 0
        if not isinstance(web, dict) or not isinstance(web.get("results"), list):
            raise ValueError("Invalid search response.")
        indicator = Entity("domain", domain)
        for result in web["results"][:SEARCH_LIMIT]:
            if not isinstance(result, dict):
                continue
            url = public_result_url(result.get("url"), host, telegram=source == "telegram_search")
            if url is None:
                continue
            snippet = " ".join(result[key] for key in ("title", "description")
                               if isinstance(result.get(key), str))
            text = unescape(re.sub(r"<[^>]*>", "", snippet[:16_000]))
            # Index snippets can be stale. Keep the scoped mention and the source
            # reference, without treating a snippet as evidence of exposure.
            if indicator in extract_entities(text, domain):
                run.findings += ingest_text(source, SEARCH_TYPES[source], url, domain,
                                            asset_id=asset_id, provider_indicator=indicator)
        return run.findings


def read_intelligence_feed(asset_id, url, token_env=None):
    domain = scan_domain(asset_id)
    with source_check(asset_id, "darkweb_feed", urlsplit(url).hostname) as run:
        headers = {"Accept": "application/json"}
        if token_env:
            headers["Authorization"] = "Bearer " + os.environ[token_env]
        data, _ = fetch(url, headers=headers, params={"domain": domain})
        items = json.loads(data)["items"]
        if not isinstance(items, list) or len(items) > 100:
            raise ValueError("Expected up to 100 redacted intelligence events.")
        for item in items:
            if not isinstance(item, dict) or item.get("domain") != domain:
                continue
            ref = item.get("id")
            if not isinstance(ref, str) or not 1 <= len(ref) <= 128:
                continue
            digest = hashlib.sha256(ref.encode()).hexdigest()
            run.findings += ingest_text(
                "darkweb_feed", "Dark web intelligence feed", f"{url}#report-{digest}", domain,
                asset_id=asset_id, provider_indicator=Entity("domain", domain),
            )
        return run.findings
