"""Recognise access keys and tokens by their published formats (AWS, GitHub, Slack, Stripe, Google and others).

Only tokens in a post that names a verified domain are considered (the caller checks that). The token itself is
never stored: a finding keeps the provider name and the first 16 hex characters of the token's SHA-256, which is
enough to tell two tokens apart and to compare with a key the customer still holds.
"""
import hashlib
import re

# (provider label, pattern). Each pattern matches one documented token format; the whole match is the token.
RULES = (
    ("AWS access key", re.compile(r"(?<![A-Z0-9])(?:AKIA|ASIA)[0-9A-Z]{16}(?![A-Z0-9])")),
    ("GitHub token", re.compile(r"(?<![\w])gh[pousr]_[A-Za-z0-9]{36}(?![\w])")),
    ("GitHub token", re.compile(r"(?<![\w])github_pat_[A-Za-z0-9_]{82}(?![\w])")),
    ("GitLab token", re.compile(r"(?<![\w-])glpat-[A-Za-z0-9_-]{20}(?![\w-])")),
    ("Slack token", re.compile(r"(?<![\w-])xox[abposr]-[A-Za-z0-9-]{10,72}(?![\w-])")),
    ("Slack webhook", re.compile(r"https://hooks\.slack\.com/services/T[A-Z0-9]{6,12}/B[A-Z0-9]{6,12}/[A-Za-z0-9]{24}")),
    ("Stripe secret key", re.compile(r"(?<![\w])(?:sk|rk)_live_[A-Za-z0-9]{24,99}(?![\w])")),
    ("Google API key", re.compile(r"(?<![\w-])AIza[0-9A-Za-z_-]{35}(?![\w-])")),
    ("OpenAI key", re.compile(r"(?<![\w-])sk-(?:proj-|svcacct-|admin-)?[A-Za-z0-9_-]{16,}T3BlbkFJ[A-Za-z0-9_-]{16,}(?![\w-])")),
    ("Anthropic key", re.compile(r"(?<![\w-])sk-ant-[A-Za-z0-9_-]{32,128}(?![\w-])")),
    ("Telegram bot token", re.compile(r"(?<![\w:])\d{8,10}:AA[A-Za-z0-9_-]{33}(?![\w-])")),
    ("SendGrid key", re.compile(r"(?<![\w.])SG\.[A-Za-z0-9_-]{22}\.[A-Za-z0-9_-]{43}(?![\w-])")),
    ("Twilio key", re.compile(r"(?<![\w])SK[0-9a-f]{32}(?![\w])")),
    ("npm token", re.compile(r"(?<![\w])npm_[A-Za-z0-9]{36}(?![\w])")),
    ("PyPI token", re.compile(r"(?<![\w-])pypi-AgEIcHlwaS5vcmc[A-Za-z0-9_-]{50,}(?![\w-])")),
    ("Shopify token", re.compile(r"(?<![\w])shp(?:at|ca|pa|ss)_[a-fA-F0-9]{32}(?![\w])")),
    ("Azure storage key", re.compile(r"AccountKey=[A-Za-z0-9+/]{86}==")),
    ("Private key", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY(?: BLOCK)?-----")),
)
SEPARATOR = ":"


def find_tokens(text):
    """[(provider, token)] for every recognised token in the text (duplicates removed, order kept)."""
    seen, found = set(), []
    for provider, pattern in RULES:
        for match in pattern.finditer(text):
            token = match.group()
            if token not in seen:
                seen.add(token)
                found.append((provider, token))
    return found


def token_value(provider, token):
    """The stored indicator: provider and a short SHA-256 of the token (never the token itself)."""
    return f"{provider}{SEPARATOR}{hashlib.sha256(token.encode()).hexdigest()[:16]}"


def masked(value):
    provider, _, digest = value.partition(SEPARATOR)
    return f"{provider} · SHA-256 {digest[:12]}"
