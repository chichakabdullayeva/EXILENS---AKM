"""Takedown helper: who to report a look-alike domain to, and a ready complaint text.

The registrar and its abuse contact come from RDAP, the registries' public registration-data service (rdap.org
forwards each query to the right registry). EXILENS never sends the complaint: the customer reviews and sends it
from their own mailbox, which registrars expect from the brand owner.
"""
import requests

RDAP_URL = "https://rdap.org/domain/{}"
MAX_BYTES = 1_000_000


def fetch_rdap(name):
    response = requests.get(RDAP_URL.format(name), timeout=8, allow_redirects=True,
                            headers={"Accept": "application/rdap+json", "User-Agent": "EXILENS-takedown"})
    if not response.url.startswith("https://") or response.status_code != 200 or len(response.content) > MAX_BYTES:
        raise ValueError("Registration data is unavailable for this domain.")
    return response.json()


def _vcard(entity, field):
    for item in (entity.get("vcardArray") or [None, []])[1] or []:
        if isinstance(item, list) and len(item) >= 4 and item[0] == field:
            value = item[3]
            return value[0] if isinstance(value, list) and value else str(value)
    return None


def contacts(data):
    """(registrar name, abuse email, abuse phone) from an RDAP domain record."""
    registrar = abuse_email = abuse_phone = None
    for entity in data.get("entities") or []:
        if "registrar" not in (entity.get("roles") or []):
            continue
        registrar = _vcard(entity, "fn") or registrar
        for inner in entity.get("entities") or []:
            if "abuse" in (inner.get("roles") or []):
                abuse_email = _vcard(inner, "email") or abuse_email
                abuse_phone = _vcard(inner, "tel") or abuse_phone
    if abuse_email is None:
        for entity in data.get("entities") or []:
            if "abuse" in (entity.get("roles") or []):
                abuse_email = _vcard(entity, "email")
    if abuse_phone and abuse_phone.startswith("tel:"):
        abuse_phone = abuse_phone[4:]
    return registrar, abuse_email, abuse_phone


def prepare(name, brand_domain, company, evidence, *, fetch=None):
    """Registrar contacts and a complaint letter for one look-alike domain."""
    try:
        registrar, email, phone = contacts((fetch or fetch_rdap)(name))
        lookup_error = None
    except (ValueError, requests.RequestException, OSError):
        registrar = email = phone = None
        lookup_error = "Registration data could not be retrieved; look up the registrar at https://lookup.icann.org."
    subject = f"Abuse report: {name} impersonates {brand_domain}"
    lines = [
        f"Dear {registrar or 'registrar'} abuse team,",
        "",
        f"We are {company}, the owner of {brand_domain}. The domain {name}, registered through your service, imitates "
        f"our domain and is likely to be used to deceive our customers and staff (phishing or fraud).",
        "",
        "Evidence:",
        *[f"- {line}" for line in evidence],
        "",
        f"We ask you to investigate {name} under your abuse policy and to suspend it if it is used for phishing or "
        "fraud. We can provide further details on request.",
        "",
        "Kind regards,",
        company,
    ]
    return {"domain": name, "registrar": registrar, "abuse_email": email, "abuse_phone": phone,
            "rdap_url": RDAP_URL.format(name), "subject": subject, "letter": "\n".join(lines), "error": lookup_error}
