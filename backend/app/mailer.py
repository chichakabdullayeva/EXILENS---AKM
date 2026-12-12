"""Transactional email through Resend (https://resend.com) for verification and password reset links.

Configured in Settings -> Platform (or RESEND_API_KEY, EXILENS_EMAIL_FROM, EXILENS_PUBLIC_URL). Links always use the
configured public URL, never the request's Host header, so a forged Host cannot redirect a reset link. Messages carry
no findings or other workspace data.
"""
import html
import os
import re
from urllib.parse import urlsplit

import requests

from app import platform_settings

ENDPOINT = "https://api.resend.com/emails"
SEND_FAILED = "The email could not be sent. Try again later."
NOT_CONFIGURED = "Email is not configured on this server."
SENDER = re.compile(r"^(?:[^<>@\r\n]{1,60} )?<?[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}>?$")


def public_url():
    """The HTTPS origin used in links: the saved setting, else the first HTTPS allowed origin."""
    candidates = [platform_settings.get("public_url")]
    candidates += [o.strip() for o in os.getenv("EXILENS_ALLOWED_ORIGINS", "").split(",")]
    for value in candidates:
        value = (value or "").strip().rstrip("/")
        parts = urlsplit(value)
        if parts.scheme == "https" and parts.hostname and not parts.path and not parts.query and "@" not in value:
            return value
    return ""


def sender():
    value = " ".join(platform_settings.get("email_from").split())
    return value if SENDER.fullmatch(value) else ""


def configured():
    return bool(platform_settings.get("resend_api_key") and sender() and public_url())


def link(path, token):
    return f"{public_url()}{path}?token={token}"


def send(to, subject, text, *, transport=None):
    """Send one message; raises ValueError(SEND_FAILED) on any failure (details are not exposed)."""
    key = platform_settings.get("resend_api_key")
    if not configured():
        raise ValueError(NOT_CONFIGURED)
    body = "".join(f"<p>{html.escape(part).replace(chr(10), '<br>')}</p>" for part in text.split("\n\n"))
    payload = {"from": sender(), "to": [to], "subject": subject, "text": text,
               "html": f'<div style="font-family:Arial,sans-serif;font-size:15px;color:#111">{body}</div>'}
    post = transport or requests.post
    try:
        response = post(ENDPOINT, json=payload, headers={"Authorization": f"Bearer {key}"}, timeout=10,
                        allow_redirects=False)
    except requests.RequestException:
        raise ValueError(SEND_FAILED) from None
    if not 200 <= response.status_code < 300:
        raise ValueError(SEND_FAILED)
