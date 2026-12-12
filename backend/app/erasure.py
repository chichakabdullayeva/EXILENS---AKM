"""Permanent deletion of an asset or a whole workspace.

About sixty foreign keys connect the tables. Instead of a hand-written list that would silently miss a table added
later, deletion walks the SQLAlchemy metadata: every row that belongs to a deleted row (an owning key) is deleted with
it, children before parents. Columns that only name the account that acted (ACTOR_COLUMNS) do not make a row belong to
that account: rows outside the deletion keep their history with the reference cleared where the column allows it;
otherwise deletion is refused before anything changes.

Findings belong to exactly one asset (finding_assets.finding_id is its primary key), so deleting an asset deletes its
findings, their evidence, reviews, deliveries and timeline. Deleting a domain also removes its DNS proof, so the domain
can be verified again by another workspace.
"""
from __future__ import annotations

from sqlalchemy import select, tuple_, update

from app.models import Account, Asset, Base, Company, FindingAsset

ACTOR_COLUMNS = {"actor", "actor_id", "reviewer_id", "assignee", "invited_by", "added_by", "decided_by"}
CHUNK = 500


class ErasureBlocked(ValueError):
    """Deletion would leave a required reference pointing at a deleted row."""


def _metadata():
    from app import (account_models, catalog_models, context_models, darkweb_models, expansion_models,  # noqa: F401
                     feature_models, intel_models, notification_models, platform_models, profile_models)
    return Base.metadata


def _chunks(values):
    values = list(values)
    for start in range(0, len(values), CHUNK):
        yield values[start:start + CHUNK]


def _pk(table):
    return list(table.primary_key.columns)


def _in(table, keys):
    """WHERE clause matching primary-key tuples (plain IN for single-column keys)."""
    pk = _pk(table)
    if len(pk) == 1:
        return pk[0].in_([key[0] for key in keys])
    return tuple_(*pk).in_(list(keys))


def _key_values(parent, keys, column):
    """Values of the referenced parent column for the given primary-key tuples."""
    pk = _pk(parent)
    if column not in pk:
        raise ErasureBlocked(f"{parent.name}.{column.name} is referenced but is not part of the primary key.")
    index = pk.index(column)
    return {key[index] for key in keys}


def _owning_keys(metadata):
    return [(child, fk) for child in metadata.sorted_tables for fk in child.foreign_keys
            if fk.parent.name not in ACTOR_COLUMNS]


def plan(db, roots):
    """{table: set of primary-key tuples} for the roots and every row that belongs to them."""
    metadata = _metadata()
    owning = _owning_keys(metadata)
    doomed = {}
    queue = []
    for table, keys in roots.items():
        keys = {tuple(key) if isinstance(key, tuple) else (key,) for key in keys}
        if keys:
            doomed.setdefault(table, set()).update(keys)
            queue.append((table, keys))
    while queue:
        parent, keys = queue.pop()
        for child, fk in owning:
            if fk.column.table is not parent:
                continue
            values = _key_values(parent, keys, fk.column)
            found = set()
            for chunk in _chunks(values):
                found.update(tuple(row) for row in db.execute(select(*_pk(child)).where(fk.parent.in_(chunk))).all())
            new = found - doomed.get(child, set())
            if new:
                doomed.setdefault(child, set()).update(new)
                queue.append((child, new))
    return doomed


def _clear_actor_references(db, doomed):
    """Rows that survive but name a deleted account as the actor: clear nullable references, refuse otherwise."""
    metadata = _metadata()
    for table in metadata.sorted_tables:
        for fk in table.foreign_keys:
            parent = fk.column.table
            if fk.parent.name not in ACTOR_COLUMNS or parent not in doomed:
                continue
            values = _key_values(parent, doomed[parent], fk.column)
            survivors = set()
            for chunk in _chunks(values):
                rows = db.execute(select(*_pk(table)).where(fk.parent.in_(chunk))).all()
                survivors.update(tuple(row) for row in rows)
            survivors -= doomed.get(table, set())
            if not survivors:
                continue
            if not fk.parent.nullable:
                raise ErasureBlocked(f"Records in {table.name} still name an account of this workspace.")
            for chunk in _chunks(survivors):
                db.execute(update(table).where(_in(table, chunk)).values({fk.parent.name: None}))


def _execute(db, doomed):
    _clear_actor_references(db, doomed)
    counts = {}
    for table in reversed(_metadata().sorted_tables):
        keys = doomed.get(table)
        if not keys:
            continue
        for chunk in _chunks(keys):
            db.execute(table.delete().where(_in(table, chunk)))
        counts[table.name] = len(keys)
    return counts


def _findings_of(db, asset_ids):
    found = set()
    for chunk in _chunks(asset_ids):
        found.update(db.scalars(select(FindingAsset.finding_id).where(FindingAsset.asset_id.in_(chunk))).all())
    return found


def delete_asset(db, company_id, asset_id):
    """Delete one asset of a workspace with its findings and everything recorded about them. Returns the asset value."""
    asset = db.get(Asset, asset_id)
    if asset is None or asset.company_id != company_id:
        raise LookupError("Asset unavailable.")
    value = asset.value
    tables = _metadata().tables
    _execute(db, plan(db, {tables["assets"]: {asset_id}, tables["findings"]: _findings_of(db, [asset_id])}))
    return value


def delete_workspace(db, company_id):
    """Delete a workspace: accounts, assets, findings, investigations, integrations and its audit log."""
    company = db.get(Company, company_id)
    if company is None:
        raise LookupError("Workspace unavailable.")
    name = company.name
    asset_ids = db.scalars(select(Asset.id).where(Asset.company_id == company_id)).all()
    tables = _metadata().tables
    counts = _execute(db, plan(db, {tables["companies"]: {company_id}, tables["findings"]: _findings_of(db, asset_ids)}))
    return {"name": name, "accounts": counts.get(Account.__tablename__, 0),
            "assets": counts.get(Asset.__tablename__, 0), "findings": counts.get("findings", 0)}
