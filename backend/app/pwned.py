"""Is a leaked password new, or already public? (Pwned Passwords, k-anonymity, free for commercial use.)

When a post contains an `address:password` line for a verified domain, EXILENS asks Pwned Passwords whether the
password is already in known breach corpora. Only the first five hex characters of its SHA-1 leave the server
(with padding, so the response size reveals nothing); the comparison happens locally and the password is never
stored. A password that is not in any known corpus points to a new leak, which raises the evidence score; one that
is there points to a recycled combolist. The terms of use allow the range API in commercial products without
attribution. EXILENS_PWNED_PASSWORDS=0 switches the lookup off (tests do).
"""
import hashlib
import logging
import os

import requests

log = logging.getLogger("exilens.pwned")
RANGE_URL = "https://api.pwnedpasswords.com/range/{}"
MAX_LOOKUPS = 20                        # per ingested text, so one huge combolist cannot stall collection
FRESH = "password not in known breach corpora"
RECYCLED = "password in known breaches"


def enabled():
    return os.getenv("EXILENS_PWNED_PASSWORDS", "1") != "0"


def range_body(prefix):
    try:
        response = requests.get(RANGE_URL.format(prefix), timeout=4, allow_redirects=False,
                                headers={"Add-Padding": "true", "User-Agent": "EXILENS-leak-check"})
        if response.status_code == 200 and len(response.content) < 2_000_000:
            return response.text
    except Exception as exc:  # noqa: BLE001 - offline or blocked: the signal is simply absent
        log.warning("Pwned Passwords unavailable: %s", type(exc).__name__)
    return None


def breach_counts(passwords, *, fetch=None):
    """{password: count} (0 = not in any known corpus); passwords that could not be checked are left out."""
    if not enabled() and fetch is None:
        return {}
    fetch = fetch or range_body
    bodies, counts = {}, {}
    for password in list(dict.fromkeys(passwords))[:MAX_LOOKUPS]:
        digest = hashlib.sha1(password.encode("utf-8")).hexdigest().upper()
        prefix, suffix = digest[:5], digest[5:]
        if prefix not in bodies:
            bodies[prefix] = fetch(prefix)
        body = bodies[prefix]
        if body is None:
            continue
        count = 0
        for line in body.splitlines():
            candidate, _, number = line.strip().partition(":")
            if candidate == suffix:
                count = int(number) if number.strip().isdigit() else 0
                break
        counts[password] = count            # padding rows carry a count of 0, which reads as "not found"
    return counts


def reason_for(count):
    """The detector reason added to a credential pair finding."""
    return FRESH if count == 0 else f"{RECYCLED} ({count:,} times)"
