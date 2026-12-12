import hashlib
import json

import pytest
from sqlalchemy import select

from app import advisor, workspaces as ws
from app.context import classify, context_view, link_assets, set_policy
from app.db import get_session
from app.detector import Entity
from app.evidence_api import application
from app.models import Delivery, Observation
from app.pipeline import ingest_text
from private_match import import_receipt, make_receipts


def test_policy_evidence_private_match_and_advisor(database, monkeypatch):
    owners = []
    for name in ("orbit","delta"):
        account = ws.register(name,"owner@"+name+".example","test-owner-password")
        aid = ws.add_asset(account,"Domain",name+".example","Critical")
        a = ws.workspace_view(account)[2][0]
        monkeypatch.setattr(ws,"txt_records",lambda _: [("exilens="+a.challenge).encode()])
        ws.verify_domain(account,aid)
        owners.append((account,a.company_id,aid))
    owner,company,asset = owners[0]
    other,other_company,other_asset = owners[1]
    ref = ws.add_asset(owner,"Repository","Orbit/app","High")
    link_assets(owner,asset,ref,"operates","Approved integration 42",30)
    with pytest.raises(ValueError):
        link_assets(other,other_asset,ref,"operates","Out of scope",30)
    assert len(context_view(owner)[2]) == 1 and not context_view(other)[2]
    text = "orbit.example customer account\nsecret=LOCAL-SAMPLE-987"
    ingest_text("forum","Example","https://forum.example/1",text,asset_id=asset,visibility="public")
    url = "https://github.com/orbit/app/security/secret-scanning/1"
    ingest_text("github","orbit/app",url,"orbit.example alert",asset_id=asset,visibility="private",
                provider_indicator=Entity("github_alert","sample"), validity="active")
    with get_session() as db:
        obs = db.scalar(select(Observation).filter_by(asset_id=asset,source="forum"))
        assert obs.digest == hashlib.sha256(text.encode()).hexdigest()
        obs_id = obs.id
    findings = ws.workspace_view(owner)[3]
    git = next(f for f in findings if f.entity_type=="github_alert")
    events, policies, _, _ = context_view(owner)
    asset_obj = next(a for a in ws.workspace_view(owner)[2] if a.id==asset)
    result = classify(git,asset_obj,events[git.id][0])
    assert result["Exposure"] == "Unverified finding" and result["Validity"] == "active" and not result["Escalate"]
    # Same provider event gets a distinct evidence revision on a visibility change.
    ingest_text("github","orbit/app",url,"orbit.example alert",asset_id=asset,visibility="public",
                provider_indicator=Entity("github_alert","sample"), validity="inactive")
    latest = context_view(owner)[0][git.id]
    assert len(latest) == 2 and classify(git,asset_obj,latest[0])["Exposure"] == "Likely exposure"
    assert not classify(git,asset_obj,latest[0])["Escalate"]
    set_policy(owner,"Credential","Low")
    authkey = bytes(range(32))
    monkeypatch.setenv(f"EXILENS_RECEIPT_KEY_{company}",authkey.hex())
    receipt, = make_receipts(company,obs_id,text,{"local_secret":["LOCAL-SAMPLE-987"]},b"a"*32,authkey)
    assert "LOCAL-SAMPLE-987" not in json.dumps(receipt)
    with pytest.raises(ValueError):
        import_receipt(receipt,other_company)
    with pytest.raises(ValueError):
        import_receipt(dict(receipt,mac="00"*32),company)
    assert import_receipt(receipt,company) and not import_receipt(receipt,company)
    local = next(f for f in ws.workspace_view(owner)[3] if f.entity_type=="local_secret")
    ev, policies, _, _ = context_view(owner)
    result = classify(local,asset_obj,ev[local.id][0],policies["Credential"])
    assert (result["Exposure"], result["BPS"], result["Escalate"]) == ("Confirmed exposure",25,False)
    set_policy(owner,"Credential","Critical")
    with get_session() as db:
        assert db.get(Delivery,(local.id,"webhook"))
    token = "x"*40
    monkeypatch.setenv("TEST_SIEM_TOKEN",token)
    monkeypatch.setenv("EXILENS_API_CLIENTS",json.dumps([{"company":other_company,"token_env":"TEST_SIEM_TOKEN"}]))
    status = []
    application({"REQUEST_METHOD":"GET","PATH_INFO":f"/v1/findings/{local.id}/evidence",
                 "HTTP_AUTHORIZATION":"Bearer "+token},lambda s,h:status.append(s))
    assert status == ["404 Not Found"]
    monkeypatch.setenv("EXILENS_AI_ENDPOINT","https://test.example/chat")
    monkeypatch.setenv("EXILENS_AI_MODEL","test-model")
    weak = next(f for f in findings if f.entity_type=="domain")
    eid = ev[weak.id][0].id
    calls = []
    def model(url, **kwargs):
        facts = json.loads(kwargs["json"]["messages"][1]["content"])
        calls.append(facts)
        assert "orbit.example" not in json.dumps(facts)
        answer = dict(evidence_id=eid,summary="A domain mention",alternative="Public documentation",missing="Source context")
        from types import SimpleNamespace
        return SimpleNamespace(status_code=200,json=lambda:{"choices":[{"message":{"content":json.dumps(answer)}}]})
    monkeypatch.setattr(advisor.requests,"post",model)
    with pytest.raises(ValueError):
        advisor.advice(owner,eid)
    advisor.set_budget(owner,1)
    assert advisor.advice(owner,eid) == advisor.advice(owner,eid)
    assert len(calls)==1
    with pytest.raises(ValueError):
        advisor.advice(owner,latest[0].id)
    with pytest.raises(ValueError):
        advisor.advice(other,eid)
