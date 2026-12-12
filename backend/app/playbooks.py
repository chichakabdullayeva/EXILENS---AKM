"""What to do next for each kind of finding: short, ordered response steps, plus who acts, how fast, which
evidence to keep and when the response is complete.

The texts are English sentences; the web app translates them (frontend/src/i18n/web.tsv). Alerts carry the first
steps so the person who receives one knows the first move without opening EXILENS. EXILENS never performs the steps
itself (it does not reset passwords, revoke credentials or change third-party systems).
"""

STEPS = {
    "credential": (
        "Reset the password of the affected account now.",
        "Sign the account out of every session and revoke its app passwords and tokens.",
        "Make sure two-factor sign-in is on for this account.",
        "Review sign-in logs since the leak for access from unknown places.",
        "Tell the employee not to reuse the password anywhere else.",
    ),
    "secret": (
        "Revoke or rotate the exposed key or token now.",
        "Check the provider's audit log for any use of the key.",
        "Remove the secret from the code or document and from its history.",
        "Store the replacement in a secrets manager, not in code.",
    ),
    "email": (
        "Warn the employee about targeted phishing that uses this address.",
        "Check whether a password for this address was leaked too.",
        "Make sure two-factor sign-in is on for this account.",
    ),
    "canary": (
        "Identify the vendor or system this canary address was given to.",
        "Ask that party to investigate and confirm the breach in writing.",
        "Review which of your data that party holds and assess the impact.",
        "Replace the canary with a new address to keep watching that party.",
    ),
    "document": (
        "Confirm which document leaked and how sensitive it is.",
        "Ask the hosting site to remove it.",
        "Check notification duties with your legal team (for example the GDPR 72-hour rule).",
        "Find the internal source of the leak and restrict access to the original.",
    ),
    "lookalike": (
        "Check whether the domain hosts a site that imitates yours.",
        "Report it to the registrar's abuse contact (prepare a takedown request).",
        "Report phishing pages to Google Safe Browsing and Microsoft.",
        "Warn staff and customers about the look-alike address.",
        "Consider registering the most likely variants yourself.",
    ),
    "ransomware": (
        "Start your incident response plan now.",
        "Verify the claim with your IT and backup teams; do not contact the group.",
        "Preserve logs and evidence before anything is changed.",
        "Inform management and legal; notify regulators and the national CERT where required.",
    ),
    "infrastructure": (
        "Check what is exposed on this address and whether it should be public.",
        "Close unneeded services and patch the ones that must stay open.",
    ),
    "email_security": (
        "Publish or correct the DNS record named in this finding.",
        "Move DMARC from p=none to quarantine, then reject, once the reports look clean.",
        "Ask your email provider for the exact SPF and DKIM values.",
    ),
    "subdomain": (
        "Confirm the subdomain belongs to a service you run.",
        "Delete DNS records of services you no longer use.",
        "If the target is unclaimed, remove the record before someone else claims it.",
    ),
    "darkweb": (
        "Read the snippet and decide whether the page really concerns your organisation; do not open the onion page yourself.",
        "If it does, check the named systems or data with your IT team and preserve evidence.",
        "Record your decision in the attribution review and start incident response if your data is offered.",
    ),
    "vulnerability": (
        "Confirm the affected product and version are installed where the inventory says.",
        "Apply the vendor's update or the mitigation named in the CISA catalog by its due date.",
        "If you cannot patch, isolate the system or switch off the affected feature.",
        "Look for signs of exploitation in the system's logs since the vulnerability was published.",
    ),
    "phishing": (
        "Check the reported page and confirm it imitates your organisation; do not enter any data.",
        "Report it to the hosting provider and the registrar's abuse contact.",
        "Warn staff and customers and block the address on your mail and web filters.",
    ),
    "threat_intel": (
        "Read the shared indicator's context in your threat-intelligence platform.",
        "Search your own logs for the indicator and decide whether it affects you.",
        "Record your decision in the attribution review.",
    ),
    "mention": (
        "Open the source and confirm whether it concerns your organisation.",
        "Record your decision in the attribution review.",
    ),
}

HOUR, DAY, WEEK = "Act within 1 hour", "Act within 24 hours", "Act within 7 days"
# kind: (how fast, who acts, evidence to keep, when the response is complete)
GUIDE = {
    "credential": (HOUR, "Identity and IT team",
                   ("Source address and time of the leak", "Sign-in log extract for the account since the leak"),
                   "The password is changed, sessions are revoked and no unknown sign-ins were found."),
    "secret": (HOUR, "Engineering and security team",
               ("Where the secret was exposed and since when", "Provider audit log for the key"),
               "The key is revoked, its replacement is in a secrets manager and no misuse was found."),
    "email": (WEEK, "Security awareness team", ("Source address of the mention",),
              "The employee is warned and no password leak was found for the address."),
    "canary": (DAY, "Vendor management and legal", ("Which party received the canary address and when",
                                                    "The party's written answer"),
               "The party confirmed or ruled out a breach in writing and a new canary is in place."),
    "document": (DAY, "Legal, data protection and security", ("Source address and time of the leak",
                                                              "Which document and which version leaked"),
                 "The document is removed or reported, legal duties are assessed and access to the original is restricted."),
    "lookalike": (DAY, "Security and brand teams", ("Screenshot or record of the look-alike site", "Registrar and host"),
                  "The domain is reported or taken down and staff are warned."),
    "ransomware": (HOUR, "Incident response team", ("The leak-site entry and its publication time",
                                                    "System and backup logs, preserved before changes"),
                   "The claim is verified or ruled out and incident response, legal and regulators are informed as required."),
    "infrastructure": (WEEK, "Infrastructure team", ("Which service is exposed on the address",),
                       "Only services that must be public remain reachable and they are patched."),
    "email_security": (WEEK, "Email and DNS administrators", ("The DNS record before and after the change",),
                       "SPF, DKIM and DMARC are published and DMARC is at quarantine or reject."),
    "subdomain": (DAY, "DNS administrators", ("The DNS record and the service it points to",),
                  "Every subdomain points to a service you run; unused records are deleted."),
    "darkweb": (DAY, "Security analyst", ("The snippet and when the page was read",),
                "The page is attributed or rejected in the attribution review."),
    "vulnerability": (DAY, "Infrastructure and application owners", ("Affected systems and installed versions",
                                                                     "Patch or mitigation record"),
                      "Every affected system is patched or mitigated before the CISA due date."),
    "phishing": (DAY, "Security and brand teams", ("The reported address and when it was listed",),
                 "The page is reported, blocked on your filters and staff are warned."),
    "threat_intel": (WEEK, "Security analyst", ("The shared event and attribute identifiers",),
                     "The indicator is checked in your logs and the decision is recorded."),
    "mention": (WEEK, "Security analyst", ("Source address of the mention",),
                "The decision is recorded in the attribution review."),
}

KIND = {
    "credential_pair": "credential", "credential_marker": "credential", "username": "credential",
    "registered_secret": "secret", "github_alert": "secret", "local_secret": "secret", "api_token": "secret",
    "email": "email", "canary_email": "canary",
    "document_fragment": "document", "document_marker": "document", "local_record": "document",
    "document_similar": "document", "document_partial": "document",
    "lookalike": "lookalike", "brand_variant": "lookalike", "ransomware_claim": "ransomware",
    "ip": "infrastructure", "cloud_tenant": "infrastructure",
    "email_security": "email_security", "subdomain": "subdomain", "subdomain_takeover": "subdomain",
    "darkweb_mention": "darkweb",
    "kev_vulnerability": "vulnerability", "phishing_url": "phishing", "misp_indicator": "threat_intel",
    "crawl_exposure": "infrastructure",
}


def steps(entity_type):
    """The ordered response steps for a finding type (a generic review step for anything else)."""
    return list(STEPS[KIND.get(entity_type, "mention")])


def guide(entity_type):
    """The full playbook for a finding type: steps, urgency, owner team, evidence to keep and completion criterion."""
    kind = KIND.get(entity_type, "mention")
    urgency, owner, evidence, done = GUIDE[kind]
    return {"kind": kind, "steps": list(STEPS[kind]), "urgency": urgency, "owner": owner, "evidence": list(evidence),
            "done_when": done}


def all_steps():
    """Every playbook text, for translation coverage checks."""
    texts = {step for group in STEPS.values() for step in group}
    for urgency, owner, evidence, done in GUIDE.values():
        texts |= {urgency, owner, done, *evidence}
    return sorted(texts)
