"""Encrypted backups of the whole database, downloadable by platform administrators and copied off-site daily.

A backup is every table exported as JSON (portable between PostgreSQL and SQLite), gzip-compressed and encrypted with
Fernet (AES-128-CBC + HMAC-SHA256). The key is EXILENS_BACKUP_KEY, or the platform encryption key when no separate
backup key is set; without the key a backup cannot be read, so keep it outside the hosting provider. Restore with
`python tools/restore_backup.py <file>` into an empty database.

Off-site copies: when an S3-compatible bucket is configured (Backblaze B2, Cloudflare R2, AWS S3 or any other), the
worker uploads one backup a day with an AWS Signature Version 4 request. Old copies are removed by the bucket's
lifecycle rules (set one up in the storage provider).
"""
import base64
import gzip
import hashlib
import hmac
import json
import os
from datetime import date, datetime, timezone
from decimal import Decimal
from urllib.parse import quote, urlsplit

import requests
from cryptography.fernet import Fernet
from sqlalchemy import insert, select

from app.db import engine
from app.models import Base

FORMAT = "exilens-backup/1"
KEY_ENV = "EXILENS_BACKUP_KEY"
S3_SETTINGS = ("backup_s3_endpoint", "backup_s3_region", "backup_s3_bucket", "backup_s3_access_key",
               "backup_s3_secret_key")


def backup_cipher():
    key = os.getenv(KEY_ENV, "").strip()
    if key:
        return Fernet(key.encode("ascii"))
    from app.platform_settings import cipher
    return cipher()


def _encode(value):
    if isinstance(value, datetime):
        return {"$dt": value.isoformat()}
    if isinstance(value, date):
        return {"$date": value.isoformat()}
    if isinstance(value, bytes):
        return {"$b64": base64.b64encode(value).decode("ascii")}
    if isinstance(value, Decimal):
        return str(value)
    return value


def _decode(value):
    if isinstance(value, dict):
        if "$dt" in value:
            return datetime.fromisoformat(value["$dt"])
        if "$date" in value:
            return date.fromisoformat(value["$date"])
        if "$b64" in value:
            return base64.b64decode(value["$b64"])
    return value


def tables():
    """Every table, parents before children (the additive model modules are imported so none is missed)."""
    from app import (account_models, catalog_models, context_models, feature_models, notification_models,  # noqa: F401
                     platform_models, profile_models)
    return Base.metadata.sorted_tables


def export_bytes(now=None):
    """The encrypted backup of every table."""
    now = now or datetime.now(timezone.utc)
    data = {"format": FORMAT, "created": now.isoformat(), "tables": {}}
    with engine().connect() as connection:
        for table in tables():
            rows = connection.execute(select(table)).mappings().all()
            data["tables"][table.name] = [{key: _encode(value) for key, value in row.items()} for row in rows]
    raw = gzip.compress(json.dumps(data, separators=(",", ":")).encode(), compresslevel=6)
    return backup_cipher().encrypt(raw)


def read_backup(blob):
    data = json.loads(gzip.decompress(backup_cipher().decrypt(blob)))
    if data.get("format") != FORMAT:
        raise ValueError("This file is not an EXILENS backup.")
    return data


def restore(blob, target_engine):
    """Load a backup into an empty database (tables are created first). Returns {table: rows restored}."""
    data = read_backup(blob)
    Base.metadata.create_all(target_engine, tables=tables())
    counts = {}
    with target_engine.begin() as connection:
        for table in tables():
            if connection.execute(select(table).limit(1)).first() is not None:
                raise ValueError(f"The target database is not empty (table {table.name}).")
            rows = [{key: _decode(value) for key, value in row.items()} for row in data["tables"].get(table.name, [])]
            if rows:
                connection.execute(insert(table), rows)
            counts[table.name] = len(rows)
    if target_engine.dialect.name == "postgresql":
        with target_engine.begin() as connection:     # identity sequences continue after the restored rows
            for table in tables():
                for column in table.primary_key.columns:
                    if column.autoincrement is True or (column.autoincrement == "auto" and column.type.python_type is int):
                        connection.exec_driver_sql(
                            f"SELECT setval(pg_get_serial_sequence('{table.name}', '{column.name}'), "
                            f"COALESCE((SELECT MAX({column.name}) FROM {table.name}), 1))")
    return counts


def file_name(now=None):
    return f"exilens-backup-{(now or datetime.now(timezone.utc)):%Y%m%d-%H%M}.json.gz.enc"


# -- off-site copies (S3-compatible, AWS Signature Version 4) ---------------------------------------------------

def _hmac(key, text):
    return hmac.new(key, text.encode(), hashlib.sha256).digest()


def sigv4_authorization(method, url, headers, payload_hash, access_key, secret_key, region, now, service="s3"):
    """The Authorization header for a request whose `headers` (including x-amz-date) are all signed."""
    parts = urlsplit(url)
    signed = {name.lower(): " ".join(str(value).split()) for name, value in headers.items()}
    signed["host"] = parts.netloc
    names = sorted(signed)
    canonical = "\n".join([method, quote(parts.path or "/", safe="/-_.~"), parts.query,
                           "".join(f"{name}:{signed[name]}\n" for name in names), ";".join(names), payload_hash])
    day = now.strftime("%Y%m%d")
    scope = f"{day}/{region}/{service}/aws4_request"
    to_sign = "\n".join(["AWS4-HMAC-SHA256", now.strftime("%Y%m%dT%H%M%SZ"), scope,
                         hashlib.sha256(canonical.encode()).hexdigest()])
    key = _hmac(_hmac(_hmac(_hmac(("AWS4" + secret_key).encode(), day), region), service), "aws4_request")
    signature = hmac.new(key, to_sign.encode(), hashlib.sha256).hexdigest()
    return f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, SignedHeaders={';'.join(names)}, Signature={signature}"


def s3_settings():
    from app import platform_settings as ps
    values = {name: ps.get(name).strip() for name in S3_SETTINGS}
    return values if all(values.values()) and values["backup_s3_endpoint"].startswith("https://") else None


def upload(blob, name, settings, *, now=None, put=None):
    now = now or datetime.now(timezone.utc)
    url = f"{settings['backup_s3_endpoint'].rstrip('/')}/{settings['backup_s3_bucket']}/{name}"
    payload_hash = hashlib.sha256(blob).hexdigest()
    headers = {"x-amz-date": now.strftime("%Y%m%dT%H%M%SZ"), "x-amz-content-sha256": payload_hash}
    headers["Authorization"] = sigv4_authorization("PUT", url, headers, payload_hash, settings["backup_s3_access_key"],
                                                   settings["backup_s3_secret_key"], settings["backup_s3_region"], now)
    response = (put or requests.put)(url, data=blob, headers=headers, timeout=120, allow_redirects=False)
    if not 200 <= response.status_code < 300:
        raise ValueError(f"The storage provider answered HTTP {response.status_code}.")
    return url


def offsite_backup(*, now=None, put=None):
    """Daily worker job: upload one encrypted backup when a bucket is configured. Returns the size in bytes."""
    settings = s3_settings()
    if settings is None:
        return 0
    now = now or datetime.now(timezone.utc)
    blob = export_bytes(now)
    upload(blob, file_name(now), settings, now=now, put=put)
    return len(blob)
