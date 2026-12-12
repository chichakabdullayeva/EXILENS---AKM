"""Opt-in advisory gateway. Sends enumerated metadata only, with a per-company UTC budget."""
import hashlib
import json
import os
from datetime import datetime, timezone
from urllib.parse import urlsplit

import requests
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.context import decision
from app.context_models import AIAdvice, AIConsent, Evidence
from app.db import get_session
from app.models import Asset, Finding, FindingAsset
from app.workspaces import member


def set_budget(account_id, limit):
    if type(limit) != int or not 0 <= limit <= 100:
        raise ValueError("Choose 0–100 requests per UTC day.")
    with get_session() as db, db.begin():
        company = member(db, account_id, owner=True).company_id
        db.merge(AIConsent(company_id=company, daily_limit=limit))


def advice(account_id, evidence_id):
    with get_session() as db, db.begin():
        company = member(db, account_id).company_id
        consent = db.get(AIConsent,company)
        evidence = db.get(Evidence,evidence_id)
        link = db.get(FindingAsset,evidence.finding_id) if evidence else None
        asset = db.get(Asset,link.asset_id) if link else None
        if not asset or asset.company_id != company or not consent or not consent.daily_limit:
            raise ValueError("Workspace AI is disabled or evidence is unavailable.")
        finding = db.get(Finding,evidence.finding_id)
        assessment = decision(db,finding,asset)
        current = db.scalar(select(func.max(Evidence.id)).filter_by(finding_id=finding.id))
        if current != evidence_id or assessment["Exposure"] not in ("Likely exposure","Unverified finding") or assessment["BPS"] < 50:
            raise ValueError("Only current ambiguous evidence of medium or higher priority is eligible.")
        facts = {k:assessment[k] for k in ("Exposure","Visibility","Validity","Category","Environment","BPS","TCS")}
        facts["evidence_id"] = evidence_id
        model = os.getenv("EXILENS_AI_MODEL","")
        endpoint = os.getenv("EXILENS_AI_ENDPOINT","")
        if not model or urlsplit(endpoint).scheme != "https":
            raise ValueError("Configure an approved HTTPS chat-completions endpoint and model.")
        today = datetime.now(timezone.utc).date().isoformat()
        cache = hashlib.sha256(json.dumps([model,endpoint,facts],sort_keys=True).encode()).hexdigest()
        cached = db.scalar(select(AIAdvice).filter_by(company_id=company,cache_key=cache,status="Complete"))
        if cached:
            return cached.answer
        abandoned = db.scalar(select(AIAdvice).filter_by(company_id=company,cache_key=cache,status="Pending"))
        if abandoned and abandoned.day < today:
            abandoned.cache_key = hashlib.sha256(f"expired:{abandoned.id}".encode()).hexdigest()
            abandoned.status = "Expired"
            db.flush()
        slot = (db.scalar(select(func.max(AIAdvice.slot)).filter_by(company_id=company,day=today)) or 0) + 1
        if slot > consent.daily_limit:
            raise ValueError("Daily AI budget reached.")
        row = AIAdvice(company_id=company,evidence_id=evidence_id,cache_key=cache,day=today,slot=slot,status="Pending")
        db.add(row)
        try:
            db.flush()
        except IntegrityError as exc:
            raise ValueError("A request is already running or the budget changed. Refresh.") from exc
        request_id = row.id
    try:
        headers = {}
        if os.environ.get("EXILENS_AI_TOKEN"):
            headers["Authorization"] = "Bearer "+os.environ["EXILENS_AI_TOKEN"]
        instruction = ("Summarize only the supplied facts. Give one alternative explanation and one missing fact. "
                       "Return JSON with evidence_id, summary, alternative and missing. No actions or final verdict.")
        response = requests.post(endpoint,headers=headers,json={"model":model,"max_tokens":300,
            "messages":[{"role":"system","content":instruction},{"role":"user","content":json.dumps(facts)}]},
            timeout=15,allow_redirects=False)
        if response.status_code != 200:
            raise ValueError("AI gateway unavailable.")
        result = json.loads(response.json()["choices"][0]["message"]["content"])
        if result["evidence_id"] != evidence_id or any(not isinstance(result[k],str) or not 0<len(result[k])<=600
                                                       for k in ("summary","alternative","missing")):
            raise ValueError("Invalid AI evidence reference or response.")
        answer = json.dumps({k:result[k] for k in ("evidence_id","summary","alternative","missing")},ensure_ascii=False)
    except (ValueError,KeyError,TypeError,IndexError,requests.RequestException) as exc:
        with get_session() as db, db.begin():
            failed = db.get(AIAdvice,request_id)
            failed.status = "Failed"
            failed.cache_key = hashlib.sha256(f"failed:{request_id}".encode()).hexdigest()
        raise ValueError("AI advice unavailable; manual review remains available.") from exc
    with get_session() as db, db.begin():
        row = db.get(AIAdvice,request_id)
        row.status, row.answer = "Complete", answer
    return answer
