"""Workspace identity, Overview and Analysis. All data is scoped to the authenticated account."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from api import analytics
from api.deps import report_filters, service
from api.queries import delivery_counts
from api.rows import ReportFilters, row_out, workspace_rows
from api.security import Principal, require_principal
from app import response_metrics
from app.auto_monitoring import enabled as automatic_monitoring_enabled
from app.cases import case_view
from app.collection import collection_history
from app.integration_status import integration_rows
from app.overview_data import open_incident_count, source_counts, source_health
from app.workspace_monitoring import workspace_monitoring
from app.workspaces import team
from app.global_search import safe_location

router = APIRouter(tags=["workspace"])


def iso(value):
    return value.isoformat(timespec="seconds") if value else None


@router.get("/workspace", summary="Workspace identity, members and navigation counters")
def workspace(include_demo: bool = True, principal: Principal = Depends(require_principal)):
    with service():
        data = workspace_rows(principal.account_id, ReportFilters(include_demo=include_demo))
        members = team(principal.account_id)
        deliveries = delivery_counts(principal.account_id)
    return {
        "company": data.company,
        "role": data.role,
        "email": principal.email,
        "members": [{"email": email, "role": role} for email, role in members],
        "has_demo": data.has_demo,
        "show_demo": data.show_demo,
        "sources_present": data.sources_present,
        "counters": {
            "findings": len(data.rows),
            "pending_alerts": deliveries.get("Pending", 0) + deliveries.get("Sending", 0),
        },
    }


@router.get("/overview", summary="Overview metrics for the current report filters")
def overview(filters: ReportFilters = Depends(report_filters), principal: Principal = Depends(require_principal)):
    with service():
        data = workspace_rows(principal.account_id, filters)
        sources, _ = workspace_monitoring(principal.account_id)
        cases, _, _, _ = case_view(principal.account_id)
        runs, _ = collection_history(principal.account_id)
        integrations = integration_rows(principal.account_id, principal.role)
        telegram = delivery_counts(principal.account_id, "telegram")
    rows = data.rows
    domains = [a for a in data.assets if a.kind == "Domain"]
    domain_names = {a.id: a.value for a in domains}
    enabled_types: dict[str, bool] = {}
    for source in sources:
        enabled_types[source.source] = enabled_types.get(source.source, False) or bool(source.enabled)
    health = source_health(sources, list(runs), domain_names)
    latest = runs[0] if runs else None
    return {
        "company": data.company,
        "role": data.role,
        "has_demo": data.has_demo,
        "show_demo": data.show_demo,
        "demo_rows": sum(row["Origin"] == "Synthetic demo" for row in rows),
        "filters_narrowed": filters.narrowed,
        "metrics": analytics.metrics(rows),
        "timeline": analytics.timeline(rows, filters.date_from, filters.date_to),
        "severity": analytics.severity(rows),
        "recent": [row_out(row) for row in analytics.recent(rows, 6)],
        "sources_summary": [
            {**item, "state": ("Active" if enabled_types[item["name"]] else "Paused")
             if item["name"] in enabled_types else None}
            for item in analytics.distribution(rows, "Source", 6)],
        "source_counts": source_counts(sources),
        # The platform catalog and Certificate Transparency cover every verified domain without workspace sources.
        "automatic_monitoring": automatic_monitoring_enabled() and any(d.verified_at for d in domains),
        "categories": analytics.distribution(rows, "Category", 8),
        "domain_coverage": {
            "total": len(domains),
            "verified": sum(bool(d.verified_at) for d in domains),
            "domains": [{"id": d.id, "value": d.value, "verified": bool(d.verified_at), "priority": d.priority}
                        for d in domains[:12]],
        },
        "source_health": [{**item, "location": safe_location(item["location"]), "started": iso(item["started"]), "finished": iso(item["finished"])}
                          for item in health[:8]],
        "latest_check": {"source": latest.source, "status": latest.status, "started": iso(latest.started),
                         "finished": iso(latest.finished)} if latest else None,
        "open_investigations": open_incident_count(cases),
        "investigations_total": len(cases),
        "integrations": integrations,
        "telegram_deliveries": {"sent": telegram.get("Sent", 0),
                                "pending": telegram.get("Pending", 0) + telegram.get("Sending", 0),
                                },
        "awaiting_review": [row_out(row) for row in rows if row["Attribution"] in ("Pending", "Needs evidence")][:5],
    }


@router.get("/analysis", summary="Exposure analytics for the current report filters")
def analysis(filters: ReportFilters = Depends(report_filters), principal: Principal = Depends(require_principal)):
    with service():
        data = workspace_rows(principal.account_id, filters)
    rows = data.rows
    domains = [a for a in data.assets if a.kind == "Domain"]
    by_asset: dict[str, int] = {}
    for row in rows:
        by_asset[row["Asset"]] = by_asset.get(row["Asset"], 0) + 1
    return {
        "total": len(rows),
        "metrics": analytics.metrics(rows),
        "timeline": analytics.timeline(rows, filters.date_from, filters.date_to),
        "severity": analytics.severity(rows),
        "sources": analytics.distribution(rows, "Source"),
        "categories": analytics.distribution(rows, "Category"),
        "exposure": analytics.distribution(rows, "Exposure"),
        "attribution": analytics.distribution(rows, "Attribution"),
        "assets": sorted(({"name": k, "count": v} for k, v in by_asset.items()), key=lambda i: -i["count"])[:10],
        "domain_coverage": {"total": len(domains), "verified": sum(bool(d.verified_at) for d in domains)},
        "response": response_metrics.summary(row["Finding ID"] for row in rows if row["Origin"] != "Synthetic demo"),
    }
