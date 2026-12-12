"""GitHub-wide code search for a verified domain (needs any GitHub token; no repository list).

The search API returns matching files with short text fragments around the match. Only those fragments are analysed
(masked like every other finding); files are not downloaded. GitHub allows 10 code searches per minute per token.
"""
import json
import re

import requests

from app.collection import source_check
from app.pipeline import ingest_text
from app.scope import scan_domain

ENDPOINT = "https://api.github.com/search/code"
MAX_RESULTS = 50
REPO = re.compile(r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}", re.ASCII)


def search_code(query, token, *, page_size=MAX_RESULTS):
    headers = {"Accept": "application/vnd.github.text-match+json", "Authorization": f"Bearer {token}",
               "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "EXILENS-code-search"}
    with requests.get(ENDPOINT, headers=headers, params={"q": query, "per_page": page_size}, timeout=(5, 20),
                      allow_redirects=False, stream=True) as reply:
        if reply.status_code in (401, 403) and "rate limit" not in reply.text.lower():
            raise ValueError("The GitHub token was rejected.")
        if reply.status_code in (403, 429):
            raise ValueError("GitHub rate limit reached. The next check retries later.")
        if reply.status_code != 200:
            raise ValueError(f"GitHub returned HTTP {reply.status_code}")
        data = bytearray()
        for chunk in reply.iter_content(65536):
            data.extend(chunk)
            if len(data) > 4_000_000:
                raise ValueError("GitHub response exceeds the size limit.")
    payload = json.loads(data)
    if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        raise ValueError("Unexpected GitHub response.")
    return payload["items"]


def github_code_search(asset_id, token, *, search=None):
    """Record public code that mentions the verified domain; return new findings."""
    domain = scan_domain(asset_id)
    with source_check(asset_id, "github_search", "github.com") as run:
        for item in (search or search_code)(f'"{domain}"', token)[:MAX_RESULTS]:
            if not isinstance(item, dict):
                continue
            repo = (item.get("repository") or {}).get("full_name")
            url = item.get("html_url")
            if not isinstance(repo, str) or not REPO.fullmatch(repo) or not isinstance(url, str) \
                    or not url.startswith(f"https://github.com/{repo}/"):
                continue
            fragments = [m.get("fragment") for m in item.get("text_matches") or [] if isinstance(m, dict)]
            text = "\n".join(f for f in fragments if isinstance(f, str))[:20_000]
            if text:
                run.findings += ingest_text("github_search", repo[:128], url[:1024], text, asset_id=asset_id,
                                            visibility="public")
        return run.findings
