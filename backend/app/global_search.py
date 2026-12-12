"""Global Search over the signed-in account's own workspace.

Everything here is server-side and keyed by the account id:

* `member()` resolves the account (and raises "Access denied." for an unknown one); its company id is
  the only workspace boundary. Every query below filters on that company id through the same joins the
  rest of the product uses (Asset.company_id, Case.company_id), so another tenant's rows can never match.
* Owners and Analysts can both see findings, assets, sources and investigations, so one result set
  serves both roles. Search is read-only and navigates to pages that enforce their own permissions.
* Only masked or non-secret columns are searched and returned: `Finding.entity_masked` (never the
  SHA-256), asset values (digest assets are shortened and only prefix-matched), source locations with
  credentials, query strings and fragments removed, and incident titles/status. Jira and Telegram
  credential tables, review notes and case-event notes are never read.
"""
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from sqlalchemy import func, select

from app.db import get_session
from app.models import Asset, Case, CaseEvidence, Finding, FindingAsset, WorkspaceSource
from app.workspaces import member

MAX_QUERY = 80
MIN_QUERY = 2
PER_CATEGORY = 5
CATEGORIES = ("pages", "findings", "indicators", "assets", "sources", "investigations")
RISK_RANK = {"HIGH": 3, "MEDIUM": 2, "LOW": 1}
DIGEST_KINDS = ("Secret SHA-256", "Document SHA-256")


@dataclass(frozen=True)
class SearchResult:
    category: str
    key: str                      # unique and stable, e.g. "finding:12"
    title: str
    detail: str = ""
    severity: str | None = None   # HIGH / MEDIUM / LOW when the record has one
    state: str | None = None      # catalog key for a status badge (e.g. "Verified", "Paused")
    source: str | None = None     # source type of a finding, or a monitoring source type
    page: str = "overview"        # workspace page to open
    record_id: int | None = None  # record to focus on that page


@dataclass(frozen=True)
class SearchResults:
    query: str
    groups: dict                  # category -> list[SearchResult], only non-empty categories
    more: frozenset               # categories that have more matches than are listed

    @property
    def total(self):
        return sum(len(items) for items in self.groups.values())


def clean_query(query):
    """Collapse whitespace and cap the length. Returns '' when the query is too short to search."""
    query = " ".join(str(query or "").split())[:MAX_QUERY]
    bare = query.removeprefix("#")
    if len(bare) < (1 if bare.isdigit() else MIN_QUERY):
        return ""
    return query


def safe_location(location):
    """A source address without credentials, query string or fragment (those can carry tokens)."""
    text = (location or "").strip()
    parts = urlsplit(text)
    if parts.scheme in ("http", "https") and parts.hostname:
        shown = parts.hostname + (f":{parts.port}" if parts.port else "") + parts.path
        return shown[:100]
    return text[:100]


def short_digest(value):
    return f"{value[:8]}…{value[-4:]}" if len(value) > 14 else value


def _contains(column, needle):
    return func.lower(column).contains(needle.lower(), autoescape=True)


def _id_match(column, bare):
    return column == int(bare) if bare.isdigit() and len(bare) < 10 else None


def _any(*conditions):
    from sqlalchemy import or_
    return or_(*[c for c in conditions if c is not None])


def search_workspace(account_id, query, page_labels=None, include_demo=True):
    """Search the account's workspace. `page_labels` maps page id -> iterable of searchable labels
    (the caller passes translated and English names); `include_demo` mirrors the dashboard toggle."""
    query = clean_query(query)
    groups, more = {}, set()
    with get_session() as db:
        company = member(db, account_id).company_id
        if not query:
            return SearchResults("", {}, frozenset())
        bare = query.removeprefix("#")
        needle = query.casefold()

        def put(category, items):
            if items:
                groups[category] = items[:PER_CATEGORY]
                if len(items) > PER_CATEGORY:
                    more.add(category)

        # -- navigation ------------------------------------------------------------------------
        pages = []
        for page, labels in (page_labels or {}).items():
            labels = [label for label in labels if label]
            if any(needle in label.casefold() for label in labels):
                pages.append(SearchResult("pages", f"page:{page}", labels[0], page=page))
        put("pages", pages)

        # -- findings and masked indicators ------------------------------------------------------
        workspace_findings = select(FindingAsset.finding_id).join(Asset, Asset.id == FindingAsset.asset_id).where(
            Asset.company_id == company)
        base = select(Finding).where(Finding.id.in_(workspace_findings))
        if not include_demo:
            base = base.where(~Finding.source_url.startswith("demo://"))
        base = base.order_by(Finding.created_at.desc(), Finding.id.desc())

        def finding_result(category, finding):
            return SearchResult(category, f"finding:{finding.id}:{category}",
                                f"#{finding.id} · {finding.entity_masked}" if category == "indicators"
                                else f"#{finding.id} · {finding.source_name}",
                                detail=finding.matched_domain, severity=finding.risk_level,
                                source=finding.source_type, page="findings", record_id=finding.id)

        indicator_rows = db.scalars(base.where(_contains(Finding.entity_masked, query))
                                    .limit(PER_CATEGORY + 1)).all()
        seen = {finding.id for finding in indicator_rows}
        put("indicators", [finding_result("indicators", f) for f in indicator_rows])
        other = _any(_id_match(Finding.id, bare), _contains(Finding.source_name, query),
                     _contains(Finding.source_type, query), _contains(Finding.matched_domain, query),
                     _contains(Finding.entity_type, query),
                     Finding.risk_level == query.upper() if query.upper() in RISK_RANK else None)
        finding_rows = [f for f in db.scalars(base.where(other).limit(PER_CATEGORY + len(seen) + 1)).all()
                        if f.id not in seen]
        put("findings", [finding_result("findings", f) for f in finding_rows])

        # -- assets and domains ------------------------------------------------------------------
        assets = select(Asset).where(Asset.company_id == company, Asset.kind != "Demo").order_by(Asset.id)
        digest_prefix = (Asset.kind.in_(DIGEST_KINDS) & func.lower(Asset.value).startswith(
            needle, autoescape=True)) if len(needle) >= 6 and re.fullmatch(r"[0-9a-f]+", needle) else None
        plain = (~Asset.kind.in_(DIGEST_KINDS)) & _contains(Asset.value, query)
        rows = db.scalars(assets.where(_any(plain, digest_prefix, _contains(Asset.kind, query),
                                            _id_match(Asset.id, bare) if query.startswith("#") else None))
                          .limit(PER_CATEGORY + 1)).all()
        put("assets", [SearchResult(
            "assets", f"asset:{a.id}", short_digest(a.value) if a.kind in DIGEST_KINDS else a.value,
            detail=a.kind, page="assets", record_id=a.id,
            state=(("Verified" if a.verified_at else "Awaiting DNS verification")
                   if a.kind == "Domain" else None)) for a in rows])

        # -- monitoring sources ------------------------------------------------------------------
        # The stored location is searched only after redaction, in Python, so a token in a query
        # string can neither match nor be echoed.
        stored = db.execute(select(WorkspaceSource, Asset.value).join(Asset, Asset.id == WorkspaceSource.asset_id)
                            .where(Asset.company_id == company).order_by(WorkspaceSource.id)).all()
        matched = []
        for source, domain in stored:
            location = safe_location(source.location)
            if any(needle in text.casefold() for text in (source.source, location, domain)):
                matched.append(SearchResult("sources", f"source:{source.id}", location, detail=domain,
                                            source=source.source, page="sources", record_id=source.id,
                                            state=None if source.enabled else "Paused"))
        put("sources", matched)

        # -- investigations ----------------------------------------------------------------------
        cases = db.scalars(select(Case).where(Case.company_id == company, _any(
            _contains(Case.title, query), _contains(Case.status, query),
            _id_match(Case.id, bare))).order_by(Case.id.desc()).limit(PER_CATEGORY + 1)).all()
        worst = {}
        if cases:
            linked = select(CaseEvidence.case_id, Finding.risk_level, Finding.source_url).join(
                Finding, Finding.id == CaseEvidence.finding_id).where(
                CaseEvidence.case_id.in_([c.id for c in cases[:PER_CATEGORY]]),
                Finding.id.in_(workspace_findings))
            for case_id, risk, url in db.execute(linked):
                if include_demo or not url.startswith("demo://"):
                    if RISK_RANK.get(risk, 0) > RISK_RANK.get(worst.get(case_id), 0):
                        worst[case_id] = risk
        put("investigations", [SearchResult("investigations", f"case:{c.id}", f"#{c.id} · {c.title}",
                                            detail=c.status, severity=worst.get(c.id), state=c.status,
                                            page="investigations", record_id=c.id) for c in cases])
    ordered = {category: groups[category] for category in CATEGORIES if category in groups}
    return SearchResults(query, ordered, frozenset(more))
