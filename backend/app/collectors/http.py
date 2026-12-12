"""Bounded HTTP reads shared by the 1.26 connectors (KEV, EPSS, phishing feeds, MISP, Bluesky, GitLab, Common Crawl,
Mastodon, Matrix, Discord).

Every read: HTTPS only, no redirects followed (a redirect could point anywhere), a hard size cap read from the raw
stream, a connect and read timeout, a fixed User-Agent and readable errors (`ValueError`) for refused credentials,
rate limits and other failures. Errors never include the response body or the credential. Tests inject `get`.
"""
import json
from urllib.parse import urlsplit

import requests

USER_AGENT = "EXILENS-monitor (+https://exilens.site)"


class RateLimited(ValueError):
    """The provider asked us to slow down; the job backs off and retries later."""


def https_only(url):
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise ValueError("Only https:// addresses without a user name or password are allowed.")
    return url


def read(url, *, provider, params=None, headers=None, limit=5_000_000, timeout=20, get=None, method="GET", body=None):
    """The response body (bytes) of one request, or ValueError with a readable reason."""
    https_only(url)
    get = get or (requests.get if method == "GET" else requests.post)
    head = {"User-Agent": USER_AGENT, **(headers or {})}
    kwargs = {"params": params, "headers": head, "timeout": (5, timeout), "allow_redirects": False, "stream": True}
    if body is not None:
        kwargs["json"] = body
    try:
        with get(url, **kwargs) as reply:
            status = reply.status_code
            if status in (401, 403):
                raise ValueError(f"{provider} refused the request (HTTP {status}); check the credential or permission.")
            if status == 429:
                raise RateLimited(f"{provider} rate limit reached. The next check retries later.")
            if status != 200:
                raise ValueError(f"{provider} returned HTTP {status}.")
            data = reply.raw.read(limit + 1, decode_content=True)
    except requests.Timeout:
        raise ValueError(f"{provider} did not answer in time.") from None
    except requests.ConnectionError:
        raise ValueError(f"{provider} could not be reached.") from None
    if len(data) > limit:
        raise ValueError(f"{provider} response exceeds the size limit.")
    return data


def read_json(url, **kwargs):
    data = read(url, **kwargs)
    try:
        return json.loads(data or b"null")
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise ValueError(f"{kwargs.get('provider', 'The provider')} returned a response that is not JSON.") from None


def read_text(url, **kwargs):
    return read(url, **kwargs).decode("utf-8", errors="replace")
