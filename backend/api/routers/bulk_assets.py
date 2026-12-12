"""Bulk asset import: a pasted list, a CSV exported from Excel, or fingerprints hashed in the browser.

Every row goes through the same validation as a single asset (`app.workspaces.normalized_asset`) and is created
with `app.workspaces.add_asset`, so DNS challenges, owner checks and tenant scoping are unchanged. Secret and
document fingerprints arrive already hashed; the server never receives the secret itself.
"""
from __future__ import annotations

import csv
import ipaddress
import re
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select

from api.deps import service
from api.errors import ApiError
from api.security import Principal, require_owner
from app.db import get_session
from app.global_search import short_digest
from app.models import Asset
from app.workspaces import KINDS, PRIORITIES, add_asset, member, normalized_asset

router = APIRouter(prefix="/assets/bulk", tags=["assets"])

MAX_ROWS = 500
DIGEST_KINDS = ("Secret SHA-256", "Document SHA-256")
HEADER_KIND = {"kind", "type", "asset type", "növ", "tip", "тип"}
HEADER_VALUE = {"value", "asset", "dəyər", "значение"}
HEADER_PRIORITY = {"priority", "prioritet", "приоритет"}
KIND_ALIASES = {k.casefold(): k for k in KINDS} | {
    "secret": "Secret SHA-256", "document": "Document SHA-256", "repo": "Repository", "github": "Repository",
    "e-mail": "Email", "mail": "Email", "ip address": "IP"}
PRIORITY_ALIASES = {p.casefold(): p for p in PRIORITIES}
Kind = Literal["Domain", "Email", "IP", "Key identifier", "Secret SHA-256", "Document SHA-256", "Repository",
               "Project reference", "Brand", "Cloud tenant", "ASN"]
Priority = Literal["Low", "Medium", "High", "Critical"]


def detect_kind(value: str) -> str | None:
    """Best-effort type for a bare value; None when the owner has to say what it is."""
    text = value.strip()
    if re.fullmatch(r"(?:sha256:)?[0-9a-fA-F]{64}", text):
        return "Secret SHA-256"
    if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", text):
        return "Email"
    try:
        ipaddress.ip_address(text)
        return "IP"
    except ValueError:
        pass
    if re.fullmatch(r"(?i)AS\d{1,10}", text):
        return "ASN"
    if re.fullmatch(r"[A-Za-z0-9_-]+/[A-Za-z0-9._-]+", text):
        return "Repository"
    if "." in text and re.fullmatch(r"[\w.-]+", text) and not text.replace(".", "").isdigit():
        return "Domain"
    return None


def split_line(line: str) -> list[str]:
    for delimiter in ("\t", ";", ","):
        if delimiter in line:
            return [part.strip() for part in next(csv.reader([line], delimiter=delimiter))]
    return [line.strip()]


def parse_text(text: str, default_priority: str) -> list[dict]:
    rows, header = [], None
    for number, line in enumerate(text.replace("\r\n", "\n").split("\n"), start=1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = split_line(line)
        lowered = [part.casefold() for part in parts]
        if header is None and any(part in HEADER_VALUE for part in lowered):
            header = {"kind": next((i for i, p in enumerate(lowered) if p in HEADER_KIND), None),
                      "value": next(i for i, p in enumerate(lowered) if p in HEADER_VALUE),
                      "priority": next((i for i, p in enumerate(lowered) if p in HEADER_PRIORITY), None)}
            continue
        if header:
            def cell(key):
                index = header[key]
                return parts[index] if index is not None and index < len(parts) else ""
            kind_text, value, priority_text = cell("kind"), cell("value"), cell("priority")
        elif len(parts) >= 2 and parts[0].casefold() in KIND_ALIASES:
            kind_text, value, priority_text = parts[0], parts[1], parts[2] if len(parts) > 2 else ""
        else:
            kind_text, value, priority_text = "", line.strip(), ""
        if len(rows) >= MAX_ROWS:
            raise ApiError(422, "Import up to 500 assets at a time.")
        kind = KIND_ALIASES.get(kind_text.casefold()) if kind_text else detect_kind(value)
        priority = PRIORITY_ALIASES.get(priority_text.casefold()) if priority_text else default_priority
        rows.append({"line": number, "kind": kind, "input": value[:254], "priority": priority,
                     "kind_given": bool(kind_text)})
    return rows


def classify(principal: Principal, rows: list[dict]) -> list[dict]:
    with get_session() as db:
        company = member(db, principal.account_id, owner=True).company_id
        existing = set(db.execute(select(Asset.kind, Asset.value).where(Asset.company_id == company)).all())
    seen, out = set(), []
    for row in rows:
        entry = {"line": row["line"], "kind": row["kind"], "priority": row["priority"], "value": row["input"],
                 "status": "new", "message": None}
        if row["kind"] is None:
            entry.update(status="invalid", message="Unknown asset type." if row["kind_given"]
                         else "Choose the asset type for this row (for example: Brand,Acme).")
        elif row["priority"] is None:
            entry.update(status="invalid", message="Invalid priority.")
        else:
            try:
                value = normalized_asset(row["kind"], row["input"])
            except ValueError as exc:
                entry.update(status="invalid", message=str(exc))
            else:
                entry["value"] = value
                if (row["kind"], value) in existing:
                    entry["status"] = "exists"
                elif (row["kind"], value) in seen:
                    entry["status"] = "duplicate"
                seen.add((row["kind"], value))
        entry["display"] = (short_digest(entry["value"]) if entry["kind"] in DIGEST_KINDS
                            and entry["status"] != "invalid" else entry["value"])
        out.append(entry)
    return out


class BulkItem(BaseModel):
    kind: Kind
    value: str = Field(min_length=1, max_length=254)
    priority: Priority | None = None


class BulkIn(BaseModel):
    text: str | None = Field(default=None, max_length=64_000)
    items: list[BulkItem] | None = Field(default=None, max_length=MAX_ROWS)
    default_priority: Priority = "Medium"


def rows_from(payload: BulkIn) -> list[dict]:
    if payload.items:
        return [{"line": i, "kind": item.kind, "input": item.value, "priority": item.priority or payload.default_priority,
                 "kind_given": True} for i, item in enumerate(payload.items, start=1)]
    if payload.text and payload.text.strip():
        return parse_text(payload.text, payload.default_priority)
    raise ApiError(422, "Paste assets or upload a file to import.")


def counts(rows: list[dict]) -> dict[str, int]:
    result = {"new": 0, "exists": 0, "duplicate": 0, "invalid": 0, "created": 0}
    for row in rows:
        result[row["status"]] += 1
    return result


@router.post("/preview", summary="Validate a pasted list, CSV or hashed fingerprints before importing (Owner)")
def bulk_preview(payload: BulkIn, principal: Principal = Depends(require_owner)):
    with service():
        rows = classify(principal, rows_from(payload))
    return {"rows": rows, "counts": counts(rows)}


@router.post("/apply", summary="Create every new, valid asset from the list (Owner)")
def bulk_apply(payload: BulkIn, principal: Principal = Depends(require_owner)):
    with service():
        rows = classify(principal, rows_from(payload))
    for row in rows:
        if row["status"] != "new":
            continue
        try:
            row["id"] = add_asset(principal.account_id, row["kind"], row["value"], row["priority"])
            row["status"] = "created"
        except ValueError as exc:
            row.update(status="invalid", message=str(exc))
    return {"rows": rows, "counts": counts(rows)}
