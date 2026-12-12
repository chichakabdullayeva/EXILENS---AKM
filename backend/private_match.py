"""Run 'match' inside the customer boundary. Run 'import' on the EXILENS server."""
import argparse
import hashlib
import hmac
import json
import os
import re
import time
from pathlib import Path


def key(name):
    raw = bytes.fromhex(os.environ[name])
    if len(raw) < 32:
        raise ValueError("Use at least 32 random bytes per key.")
    return raw


def canonical(value):
    return json.dumps(value, separators=(",", ":"), sort_keys=True).encode()


def tag(secret, purpose, value):
    return hmac.new(secret, purpose.encode()+b"\x00"+value, hashlib.sha256).hexdigest()


def make_receipts(company, observation, text, inventory, local_key, signing_key):
    # Match exact UTF-8 values locally; only pseudonyms and the observation binding leave.
    digest = hashlib.sha256(text.encode()).hexdigest()
    candidates = set(text.splitlines()) | set(re.findall(r"[\w@.+/=:-]{3,512}", text))
    candidates.update(re.findall(r"""(?i)(?:api[_-]?key|secret|password|token)\s*[:=]\s*["']?([^\s"']{3,512})""", text))
    index = {tag(local_key, "value-v1", c.encode()) for c in candidates}
    receipts = []
    for category, values in inventory.items():
        if category not in ("local_secret", "local_record"):
            raise ValueError("Invalid inventory category.")
        for value in set(values):
            opaque = tag(local_key, "value-v1", value.encode())
            if opaque in index:
                body = dict(version=1, company=company, observation=observation, digest=digest,
                            kind=category, opaque=opaque, issued=int(time.time()))
                receipts.append(dict(body=body, mac=tag(signing_key, "receipt-v1", canonical(body))))
    return receipts


def import_receipt(envelope, expected_company):
    from sqlalchemy import select
    from sqlalchemy.dialects.sqlite import insert as sqlite_insert
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    from app.context import persist_evidence
    from app.context_models import Evidence
    from app.db import get_session
    from app.models import Asset, Finding, FindingAsset, Observation
    body = envelope["body"]
    if body["company"] != expected_company or body["version"] != 1:
        raise ValueError("Invalid receipt scope.")
    signature = tag(key(f"EXILENS_RECEIPT_KEY_{expected_company}"), "receipt-v1", canonical(body))
    if not hmac.compare_digest(envelope["mac"], signature) or not -60 <= time.time()-body["issued"] <= 86400:
        raise ValueError("Invalid or expired receipt.")
    kind, opaque = body["kind"], body["opaque"]
    if kind not in ("local_secret","local_record") or not re.fullmatch("[a-f0-9]{64}", opaque):
        raise ValueError("Invalid receipt values.")
    with get_session() as db, db.begin():
        obs = db.get(Observation, body["observation"])
        asset = db.get(Asset, obs.asset_id) if obs else None
        if not asset or asset.company_id != expected_company or not asset.verified_at or body["digest"] != obs.digest:
            raise ValueError("No matching authorized observation.")
        original = db.scalar(select(Evidence).filter_by(observation_id=obs.id).where(
            Evidence.origin != "local-agent").order_by(Evidence.id.desc()).limit(1))
        fp = hashlib.sha256(canonical([expected_company,obs.id,kind,opaque])).hexdigest()
        insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
        stmt = insert(Finding).values(fingerprint=fp,source_type=obs.source,source_name="Customer matcher",
                source_url=obs.url,entity_type=kind,entity_masked="Local match "+opaque[:12],entity_sha256=opaque,
                matched_domain=asset.value,risk_score=95,risk_level="HIGH",reason="Authenticated local exact match")
        finding = db.scalar(stmt.on_conflict_do_nothing(index_elements=["fingerprint"]).returning(Finding))
        if finding is None:
            return False
        db.add(FindingAsset(finding_id=finding.id,asset_id=asset.id))
        persist_evidence(db,finding,asset,obs.id,original.visibility if original else "unknown","unknown",
                         original.environment if original else "unknown","local-agent")
        return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="mode",required=True)
    match = subs.add_parser("match")
    match.add_argument("--observation",type=int,required=True)
    match.add_argument("--text",type=Path,required=True)
    match.add_argument("--inventory",type=Path,required=True)
    for cmd in (match,subs.add_parser("import")):
        cmd.add_argument("--company",type=int,required=True)
        cmd.add_argument("--receipts",type=Path,required=True)
    args = parser.parse_args()
    if args.mode == "match":
        rows = make_receipts(args.company,args.observation,args.text.read_bytes().decode("utf-8"),
                             json.loads(args.inventory.read_text(encoding="utf-8-sig")),
                             key("EXILENS_LOCAL_MATCH_KEY"),key(f"EXILENS_RECEIPT_KEY_{args.company}"))
        args.receipts.write_bytes(canonical(rows))
    else:
        from app.db import init_db
        init_db()
        print(sum(import_receipt(r,args.company) for r in json.loads(args.receipts.read_bytes())), "new matches")


if __name__ == "__main__":
    main()
