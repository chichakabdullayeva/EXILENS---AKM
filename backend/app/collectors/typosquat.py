"""Look-alike domain watch: registered domains that imitate a verified domain.

The permutation techniques follow the well-known dnstwist approach (typos, swapped and doubled letters, keyboard
neighbours, homoglyphs, hyphens, other top-level domains and added words such as "login"); the code is EXILENS's
own. Each candidate is resolved in public DNS once a day. A registered look-alike becomes a "Brand impersonation"
finding, and one with an MX record (it can send and receive email) scores higher, because that is how invoice and
credential phishing against a company's customers is prepared. Nothing is fetched from the look-alike sites.
"""
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from sqlalchemy import select

from app import dnsutil
from app.collection import source_check
from app.db import get_session
from app.detector import Entity
from app.feature_models import LookalikeDomain
from app.pipeline import ingest_text
from app.scope import scan_domain

SOURCE = "typosquat"
MAX_CANDIDATES = 400
KEYBOARD = {
    "q": "wa", "w": "qeas", "e": "wrds", "r": "etdf", "t": "ryfg", "y": "tugh", "u": "yihj", "i": "uojk", "o": "ipkl",
    "p": "ol", "a": "qwsz", "s": "awedxz", "d": "serfcx", "f": "drtgvc", "g": "ftyhbv", "h": "gyujnb", "j": "huikmn",
    "k": "jiolm", "l": "kop", "z": "asx", "x": "zsdc", "c": "xdfv", "v": "cfgb", "b": "vghn", "n": "bhjm", "m": "njk",
    "1": "2q", "2": "13w", "3": "24e", "4": "35r", "5": "46t", "6": "57y", "7": "68u", "8": "79i", "9": "80o", "0": "9p",
}
HOMOGLYPHS = {"o": ("0",), "0": ("o",), "l": ("1", "i"), "i": ("1", "l"), "1": ("l", "i"), "e": ("3",), "a": ("4",),
              "s": ("5",), "g": ("9", "q"), "b": ("6",), "m": ("rn", "nn"), "w": ("vv",), "d": ("cl",), "u": ("v",)}
VOWELS = "aeiou"
TLDS = ("com", "net", "org", "co", "io", "info", "biz", "az", "ru", "online", "site", "xyz", "app", "dev", "me", "us",
        "eu", "store", "shop", "tech")
WORDS = ("login", "secure", "account", "support", "verify", "portal", "mail", "online", "service", "my")


def permutations(domain):
    """{candidate domain: technique} for one domain (the domain itself excluded), at most MAX_CANDIDATES."""
    label, _, suffix = domain.partition(".")
    found = {}

    def add(candidate, technique):
        candidate = candidate.strip("-")
        if candidate and candidate != label and "--" not in candidate and len(candidate) <= 63:
            found.setdefault(f"{candidate}.{suffix}", technique)

    # The most common squats first, so the candidate limit never cuts them.
    for tld in TLDS:
        if tld != suffix:
            found.setdefault(f"{label}.{tld}", "other TLD")
    for word in WORDS:
        add(f"{label}-{word}", "added word")
        add(f"{word}-{label}", "added word")
    for i in range(len(label)):
        add(label[:i] + label[i + 1:], "omission")
        add(label[:i] + label[i] + label[i:], "repetition")
        for near in KEYBOARD.get(label[i], ""):
            add(label[:i] + near + label[i + 1:], "replacement")
            add(label[:i] + near + label[i:], "insertion")
        for glyph in HOMOGLYPHS.get(label[i], ()):
            add(label[:i] + glyph + label[i + 1:], "homoglyph")
        if label[i] in VOWELS:
            for vowel in VOWELS.replace(label[i], ""):
                add(label[:i] + vowel + label[i + 1:], "vowel swap")
    for i in range(len(label) - 1):
        add(label[:i] + label[i + 1] + label[i] + label[i + 2:], "transposition")
        add(label[:i + 1] + "-" + label[i + 1:], "hyphenation")
    for pair, glyph in (("rn", "m"), ("vv", "w"), ("cl", "d")):
        if pair in label:
            add(label.replace(pair, glyph, 1), "homoglyph")
    for letter in "abcdefghijklmnopqrstuvwxyz":
        add(label + letter, "addition")
    found.pop(domain, None)
    return dict(list(found.items())[:MAX_CANDIDATES])


def wildcard_suffixes(suffixes, lookup):
    """Suffixes whose DNS answers for any name (then only an MX record counts as evidence)."""
    probe = "exilens-" + secrets.token_hex(6)
    return {suffix for suffix in suffixes if lookup(f"{probe}.{suffix}", "A")[0] == dnsutil.OK}


def registration(name, lookup, wildcard):
    """(registered, addresses, mx) for one candidate; ERROR answers count as not registered."""
    a_status, addresses = lookup(name, "A")
    mx_status, mx = lookup(name, "MX")
    has_mx = mx_status == dnsutil.OK and bool(mx) and mx != ["."]
    if wildcard:
        return has_mx, [], has_mx
    exists = a_status in (dnsutil.OK, dnsutil.NODATA) or mx_status in (dnsutil.OK, dnsutil.NODATA)
    return exists, addresses[:5], has_mx


def lookalike_scan(asset_id, *, lookup=None):
    """Resolve the look-alike candidates of one verified domain and record the registered ones."""
    domain = scan_domain(asset_id)
    lookup = lookup or dnsutil.lookup
    with source_check(asset_id, SOURCE, "dns") as run:
        candidates = permutations(domain)
        wild = wildcard_suffixes({name.partition(".")[2] for name in candidates}, lookup)
        with ThreadPoolExecutor(max_workers=32) as pool:
            results = dict(zip(candidates, pool.map(
                lambda name: registration(name, lookup, name.partition(".")[2] in wild), candidates)))
        registered = {name: result for name, result in results.items() if result[0]}
        now = datetime.now(timezone.utc)
        with get_session() as db, db.begin():
            for name, (_, addresses, mx) in registered.items():
                row = db.scalar(select(LookalikeDomain).filter_by(asset_id=asset_id, name=name))
                if row is None:
                    row = LookalikeDomain(asset_id=asset_id, name=name, technique=candidates[name], first_seen=now)
                    db.add(row)
                row.last_seen, row.mx = now, mx
                row.addresses = ",".join(addresses)[:300] or None
        for name, (_, _, mx) in sorted(registered.items()):
            signals = ("registered look-alike domain",) + (("can receive email (MX record)",) if mx else ())
            run.findings += ingest_text(
                SOURCE, "Look-alike domains", f"https://rdap.org/domain/{name}",
                f"{name} is registered and imitates {domain} ({candidates[name]})."
                + (" It has an MX record, so it can send and receive email." if mx else ""),
                asset_id=asset_id, provider_indicator=Entity("lookalike", name), visibility="public", signals=signals)
        return run.findings
