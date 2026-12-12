"""Operator-configured repository and forum sources for verified assets."""
import base64
import hashlib
import json
import os
import re
from html import unescape
from urllib.parse import parse_qs, quote, urlsplit

import requests
from defusedxml import ElementTree

from app.collectors.forum_http import fetch_forum
from app.collection import source_check
from app.detector import Entity
from app.pipeline import ingest_text
from app.scope import scan_domain


def https_url(value):
    parsed = urlsplit(value)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
        raise ValueError("Expected an operator-configured HTTPS URL.")
    return value


def fetch(url, **kwargs):
    with requests.get(url, stream=True, allow_redirects=False, timeout=(4, 12), **kwargs) as reply:
        if reply.status_code != 200:
            raise ValueError(f"Source returned HTTP {reply.status_code}")
        data = bytearray()
        for chunk in reply.iter_content(8192):
            data.extend(chunk)
            if len(data) > 2_000_000:
                raise ValueError("Source response exceeds 2 MB.")
        return bytes(data), reply.links


def forum_entries(location):
    """Fetch one RSS/Atom feed through the SSRF-guarded transport and return its (link, text) entries."""
    data = fetch_forum(location)
    root = ElementTree.fromstring(data)
    if root.tag.split("}")[-1] not in ("rss", "feed", "RDF"):
        raise ValueError("Expected an RSS or Atom feed.")
    entries = []
    for entry in root.findall(".//{*}item") + root.findall(".//{*}entry"):
        fields = {}
        for child in entry:
            key = child.tag.split("}")[-1]
            fields[key] = child.get("href") or "".join(child.itertext())
        body = unescape(re.sub(r"<[^>]*>", " ", " ".join(fields.get(k, "") for k in
                           ("title", "description", "summary", "content", "encoded"))))
        link = fields.get("link", "")
        parsed = urlsplit(link)
        if parsed.scheme != "https" or parsed.netloc != urlsplit(location).netloc or len(link) > 1024:
            identity = fields.get("id") or fields.get("guid") or fields.get("title") or body
            link = location.split("?")[0] + "#entry-" + hashlib.sha256(identity.encode()).hexdigest()[:24]
        entries.append((link, body))
    return entries


def forum(asset_id, location):
    # Reject credentials and fragments before the location enters source history.
    https_url(location)
    with source_check(asset_id, "forum", location) as run:
        for link, body in forum_entries(location):
            run.findings += ingest_text("forum", urlsplit(location).hostname[:128], link, body, asset_id=asset_id, visibility="public")
        return run.findings


def github(asset_id, repo, token_env, files=()):
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo, re.ASCII) or any(part in (".", "..") for part in repo.split("/")):
        raise ValueError("Expected GitHub owner/repository.")
    token = os.environ[token_env]
    headers = {"Accept": "application/vnd.github+json", "Authorization": f"Bearer {token}"}
    endpoint = f"https://api.github.com/repos/{repo}"
    domain = scan_domain(asset_id)
    with source_check(asset_id, "github", repo) as run:
        params = {"hide_secret": "true", "state": "open", "per_page": 100}
        used_cursors = set()
        while True:
            data, links = fetch(endpoint + "/secret-scanning/alerts", headers=headers, params=params)
            for item in json.loads(data):
                number = int(item["number"])
                kind = item.get("secret_type") or "unspecified"
                if not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", kind):
                    kind = "unspecified"
                url = f"https://github.com/{repo}/security/secret-scanning/{number}"
                run.findings += ingest_text("github", repo[:128], url, f"{domain} repository alert {kind}",
                                            asset_id=asset_id, provider_indicator=Entity("github_alert", kind),
                                            visibility="public" if item.get("publicly_leaked") is True else "unknown",
                                            validity=item.get("validity") if item.get("validity") in
                                            ("active","inactive") else "unknown")
            if "next" not in links:
                break
            cursor = parse_qs(urlsplit(links["next"]["url"]).query).get("after", [None])[0]
            if not cursor or cursor in used_cursors:
                raise ValueError("Invalid GitHub pagination cursor.")
            used_cursors.add(cursor)
            params["after"] = cursor
        repo_visibility = "unknown"
        if files:
            metadata, _ = fetch(endpoint, headers=headers)
            if json.loads(metadata).get("visibility") in ("public", "private", "internal"):
                repo_visibility = json.loads(metadata)["visibility"]
        for path in files:
            if not path or any(part in ("", ".", "..") for part in path.split("/")):
                raise ValueError("Invalid repository file path.")
            data, _ = fetch(endpoint + "/contents/" + quote(path, safe="/"), headers=headers)
            obj = json.loads(data)
            if obj.get("encoding") != "base64" or obj.get("size", 0) > 200000:
                raise ValueError("Expected a repository text file up to 200 KB.")
            text = base64.b64decode(obj["content"]).decode()
            url = f"https://github.com/{repo}/blob/HEAD/{quote(path, safe='/')}"
            run.findings += ingest_text("github", repo[:128], url, text, asset_id=asset_id,
                                        visibility=repo_visibility, environment="test" if
                                        {"test","tests","examples","fixtures"}.intersection(path.lower().split("/"))
                                        else "unknown")
        return run.findings
