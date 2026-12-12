"""Shared request dependencies: report filters, pagination and service error translation."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date
from typing import Annotated

from fastapi import Query

from api.errors import ApiError, service_error
from api.rows import ATTRIBUTION_STATES, RISKS, ReportFilters

SOURCE_PATTERN = r"^[a-z0-9_]{1,32}$"


@contextmanager
def service():
    """Translate the fixed ValueError messages raised by app/ services into API errors."""
    try:
        yield
    except ApiError:
        raise
    except ValueError as exc:
        raise service_error(exc) from None


def report_filters(
    risk: Annotated[list[str] | None, Query(max_length=3)] = None,
    source: Annotated[list[Annotated[str, Query(pattern=SOURCE_PATTERN)]] | None, Query(max_length=20)] = None,
    attribution: Annotated[list[str] | None, Query(max_length=4)] = None,
    date_from: date | None = None,
    date_to: date | None = None,
    include_demo: bool = True,
) -> ReportFilters:
    risks = tuple(r for r in RISKS if r in set(risk)) if risk else RISKS
    if risk and len(risks) != len(set(risk)):
        raise ApiError(422, "Unknown risk level.")
    states = tuple(s for s in ATTRIBUTION_STATES if s in set(attribution)) if attribution else ATTRIBUTION_STATES
    if attribution and len(states) != len(set(attribution)):
        raise ApiError(422, "Unknown attribution state.")
    if date_from and date_to and date_from > date_to:
        raise ApiError(422, "The start date must be on or before the end date.")
    return ReportFilters(risks=risks, sources=tuple(source) if source else None, attribution=states,
                         date_from=date_from, date_to=date_to, include_demo=include_demo)


def page_window(page: int, page_size: int, total: int) -> tuple[int, int]:
    start = (page - 1) * page_size
    return start, min(start + page_size, total)
