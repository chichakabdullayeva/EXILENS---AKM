"""Similarity fingerprints of confidential documents: find modified or partial copies, not only identical lines.

The existing "Document SHA-256" asset matches one whole line exactly, so a changed space or word hides it. This module
adds winnowed word-shingle fingerprints (the method behind MOSS plagiarism detection, Schleimer et al. 2003):

1. Text is normalised (Unicode NFKC, lower case, punctuation and spacing ignored) and cut into overlapping five-word
   shingles; each shingle is hashed with SHA-256.
2. Winnowing keeps the smallest hash of every window of four consecutive shingles. Any passage of at least
   SHINGLE + WINDOW - 1 = 8 words that a leak shares with the document is therefore guaranteed to share a fingerprint,
   whatever surrounds it, which detects partial copies, re-wrapped or re-spaced text, small edits (only the shingles
   around an edit change) and reordered paragraphs (fingerprints are compared as a set).
3. The browser does steps 1–2 and sends only the selected SHA-256 values; the server stores
   HMAC-SHA256(workspace key, value), so a stolen database cannot be tested against guessed phrases without the key,
   which comes from the environment (EXILENS_FINGERPRINT_KEY, else the platform encryption key), never the database.

Alternatives considered: SimHash and TLSH (Apache-2.0) summarise a whole document in one hash, which works for
near-duplicate files but not for a paragraph pasted inside a larger post, and TLSH needs at least 50 bytes of input
per comparison; MinHash estimates Jaccard similarity of whole sets and needs LSH tuning to find small overlaps.
Winnowing measures containment directly, needs no dependency and is deterministic in Python and the browser.

Match classes (thresholds configurable through EXILENS_DOC_MATCH_* environment variables): a share of the registered
document's fingerprints of at least EXACT is an exact or near-exact copy, HIGH a high similarity, and PARTIAL_MIN
shared fingerprints that cover PARTIAL of the document or half of the leaked text a partial similarity. Fewer is
insufficient evidence and records nothing.
"""
import hashlib
import hmac
import os
import re
import unicodedata

from sqlalchemy import func, select

SHINGLE, WINDOW = 5, 4
MIN_REGISTERED, MAX_REGISTERED = 8, 5000
KIND = "Document fingerprint"
TOKEN = re.compile(r"[^\W_]+")
HEX64 = re.compile(r"[0-9a-f]{64}")
KEY_ENVS = ("EXILENS_FINGERPRINT_KEY", "EXILENS_PLATFORM_ENCRYPTION_KEY", "EXILENS_TELEGRAM_ENCRYPTION_KEY")
KEY_MISSING = "Document fingerprints need a fingerprint key on this server."
CLASSES = ("Exact or near-exact match", "High similarity", "Partial similarity")


def thresholds():
    def read(name, default):
        try:
            return float(os.getenv(name, "").strip() or default)
        except ValueError:
            return default
    return {"exact": read("EXILENS_DOC_MATCH_EXACT", 0.9), "high": read("EXILENS_DOC_MATCH_HIGH", 0.5),
            "partial": read("EXILENS_DOC_MATCH_PARTIAL", 0.1), "partial_min": int(read("EXILENS_DOC_MATCH_PARTIAL_MIN", 4))}


def tokens(text):
    return TOKEN.findall(unicodedata.normalize("NFKC", text or "").lower())


def shingle_hashes(text):
    words = tokens(text)
    return [hashlib.sha256(" ".join(words[i:i + SHINGLE]).encode()).hexdigest()
            for i in range(len(words) - SHINGLE + 1)]


def winnow(hashes, window=WINDOW):
    """The fingerprints of a hash sequence: the smallest hash of every window (all of them when shorter)."""
    if len(hashes) <= window:
        return set(hashes)
    selected = set()
    for start in range(len(hashes) - window + 1):
        block = hashes[start:start + window]
        smallest = min(block)
        selected.add(smallest)
    return selected


def fingerprints(text):
    """The SHA-256 fingerprints the browser sends when a document is registered (and the server derives from leaks)."""
    return winnow(shingle_hashes(text))


def workspace_key(company_id):
    for env in KEY_ENVS:
        secret = os.getenv(env, "").strip()
        if secret:
            return hmac.new(secret.encode(), f"exilens-document-fingerprint:{company_id}".encode(),
                            hashlib.sha256).digest()
    raise ValueError(KEY_MISSING)


def keyed(key, digest):
    return hmac.new(key, bytes.fromhex(digest), hashlib.sha256).hexdigest()[:32]


def register_document(account_id, label, priority, digests):
    """Register a document from its browser-computed fingerprints; return the new asset id. No text is received."""
    from app.db import get_session
    from app.intel_models import DocumentFingerprint, DocumentProfile
    from app.models import Asset
    from app.workspaces import check_priority, member
    check_priority(priority)
    label = " ".join(str(label or "").split())
    if not 1 <= len(label) <= 120:
        raise ValueError("Enter a document name of up to 120 characters.")
    digests = sorted({d for d in digests if isinstance(d, str) and HEX64.fullmatch(d)})
    if len(digests) < MIN_REGISTERED:
        raise ValueError("The document is too short to fingerprint: use at least about 40 words of text.")
    if len(digests) > MAX_REGISTERED:
        raise ValueError("The document is too long: register at most about 20,000 words at a time.")
    with get_session() as db, db.begin():
        account = member(db, account_id, owner=True)
        if db.scalar(select(Asset.id).where(Asset.company_id == account.company_id, Asset.kind == KIND,
                                            Asset.value == label)):
            raise ValueError("A document with this name is already registered.")
        key = workspace_key(account.company_id)
        asset = Asset(company_id=account.company_id, kind=KIND, value=label, priority=priority)
        db.add(asset)
        db.flush()
        db.add_all(DocumentFingerprint(asset_id=asset.id, company_id=account.company_id, digest=keyed(key, d))
                   for d in digests)
        db.add(DocumentProfile(asset_id=asset.id, shingles=len(digests)))
        return asset.id


def classify(shared, registered, leaked):
    """The match class for `shared` fingerprints of a `registered`-size document in a `leaked`-size text, or None."""
    limits = thresholds()
    share = shared / registered if registered else 0
    if share >= limits["exact"]:
        return CLASSES[0], share
    if share >= limits["high"]:
        return CLASSES[1], share
    if shared >= limits["partial_min"] and (share >= limits["partial"] or (leaked and shared / leaked >= 0.5)):
        return CLASSES[2], share
    return None


def document_entities(text, company_id, db):
    """Entities for registered documents of the workspace that `text` copies in whole or in part."""
    from app.detector import Entity
    from app.intel_models import DocumentFingerprint, DocumentProfile
    from app.models import Asset
    profiles = dict(db.execute(select(DocumentProfile.asset_id, DocumentProfile.shingles)
                               .join(Asset, Asset.id == DocumentProfile.asset_id)
                               .where(Asset.company_id == company_id)).all())
    if not profiles:
        return []
    leaked = fingerprints(text)
    if not leaked:
        return []
    key = workspace_key(company_id)
    digests = sorted({keyed(key, d) for d in leaked})
    shared = {}
    for start in range(0, len(digests), 500):
        rows = db.execute(select(DocumentFingerprint.asset_id, func.count())
                          .where(DocumentFingerprint.company_id == company_id,
                                 DocumentFingerprint.digest.in_(digests[start:start + 500]))
                          .group_by(DocumentFingerprint.asset_id)).all()
        for asset_id, count in rows:
            shared[asset_id] = shared.get(asset_id, 0) + count
    entities = []
    for asset_id, count in shared.items():
        verdict = classify(count, profiles.get(asset_id, 0), len(leaked))
        if verdict is None:
            continue
        label, share = verdict
        name = db.scalar(select(Asset.value).where(Asset.id == asset_id))
        kind = "document_partial" if label == CLASSES[2] else "document_similar"
        entities.append(Entity(kind, f"{name}: {label}, {round(share * 100)}% of the registered text"[:250]))
    return entities
