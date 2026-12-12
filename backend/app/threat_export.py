"""Findings as STIX 2.1 and MISP JSON for security operations tools (masked indicators only).

Look-alike domains belong to someone else and are used against the customer, so they are exported as indicators:
STIX indicators with a domain-name pattern, MISP "domain" attributes with IDS on. Every other finding describes the
customer's own exposure; it is exported as a STIX note / MISP comment with the masked indicator, category, risk and
exposure state, never as something a firewall would block. Raw evidence and unmasked values are never exported.
"""
import uuid
from datetime import datetime, timezone

NAMESPACE = uuid.UUID("6f3b8c5e-4a8f-4a7e-9d61-0e5c1b0f2a11")  # stable ids: re-exports update the same objects


def _id(kind, *parts):
    return f"{kind}--{uuid.uuid5(NAMESPACE, '|'.join(str(p) for p in parts))}"


def _ts(value):
    """ISO time in the STIX form (UTC, Z suffix, millisecond precision)."""
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _external(row):
    url = str(row.get("URL") or "")
    return [{"source_name": "EXILENS source", "url": url}] if url.startswith("https://") else []


def stix_bundle(company, rows, now=None):
    now = _ts(now or datetime.now(timezone.utc))
    identity_id = _id("identity", company)
    objects = [{"type": "identity", "spec_version": "2.1", "id": identity_id, "created": now, "modified": now,
                "name": company, "identity_class": "organization"}]
    refs = []
    for row in rows:
        fid, created = row["Finding ID"], _ts(row["Detected UTC"])
        indicator = row["Indicator (masked)"]
        summary = (f"EXILENS finding #{fid}: {row['Type']} {indicator} via {row['Source']} ({row['Source name']}); "
                   f"risk {row['Risk']} ({row['Score']}/100); {row['Exposure']}.")
        if row["Type"] == "lookalike":
            obj = {"type": "indicator", "spec_version": "2.1", "id": _id("indicator", company, fid), "created": created,
                   "modified": created, "created_by_ref": identity_id, "name": f"Look-alike domain {indicator}",
                   "description": f"{summary} {row['Reason']}", "indicator_types": ["anomalous-activity"],
                   "pattern": f"[domain-name:value = '{indicator}']", "pattern_type": "stix", "valid_from": created,
                   "confidence": int(row["TCS"]), "labels": [row["Category"]]}
        else:
            obj = {"type": "note", "spec_version": "2.1", "id": _id("note", company, fid), "created": created,
                   "modified": created, "created_by_ref": identity_id,
                   "abstract": f"{row['Category']}: {indicator}", "content": f"{summary} {row['TCS reason']}",
                   "object_refs": [identity_id], "labels": [row["Category"], row["Risk"].lower()]}
        if _external(row):
            obj["external_references"] = _external(row)
        objects.append(obj)
        refs.append(obj["id"])
    objects.append({"type": "report", "spec_version": "2.1", "id": _id("report", company, now), "created": now,
                    "modified": now, "created_by_ref": identity_id, "name": f"EXILENS exposure report for {company}",
                    "report_types": ["threat-report"], "published": now, "object_refs": refs or [identity_id]})
    return {"type": "bundle", "id": f"bundle--{uuid.uuid4()}", "objects": objects}


def misp_event(company, rows, now=None):
    now = now or datetime.now(timezone.utc)
    attributes = []
    for row in rows:
        fid, indicator = row["Finding ID"], row["Indicator (masked)"]
        comment = f"EXILENS finding #{fid}; {row['Category']}; risk {row['Risk']}; {row['Exposure']}"
        if row["Type"] == "lookalike":
            attributes.append({"type": "domain", "category": "Network activity", "value": indicator, "to_ids": True,
                               "comment": comment, "uuid": str(uuid.uuid5(NAMESPACE, f"{company}|{fid}|domain"))})
        else:
            attributes.append({"type": "comment", "category": "Other", "to_ids": False,
                               "value": f"{row['Category']}: {indicator} ({row['Type']} via {row['Source']})",
                               "comment": comment, "uuid": str(uuid.uuid5(NAMESPACE, f"{company}|{fid}|comment"))})
        for reference in _external(row):
            attributes.append({"type": "link", "category": "External analysis", "value": reference["url"],
                               "to_ids": False, "comment": f"Source of EXILENS finding #{fid}",
                               "uuid": str(uuid.uuid5(NAMESPACE, f"{company}|{fid}|link"))})
    return {"Event": {"info": f"EXILENS exposure report for {company}", "date": now.strftime("%Y-%m-%d"),
                      "threat_level_id": "2", "analysis": "1", "distribution": "0",
                      "uuid": str(uuid.uuid5(NAMESPACE, f"{company}|{now:%Y-%m-%dT%H:%M}")),
                      "Tag": [{"name": "tlp:amber"}], "Attribute": attributes}}
