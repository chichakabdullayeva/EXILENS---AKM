"""Aggregations over classified report rows. Pure functions; every number comes from real rows."""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta, timezone

from app.overview_data import detected_at, finding_metrics, recent_findings, severity_counts

MAX_DAILY_BINS = 92


def timeline(rows, date_from: date | None, date_to: date | None, today: date | None = None):
    """Findings per day (or per week for long spans) split by risk. Empty bins are included."""
    today = today or datetime.now(timezone.utc).date()
    stamps = [(detected_at(row.get("Detected UTC")), row.get("Risk")) for row in rows]
    days = [moment.date() for moment, _ in stamps if moment]
    end = date_to or max([today, *days])
    start = date_from or (min(days) if days else end - timedelta(days=13))
    if (end - start).days < 6:
        start = end - timedelta(days=6)
    span = (end - start).days + 1
    step = 1 if span <= MAX_DAILY_BINS else 7
    bins = {}
    cursor = start
    while cursor <= end:
        bins[cursor] = {"date": cursor.isoformat(), "HIGH": 0, "MEDIUM": 0, "LOW": 0}
        cursor += timedelta(days=step)
    keys = sorted(bins)
    for moment, risk in stamps:
        if not moment or risk not in ("HIGH", "MEDIUM", "LOW"):
            continue
        day = moment.date()
        if day < start or day > end:
            continue
        index = (day - start).days // step
        bins[keys[min(index, len(keys) - 1)]][risk] += 1
    return {"granularity": "day" if step == 1 else "week", "points": [bins[k] for k in keys]}


def distribution(rows, field: str, limit: int | None = None):
    counts = Counter(str(row.get(field)) for row in rows if row.get(field) is not None)
    items = [{"name": name, "count": count} for name, count in counts.most_common(limit)]
    return items


def severity(rows):
    total = len(rows)
    return [{"risk": risk, "count": count, "share": round(count / total, 4) if total else 0}
            for risk, count in severity_counts(rows)]


def metrics(rows):
    return finding_metrics(rows)


def recent(rows, limit=6):
    return recent_findings(rows, limit)
