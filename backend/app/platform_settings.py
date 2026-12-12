"""Platform-wide provider settings that a platform administrator manages in the UI.

Provider API keys are stored encrypted (Fernet) in `platform_settings` and are never returned to the browser. The
worker reads them on every cycle, so a saved key takes effect without a restart. When a setting has not been saved,
the matching environment variable is used, so existing deployments keep working.

Encryption key: EXILENS_PLATFORM_ENCRYPTION_KEY, or the existing EXILENS_TELEGRAM_ENCRYPTION_KEY when the platform key
is not configured (one fewer secret to create for small deployments).
"""
import os

from cryptography.fernet import Fernet, InvalidToken

from app.db import get_session
from app.platform_models import PlatformSetting

KEY_ENVS = ("EXILENS_PLATFORM_ENCRYPTION_KEY", "EXILENS_TELEGRAM_ENCRYPTION_KEY")
ENCRYPTION_UNAVAILABLE = "Credential encryption is not configured on this server."
DEFAULT_KEYWORDS = ("leak", "combolist", "database dump", "data breach", "stealer logs")

# name: (secret, environment fallback)
SETTINGS = {
    "github_token": (True, "GITHUB_TOKEN"),
    "brave_api_key": (True, "BRAVE_SEARCH_API_KEY"),
    "brave_storage_rights": (False, "BRAVE_SEARCH_STORAGE_ALLOWED"),
    "telegram_keywords": (False, None),
    "telegram_auto_add": (False, None),
    "resend_api_key": (True, "RESEND_API_KEY"),
    "email_from": (False, "EXILENS_EMAIL_FROM"),
    "public_url": (False, "EXILENS_PUBLIC_URL"),
    "google_client_id": (False, "GOOGLE_CLIENT_ID"),
    "google_client_secret": (True, "GOOGLE_CLIENT_SECRET"),
    "worker_ping_url": (True, "EXILENS_WORKER_PING_URL"),   # external heartbeat check (contains its own token)
    # Off-site encrypted backups to any S3-compatible bucket (Backblaze B2, Cloudflare R2, AWS S3).
    "backup_s3_endpoint": (False, "EXILENS_BACKUP_S3_ENDPOINT"),
    "backup_s3_region": (False, "EXILENS_BACKUP_S3_REGION"),
    "backup_s3_bucket": (False, "EXILENS_BACKUP_S3_BUCKET"),
    "backup_s3_access_key": (True, "EXILENS_BACKUP_S3_ACCESS_KEY"),
    "backup_s3_secret_key": (True, "EXILENS_BACKUP_S3_SECRET_KEY"),
    # Cloudflare Turnstile on registration and password reset (bot protection).
    "turnstile_site_key": (False, "EXILENS_TURNSTILE_SITE_KEY"),
    "turnstile_secret_key": (True, "EXILENS_TURNSTILE_SECRET_KEY"),
    # Set by the worker when Telegram answers 403 to the global post search (epoch seconds; re-checked weekly).
    "telegram_global_refused": (False, None),
    # Set by the worker: the time of the last read of the public GitHub gist stream (app.collectors.gists).
    "gist_since": (False, None),
    # Dark-web intelligence (app.darkweb). Ransomware.live data may be used commercially only with the owner's written
    # approval, so its collector stays off until an administrator records that approval ("1").
    "ransomware_live_approved": (False, None),
    "ransomware_live_api_key": (True, "RANSOMWARE_LIVE_API_KEY"),
    "darkweb_onion_allowlist": (False, "DARKWEB_ONION_ALLOWLIST"),   # reviewed onion pages, one per line
    # Release 1.26 sources. OpenPhish's free feed forbids commercial use without written consent: off until an
    # administrator records that consent ("1"). The others need an operator account or token and stay off without one.
    "openphish_approved": (False, None),
    "bluesky_handle": (False, "BLUESKY_HANDLE"),
    "bluesky_app_password": (True, "BLUESKY_APP_PASSWORD"),          # an app password, never the account password
    "gitlab_token": (True, "GITLAB_TOKEN"),                          # read_api scope is enough
    "mastodon_instance": (False, "MASTODON_INSTANCE"),
    "mastodon_token": (True, "MASTODON_TOKEN"),                      # read:search scope
    "matrix_homeserver": (False, "MATRIX_HOMESERVER"),
    "matrix_token": (True, "MATRIX_ACCESS_TOKEN"),
    "matrix_rooms": (False, "MATRIX_ROOMS"),                         # reviewed public room IDs, one per line
    "common_crawl_off": (False, "EXILENS_COMMON_CRAWL_OFF"),          # "1" switches the Common Crawl index check off
    # Read positions kept by the worker (not secrets).
    "bluesky_since": (False, None),
    "gitlab_since": (False, None),
    "mastodon_since": (False, None),
    "matrix_since": (False, None),
}


def cipher():
    for env in KEY_ENVS:
        key = os.getenv(env, "").strip()
        if key:
            try:
                return Fernet(key.encode("ascii"))
            except ValueError:
                break
    raise ValueError(ENCRYPTION_UNAVAILABLE)


def encryption_ready():
    try:
        cipher()
        return True
    except ValueError:
        return False


def _stored(name):
    with get_session() as db:
        row = db.get(PlatformSetting, name)
        return (row.value, row.secret, row.updated_at) if row else None


def get(name):
    """The effective value: saved in the UI, else the environment fallback, else ''."""
    secret, env = SETTINGS[name]
    stored = _stored(name)
    if stored is not None:
        value, is_secret, _ = stored
        if not is_secret:
            return value
        try:
            return cipher().decrypt(value.encode("ascii")).decode()
        except (InvalidToken, ValueError):
            return ""
    return os.getenv(env, "").strip() if env else ""


def flag(name):
    return get(name).strip() == "1"


def keywords():
    stored = _stored("telegram_keywords")
    raw = stored[0] if stored else ",".join(DEFAULT_KEYWORDS)
    return [k for k in (part.strip() for part in raw.split(",")) if k]


def save(name, value):
    """Store a value ('' removes it, falling back to the environment)."""
    secret, _ = SETTINGS[name]
    with get_session() as db, db.begin():
        row = db.get(PlatformSetting, name)
        if value == "":
            if row is not None:
                db.delete(row)
            return
        stored = cipher().encrypt(value.encode()).decode("ascii") if secret else value
        if row is None:
            db.add(PlatformSetting(name=name, value=stored, secret=secret))
        else:
            row.value, row.secret = stored, secret


def origin(name):
    """'saved', 'environment' or None: where the effective value comes from (never the value itself)."""
    secret, env = SETTINGS[name]
    if _stored(name) is not None:
        return "saved"
    return "environment" if env and os.getenv(env, "").strip() else None
