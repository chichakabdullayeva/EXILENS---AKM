"""Response playbooks: every finding kind has steps, an urgency, an owner team, evidence to keep and a done criterion."""
from app import playbooks
from test_api import api, ingest, sign_up, two_tenants, verified_domain  # noqa: F401  (fixtures/helpers)


def test_every_kind_has_a_complete_playbook():
    assert set(playbooks.KIND.values()) <= set(playbooks.STEPS) == set(playbooks.GUIDE)
    for kind, (urgency, owner, evidence, done) in playbooks.GUIDE.items():
        assert urgency in (playbooks.HOUR, playbooks.DAY, playbooks.WEEK), kind
        assert owner and evidence and done.endswith("."), kind
    guide = playbooks.guide("kev_vulnerability")
    assert guide["kind"] == "vulnerability" and guide["steps"][0].startswith("Confirm the affected product")
    assert playbooks.guide("something_new")["kind"] == "mention"          # unknown kinds get the review steps
    texts = playbooks.all_steps()
    assert "Act within 1 hour" in texts and "Identity and IT team" in texts


def test_finding_detail_and_executive_actions_carry_the_guide(two_tenants):
    owner_a, *_ = two_tenants
    finding = owner_a.get("/api/v1/findings").json()["items"][0]
    detail = owner_a.get(f"/api/v1/findings/{finding['id']}").json()
    assert detail["playbook_guide"]["steps"] == detail["playbook"]
    assert detail["playbook_guide"]["urgency"] and detail["playbook_guide"]["done_when"]
    actions = owner_a.get("/api/v1/reports/executive").json()["actions"]
    assert actions and all(a["owner"] and a["urgency"] for a in actions)
