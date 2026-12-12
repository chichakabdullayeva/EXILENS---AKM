"""Global Search over the signed-in workspace (app.global_search). Navigation entries are added client-side."""
from __future__ import annotations

from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from api.deps import service
from api.security import Principal, require_principal
from app.global_search import search_workspace

router = APIRouter(tags=["search"])


@router.get("/search", summary="Masked, tenant-scoped search across findings, assets, sources and cases")
def search(q: Annotated[str, Query(max_length=200)] = "", include_demo: bool = True,
           principal: Principal = Depends(require_principal)):
    with service():
        results = search_workspace(principal.account_id, q, page_labels=None, include_demo=include_demo)
    return {
        "query": results.query,
        "total": results.total,
        "groups": [{"category": category, "more": category in results.more,
                    "items": [asdict(item) for item in items]}
                   for category, items in results.groups.items()],
    }
