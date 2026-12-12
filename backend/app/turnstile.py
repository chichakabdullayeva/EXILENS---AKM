"""Cloudflare Turnstile (free) on registration and password reset: keeps bots from creating workspaces or mailing.

When a platform administrator saves a Turnstile site key and secret key, the registration and forgot-password forms
show the Turnstile widget and the API verifies its token with Cloudflare before doing anything. Without the keys the
forms work as before. The browser loads https://challenges.cloudflare.com only when Turnstile is configured.
"""
import time

import requests

VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
ORIGIN = "https://challenges.cloudflare.com"
FAILED = "Complete the check that you are human, then try again."
_cache = {"at": 0.0, "value": None}


def keys():
    """(site key, secret key) when both are configured, else None (cached for 60 s: it is read on every page)."""
    if time.monotonic() - _cache["at"] < 60:
        return _cache["value"]
    from app import platform_settings as ps
    site, secret = ps.get("turnstile_site_key").strip(), ps.get("turnstile_secret_key").strip()
    _cache.update(at=time.monotonic(), value=(site, secret) if site and secret else None)
    return _cache["value"]


def reset_cache():
    _cache.update(at=0.0, value=None)


def site_key():
    found = keys()
    return found[0] if found else None


def verify(token, remote_ip=None, *, post=None):
    """Raise ValueError(FAILED) unless Cloudflare confirms the token (does nothing when Turnstile is off)."""
    found = keys()
    if found is None:
        return
    if not token or len(token) > 2048:
        raise ValueError(FAILED)
    data = {"secret": found[1], "response": token}
    if remote_ip:
        data["remoteip"] = remote_ip
    try:
        reply = (post or requests.post)(VERIFY_URL, data=data, timeout=8, allow_redirects=False)
        ok = reply.status_code == 200 and reply.json().get("success") is True
    except (requests.RequestException, ValueError, OSError):
        ok = False
    if not ok:
        raise ValueError(FAILED)
