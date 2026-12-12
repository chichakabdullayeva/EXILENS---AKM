"""Executive summary: the workspace's exposure on a page or two, this period against the previous one.

Built from the same classified rows as every other report (`api.rows.workspace_rows`), so its figures match the
Findings, Analysis and Reports pages. A period is the last N days (7, 30 or 90) ending now; the previous period is
the N days before it. Findings an analyst rejected and false positives are counted apart and never as risk.

* **Key figures**: new findings, high risk, confirmed exposures, exposed credentials and secrets, escalations, with
  the previous period's value next to each.
* **Posture**: a level (Critical, Elevated, Guarded, Low) from what is open now, and a trend (Worsening, Stable,
  Improving) from a weighted comparison of the two periods. Both carry a written reason.
* **Top incidents**: open exposure clusters (the same indicator in several sources) and the highest business-priority
  findings of the period, masked.
* **Response**: time to detect, triage and resolve (`response_metrics`) for both periods.
* **Actions**: the first playbook step for each kind of exposure seen in the period, most urgent first.

Messages are English templates with named values; the web app translates them, the PDF prints them as they are.
"""
from collections import Counter
from datetime import datetime, timedelta, timezone

from app import response_metrics
from app.assessment import PENDING
from app.playbooks import GUIDE, KIND, STEPS

PERIODS = (7, 30, 90)
TOP = 5
SECRET_TYPES = {"credential_pair", "registered_secret", "api_token", "github_alert", "local_secret"}
INACTIVE = ("Rejected",)
# Weights for the trend: a confirmed exposure or an exposed secret matters more than a mention.
WEIGHTS = {"high": 3, "confirmed": 5, "secrets": 4, "other": 1}
URGENCY = ("secret", "credential", "canary", "ransomware", "vulnerability", "document", "lookalike", "phishing",
           "subdomain", "email_security", "darkweb", "infrastructure", "threat_intel", "email", "mention")


def _when(row):
    value = datetime.fromisoformat(row["Detected UTC"])
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def active(row):
    return row["Attribution"] not in INACTIVE and row["Exposure"] != "False positive"


def figures(rows):
    live = [row for row in rows if active(row)]
    return {
        "findings": len(live),
        "high": sum(row["Risk"] == "HIGH" for row in live),
        "confirmed": sum(row["Exposure"] == "Confirmed exposure" for row in live),
        "secrets": sum(row["Type"] in SECRET_TYPES for row in live),
        "escalations": sum(bool(row["Escalate"]) for row in live),
        "dismissed": len(rows) - len(live),
    }


def weight(values):
    other = values["findings"] - values["high"]
    return (WEIGHTS["high"] * values["high"] + WEIGHTS["confirmed"] * values["confirmed"]
            + WEIGHTS["secrets"] * values["secrets"] + WEIGHTS["other"] * max(0, other))


def trend(current, previous):
    now, before = weight(current), weight(previous)
    if now == before or abs(now - before) <= max(2, 0.15 * max(now, before)):
        return "Stable", "Weighted exposure is about the same as in the previous period."
    if now > before:
        return "Worsening", "Weighted exposure is higher than in the previous period."
    return "Improving", "Weighted exposure is lower than in the previous period."


def level(current, open_clusters, pending_high):
    if current["escalations"]:
        return "Critical", "Confirmed or likely exposures of high business priority need a response now."
    if current["confirmed"] or current["secrets"] or open_clusters:
        return "Elevated", "Confirmed exposures, exposed secrets or incidents seen in several sources are open."
    if current["high"] or pending_high:
        return "Guarded", "High-risk findings are waiting for review."
    if current["findings"]:
        return "Low", "Only lower-risk findings were recorded."
    return "Low", "No new findings in this period."


def messages(current, previous, open_clusters, pending_high):
    out = [{"text": "New findings: {current} (previous period: {previous}).",
            "values": {"current": current["findings"], "previous": previous["findings"]}},
           {"text": "High-risk findings: {current} (previous period: {previous}).",
            "values": {"current": current["high"], "previous": previous["high"]}}]
    if current["confirmed"]:
        out.append({"text": "{count} exposures are confirmed and need a response.",
                    "values": {"count": current["confirmed"]}})
    if current["secrets"]:
        out.append({"text": "{count} credentials or secrets were exposed; reset or rotate them first.",
                    "values": {"count": current["secrets"]}})
    if open_clusters:
        out.append({"text": "{count} incidents were seen in several places and are still open.",
                    "values": {"count": open_clusters}})
    if pending_high:
        out.append({"text": "{count} high-risk findings still wait for an attribution decision.",
                    "values": {"count": pending_high}})
    if current["dismissed"]:
        out.append({"text": "{count} findings were rejected or marked as false positives.",
                    "values": {"count": current["dismissed"]}})
    return out


def actions(rows):
    """The first playbook step for each kind of exposure in the period, most urgent kind first."""
    kinds = Counter(KIND.get(row["Type"], "mention") for row in rows if active(row))
    ordered = sorted(kinds, key=lambda k: (URGENCY.index(k) if k in URGENCY else len(URGENCY), -kinds[k]))
    return [{"kind": kind, "findings": kinds[kind], "step": STEPS[kind][0], "urgency": GUIDE[kind][0],
             "owner": GUIDE[kind][1]} for kind in ordered if kind in STEPS]


def daily(rows, start, days):
    counts = Counter(_when(row).date() for row in rows if active(row))
    high = Counter(_when(row).date() for row in rows if active(row) and row["Risk"] == "HIGH")
    first = start.date()
    return [{"date": (first + timedelta(days=i)).isoformat(), "findings": counts.get(first + timedelta(days=i), 0),
             "high": high.get(first + timedelta(days=i), 0)} for i in range(days)]


def top_findings(rows):
    live = sorted((row for row in rows if active(row)),
                  key=lambda r: (bool(r["Escalate"]), r["BPS"], r["TCS"], r["Score"]), reverse=True)
    return [{"id": row["Finding ID"], "indicator": row["Indicator (masked)"], "category": row["Category"],
             "risk": row["Risk"], "exposure": row["Exposure"], "asset": row["Asset"], "source": row["Source"],
             "business_priority": row["Business priority"], "detected_at": row["Detected UTC"],
             "escalate": bool(row["Escalate"])} for row in live[:TOP]]


def demo_state(rows):
    """How much of the summary is synthetic demo data: none, some, or all of it (management must not mistake it)."""
    demo = sum(1 for row in rows if row["Origin"] == "Synthetic demo")
    return {"findings": demo, "only": bool(rows) and demo == len(rows)}


def summary(account_id, days=30, *, include_demo=False, now=None):
    """The executive summary for the signed-in account's workspace (tenant resolved from the account)."""
    from api.rows import ReportFilters, workspace_rows
    from app.correlation import clusters
    from app.db import get_session
    from app.workspaces import member
    if days not in PERIODS:
        raise ValueError("Choose a period of 7, 30 or 90 days.")
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    start, before = now - timedelta(days=days), now - timedelta(days=2 * days)
    data = workspace_rows(account_id, ReportFilters(include_demo=include_demo))
    current = [row for row in data.rows if start <= _when(row) <= now]
    previous = [row for row in data.rows if before <= _when(row) < start]
    with get_session() as db:
        company_id = member(db, account_id).company_id
    incidents = [c for c in clusters(company_id) if c["status"] == "Open"]
    pending_high = sum(1 for row in data.rows
                       if active(row) and row["Risk"] == "HIGH" and row["Attribution"] == PENDING)
    now_figures, before_figures = figures(current), figures(previous)
    posture, posture_reason = level(now_figures, len(incidents), pending_high)
    direction, direction_reason = trend(now_figures, before_figures)
    verified = [a for a in data.assets if a.kind == "Domain" and a.verified_at is not None]
    return {
        "company": data.company,
        "period": {"days": days, "start": start.isoformat(timespec="seconds"), "end": now.isoformat(timespec="seconds"),
                   "previous_start": before.isoformat(timespec="seconds")},
        "posture": {"level": posture, "reason": posture_reason, "trend": direction, "trend_reason": direction_reason},
        "current": now_figures,
        "previous": before_figures,
        "messages": messages(now_figures, before_figures, len(incidents), pending_high),
        "categories": [{"category": name, "current": count,
                        "previous": sum(1 for r in previous if active(r) and r["Category"] == name)}
                       for name, count in Counter(r["Category"] for r in current if active(r)).most_common()],
        "sources": [{"source": name, "findings": count}
                    for name, count in Counter(r["Source"] for r in current if active(r)).most_common()],
        "daily": daily(current, start, days),
        "incidents": [{key: c[key] for key in ("id", "display_id", "indicator", "group", "confidence", "sources",
                                               "locations", "business_priority", "last_seen")}
                      for c in incidents[:TOP]],
        "open_incidents": len(incidents),
        "pending_high": pending_high,
        "top_findings": top_findings(current),
        "response": {"current": response_metrics.summary(r["Finding ID"] for r in current),
                     "previous": response_metrics.summary(r["Finding ID"] for r in previous)},
        "actions": actions(current),
        "coverage": {"verified_domains": len(verified), "assets": len(data.assets),
                     "sources": len(data.sources_present)},
        "includes_demo": include_demo and data.has_demo,
        "demo": demo_state(current + previous),
    }

