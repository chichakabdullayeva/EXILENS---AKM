"""Email security posture of each verified domain: SPF, DMARC, MTA-STS, TLS reporting and common DKIM selectors.

Only public DNS records are read (plus the MTA-STS policy file on the domain's own mta-sts host), once a day. Missing
or permissive records let anyone send email that looks like it comes from the domain, which is how most phishing
of a company's customers and staff starts. Serious gaps become findings (category "Email security"); the full
posture with fix hints is shown on the Attack surface page.
"""
import json
import re
from datetime import datetime, timezone

import requests

from app import dnsutil
from app.collection import source_check
from app.db import get_session
from app.detector import Entity
from app.feature_models import EmailPosture
from app.pipeline import ingest_text
from app.scope import scan_domain

SOURCE = "email_security"
# Selector names used by common providers: Google Workspace, Microsoft 365, Resend, Amazon SES, Mailchimp/Mandrill,
# Mailjet, SendGrid, Brevo, Zoho, Proton, Fastmail, HubSpot, Mailgun and generic defaults.
DKIM_SELECTORS = ("google", "selector1", "selector2", "resend", "amazonses", "k1", "k2", "k3", "mandrill", "mailjet",
                  "s1", "s2", "brevo1", "brevo2", "zoho", "zmail", "protonmail", "protonmail2", "protonmail3", "fm1",
                  "fm2", "fm3", "hs1", "hs2", "mx", "pic", "default", "mail", "dkim", "smtp")
PASS, WARN, FAIL, INFO = "pass", "warn", "fail", "info"


def spf_check(txt):
    records = [r for r in txt if r.lower().startswith("v=spf1")]
    if not records:
        return {"status": FAIL, "record": None, "issue": "SPF: no record",
                "hint": "Publish one TXT record starting with v=spf1 that lists your mail senders and ends with -all or ~all."}
    if len(records) > 1:
        return {"status": FAIL, "record": records[0], "issue": "SPF: several records (invalid)",
                "hint": "Merge the SPF records into one; receivers treat several records as an error."}
    record = records[0]
    ending = re.search(r"\s([+?~-]?)all\b", " " + record.lower())
    qualifier = ending.group(1) if ending else None
    if qualifier in ("+", ""):
        return {"status": FAIL, "record": record, "issue": "SPF: allows any sender (+all)",
                "hint": "End the record with -all (or ~all while testing); +all lets every server send as you."}
    if qualifier == "?" or qualifier is None:
        return {"status": WARN, "record": record, "issue": None,
                "hint": "End the record with -all or ~all so receivers can reject other senders."}
    return {"status": PASS, "record": record, "issue": None, "hint": None}


def dmarc_check(txt):
    records = [r for r in txt if r.lower().replace(" ", "").startswith("v=dmarc1")]
    if not records:
        return {"status": FAIL, "record": None, "policy": None, "issue": "DMARC: no record",
                "hint": "Publish _dmarc TXT \"v=DMARC1; p=none; rua=mailto:...\", read the reports, then move to p=quarantine and p=reject."}
    record = records[0]
    tags = dict(part.strip().split("=", 1) for part in record.split(";") if "=" in part)
    policy = tags.get("p", "").strip().lower() or None
    if policy == "none":
        return {"status": WARN, "record": record, "policy": policy, "issue": "DMARC: p=none (monitoring only)",
                "hint": "p=none only reports spoofed mail; move to p=quarantine, then p=reject, once reports look clean."}
    if policy not in ("quarantine", "reject"):
        return {"status": FAIL, "record": record, "policy": policy, "issue": "DMARC: no valid policy",
                "hint": "Set p=quarantine or p=reject in the DMARC record."}
    return {"status": PASS, "record": record, "policy": policy, "issue": None, "hint": None}


def mta_sts_check(domain, txt, fetch=None):
    if not any(r.lower().replace(" ", "").startswith("v=stsv1") for r in txt):
        return {"status": INFO, "mode": None,
                "hint": "Optional: MTA-STS makes other mail servers use TLS when they deliver to you."}
    mode = None
    try:
        body = (fetch or _fetch_policy)(domain)
        found = re.search(r"(?im)^\s*mode\s*:\s*(enforce|testing|none)\s*$", body or "")
        mode = found.group(1).lower() if found else None
    except Exception:  # noqa: BLE001 - an unreachable policy file is reported as missing
        mode = None
    if mode == "enforce":
        return {"status": PASS, "mode": mode, "hint": None}
    return {"status": WARN, "mode": mode,
            "hint": "Serve https://mta-sts.<domain>/.well-known/mta-sts.txt with mode: enforce."}


def _fetch_policy(domain):
    with requests.get(f"https://mta-sts.{domain}/.well-known/mta-sts.txt", timeout=6, allow_redirects=False,
                      stream=True, headers={"User-Agent": "EXILENS-email-security"}) as reply:
        if reply.status_code != 200:
            return None
        return reply.raw.read(65_536, decode_content=True).decode("utf-8", "replace")


def posture(domain, *, lookup=None, fetch=None):
    """The full email posture of one domain as a JSON-ready dict (with the issues that become findings)."""
    lookup = lookup or dnsutil.lookup
    status, mx = lookup(domain, "MX")
    root_status, root_txt = lookup(domain, "TXT")
    dmarc_status, dmarc_txt = lookup(f"_dmarc.{domain}", "TXT")
    if dnsutil.ERROR in (status, root_status, dmarc_status):
        # No answer is not the same as no record: never report a missing SPF or DMARC record on a DNS failure.
        raise ValueError(f"DNS did not answer for {domain}; the check is retried.")
    _, sts_txt = lookup(f"_mta-sts.{domain}", "TXT")
    _, tls_txt = lookup(f"_smtp._tls.{domain}", "TXT")
    selectors = [s for s in DKIM_SELECTORS if lookup(f"{s}._domainkey.{domain}", "TXT")[0] == dnsutil.OK]
    spf, dmarc = spf_check(root_txt), dmarc_check(dmarc_txt)
    result = {
        "domain": domain,
        "mx": sorted(mx)[:10],
        "receives_mail": status == dnsutil.OK and bool(mx),
        "spf": spf,
        "dmarc": dmarc,
        "mta_sts": mta_sts_check(domain, sts_txt, fetch) if status == dnsutil.OK else {"status": INFO, "mode": None, "hint": None},
        "tls_rpt": {"status": PASS if any(r.lower().replace(" ", "").startswith("v=tlsrptv1") for r in tls_txt) else INFO,
                    "hint": None if tls_txt else "Optional: a _smtp._tls TXT record sends you TLS delivery failure reports."},
        "dkim": {"status": PASS if selectors else INFO, "selectors": selectors,
                 "hint": None if selectors else "No DKIM key at the common selector names; ask your email provider which selector it uses."},
    }
    result["issues"] = [check["issue"] for check in (spf, dmarc) if check.get("issue")]
    score = sum({PASS: 2, WARN: 1}.get(result[name]["status"], 0) for name in ("spf", "dmarc", "mta_sts", "dkim"))
    result["grade"] = "A" if score >= 7 else "B" if score >= 5 else "C" if score >= 3 else "D"
    return result


def email_security_check(asset_id, *, lookup=None, fetch=None):
    """Check one verified domain, store its posture and record the serious gaps as findings."""
    domain = scan_domain(asset_id)
    with source_check(asset_id, SOURCE, "dns") as run:
        result = posture(domain, lookup=lookup, fetch=fetch)
        with get_session() as db, db.begin():
            row = db.get(EmailPosture, asset_id) or EmailPosture(asset_id=asset_id)
            row.result, row.checked_at = json.dumps(result), datetime.now(timezone.utc)
            db.add(row)
        for issue in result["issues"]:
            run.findings += ingest_text(
                SOURCE, "Public DNS", f"dns://{domain}/{issue.split(':')[0].lower()}",
                f"Email security check of {domain}: {issue}. Anyone can send email that appears to come from {domain}.",
                asset_id=asset_id, provider_indicator=Entity("email_security", issue), visibility="public")
        return run.findings
