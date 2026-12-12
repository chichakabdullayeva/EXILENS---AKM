import pytest

from app import workspaces as ws
from app.priority_import import apply_priorities, preview_priorities
from app.reporting import export_csv


def test_preview_permissions_and_atomic_update(database):
    owner = ws.register("Policy", "owner@policy.example", "policy-test-password")
    other = ws.register("Other", "other@policy.example", "other-test-password")
    asset = ws.add_asset(owner, "Domain", "policy.example", "Low")
    foreign = ws.add_asset(other, "Domain", "other.example", "Low")
    ws.add_analyst(owner, "analyst@policy.example", "analyst-test-password")
    analyst = ws.login("analyst@policy.example", "analyst-test-password")
    policy = f"asset_id,priority\n{asset},High"
    assert preview_priorities(owner, "policy.csv", policy.encode())[0][3:] == ("Low", "High")
    with pytest.raises(ValueError):
        apply_priorities(analyst, "policy.csv", policy.encode())
    for extra in (f"{foreign},Low", f"{asset},Low", "bad,Low"):
        # One invalid row rejects the whole file and changes nothing.
        with pytest.raises(ValueError):
            apply_priorities(owner, "policy.csv", (policy + "\n" + extra).encode())
        assert ws.workspace_view(owner)[2][0].priority == "Low"
    assert apply_priorities(owner, "policy.csv", policy.encode()) == 1
    assert preview_priorities(owner, "policy.csv", policy.encode()) == []


def test_export_preserves_numbers_and_neutralizes_formulas():
    assert export_csv([{"text": " =1+1", "score": -1}]) == b"text,score\r\n' =1+1,-1\r\n"
