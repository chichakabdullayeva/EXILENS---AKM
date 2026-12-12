"""Search public Reddit posts that mention a verified workspace domain.

Ported from the jamil branch. A workspace source is either one public
subreddit name or ``*`` for a Reddit-wide search. Reddit API access requires
REDDIT_USER_AGENT plus either REDDIT_ACCESS_TOKEN or the refresh-token trio
(REDDIT_CLIENT_ID, REDDIT_CLIENT_SECRET, REDDIT_REFRESH_TOKEN).
"""
import json
import os
import re

import requests

from app.collection import source_check
from app.pipeline import ingest_text
from app.scope import scan_domain

API = "https://oauth.reddit.com"
EVERYWHERE = "*"
COMMUNITY = re.compile(r"[a-z0-9_]{2,21}")
POST_ID = re.compile(r"[a-z0-9]{1,16}")
PUBLIC_TYPES = {"public", "restricted"}


def normalize_subreddit(value):
    value = value.strip().lower().removeprefix("https://www.reddit.com").strip("/")
    value = value.removeprefix("r/")
    if value in (EVERYWHERE, "all"):
        return EVERYWHERE
    if not COMMUNITY.fullmatch(value):
        raise ValueError("Enter a subreddit name such as netsec, or * for all of Reddit.")
    return value


def access_headers():
    agent = os.getenv("REDDIT_USER_AGENT", "").strip()
    token = os.getenv("REDDIT_ACCESS_TOKEN", "").strip()
    refresh = os.getenv("REDDIT_REFRESH_TOKEN", "").strip()
    if refresh and agent:
        client_id = os.getenv("REDDIT_CLIENT_ID", "").strip()
        secret = os.getenv("REDDIT_CLIENT_SECRET", "").strip()
        if not client_id or not secret:
            raise ValueError("Reddit refresh requires REDDIT_CLIENT_ID and REDDIT_CLIENT_SECRET.")
        reply = requests.post("https://www.reddit.com/api/v1/access_token", auth=(client_id, secret),
                              headers={"User-Agent": agent}, timeout=(4, 10), allow_redirects=False,
                              data={"grant_type": "refresh_token", "refresh_token": refresh})
        if reply.status_code != 200:
            raise ValueError("Reddit token refresh was unsuccessful.")
        token = reply.json().get("access_token", "")
    if not token or not agent:
        raise ValueError("Reddit monitoring is not configured on this server.")
    return {"Authorization": f"Bearer {token}", "User-Agent": agent}


def _get(path, headers, params=None):
    with requests.get(API + path, headers=headers, params=params, timeout=(4, 10),
                      allow_redirects=False, stream=True) as reply:
        if reply.status_code != 200:
            raise ValueError(f"Reddit returned HTTP {reply.status_code}")
        body = bytearray()
        for chunk in reply.iter_content(8192):
            body.extend(chunk)
            if len(body) > 512_000:
                raise ValueError("Reddit response exceeds the size limit.")
    return json.loads(body)


def subreddit(asset_id, location, *, get=None, headers=None):
    """Read up to 25 newest posts that quote the domain; return new findings."""
    community = normalize_subreddit(location)
    domain = scan_domain(asset_id)
    fetch = get or _get
    headers = headers if headers is not None else access_headers()
    with source_check(asset_id, "reddit", community) as run:
        scoped = community != EVERYWHERE
        path = f"/r/{community}" if scoped else ""
        if scoped and fetch(path + "/about", headers)["data"].get("subreddit_type") not in PUBLIC_TYPES:
            raise ValueError("Subreddit is not public.")
        posts = fetch(path + "/search", headers, {"q": f'"{domain}"', "restrict_sr": str(scoped).lower(),
                                                  "sort": "new", "type": "link", "limit": 25, "raw_json": 1})
        public = {}
        for item in posts["data"]["children"][:25]:
            post = item.get("data", {})
            name, post_id = str(post.get("subreddit", "")).lower(), str(post.get("id", ""))
            if (item.get("kind") != "t3" or not COMMUNITY.fullmatch(name) or not POST_ID.fullmatch(post_id)
                    or (scoped and name != community)):
                continue
            body = post.get("selftext") or ""
            if body in ("[removed]", "[deleted]"):
                continue
            if not scoped:
                if name not in public:
                    if len(public) >= 25:
                        continue
                    public[name] = fetch(f"/r/{name}/about", headers)["data"].get("subreddit_type") in PUBLIC_TYPES
                if not public[name]:
                    continue
            run.findings += ingest_text("reddit", f"r/{name}", f"https://www.reddit.com/r/{name}/comments/{post_id}/",
                                        f"{post.get('title') or ''}\n{body}", asset_id=asset_id, visibility="public")
        return run.findings
