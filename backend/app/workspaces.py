"""Account, asset and finding access for authenticated workspace members."""
import hashlib
import hmac
import ipaddress
import re
import secrets
import time
from datetime import datetime, timezone

import dns.exception
import dns.resolver
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError

from app.db import get_session
from app.models import Account, Asset, Company, DomainProof, Finding, FindingAsset, LoginThrottle

PRIORITIES = ("Low", "Medium", "High", "Critical")
KINDS = ("Domain", "Email", "IP", "Key identifier", "Secret SHA-256", "Document SHA-256", "Repository", "Project reference", "Brand", "Cloud tenant", "ASN",
         "Canary email")
CANARY = "Canary email"
ROUNDS = 600_000
LOGIN_MAX_FAILURES = 5
LOGIN_PERIOD = 15 * 60


def email_address(value):
    value = value.strip().lower()
    if len(value) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
        raise ValueError("Enter a valid email address.")
    return value


# A removed member keeps their history (reviews, investigation events) but can no longer sign in.
REMOVED = "Removed"


def hash_password(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ROUNDS).hex()


def new_account(email, password, role):
    if not 12 <= len(password) <= 256:
        raise ValueError("Use a password of 12 to 256 characters.")
    salt = secrets.token_bytes(16)
    return Account(email=email_address(email), salt=salt.hex(),
                   password_hash=hash_password(password, salt), role=role)


def register(name, email, password):
    name = name.strip()
    if not 1 <= len(name) <= 120:
        raise ValueError("Enter a company name of up to 120 characters.")
    account = new_account(email, password, "Owner")
    try:
        with get_session() as db, db.begin():
            company = Company(name=name)
            db.add(company)
            db.flush()
            account.company_id = company.id
            db.add(account)
            db.flush()
            return account.id
    except IntegrityError as exc:
        raise ValueError("Registration could not be completed with this email.") from exc


def login(email, password):
    if len(password) > 256:
        raise ValueError("Invalid login.")
    try:
        email = email_address(email)
    except ValueError:
        raise ValueError("Invalid login.") from None
    identity = hashlib.sha256(email.encode()).hexdigest()
    now = int(time.time())
    account_id = None
    with get_session() as db, db.begin():
        insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
        db.execute(insert(LoginThrottle).values(identity_digest=identity, failures=0, expires_at=now + LOGIN_PERIOD)
                   .on_conflict_do_nothing(index_elements=["identity_digest"]))
        throttle = db.scalar(select(LoginThrottle).where(LoginThrottle.identity_digest == identity).with_for_update())
        if throttle.expires_at <= now:
            throttle.failures = 0
            throttle.expires_at = now + LOGIN_PERIOD
        if throttle.failures < LOGIN_MAX_FAILURES:
            account = db.scalar(select(Account).where(Account.email == email))
            salt = bytes.fromhex(account.salt) if account else bytes(16)
            digest = hash_password(password, salt)
            if account and hmac.compare_digest(digest, account.password_hash) and account.role != REMOVED:
                account_id = account.id
                db.delete(throttle)
            else:
                throttle.failures += 1
                if throttle.failures == LOGIN_MAX_FAILURES:
                    throttle.expires_at = now + LOGIN_PERIOD
        # Discard old buckets without retaining submitted addresses.
        if account_id is not None:
            expired = (select(LoginThrottle.identity_digest).where(LoginThrottle.expires_at <= now)
                       .order_by(LoginThrottle.expires_at).limit(50).with_for_update(skip_locked=True))
            db.execute(delete(LoginThrottle).where(LoginThrottle.identity_digest.in_(expired)))
    if account_id is None:
        raise ValueError("Invalid login.")
    return account_id


def member(db, account_id, *, owner=False):
    account = db.get(Account, account_id)
    if not account or account.role == REMOVED or (owner and account.role != "Owner"):
        raise ValueError("Access denied.")
    return account


def add_analyst(account_id, email, password):
    try:
        with get_session() as db, db.begin():
            owner = member(db, account_id, owner=True)
            analyst = new_account(email, password, "Analyst")
            analyst.company_id = owner.company_id
            db.add(analyst)
    except IntegrityError as exc:
        raise ValueError("Unable to add this account.") from exc


def normalized_asset(kind, value):
    value = value.strip()
    if kind in ("Secret SHA-256", "Document SHA-256"):
        digest = value.lower().removeprefix("sha256:")
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("Enter the 64-character SHA-256 digest.")
        return digest
    if kind in ("Email", CANARY):
        return email_address(value)
    if kind == "IP":
        try:
            return str(ipaddress.ip_address(value))
        except ValueError as exc:
            raise ValueError("Enter an IPv4 or IPv6 address.") from exc
    if kind == "Domain":
        try:
            domain = value.removesuffix(".").encode("idna").decode().lower()
        except UnicodeError as exc:
            raise ValueError("Invalid domain.") from exc
        label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
        if len(domain) > 245 or not re.fullmatch(rf"{label}(?:\.{label})+", domain) or domain.split(".")[-1].isdigit():
            raise ValueError("Enter a DNS hostname with a valid TXT challenge name.")
        return domain
    if kind == "Repository" and re.fullmatch(r"[A-Za-z0-9_-]+/[A-Za-z0-9._-]+", value):
        return value.lower()
    if kind == "ASN" and value.upper().startswith("AS") and value[2:].isdigit() and 0 < int(value[2:]) < 2**32:
        return value.upper()
    if kind in ("Project reference","Brand","Cloud tenant") and re.fullmatch(r"[\w.-][\w .-]{2,79}",value):
        return value
    if kind == "Key identifier" and re.fullmatch(r"[A-Za-z0-9._ -]{1,80}", value):
        return value
    raise ValueError("Use an asset label of up to 80 characters for a key identifier.")


def check_priority(priority):
    if priority not in PRIORITIES:
        raise ValueError("Invalid priority.")


def add_asset(account_id, kind, value, priority, given_to=None):
    check_priority(priority)
    value = normalized_asset(kind, value)
    if kind == CANARY:
        given_to = " ".join((given_to or "").split())
        if not 1 <= len(given_to) <= 120:
            raise ValueError("Enter who this canary address was given to (up to 120 characters).")
    try:
        with get_session() as db, db.begin():
            account = member(db, account_id, owner=True)
            if kind == CANARY and value.rsplit("@", 1)[1] not in set(db.scalars(select(Asset.value).where(
                    Asset.company_id == account.company_id, Asset.kind == "Domain"))):
                raise ValueError("Use a canary address on one of your registered domains.")
            asset = Asset(company_id=account.company_id, kind=kind, value=value, priority=priority,
                          challenge=secrets.token_urlsafe(32) if kind == "Domain" else None)
            db.add(asset)
            db.flush()
            if kind == CANARY:
                from app.feature_models import CanaryLabel
                db.add(CanaryLabel(asset_id=asset.id, given_to=given_to))
            return asset.id
    except IntegrityError as exc:
        raise ValueError("This asset is already registered in your workspace.") from exc


def canary_labels(db, asset_ids):
    """{asset_id: who the canary address was given to} for the given assets."""
    from app.feature_models import CanaryLabel
    ids = list(asset_ids)
    if not ids:
        return {}
    return dict(db.execute(select(CanaryLabel.asset_id, CanaryLabel.given_to).where(CanaryLabel.asset_id.in_(ids))).all())


def owned_asset(db, account_id, asset_id):
    account = member(db, account_id, owner=True)
    asset = db.scalar(select(Asset).where(Asset.id == asset_id, Asset.company_id == account.company_id))
    if asset is None:
        raise ValueError("Asset is unavailable.")
    return asset


def set_priority(account_id, asset_id, priority):
    check_priority(priority)
    with get_session() as db, db.begin():
        owned_asset(db, account_id, asset_id).priority = priority


def txt_records(name):
    try:
        answers = dns.resolver.resolve(name + ".", "TXT", lifetime=5, search=False)
        return [b"".join(record.strings) for record in answers]
    except dns.exception.DNSException as exc:
        raise ValueError("TXT record unavailable. Check DNS and retry.") from exc


def verify_domain(account_id, asset_id):
    try:
        with get_session() as db, db.begin():
            asset = owned_asset(db, account_id, asset_id)
            if asset.kind != "Domain":
                raise ValueError("Choose a domain asset.")
            if asset.verified_at:
                return
            records = txt_records("_exilens." + asset.value)
            if ("exilens=" + asset.challenge).encode() not in records:
                raise ValueError("TXT challenge does not match.")
            db.add(DomainProof(domain=asset.value, asset_id=asset.id))
            asset.verified_at = datetime.now(timezone.utc)
    except IntegrityError as exc:
        raise ValueError("This domain already has a verified claim. Refresh the workspace.") from exc


def workspace_view(account_id):
    with get_session() as db:
        account = member(db, account_id)
        company = db.get(Company, account.company_id)
        assets = db.scalars(select(Asset).where(Asset.company_id == company.id).order_by(Asset.id)).all()
        findings = db.scalars(select(Finding).join(FindingAsset, FindingAsset.finding_id == Finding.id)
                              .join(Asset, Asset.id == FindingAsset.asset_id)
                              .where(Asset.company_id == company.id)
                              .order_by(Finding.created_at.desc(), Finding.id.desc())).all()
        return company.name, account.role, assets, findings


def team(account_id):
    """Members of the signed-in account's workspace as (email, role), owners first."""
    with get_session() as db:
        company = member(db, account_id).company_id
        return db.execute(select(Account.email, Account.role).where(Account.company_id == company, Account.role != REMOVED)
                          .order_by(Account.role.desc(), Account.email)).all()


def remove_member(account_id, target_id):
    """An Owner removes another member: sessions end, sign-in and reset stop working, open investigations assigned to
    them move to the Owner. The account row stays so reviews and investigation history keep their author."""
    from app.account_models import MfaChallenge, PasswordReset
    from app.models import BrowserLoginGrant, Case, CaseEvent, WorkspaceBrowserSession
    with get_session() as db, db.begin():
        owner = member(db, account_id, owner=True)
        target = db.get(Account, target_id)
        if target is None or target.company_id != owner.company_id or target.role == REMOVED:
            raise ValueError("Member unavailable.")
        if target.id == owner.id:
            raise ValueError("You cannot remove your own account.")
        for case in db.scalars(select(Case).where(Case.company_id == owner.company_id, Case.assignee == target.id,
                                                  Case.status.in_(("Open", "Investigating")))).all():
            case.assignee = owner.id
            case.revision += 1
            db.add(CaseEvent(case_id=case.id, actor=owner.id, assignee=owner.id, status=case.status,
                             note=f"Reassigned because {target.email} was removed from the workspace."))
        target.role = REMOVED
        for model in (WorkspaceBrowserSession, BrowserLoginGrant, MfaChallenge, PasswordReset):
            db.execute(delete(model).where(model.account_id == target.id))
        return target.email
