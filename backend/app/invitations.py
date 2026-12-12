"""Email invitations to a workspace and the workspace two-factor requirement.

An Owner invites an address with a role; the invitee opens a 7-day single-use link, chooses their own password and
accepts the terms. Accepting proves control of the address, so the account starts verified. Only token digests are
stored. The workspace two-factor requirement makes every member set up an authenticator app before working.
"""
import hashlib
import secrets
import time

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from app import legal, mailer, mfa
from app.account_models import Invitation, WorkspaceSecurityPolicy
from app.db import get_session
from app.models import Account, Company
from app.workspaces import email_address, member, new_account

INVITE_SECONDS = 7 * 86400
RESEND_SECONDS = 60
MAX_PENDING = 50
ROLES = ("Analyst", "Owner")
INVALID = "This invitation is invalid or has expired. Ask the workspace Owner for a new one."
TAKEN = "This address already has an EXILENS account."
UNAVAILABLE = "Invitation unavailable."
OWN_MFA_FIRST = "Turn on two-factor sign-in for your own account first."
MFA_REQUIRED = "Your workspace requires two-factor sign-in. Set it up to continue."


def _digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def _send(email, company, inviter, role, token):
    mailer.send(email, f"You are invited to {company} on EXILENS",
                f"{inviter} invited you to join the {company} workspace on EXILENS as {role}.\n\n"
                f"Accept the invitation and choose your password within 7 days:\n\n"
                f"{mailer.link('/accept-invite', token)}\n\n"
                "If you did not expect this invitation, ignore this message.")


def invite(account_id, email, role, now=None):
    if role not in ROLES:
        raise ValueError("Choose Analyst or Owner.")
    if not mailer.configured():
        raise ValueError(mailer.NOT_CONFIGURED)
    now = int(time.time()) if now is None else now
    email = email_address(email)
    token = secrets.token_urlsafe(32)
    with get_session() as db, db.begin():
        inviter = member(db, account_id, owner=True)
        company = db.get(Company, inviter.company_id).name
        if db.scalar(select(Account.id).where(Account.email == email)) is not None:
            raise ValueError(TAKEN)
        db.execute(delete(Invitation).where(Invitation.expires <= now))
        db.execute(delete(Invitation).where(Invitation.company_id == inviter.company_id, Invitation.email == email))
        pending = db.scalar(select(func.count()).select_from(Invitation)
                            .where(Invitation.company_id == inviter.company_id))
        if pending >= MAX_PENDING:
            raise ValueError("Revoke unused invitations before inviting more people.")
        row = Invitation(company_id=inviter.company_id, email=email, role=role, token_digest=_digest(token),
                         invited_by=inviter.id, created=now, expires=now + INVITE_SECONDS)
        db.add(row)
        db.flush()
        invitation_id, inviter_email = row.id, inviter.email
    try:
        _send(email, company, inviter_email, role, token)
    except ValueError:
        with get_session() as db, db.begin():
            db.execute(delete(Invitation).where(Invitation.id == invitation_id))
        raise
    return invitation_id


def pending(account_id, now=None):
    now = int(time.time()) if now is None else now
    with get_session() as db:
        company = member(db, account_id).company_id
        rows = db.execute(select(Invitation, Account.email).join(Account, Account.id == Invitation.invited_by)
                          .where(Invitation.company_id == company, Invitation.expires > now)
                          .order_by(Invitation.created.desc())).all()
    return [{"id": row.id, "email": row.email, "role": row.role, "invited_by": by, "created": row.created,
             "expires": row.expires} for row, by in rows]


def _owned(db, account_id, invitation_id):
    company = member(db, account_id, owner=True).company_id
    row = db.get(Invitation, invitation_id)
    if row is None or row.company_id != company:
        raise ValueError(UNAVAILABLE)
    return row


def revoke(account_id, invitation_id):
    with get_session() as db, db.begin():
        db.delete(_owned(db, account_id, invitation_id))


def resend(account_id, invitation_id, now=None):
    now = int(time.time()) if now is None else now
    token = secrets.token_urlsafe(32)
    with get_session() as db, db.begin():
        row = _owned(db, account_id, invitation_id)
        if now - row.created < RESEND_SECONDS:
            raise ValueError("Wait a minute before requesting another email.")
        row.token_digest, row.created, row.expires = _digest(token), now, now + INVITE_SECONDS
        email, role = row.email, row.role
        company = db.get(Company, row.company_id).name
        inviter = db.get(Account, account_id).email
    _send(email, company, inviter, role, token)


def lookup(token, now=None):
    """What the accept page shows: workspace, address and role of a valid invitation."""
    now = int(time.time()) if now is None else now
    with get_session() as db:
        row = db.scalar(select(Invitation).where(Invitation.token_digest == _digest(str(token or ""))))
        if row is None or row.expires <= now:
            raise ValueError(INVALID)
        return {"company": db.get(Company, row.company_id).name, "email": row.email, "role": row.role}


def accept(token, password, now=None):
    """Create the invited account with the invitee's own password; the invitation is spent."""
    now = int(time.time()) if now is None else now
    account = new_account("placeholder@invalid.example", password, "Analyst")   # validates the password first
    try:
        with get_session() as db, db.begin():
            row = db.scalar(select(Invitation).where(Invitation.token_digest == _digest(str(token or "")))
                            .with_for_update())
            if row is None or row.expires <= now:
                raise ValueError(INVALID)
            account.email, account.role, account.company_id = row.email, row.role, row.company_id
            db.add(account)
            db.delete(row)
            db.flush()
            account_id = account.id
    except IntegrityError:
        raise ValueError(TAKEN) from None
    legal.record(account_id)
    return account_id


# -- workspace two-factor requirement ---------------------------------------------------------------------------

def requires_mfa(company_id):
    with get_session() as db:
        row = db.get(WorkspaceSecurityPolicy, company_id)
        return bool(row and row.require_mfa)


def set_mfa_requirement(account_id, required):
    with get_session() as db:
        company = member(db, account_id, owner=True).company_id
    if required and not mfa.is_enabled(account_id):
        raise ValueError(OWN_MFA_FIRST)
    with get_session() as db, db.begin():
        row = db.get(WorkspaceSecurityPolicy, company) or WorkspaceSecurityPolicy(company_id=company)
        row.require_mfa = bool(required)
        db.add(row)
