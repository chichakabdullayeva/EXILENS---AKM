"""Overview metrics derived from real workspace state. No invented values.

Every function takes records the dashboard already loaded for the signed-in workspace, so tenant
isolation is inherited from those queries: nothing here reads the database.
"""
from datetime import datetime, timedelta, timezone

NEW_WINDOW_DAYS = 7
OPEN_CASE_STATES = ("Open", "Investigating")
REVIEW_STATES = ("Pending", "Needs evidence")
RISKS = ("HIGH", "MEDIUM", "LOW")

# SourceRun.status values written by app/collection.py, mapped to a display state and tone.
RUN_STATES = {"OK": ("Succeeded", "success"), "Failed": ("Failed", "danger"),
              "Interrupted": ("Interrupted", "warning"), "Running": ("Running", "info")}


def detected_at(value):
    """Parse a report row's 'Detected UTC' stamp; None when it is missing or unreadable."""
    try:
        moment = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def finding_metrics(rows, now=None):
    """Counts over the currently filtered report rows."""
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=NEW_WINDOW_DAYS)
    recent = 0
    for row in rows:
        moment = detected_at(row.get("Detected UTC"))
        recent += bool(moment and moment >= cutoff)
    high = [row for row in rows if row.get("Risk") == "HIGH"]
    return {
        "total": len(rows),
        "high": len(high),
        "high_critical_priority": sum(row.get("Business priority") == "Critical" for row in high),
        "confirmed": sum(row.get("Exposure") == "Confirmed exposure" for row in rows),
        "awaiting_review": sum(row.get("Attribution") in REVIEW_STATES for row in rows),
        "new_recent": recent,
        "sources": len({row.get("Source") for row in rows}),
    }


def severity_counts(rows):
    """Findings per risk level in fixed severity order, zeros included."""
    counts = {risk: 0 for risk in RISKS}
    for row in rows:
        if row.get("Risk") in counts:
            counts[row["Risk"]] += 1
    return [(risk, counts[risk]) for risk in RISKS]


def recent_findings(rows, limit=6):
    """Most recently detected findings first."""
    stamped = [(detected_at(row.get("Detected UTC")), row) for row in rows]
    floor = datetime.min.replace(tzinfo=timezone.utc)
    stamped.sort(key=lambda item: (item[0] or floor, item[1].get("Finding ID", 0)), reverse=True)
    return [row for _, row in stamped[:limit]]


def open_incident_count(cases):
    return sum(case.status in OPEN_CASE_STATES for case in cases)


CASE_TONES = {"Open": "warning", "Investigating": "info", "Resolved": "success", "Closed": "neutral"}


def case_severity(finding_ids, risk_by_id):
    """Highest risk among an incident's linked findings; None when none are visible."""
    ranks = [RISKS.index(risk_by_id[fid]) for fid in finding_ids if risk_by_id.get(fid) in RISKS]
    return RISKS[min(ranks)] if ranks else None


def source_counts(sources):
    enabled = sum(bool(source.enabled) for source in sources)
    return {"total": len(sources), "active": enabled, "paused": len(sources) - enabled}


def _location_key(location):
    key = str(location).strip().lower()
    return key[1:] if key.startswith("@") else key[2:] if key.startswith("r/") else key


def source_health(sources, runs, domains):
    """One entry per scheduled source with its most recent recorded check.

    `runs` is newest first (collection_history). A source whose last check is older than that window,
    or whose stored location differs from the collector's normalized one, reports no recorded check.
    """
    latest = {}
    for run in runs:
        latest.setdefault((run.asset_id, run.source, _location_key(run.location)), run)
    health = []
    for source in sources:
        run = latest.get((source.asset_id, source.source, _location_key(source.location)))
        if not source.enabled:
            state, tone = "Paused", "neutral"
        elif run is None:
            state, tone = "Awaiting first check", "neutral"
        else:
            state, tone = RUN_STATES.get(run.status, (run.status, "neutral"))
        health.append({
            "id": source.id, "source": source.source, "location": source.location,
            "domain": domains.get(source.asset_id), "enabled": bool(source.enabled),
            "state": state, "tone": tone,
            "started": run.started if run else None, "finished": run.finished if run else None,
            "findings": run.findings if run else None, "error": run.error if run else None,
        })
    return health


def latest_scan(runs):
    """The most recent source check, or None when nothing has run."""
    return runs[0] if runs else None


def is_demo(row):
    """Synthetic demo findings carry a demo:// source URL; everything else is a monitoring result."""
    return str(row.get("URL", "")).startswith("demo://")
