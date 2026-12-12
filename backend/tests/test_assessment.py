import pytest

from app import workspaces as ws
from app.assessment import BUSINESS_PRIORITY, assessment_index, record_review, score_evidence
from app.collectors.demo import seed_demo


def test_two_company_attribution(database, monkeypatch):
    tenants = []
    for name in ("maple", "cedar"):
        domain = f"{name}.example"
        owner = ws.register(name, f"owner@{domain}", "owner-test-password")
        aid = ws.add_asset(owner, "Domain", domain, "Critical")
        token = ws.workspace_view(owner)[2][0].challenge
        monkeypatch.setattr(ws, "txt_records", lambda _: [f"exilens={token}".encode()])
        ws.verify_domain(owner, aid)
        seed_demo(asset_id=aid)
        findings = ws.workspace_view(owner)[3]
        mention = next(f for f in findings if f.source_url.endswith("/101"))
        mail = next(f for f in findings if f.entity_type == "email" and f.source_url.endswith("/301"))
        links, history = assessment_index(owner)
        assert BUSINESS_PRIORITY[links[mention.id].priority] == 100
        assert score_evidence(mention)[0] == 10
        assert score_evidence(mail)[0] == 70
        assert history == {}
        tenants.append((owner, aid, mention))
    owner, asset, finding = tenants[0]
    foreign_owner = tenants[1][0]
    ws.add_analyst(owner, "analyst@maple.example", "analyst-test-password")
    analyst = ws.login("analyst@maple.example", "analyst-test-password")
    with pytest.raises(ValueError, match="reason"):
        record_review(analyst, finding.id, "Confirmed", "  ", 0)
    with pytest.raises(ValueError, match="unavailable"):
        record_review(foreign_owner, finding.id, "Confirmed", "cross-tenant test", 0)
    record_review(analyst, finding.id, "Needs evidence", "Domain mention only", 0)
    with pytest.raises(ValueError, match="changed"):
        record_review(owner, finding.id, "Confirmed", "Stale form", 0)
    record_review(owner, finding.id, "Rejected", "Public job ad", 1)
    assert assessment_index(foreign_owner)[1] == {}
    ws.set_priority(owner, asset, "Medium")
    links, histories = assessment_index(analyst)
    assert BUSINESS_PRIORITY[links[finding.id].priority] == 50
    assert score_evidence(finding)[0] == 10
    assert [(r.revision, r.decision, r.note, who) for r, who in histories[finding.id]] == [
        (2, "Rejected", "Public job ad", "owner@maple.example"),
        (1, "Needs evidence", "Domain mention only", "analyst@maple.example")]
