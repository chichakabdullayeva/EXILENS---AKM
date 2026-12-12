"""Bounded passive analysis of supplied material for a verified workspace asset."""
import base64
import binascii
import hashlib
import ipaddress
import re
import unicodedata
from urllib.parse import unquote

from app.detector import Entity, extract_entities
from app.name_variants import find_variant, loose_skeleton, mentions_folded, skeleton

HOST = re.compile(r"(?<![\w.-])(?:[\w-]{1,63}\.)+[\w-]{2,63}(?![\w.-])", re.UNICODE)
ASSIGN = re.compile(r"""(?i)\b(api[_-]?key|access[_-]?token|password|secret)\s*[:=]\s*["']?([A-Za-z0-9_./+=-]{8,256})""")
# A whole line "address:password" (combolists, stealer-log exports): separator : ; | or a tab, no spaces.
COMBO = re.compile(r"(?m)^[ \t]*([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})[:;|\t]([^\s:;|]{4,256})[ \t]*\r?$")


def normalized_text(text):
    plain = unicodedata.normalize("NFKC", unquote(text))
    decoded = []
    for token in re.finditer(r"(?<![\w+/])[A-Za-z0-9+/]{12,1024}={0,2}(?![\w+/])", plain):
        if len(decoded) >= 128:
            break
        try:
            chunk = base64.b64decode(token.group(), validate=True).decode()
        except (ValueError, binascii.Error):
            continue
        if chunk.isprintable():
            decoded.append(chunk)
    return "\n".join([plain, *decoded])


def mentions_domain(text, domain):
    """Cheap pre-filter: does the decoded text contain the domain at all, also written with look-alike letters or
    digits (app.name_variants)? Entity extraction decides the rest."""
    if not text:
        return False
    return domain.casefold() in normalized_text(text).casefold() or mentions_folded(text, domain)


def looks_similar(host, domain):
    if host.isascii() and "xn--" in host:
        try:
            host = host.encode().decode("idna")
        except UnicodeError:
            return False
    if host == domain or host.endswith("." + domain):
        return False
    if skeleton(host) == domain or loose_skeleton(host) == domain:
        return True   # look-alike letters (TR39 skeleton) or digits used as letters
    left, dot, suffix = host.partition(".")
    right, _, target_suffix = domain.partition(".")
    if not dot or suffix != target_suffix or len(right) < 4 or abs(len(left) - len(right)) > 1:
        return False
    if len(left) == len(right):
        mismatches = [i for i, pair in enumerate(zip(left, right)) if pair[0] != pair[1]]
        return len(mismatches) == 1 or (len(mismatches) == 2 and mismatches[1] == mismatches[0]+1
                                       and left[mismatches[0]:mismatches[1]+1][::-1] == right[mismatches[0]:mismatches[1]+1])
    long, short = sorted((left, right), key=len, reverse=True)
    return any(long[:i] + long[i+1:] == short for i in range(len(long)))


def workspace_entities(text, domain, registry, *, passwords=None):
    """Entities in `text` for one verified domain and the workspace registry.

    `passwords`, when given, collects {address: password} of credential pairs so the caller can check whether each
    password is new or already public (app.pwned); the passwords are never stored.
    """
    from app.secret_rules import find_tokens, token_value
    normalized = normalized_text(text)
    entities = set(extract_entities(normalized, domain))
    for match in HOST.finditer(normalized.lower()):
        host = match.group()
        if len(host) <= 253 and looks_similar(host, domain):
            entities.add(Entity("lookalike", host))
    for kind, value in registry:
        if kind in ("Project reference", "Brand", "Cloud tenant") and re.search(
                r"(?<![\w.-])" + re.escape(value) + r"(?![\w.-])", normalized, flags=re.I):
            entities.add(Entity({"Project reference":"project","Brand":"brand","Cloud tenant":"cloud_tenant"}[kind],value))
        elif kind == "Brand":
            # The brand written with look-alike letters, other spacing, in Cyrillic or with digits: recorded with the
            # rule and its confidence, for an analyst to confirm.
            variant = find_variant(normalized, value)
            if variant:
                _, label, confidence = variant
                entities.add(Entity("brand_variant", f"{value} ({label}; {confidence} confidence)"[:250]))
    domain_match = Entity("domain", domain) in entities
    for match in ASSIGN.finditer(normalized):
        digest = hashlib.sha256(match[2].encode()).hexdigest()
        if ("Secret SHA-256", digest) in registry:
            entities.add(Entity("registered_secret", digest))
        elif domain_match:
            entities.add(Entity("credential_marker", match[1].lower()))
    for address, secret in COMBO.findall(normalized):
        if address.rsplit("@", 1)[-1].casefold() != domain.casefold():
            continue
        digest = hashlib.sha256(secret.encode()).hexdigest()
        if ("Secret SHA-256", digest) in registry:
            entities.add(Entity("registered_secret", digest))
        elif ("Canary email", address.lower()) in registry:
            entities.add(Entity("canary_email", address.lower()))
        else:
            # Only the address is kept (masked when stored); the password itself is never stored.
            entities.add(Entity("credential_pair", address.lower()))
            if passwords is not None:
                passwords.setdefault(address.lower(), secret)
    if domain_match:
        # Access keys and tokens in a documented provider format, in a post that names the domain.
        for provider, token in find_tokens(normalized):
            entities.add(Entity("api_token", token_value(provider, token)))
    for entity in [e for e in entities if e.kind == "email" and ("Canary email", e.value) in registry]:
        # A canary address appears only when the one party it was given to leaked it.
        entities.discard(entity)
        entities.add(Entity("canary_email", entity.value))
    for line in normalized.splitlines():
        digest = hashlib.sha256(line.strip().encode()).hexdigest()
        if ("Document SHA-256", digest) in registry:
            entities.add(Entity("document_fragment", digest))
    for token in re.findall(r"(?<![\w:.])[0-9A-Fa-f:.]{3,45}(?![\w:.])", normalized):
        try:
            ip = str(ipaddress.ip_address(token))
        except ValueError:
            continue
        if ("IP", ip) in registry:
            entities.add(Entity("ip", ip))
    return sorted(entities, key=lambda item: (item.kind, item.value))
