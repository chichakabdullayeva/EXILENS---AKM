"""Report preview and redacted CSV / PDF exports through app.reporting and app.pdf_report."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from api.deps import report_filters, service
from api.rows import ReportFilters, row_out, workspace_rows
from api.security import Principal, require_principal
from app.pdf_report import report_pdf
from app.reporting import export_csv

router = APIRouter(prefix="/reports", tags=["reports"])
API_ONLY_FIELDS = ("Asset ID", "Review revision", "Origin")
PREVIEW_ROWS = 25


def export_rows(rows):
    """Exactly the dashboard's export columns: masked indicators, no API bookkeeping."""
    return [{k: v for k, v in row.items() if k not in API_ONLY_FIELDS} for row in rows]


def stamp():
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")


@router.get("/preview", summary="Report summary and the first rows for the current filters")
def preview(filters: ReportFilters = Depends(report_filters), principal: Principal = Depends(require_principal)):
    with service():
        data = workspace_rows(principal.account_id, filters)
    rows = data.rows
    risks = Counter(row["Risk"] for row in rows)
    return {
        "company": data.company,
        "total": len(rows),
        "risks": {risk: risks.get(risk, 0) for risk in ("HIGH", "MEDIUM", "LOW")},
        "sources": sorted({row["Source"] for row in rows}),
        "confirmed": sum(row["Exposure"] == "Confirmed exposure" for row in rows),
        "demo_rows": sum(row["Origin"] == "Synthetic demo" for row in rows),
        "filters_narrowed": filters.narrowed,
        "rows": [row_out(row) for row in rows[:PREVIEW_ROWS]],
        "sources_present": data.sources_present,
        "has_demo": data.has_demo,
    }


@router.get("/export.csv", summary="Redacted CSV export (masked indicators only)")
def export_csv_file(filters: ReportFilters = Depends(report_filters), principal: Principal = Depends(require_principal)):
    with service():
        data = workspace_rows(principal.account_id, filters)
    content = export_csv(export_rows(data.rows))
    return Response(content, media_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="exilens-findings-{stamp()}.csv"',
        "Cache-Control": "no-store"})


@router.get("/stix.json", summary="STIX 2.1 bundle for SOC tools (masked indicators; look-alike domains as indicators)")
def export_stix(filters: ReportFilters = Depends(report_filters), principal: Principal = Depends(require_principal)):
    from app.threat_export import stix_bundle
    with service():
        data = workspace_rows(principal.account_id, filters)
    return JSONResponse(stix_bundle(data.company, data.rows), media_type="application/stix+json;version=2.1", headers={
        "Content-Disposition": f'attachment; filename="exilens-stix-{stamp()}.json"', "Cache-Control": "no-store"})


@router.get("/misp.json", summary="MISP event JSON (masked indicators; look-alike domains as domain attributes)")
def export_misp(filters: ReportFilters = Depends(report_filters), principal: Principal = Depends(require_principal)):
    from app.threat_export import misp_event
    with service():
        data = workspace_rows(principal.account_id, filters)
    return JSONResponse(misp_event(data.company, data.rows), headers={
        "Content-Disposition": f'attachment; filename="exilens-misp-{stamp()}.json"', "Cache-Control": "no-store"})


@router.get("/export.pdf", summary="Paginated PDF report (masked indicators only)")
async def export_pdf_file(filters: ReportFilters = Depends(report_filters),
                          principal: Principal = Depends(require_principal)):
    with service():
        data = await run_in_threadpool(workspace_rows, principal.account_id, filters)
        content = await run_in_threadpool(report_pdf, data.company, export_rows(data.rows))
    return Response(content, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="exilens-report-{stamp()}.pdf"',
        "Cache-Control": "no-store"})


@router.get("/executive", summary="Executive summary: posture, key figures against the previous period, open incidents, "
                                  "response times and recommended actions")
def executive(days: int = 30, include_demo: bool = False, principal: Principal = Depends(require_principal)):
    from app.executive import summary
    with service():
        return summary(principal.account_id, days, include_demo=include_demo)


@router.get("/executive.pdf", summary="Executive summary as a PDF for management (masked indicators only)")
async def executive_pdf_file(days: int = 30, include_demo: bool = False,
                             principal: Principal = Depends(require_principal)):
    from app.executive import summary
    from app.executive_pdf import executive_pdf
    with service():
        report = await run_in_threadpool(summary, principal.account_id, days, include_demo=include_demo)
        content = await run_in_threadpool(executive_pdf, report)
    return Response(content, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="exilens-executive-{stamp()}.pdf"',
        "Cache-Control": "no-store"})
