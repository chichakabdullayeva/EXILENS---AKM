"""Read-only WSGI evidence export for a TLS-protected SIEM integration."""
import hmac
import json
import os

from sqlalchemy import select

from app.context import decision
from app.context_models import Evidence
from app.db import get_session
from app.models import Asset, Finding, FindingAsset


def application(environ, start_response):
    def reply(status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode()
        start_response(status,[("Content-Type","application/json"),("Cache-Control","no-store"),
                               ("Content-Length",str(len(body)))])
        return [body]
    if environ.get("REQUEST_METHOD") != "GET":
        return reply("405 Method Not Allowed",{})
    auth = environ.get("HTTP_AUTHORIZATION","")
    if not auth.startswith("Bearer ") or len(auth)>1024:
        return reply("401 Unauthorized",{})
    company = None
    for item in json.loads(os.getenv("EXILENS_API_CLIENTS","[]")):
        secret = os.getenv(item["token_env"],"")
        if len(secret)>=32 and hmac.compare_digest(auth[7:].encode(),secret.encode()):
            company = int(item["company"])
            break
    if company is None:
        return reply("401 Unauthorized",{})
    import re
    match = re.fullmatch(r"/v1/findings/([0-9]{1,10})/evidence",environ.get("PATH_INFO",""))
    if not match:
        return reply("404 Not Found",{})
    fid = int(match[1])
    with get_session() as db:
        row = db.execute(select(Finding,Asset).join(FindingAsset,Finding.id==FindingAsset.finding_id)
                         .join(Asset,Asset.id==FindingAsset.asset_id)
                         .where(Asset.company_id==company,Finding.id==fid)).first()
        if not row:
            return reply("404 Not Found",{})
        finding, asset = row
        history = db.scalars(select(Evidence).filter_by(finding_id=fid).order_by(Evidence.id.desc())).all()
        return reply("200 OK",{"finding_id":fid,"assessment":decision(db,finding,asset),
            "evidence":[{"id":e.id,"observation":e.observation_id,"source":e.origin,
                         "recorded":e.created.isoformat(),"visibility":e.visibility,
                         "validity":e.validity,"environment":e.environment} for e in history]})
