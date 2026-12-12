"""Asset ownership graph: the workspace's assets, how they relate, who owns them and where the exposure is.

* **Nodes**: every registered asset (digest assets are shown shortened, like on the Assets page), with its kind,
  business priority, domain verification state, owner team and its open findings (not rejected, not false positive).
* **Edges**: relationships the Owner recorded (operates, hosts, depends on, belongs to; they expire), plus edges
  derived from the values themselves: an address, subdomain or canary address belongs to the registered domain it is
  under. Derived edges are marked so they are never mistaken for a recorded fact.
* **Software**: products of the software inventory hang off the asset they run on.

Every query is restricted to the caller's workspace.
"""
from datetime import datetime, timezone

from sqlalchemy import select

from app.context_models import AssetRelation
from app.db import get_session
from app.expansion_models import AssetOwner, SoftwareItem
from app.models import Asset
from app.workspaces import CANARY, member, owned_asset

DIGEST_KINDS = ("Secret SHA-256", "Document SHA-256")
TEAM_MAX = 80


def _host(asset):
    value = asset.value.strip().lower()
    if asset.kind in ("Email", CANARY):
        return value.rsplit("@", 1)[-1]
    if asset.kind == "Repository":
        return None
    return value


def _parent_domain(host, domains, own_id=None):
    """The longest registered domain that `host` equals or is under (never the asset itself)."""
    best = None
    for asset_id, name in domains:
        if asset_id == own_id:
            continue
        if host == name or host.endswith("." + name):
            if best is None or len(name) > len(best[1]):
                best = (asset_id, name)
    return best


def graph(account_id):
    from api.rows import ReportFilters, workspace_rows
    from app.executive import active
    from app.global_search import short_digest
    data = workspace_rows(account_id, ReportFilters(include_demo=False))
    open_findings, high = {}, {}
    for row in data.rows:
        if active(row):
            open_findings[row["Asset ID"]] = open_findings.get(row["Asset ID"], 0) + 1
            if row["Risk"] == "HIGH":
                high[row["Asset ID"]] = high.get(row["Asset ID"], 0) + 1
    with get_session() as db:
        company = member(db, account_id).company_id
        assets = db.scalars(select(Asset).where(Asset.company_id == company, Asset.kind != "Demo")   # as on the Assets page
                            .order_by(Asset.id)).all()
        ids = [a.id for a in assets]
        owners = {o.asset_id: o for o in db.scalars(select(AssetOwner).where(AssetOwner.asset_id.in_(ids)))} if ids else {}
        relations = db.scalars(select(AssetRelation).where(
            AssetRelation.parent.in_(ids), AssetRelation.child.in_(ids),
            AssetRelation.expires > datetime.now(timezone.utc))).all() if ids else []
        software = db.scalars(select(SoftwareItem).where(SoftwareItem.company_id == company)
                              .order_by(SoftwareItem.vendor, SoftwareItem.product)).all()
    domains = [(a.id, a.value.strip().lower()) for a in assets if a.kind == "Domain"]
    nodes = [{"id": f"a{a.id}", "asset_id": a.id, "kind": a.kind,
              "label": short_digest(a.value) if a.kind in DIGEST_KINDS else a.value,
              "priority": a.priority, "verified": bool(a.verified_at) if a.kind == "Domain" else None,
              "team": owners[a.id].team if a.id in owners else None,
              "findings": open_findings.get(a.id, 0), "high": high.get(a.id, 0)} for a in assets]
    edges = [{"from": f"a{r.parent}", "to": f"a{r.child}", "relation": r.relation, "derived": False,
              "reference": r.reference, "expires": r.expires.isoformat(timespec="seconds")} for r in relations]
    recorded = {(e["from"], e["to"]) for e in edges}
    for asset in assets:
        if asset.kind in DIGEST_KINDS:
            continue
        host = _host(asset)
        parent = _parent_domain(host, domains, own_id=asset.id) if host else None
        if parent and (f"a{asset.id}", f"a{parent[0]}") not in recorded:
            edges.append({"from": f"a{asset.id}", "to": f"a{parent[0]}", "relation": "belongs to", "derived": True,
                          "reference": None, "expires": None})
    for item in software:
        nodes.append({"id": f"s{item.id}", "asset_id": None, "kind": "Software",
                      "label": " ".join(part for part in (item.vendor, item.product, item.version) if part),
                      "priority": None, "verified": None, "team": None, "findings": 0, "high": 0})
        if item.asset_id in ids:
            edges.append({"from": f"s{item.id}", "to": f"a{item.asset_id}", "relation": "runs on", "derived": False,
                          "reference": None, "expires": None})
    teams = sorted({n["team"] for n in nodes if n["team"]})
    unowned = sum(1 for n in nodes if n["asset_id"] and not n["team"] and n["findings"])
    return {"nodes": nodes, "edges": edges, "teams": teams, "unowned_with_findings": unowned}


def set_owner(account_id, asset_id, team, contact=None):
    """Record (or clear, with an empty team) the team that owns an asset. Owner only."""
    team = " ".join((team or "").split())
    contact = (contact or "").strip() or None
    if len(team) > TEAM_MAX or (contact and (len(contact) > 254 or "@" not in contact)):
        raise ValueError("Enter a team name of up to 80 characters and, optionally, a contact email address.")
    with get_session() as db, db.begin():
        owned_asset(db, account_id, asset_id)
        row = db.get(AssetOwner, asset_id)
        if not team:
            if row is not None:
                db.delete(row)
            return None
        if row is None:
            row = AssetOwner(asset_id=asset_id, team=team)
            db.add(row)
        row.team, row.contact, row.updated_at = team, contact, datetime.now(timezone.utc)
    return team


def team_of(asset_id):
    with get_session() as db:
        row = db.get(AssetOwner, asset_id)
        return row.team if row else None
