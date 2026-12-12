"""Workspace report rows for the API (REPORT_PAGES).

Tenant isolation is inherited from the existing service functions, which all resolve the workspace from
the authenticated account id: `workspace_view`, `assessment_index` and `context_view`. Nothing here takes
a company id from the client. Rows carry masked indicators only (never `entity_sha256` or raw evidence).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from app.assessment import DECISIONS, PENDING, assessment_index
from app.context import CATEGORIES, classify, context_view
from app.reporting import report_rows
from app.workspaces import workspace_view

RISKS = ("HIGH", "MEDIUM", "LOW")
ATTRIBUTION_STATES = (PENDING, *DECISIONS)
MASKED_ASSET_KINDS = ("Email", "Secret SHA-256", "Document SHA-256", "Canary email")


@dataclass(frozen=True)
class ReportFilters:
    risks: tuple[str, ...] = RISKS
    sources: tuple[str, ...] | None = None          # None = every source present in the workspace
    attribution: tuple[str, ...] = ATTRIBUTION_STATES
    date_from: date | None = None
    date_to: date | None = None
    include_demo: bool = True

    @property
    def narrowed(self) -> bool:
        return (set(self.risks) != set(RISKS) or self.sources is not None
                or set(self.attribution) != set(ATTRIBUTION_STATES)
                or self.date_from is not None or self.date_to is not None)


@dataclass
class WorkspaceRows:
    company: str
    role: str
    assets: list            # registered assets, Demo marker excluded
    findings: list          # visible findings (demo removed when hidden)
    rows: list              # filtered, classified report rows
    has_demo: bool
    show_demo: bool
    sources_present: list = field(default_factory=list)


def is_demo_url(url: str) -> bool:
    return str(url).startswith("demo://")


def workspace_rows(account_id: int, filters: ReportFilters) -> WorkspaceRows:
    company, role, all_assets, findings = workspace_view(account_id)
    assets = [asset for asset in all_assets if asset.kind != "Demo"]
    has_demo = len(assets) != len(all_assets)
    show_demo = has_demo and filters.include_demo
    if not show_demo:
        findings = [finding for finding in findings if not is_demo_url(finding.source_url)]
    sources_present = sorted({finding.source_type for finding in findings})
    sources = sources_present if filters.sources is None else [s for s in filters.sources if s in sources_present]

    filtered = findings
    if filters.date_from or filters.date_to:
        low = filters.date_from or date.min
        high = filters.date_to or date.max
        filtered = [f for f in findings if low <= f.created_at.date() <= high]
    rows = report_rows(filtered, set(filters.risks), set(sources))

    linked_assets, histories = assessment_index(account_id)
    evidence, policies, _, _ = context_view(account_id)
    asset_lookup = {a.id: a for a in all_assets}
    by_id = {f.id: f for f in findings}
    for row in rows:
        fid = row["Finding ID"]
        asset = linked_assets[fid]
        event = evidence.get(fid, [None])[0]
        category = CATEGORIES.get(by_id[fid].entity_type, "Other")
        history = histories.get(fid, [])
        affected = asset_lookup.get(event.affected_id) if event else None
        row.update(classify(by_id[fid], affected or asset, event, None if affected else policies.get(category),
                            history[0][0] if history else None))
        target = affected or asset
        row.update({
            "Asset": target.value if target.kind not in MASKED_ASSET_KINDS else by_id[fid].entity_masked,
            "Asset ID": target.id,
            "Attribution": history[0][0].decision if history else PENDING,
            "Review revision": history[0][0].revision if history else 0,
            "Origin": "Synthetic demo" if is_demo_url(row["URL"]) else "Monitoring result",
        })
    rows = [row for row in rows if row["Attribution"] in filters.attribution]
    rows.sort(key=lambda row: (row["BPS"], row["TCS"]), reverse=True)
    return WorkspaceRows(company, role, assets, findings, rows, has_demo, show_demo, sources_present)


def safe_url(url: str) -> str | None:
    """Only http(s) or the synthetic demo scheme are returned; anything else is withheld."""
    text = str(url or "")
    return text if text.startswith(("https://", "http://", "demo://")) else None


def row_out(row: dict) -> dict:
    """Public, masked representation of one report row."""
    return {
        "id": row["Finding ID"],
        "detected_at": row["Detected UTC"],
        "source": row["Source"],
        "source_name": row["Source name"],
        "type": row["Type"],
        "indicator": row["Indicator (masked)"],
        "risk": row["Risk"],
        "score": row["Score"],
        "reason": row["Reason"],
        "url": safe_url(row["URL"]),
        "category": row["Category"],
        "business_priority": row["Business priority"],
        "bps": row["BPS"],
        "tcs": row["TCS"],
        "tcs_reason": row["TCS reason"],
        "exposure": row["Exposure"],
        "visibility": row["Visibility"],
        "validity": row["Validity"],
        "environment": row["Environment"],
        "escalate": bool(row["Escalate"]),
        "asset": row["Asset"],
        "asset_id": row["Asset ID"],
        "attribution": row["Attribution"],
        "review_revision": row["Review revision"],
        "origin": row["Origin"],
    }
