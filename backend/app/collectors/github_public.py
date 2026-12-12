"""Bounded scan of one explicitly approved public GitHub repository.

Ported from the jamil branch to the workspace model: the owner names a public
repository for a verified domain, and EXILENS reads a limited number of small
text files at the default branch's latest commit. No general GitHub search,
no private repositories and no raw file bodies are stored.
"""
import base64
import binascii
import json
import re
from urllib.parse import quote, urlsplit

import requests

from app.collection import source_check
from app.pipeline import ingest_text
from app.scope import scan_domain

API = "https://api.github.com"
MAX_FILES = 25
MAX_FILE_BYTES = 40_000
MAX_RESPONSE_BYTES = 1_000_000
TEXT_SUFFIXES = (".py", ".js", ".ts", ".json", ".md", ".txt", ".yaml", ".yml", ".env", ".toml",
                 ".ini", ".cfg", ".conf", ".properties", ".sh", ".xml", ".sql", ".csv")
SKIPPED_DIRS = {".git", "node_modules", ".venv", "venv", "vendor", "dist", "build"}
REPO = re.compile(r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}", re.ASCII)
SHA = re.compile(r"[a-f0-9]{40}")
PATH = re.compile(r"[A-Za-z0-9_.\-/]{1,180}", re.ASCII)
TOKEN_ENV = "GITHUB_TOKEN"


def normalize_repository(value):
    """Accept owner/repo or https://github.com/owner/repo and return owner/repo."""
    value = value.strip().removesuffix("/").removesuffix(".git")
    if value.startswith(("https://", "http://")):
        parsed = urlsplit(value)
        if (parsed.scheme != "https" or parsed.hostname != "github.com" or parsed.query
                or parsed.fragment or parsed.username or parsed.password or parsed.port):
            raise ValueError("Enter a public github.com repository as owner/repository.")
        value = parsed.path.strip("/")
    if not REPO.fullmatch(value) or any(part in (".", "..") for part in value.split("/")):
        raise ValueError("Enter a public github.com repository as owner/repository.")
    return value.lower()


def _get(url):
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
               "User-Agent": "EXILENS-public-repository-monitor"}
    from app import platform_settings
    token = platform_settings.get("github_token")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    with requests.get(url, headers=headers, timeout=(4, 12), allow_redirects=False, stream=True) as reply:
        if reply.status_code in (403, 429):
            raise ValueError("GitHub rate limit reached. Configure GITHUB_TOKEN or retry later.")
        if reply.status_code == 404:
            raise ValueError("Repository is not public or does not exist.")
        if reply.status_code != 200:
            raise ValueError(f"GitHub returned HTTP {reply.status_code}")
        data = bytearray()
        for chunk in reply.iter_content(8192):
            data.extend(chunk)
            if len(data) > MAX_RESPONSE_BYTES:
                raise ValueError("GitHub response exceeds the size limit.")
    payload = json.loads(data)
    if not isinstance(payload, dict):
        raise ValueError("Unexpected GitHub response.")
    return payload


def eligible(entry):
    path, size = entry.get("path"), entry.get("size")
    if (entry.get("type") != "blob" or not isinstance(path, str) or not PATH.fullmatch(path)
            or entry.get("mode") not in ("100644", "100755") or not isinstance(entry.get("sha"), str)
            or not SHA.fullmatch(entry["sha"]) or type(size) is not int or not 0 < size <= MAX_FILE_BYTES):
        return False
    parts = path.split("/")
    if any(part in ("", ".", "..") or part in SKIPPED_DIRS for part in parts):
        return False
    name = parts[-1].lower()
    return name.startswith(".env") or name.endswith(TEXT_SUFFIXES)


def blob_text(blob):
    if blob.get("encoding") != "base64" or not isinstance(blob.get("content"), str):
        return None
    try:
        data = base64.b64decode(blob["content"].replace("\n", ""), validate=True)
    except (binascii.Error, ValueError):
        return None
    if len(data) > MAX_FILE_BYTES or b"\0" in data:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def environment_for(path):
    parts = {part.lower() for part in path.split("/")}
    return "test" if parts & {"test", "tests", "examples", "example", "fixtures", "samples"} else "unknown"


SENSITIVE_NAMES = ("config", "setting", "secret", "credential", "password", "database", "prod", "deploy")
LOW_VALUE_DIRS = {".github", "docs", "doc"}


def scan_order(entry):
    """Spend the file budget where leaks are likeliest: .env, then config-like, boilerplate last."""
    path = entry["path"].lower()
    parts = path.split("/")
    name = parts[-1]
    if name.startswith(".env") or name.endswith(".env"):
        tier = 0
    elif any(word in name for word in SENSITIVE_NAMES):
        tier = 1
    elif parts[0] in LOW_VALUE_DIRS:
        tier = 3
    else:
        tier = 2
    return tier, len(parts), path


def public_repository(asset_id, repository, *, fetch=None):
    """Scan a public repository for the verified domain; return new findings."""
    repo = normalize_repository(repository)
    get = fetch or _get
    domain = scan_domain(asset_id)
    with source_check(asset_id, "github_public", repo) as run:
        info = get(f"{API}/repos/{repo}")
        if info.get("private") is not False:
            raise ValueError("Repository is not public or does not exist.")
        branch = info.get("default_branch")
        if not isinstance(branch, str) or not re.fullmatch(r"[A-Za-z0-9_./-]{1,100}", branch) or ".." in branch:
            raise ValueError("Repository default branch is invalid.")
        commit = get(f"{API}/repos/{repo}/commits/{quote(branch, safe='')}")
        sha = commit.get("sha")
        tree_sha = (commit.get("commit") or {}).get("tree", {}).get("sha")
        if not all(isinstance(value, str) and SHA.fullmatch(value) for value in (sha, tree_sha)):
            raise ValueError("Repository revision is invalid.")
        tree = get(f"{API}/repos/{repo}/git/trees/{tree_sha}?recursive=1")
        if not isinstance(tree.get("tree"), list):
            raise ValueError("Repository tree is unavailable.")
        files = sorted((entry for entry in tree["tree"] if isinstance(entry, dict) and eligible(entry)),
                       key=scan_order)
        for entry in files[:MAX_FILES]:
            text = blob_text(get(f"{API}/repos/{repo}/git/blobs/{entry['sha']}"))
            if not text or domain not in text.lower():
                continue
            url = f"https://github.com/{repo}/blob/{sha}/{quote(entry['path'], safe='/._-')}"
            run.findings += ingest_text("github_public", repo[:128], url, text, asset_id=asset_id,
                                        visibility="public", environment=environment_for(entry["path"]))
        return run.findings
