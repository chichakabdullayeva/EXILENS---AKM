"""Workspace Jira Cloud connections and issue delivery."""
import json
import os
import re
from dataclasses import dataclass, field
from uuid import UUID, uuid4

import requests
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import and_, case, delete, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.db import get_session
from app.models import Case, CaseJiraIssue, WorkspaceJira
from app.workspaces import email_address, member

SITE = re.compile(r"https://[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.atlassian\.net")
PROJECT = re.compile(r"[A-Z][A-Z0-9]{1,31}")
REJECTED_REQUEST = {400, 401, 403, 404, 422, 429}
PENDING = "Jira ticket needs verification. Search for its reference before trying again."
CREDENTIAL_KEY = "EXILENS_JIRA_ENCRYPTION_KEY"
KEY_UNAVAILABLE = "Jira credential encryption is unavailable. Contact your EXILENS operator."
CONNECTION_UNAVAILABLE = "Jira is unavailable for this workspace."


class JiraRejected(ValueError):
    """Jira rejected the request before creating an issue."""


@dataclass(frozen=True)
class JiraRoute:
    site: str
    project: str
    issue_type_id: str
    email: str
    token: str = field(repr=False)
    cloud_id: UUID | None = None

    @property
    def api_base(self):
        return f"https://api.atlassian.com/ex/jira/{self.cloud_id}" if self.cloud_id else self.site


def operator_route(company):
    try:
        config = json.loads(os.getenv("EXILENS_JIRA_ROUTES") or "{}")[str(company)]
        site = config["site"].rstrip("/")
        project = config["project"]
        issue_type_id = config["issue_type_id"]
        cloud_id = UUID(config["cloud_id"]) if config.get("cloud_id") else None
        if (not SITE.fullmatch(site) or not PROJECT.fullmatch(project)
                or not re.fullmatch(r"[0-9]{1,20}", issue_type_id)):
            return None
        email, token = os.environ[config["email_env"]], os.environ[config["token_env"]]
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
    if email and token:
        return JiraRoute(site, project, issue_type_id, email, token, cloud_id)
    return None


def credential_cipher():
    try:
        return Fernet(os.environ[CREDENTIAL_KEY].strip().encode("ascii"))
    except (KeyError, ValueError):
        raise ValueError(KEY_UNAVAILABLE) from None


def stored_route(connection):
    if not connection.credential:
        return None
    try:
        plaintext = credential_cipher().decrypt(connection.credential.encode("ascii"))
        company, site, project, issue_type, email, token, cloud = json.loads(plaintext)
        if (company, site, project) == (connection.company_id, connection.site, connection.project):
            return JiraRoute(site, project, issue_type, email, token, UUID(cloud) if cloud else None)
    except (InvalidToken, TypeError, ValueError):
        pass
    return None


def route_for(company, *, db=None):
    if db is None:
        with get_session() as session:
            return route_for(company, db=session)
    connection = db.get(WorkspaceJira, company)
    return operator_route(company) if connection is None else stored_route(connection)


def workspace_connection(account_id):
    """Return only status and public destination data to the workspace owner."""
    with get_session() as db:
        company = member(db, account_id, owner=True).company_id
        connection = db.get(WorkspaceJira, company)
        if connection is None:
            fallback = operator_route(company)
            return {"site": fallback.site, "project": fallback.project} if fallback else {}
        if not connection.credential:
            return {}
        return {"site": connection.site, "project": connection.project, "managed": True,
                "ready": stored_route(connection) is not None,
                "test_label": connection.test_label, "test_key": connection.test_key}


def jira_cloud_id(site):
    try:
        response = requests.get(f"{site}/_edge/tenant_info", timeout=10, allow_redirects=False)
        if response.status_code == 200:
            return UUID(response.json()["cloudId"])
    except (requests.RequestException, KeyError, TypeError, ValueError, AttributeError):
        pass
    raise ValueError("Jira Cloud ID could not be read from the site.")


def jira_issue_type(api_base, project, auth):
    endpoint = f"{api_base}/rest/api/3/issue/createmeta/{project}/issuetypes"
    fallback = None
    for start in range(0, 500, 50):
        try:
            response = requests.get(endpoint, auth=auth, params={"startAt": start, "maxResults": 50},
                                    headers={"Accept": "application/json"}, timeout=10, allow_redirects=False)
            if response.status_code != 200:
                raise JiraRejected("Jira project access was denied. Check the project, token and permissions.")
            payload = response.json()
            issue_types = payload.get("issueTypes", payload.get("values"))
            if not isinstance(issue_types, list):
                raise TypeError
            for item in issue_types:
                issue_type = str(item.get("id", ""))
                if (item.get("subtask") or item.get("hierarchyLevel", 0) != 0
                        or not re.fullmatch(r"[0-9]{1,20}", issue_type)):
                    continue
                if item.get("name", "").casefold() == "task":
                    return issue_type
                fallback = fallback or issue_type
            if payload.get("isLast") is True or len(issue_types) < 50:
                break
        except JiraRejected:
            raise
        except (requests.RequestException, ValueError, TypeError, AttributeError):
            raise ValueError("Jira issue types could not be read.") from None
    if fallback is None:
        raise ValueError("The Jira project has no standard issue type available for creation.")
    return fallback


def save_workspace_connection(account_id, site, project, email, token, *, scoped):
    with get_session() as db:
        company = member(db, account_id, owner=True).company_id
    site, project, token = site.strip().lower().rstrip("/"), project.strip().upper(), token.strip()
    email = email_address(email)
    if not SITE.fullmatch(site) or not PROJECT.fullmatch(project) or not re.fullmatch(r"[!-~]{1,2048}", token):
        raise ValueError("Enter a Jira Cloud site URL, project key, Atlassian email and API token.")
    cipher = credential_cipher()
    cloud = jira_cloud_id(site) if scoped else None
    api_base = f"https://api.atlassian.com/ex/jira/{cloud}" if cloud else site
    issue_type = jira_issue_type(api_base, project, (email, token))
    credential = cipher.encrypt(json.dumps([
        company, site, project, issue_type, email, token, str(cloud) if cloud else None,
    ]).encode()).decode("ascii")
    set_workspace_connection(account_id, company, site=site, project=project, credential=credential)


def set_workspace_connection(account_id, expected_company=None, *, site=None, project=None, credential=None):
    with get_session() as db, db.begin():
        company = member(db, account_id, owner=True).company_id
        if expected_company is not None and company != expected_company:
            raise ValueError("The Jira connection changed. Refresh the workspace.")
        values = dict(revision=uuid4().hex, site=site, project=project, credential=credential,
                      test_label=None, test_key=None)
        same_destination = and_(WorkspaceJira.site == site, WorkspaceJira.project == project)
        changes = values.copy()
        if credential is not None:
            for name in ("revision", "test_label", "test_key"):
                changes[name] = case((same_destination, getattr(WorkspaceJira, name)), else_=values[name])
        insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
        db.execute(insert(WorkspaceJira).values(company_id=company, **values)
                   .on_conflict_do_update(index_elements=["company_id"], set_=changes))


def disconnect_workspace(account_id):
    # An explicit disconnected state also disables any legacy operator route.
    set_workspace_connection(account_id)


def case_company(db, account_id, case_id):
    company = member(db, account_id).company_id
    if db.scalar(select(Case.id).where(Case.id == case_id, Case.company_id == company)) is None:
        raise ValueError("Case changed or unavailable. Refresh.")
    return company


def issue_key_is_valid(key, project):
    return isinstance(key, str) and re.fullmatch(rf"{re.escape(project)}-[1-9][0-9]{{0,19}}", key)


def case_jira_route(account_id, case_id):
    with get_session() as db:
        company = case_company(db, account_id, case_id)
        issue = db.get(CaseJiraIssue, case_id)
        route = route_for(company, db=db)
    if issue and route and (issue.site, issue.project) != (route.site, route.project):
        route = None
    return issue, route


def case_jira_status(account_id, case_id):
    issue, route = case_jira_route(account_id, case_id)
    return issue, route is not None


def post_issue(route, label, summary, description):
    fields = {
        "project": {"key": route.project},
        "issuetype": {"id": route.issue_type_id},
        "summary": summary,
        "labels": [label],
        "description": {"type": "doc", "version": 1, "content": [{
            "type": "paragraph", "content": [{
                "type": "text", "text": description,
            }],
        }]},
    }
    try:
        response = requests.post(f"{route.api_base}/rest/api/3/issue", json={"fields": fields},
                                 auth=(route.email, route.token), timeout=10, allow_redirects=False)
    except requests.RequestException:
        raise ValueError(PENDING) from None
    if response.status_code in REJECTED_REQUEST:
        raise JiraRejected("Jira rejected the ticket. Check the project, permissions and required fields.")
    if response.status_code != 201:
        raise ValueError(PENDING)
    try:
        payload = response.json()
    except ValueError:
        raise ValueError(PENDING) from None
    key = payload.get("key") if isinstance(payload, dict) else None
    if not issue_key_is_valid(key, route.project):
        raise ValueError(PENDING)
    return key


def create_case_issue(account_id, case_id):
    with get_session() as db, db.begin():
        route = route_for(case_company(db, account_id, case_id), db=db)
        if route is None:
            raise ValueError(CONNECTION_UNAVAILABLE)
        label = "exilens-case-" + uuid4().hex
        insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
        claimed = db.scalar(insert(CaseJiraIssue).values(
            case_id=case_id, site=route.site, project=route.project, label=label,
        ).on_conflict_do_nothing().returning(CaseJiraIssue.case_id))
        if claimed is None:
            issue = db.get(CaseJiraIssue, case_id)
            if issue.key:
                return issue.key
            raise ValueError(PENDING)
    try:
        key = post_issue(route, label, f"EXILENS incident #{case_id}",
                         f"Review incident #{case_id} in the EXILENS workspace.")
    except JiraRejected:
        with get_session() as db, db.begin():
            db.execute(delete(CaseJiraIssue).where(CaseJiraIssue.case_id == case_id, CaseJiraIssue.label == label,
                                                  CaseJiraIssue.key.is_(None)))
        raise
    return link_case_issue(case_id, label, key)


def link_case_issue(case_id, label, key):
    with get_session() as db, db.begin():
        db.execute(update(CaseJiraIssue).where(CaseJiraIssue.case_id == case_id, CaseJiraIssue.label == label,
                                              CaseJiraIssue.key.is_(None)).values(key=key))
        issue = db.get(CaseJiraIssue, case_id)
        if issue is None or issue.label != label:
            raise ValueError("Jira ticket could not be verified for this incident.")
        return issue.key


def verify_case_issue(account_id, case_id, key):
    issue, route = case_jira_route(account_id, case_id)
    if not issue or issue.key or not route:
        raise ValueError(CONNECTION_UNAVAILABLE)
    key = key.strip().upper()
    verify_issue(route, key, issue.label, "Jira ticket could not be verified for this incident.")
    link_case_issue(case_id, issue.label, key)


def verify_issue(route, key, label, error):
    if not issue_key_is_valid(key, route.project):
        raise ValueError(error)
    try:
        response = requests.get(f"{route.api_base}/rest/api/3/issue/{key}", params={"fields": "labels,project"},
                                auth=(route.email, route.token), timeout=10, allow_redirects=False)
        if response.status_code != 200:
            raise ValueError(error)
        payload = response.json()
        fields = payload["fields"]
        if (payload["key"] != key or fields["project"]["key"] != route.project
                or not isinstance(fields["labels"], list) or label not in fields["labels"]):
            raise ValueError(error)
    except (requests.RequestException, KeyError, TypeError, ValueError):
        raise ValueError(error) from None


def finish_test_issue(company, revision, label, **values):
    with get_session() as db, db.begin():
        if not db.execute(update(WorkspaceJira).where(
            WorkspaceJira.company_id == company, WorkspaceJira.revision == revision,
            WorkspaceJira.test_label == label, WorkspaceJira.test_key.is_(None),
        ).values(**values)).rowcount:
            raise ValueError("The Jira connection changed. Refresh the workspace.")


def create_workspace_test_issue(account_id):
    with get_session() as db, db.begin():
        company = member(db, account_id, owner=True).company_id
        connection = db.get(WorkspaceJira, company)
        route = stored_route(connection) if connection else None
        if route is None:
            raise ValueError(CONNECTION_UNAVAILABLE)
        if connection.test_key:
            return connection.test_key
        revision = connection.revision
        label = "exilens-test-" + uuid4().hex
        if not db.execute(update(WorkspaceJira).where(
            WorkspaceJira.company_id == company, WorkspaceJira.revision == revision,
            WorkspaceJira.test_label.is_(None),
        ).values(test_label=label)).rowcount:
            raise ValueError(PENDING)
    try:
        key = post_issue(route, label, "EXILENS integration test",
                         "This test ticket verifies delivery from the connected EXILENS workspace.")
    except JiraRejected:
        finish_test_issue(company, revision, label, test_label=None)
        raise
    finish_test_issue(company, revision, label, test_key=key)
    return key


def verify_workspace_test_issue(account_id, key):
    with get_session() as db:
        company = member(db, account_id, owner=True).company_id
        connection = db.get(WorkspaceJira, company)
    if not connection or not connection.test_label or connection.test_key:
        raise ValueError(CONNECTION_UNAVAILABLE)
    route = stored_route(connection)
    if route is None:
        raise ValueError(CONNECTION_UNAVAILABLE)
    key = key.strip().upper()
    verify_issue(route, key, connection.test_label, "Jira test ticket could not be verified.")
    finish_test_issue(company, connection.revision, connection.test_label, test_key=key)
