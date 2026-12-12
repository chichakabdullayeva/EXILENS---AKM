"""Features ported from the jamil branch into the main workspace application."""
import base64
import uuid
from io import BytesIO

import dns.resolver
import pytest

from app import workspaces as ws
from app import workspace_monitoring as monitoring
from app.collectors import github_public, reddit
from app.collection import collection_history
from app.priority_import import apply_priorities, parse_pdf, preview_priorities
from app.workspace_monitoring import (check_source_now, save_workspace_source,
                                      set_workspace_source_enabled, workspace_monitoring)

SHA_A, SHA_B, SHA_C = "a" * 40, "b" * 40, "c" * 40


def unique(name):
    # CI shares one PostgreSQL database across tests, so names must not repeat.
    return f"{name}-{uuid.uuid4().hex[:8]}"


def verified_workspace(monkeypatch, name="acme"):
    name = unique(name)
    domain = f"{name}.example"
    owner = ws.register(name, f"owner@{domain}", "test-workspace-password")
    asset = ws.add_asset(owner, "Domain", domain, "High")
    challenge = ws.workspace_view(owner)[2][0].challenge
    monkeypatch.setattr(ws, "txt_records", lambda _: [f"exilens={challenge}".encode()])
    ws.verify_domain(owner, asset)
    return owner, asset, domain


def blob(text):
    return {"encoding": "base64", "content": base64.b64encode(text.encode()).decode()}


def github_api(domain, private=False):
    files = {
        SHA_A: f"SMTP_USER=noreply@{domain}\nSMTP_PASSWORD=synthetic-only\n",
        SHA_B: "nothing relevant here\n",
        SHA_C: f"fixture contact qa@{domain}\n",
    }
    tree = [
        {"type": "blob", "path": ".env", "mode": "100644", "size": 60, "sha": SHA_A},
        {"type": "blob", "path": "README.md", "mode": "100644", "size": 30, "sha": SHA_B},
        {"type": "blob", "path": "tests/fixture.txt", "mode": "100644", "size": 30, "sha": SHA_C},
        {"type": "blob", "path": "node_modules/x.js", "mode": "100644", "size": 30, "sha": SHA_C},
        {"type": "blob", "path": "logo.png", "mode": "100644", "size": 30, "sha": SHA_C},
    ]

    def fetch(url):
        if url.endswith("/repos/octo/site"):
            return {"private": private, "default_branch": "main"}
        if url.endswith("/commits/main"):
            return {"sha": "d" * 40, "commit": {"tree": {"sha": "e" * 40}}}
        if "/git/trees/" in url:
            return {"tree": tree, "truncated": False}
        return blob(files[url.rsplit("/", 1)[1]])
    return fetch


def test_public_github_repository_scan(database, monkeypatch):
    owner, asset, domain = verified_workspace(monkeypatch)
    assert github_public.normalize_repository("https://github.com/Octo/Site.git") == "octo/site"
    for bad in ("http://github.com/octo/site", "https://gitlab.com/octo/site", "octo", "../x"):
        with pytest.raises(ValueError):
            github_public.normalize_repository(bad)
    assert github_public.public_repository(asset, "octo/site", fetch=github_api(domain)) > 0
    findings = ws.workspace_view(owner)[3]
    assert {f.source_type for f in findings} == {"github_public"}
    assert all("synthetic-only" not in f.entity_masked for f in findings)
    assert any(f.source_url.endswith("/.env") for f in findings)
    assert collection_history(owner)[0][0].status == "OK"
    with pytest.raises(ValueError, match="not public"):
        github_public.public_repository(asset, "octo/site", fetch=github_api(domain, private=True))
    assert collection_history(owner)[0][0].status == "Failed"


def test_reddit_search_keeps_to_public_communities(database, monkeypatch):
    owner, asset, domain = verified_workspace(monkeypatch)
    assert reddit.normalize_subreddit("r/NetSec") == "netsec"
    assert reddit.normalize_subreddit("all") == reddit.EVERYWHERE
    with pytest.raises(ValueError):
        reddit.normalize_subreddit("bad name!")
    posts = [{"kind": "t3", "data": {"id": "abc1", "subreddit": "netsec", "title": "Leak",
                                     "selftext": f"dump with admin@{domain}"}},
             {"kind": "t3", "data": {"id": "abc2", "subreddit": "hidden", "title": "Leak",
                                     "selftext": f"ops@{domain}"}},
             {"kind": "t3", "data": {"id": "abc3", "subreddit": "netsec", "title": "x", "selftext": "[removed]"}}]

    def get(path, headers, params=None):
        if path.endswith("/about"):
            return {"data": {"subreddit_type": "private" if "hidden" in path else "public"}}
        return {"data": {"children": posts}}
    assert reddit.subreddit(asset, "*", get=get, headers={}) > 0
    findings = ws.workspace_view(owner)[3]
    assert {f.source_name for f in findings} == {"r/netsec"}
    assert {f.source_url for f in findings} == {"https://www.reddit.com/r/netsec/comments/abc1/"}
    with pytest.raises(ValueError, match="not public"):
        reddit.subreddit(asset, "hidden", get=get, headers={})
    monkeypatch.delenv("REDDIT_ACCESS_TOKEN", raising=False)
    monkeypatch.delenv("REDDIT_REFRESH_TOKEN", raising=False)
    with pytest.raises(ValueError, match="not configured"):
        reddit.access_headers()


def test_owner_schedules_and_checks_new_source_types(database, monkeypatch):
    owner, asset, domain = verified_workspace(monkeypatch)
    analyst_email = f"analyst@{domain}"
    ws.add_analyst(owner, analyst_email, "analyst-password-123")
    analyst = ws.login(analyst_email, "analyst-password-123")
    save_workspace_source(owner, asset, "github_public", "https://github.com/Octo/Site")
    save_workspace_source(owner, asset, "reddit", "r/NetSec")
    from unittest.mock import Mock
    monkeypatch.setattr(dns.resolver, "resolve_name", lambda *a, **kw: Mock(addresses=lambda: ["93.184.216.34"]))
    save_workspace_source(owner, asset, "forum", "https://forum.example/feed.xml")
    with pytest.raises(ValueError):
        save_workspace_source(owner, asset, "forum", "http://forum.example/feed.xml")
    sources = {s.source: s for s in workspace_monitoring(owner)[0]}
    try:
        assert sources["github_public"].location == "octo/site"
        assert sources["reddit"].location == "netsec"
        calls = []
        monkeypatch.setattr(monitoring, "run_source", lambda *args: calls.append(args) or 3)
        assert check_source_now(owner, sources["github_public"].id) == 3
        assert calls == [(asset, "github_public", "octo/site")]
        with pytest.raises(ValueError):
            check_source_now(analyst, sources["reddit"].id)
        other, *_ = verified_workspace(monkeypatch, "other")
        with pytest.raises(ValueError):
            check_source_now(other, sources["reddit"].id)
        assert [email for email, _ in ws.team(owner)] == [f"owner@{domain}", analyst_email]
    finally:
        # CI shares one PostgreSQL database; enabled sources would join other tests' schedules.
        for source in sources.values():
            set_workspace_source_enabled(owner, source.id, False)


def test_saved_and_operator_forums_recheck_changed_dns(database, monkeypatch):
    import socket
    from monitor import tick

    owner, asset, _ = verified_workspace(monkeypatch)
    address = "93.184.216.34"
    from unittest.mock import Mock
    records = Mock(addresses=lambda: [address])
    monkeypatch.setattr(dns.resolver, "resolve_name", lambda *a, **kw: records)
    save_workspace_source(owner, asset, "forum", "https://forum.example/feed")
    source, = workspace_monitoring(owner)[0]
    try:
        address = "10.0.0.2"
        def unexpected_socket(*args, **kwargs):
            pytest.fail("Rejected forum destination reached the transport")
        monkeypatch.setattr(socket, "socket", unexpected_socket)
        with pytest.raises(ValueError, match="public"):
            check_source_now(owner, source.id)
        config = monitoring.with_workspace_monitoring({}, telegram_enabled=False)
        job, = [job for job in config["monitors"] if job["asset"] == asset]
        operator_job = dict(job, location="https://operator.example/feed")
        results = tick({"monitors": [job, operator_job]}, now=2_000_000_000)
        assert [result[2:] for result in results] == [("Failed", "ValueError")] * 2
        runs, observations = collection_history(owner)
        assert len(runs) == 3 and all(run.status == "Failed" for run in runs)
        assert not observations
    finally:
        set_workspace_source_enabled(owner, source.id, False)


def test_priority_import_from_csv_and_pdf(database, monkeypatch):
    owner, domain_id, domain = verified_workspace(monkeypatch)
    email_id = ws.add_asset(owner, "Email", f"ceo@{domain}", "Low")
    other, other_asset, _ = verified_workspace(monkeypatch, "other")
    csv = f"asset_id,priority\n{domain_id},critical\n{email_id},HIGH\n".encode()
    preview = preview_priorities(owner, "policy.csv", csv)
    assert [(row[0], row[3], row[4]) for row in preview] == [(domain_id, "High", "Critical"), (email_id, "Low", "High")]
    assert {a.priority for a in ws.workspace_view(owner)[2]} == {"High", "Low"}
    assert apply_priorities(owner, "policy.csv", csv) == 2
    assert apply_priorities(owner, "policy.csv", csv) == 0
    for bad in (b"id,priority\n1,High\n", f"asset_id,priority\n{domain_id},Urgent\n".encode(),
                f"asset_id,priority\n{other_asset},High\n".encode(),
                f"asset_id,priority\n{domain_id},High\n{domain_id},Low\n".encode()):
        with pytest.raises(ValueError):
            preview_priorities(owner, "policy.csv", bad)
    ws.add_analyst(owner, f"analyst@{domain}", "analyst-password-123")
    analyst = ws.login(f"analyst@{domain}", "analyst-password-123")
    with pytest.raises(ValueError, match="Access denied"):
        preview_priorities(analyst, "policy.csv", csv)

    from reportlab.pdfgen import canvas
    buffer = BytesIO()
    page = canvas.Canvas(buffer)
    page.drawString(72, 720, "Data classification policy")
    page.drawString(72, 700, f"Asset ID {email_id}: Medium")
    page.save()
    assert parse_pdf(buffer.getvalue()) == {email_id: "Medium"}
    assert apply_priorities(owner, "policy.pdf", buffer.getvalue()) == 1
    with pytest.raises(ValueError):
        parse_pdf(b"not a pdf")


def test_scheduled_run_can_report_source_failures_as_warnings(database, monkeypatch, capsys):
    import monitor
    monkeypatch.setenv("EXILENS_MONITOR_CONFIG", '{"monitors": []}')
    monkeypatch.setattr(monitor, "poll_telegram_pairings", lambda: None)
    monkeypatch.setattr(monitor, "tick", lambda config: [(7, "reddit", "Failed", "ValueError"), (7, "paste", "OK", 1)])
    monkeypatch.setattr("sys.argv", ["monitor.py", "--config-env", "--once"])
    assert monitor.main() == 1
    monkeypatch.setattr("sys.argv", ["monitor.py", "--config-env", "--once", "--allow-source-failures"])
    assert monitor.main() == 0
    assert "::warning::Source check failed: asset 7 reddit (ValueError)" in capsys.readouterr().out


def test_github_scan_spends_its_budget_on_likely_leaks():
    paths = [".github/workflows/ci.yml", "docs/conf.py", "README.md", "src/app/settings.py",
             "deploy/.env.production", "src/app/views.py"]
    ordered = [p for p in sorted(paths, key=lambda p: github_public.scan_order({"path": p}))]
    assert ordered[:3] == ["deploy/.env.production", "src/app/settings.py", "README.md"]
    assert set(ordered[-2:]) == {".github/workflows/ci.yml", "docs/conf.py"}
