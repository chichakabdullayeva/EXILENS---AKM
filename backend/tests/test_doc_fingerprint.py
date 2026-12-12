"""Similarity fingerprints of registered documents (app.doc_fingerprint): browser parity, match classes, keyed
storage and tenant isolation."""
import pytest
from sqlalchemy import select

from test_api import api, ingest, sign_up, two_tenants, verified_domain  # noqa: F401  (fixtures/helpers)
from test_auto_monitoring import findings_for

# The same text and values are asserted in frontend/src/test/fingerprint.test.ts.
SAMPLE = ("Ödəniş cədvəli: Q3 PAYROLL — İşçi maaşları, bonuslar və vergi tutulmaları; CONFIDENTIAL internal-only "
          "report 2026.")
DOCUMENT = (
    "Northwind quarterly payroll summary. Salaries for the engineering department rise by four percent from the "
    "first of October. The finance team approves bonuses for the platform group after the audit closes. Contractors "
    "are paid through the new vendor portal and must submit timesheets every Friday before noon. Severance terms for "
    "the restructuring in the logistics unit remain confidential until the board meeting in November. Questions go "
    "to the head of people operations and nobody else.")


SIMILARITY = ("document_similar", "document_partial")


@pytest.fixture
def key(monkeypatch):
    monkeypatch.setenv("EXILENS_FINGERPRINT_KEY", "test-fingerprint-key-not-secret")


def register(client, name="Q4 payroll memo", text=DOCUMENT):
    from app.doc_fingerprint import fingerprints
    return client.post("/api/v1/assets/document-fingerprints",
                       json={"name": name, "priority": "High", "fingerprints": sorted(fingerprints(text))})


def test_fingerprints_match_the_browser_implementation():
    from app.doc_fingerprint import fingerprints
    prints = sorted(fingerprints(SAMPLE))
    assert len(prints) == 4 and prints[:2] == [
        "096c9d4e1cc6cd3a0ff0254a23e90eb2b5df791e8d422027e4b6c6e3b4676af5",
        "2aad94e0093569622a627c15de78350c23389fcddd6399012f3278410615ff26"]


def test_classes_follow_the_thresholds():
    from app.doc_fingerprint import CLASSES, classify
    assert classify(19, 20, 25)[0] == CLASSES[0]
    assert classify(12, 20, 40)[0] == CLASSES[1]
    assert classify(5, 40, 8)[0] == CLASSES[2]           # most of a short leak comes from the document
    assert classify(3, 40, 6) is None                    # too few shared passages: insufficient evidence
    assert classify(5, 400, 200) is None


def test_modified_and_partial_copies_are_found_and_only_keyed_digests_are_stored(two_tenants, key):
    from app.db import get_session
    from app.doc_fingerprint import fingerprints
    from app.intel_models import DocumentFingerprint
    owner_a, _, asset_a, _ = two_tenants
    reply = register(owner_a)
    assert reply.status_code == 201, reply.text
    with get_session() as db:
        stored = set(db.scalars(select(DocumentFingerprint.digest)))
    assert stored and not stored & set(fingerprints(DOCUMENT))       # never the plain SHA-256 values
    assert all(len(d) == 32 for d in stored)

    # Re-wrapped, re-cased and lightly edited: still recognised as the document.
    edited = DOCUMENT.upper().replace(". ", ".\n\n").replace("four percent", "five percent")
    ingest(asset_a, "northwind.example dump\n" + edited, url="https://pastebin.com/raw/edited01")
    # One paragraph pasted inside unrelated chatter: a partial copy.
    partial = ("selling fresh northwind.example data, sample below. Severance terms for the restructuring in the "
               "logistics unit remain confidential until the board meeting in November. dm for more")
    ingest(asset_a, partial, url="https://pastebin.com/raw/partial1")
    rows = {}
    for kind, masked, url in findings_for(asset_a, "pastebin"):
        if kind in SIMILARITY:
            rows.setdefault(url, []).append((kind, masked))
    [(kind, masked)] = rows["https://pastebin.com/raw/edited01"]
    assert kind == "document_similar" and masked.startswith("Q4 payroll memo: ")
    assert [k for k, _ in rows["https://pastebin.com/raw/partial1"]] == ["document_partial"]
    # Unrelated text produces no document finding.
    ingest(asset_a, "northwind.example status page is down again", url="https://pastebin.com/raw/unrelat1")
    assert "https://pastebin.com/raw/unrelat1" not in rows and "https://pastebin.com/raw/unrelat1" not in {
        u for k, _, u in findings_for(asset_a, "pastebin") if k in SIMILARITY}


def test_another_workspace_never_matches_or_sees_the_document(two_tenants, key):
    owner_a, owner_b, asset_a, asset_b = two_tenants
    document_id = register(owner_a).json()["id"]
    ingest(asset_b, "contoso.example leak\n" + DOCUMENT, url="https://pastebin.com/raw/contoso1")
    assert not [k for k, _, _ in findings_for(asset_b, "pastebin") if k in SIMILARITY]
    assert owner_b.get(f"/api/v1/assets/{document_id}").status_code == 404
    # The same document registered by the second workspace gets different keyed digests.
    assert register(owner_b).status_code == 201
    from app.db import get_session
    from app.intel_models import DocumentFingerprint
    with get_session() as db:
        rows = db.execute(select(DocumentFingerprint.company_id, DocumentFingerprint.digest)).all()
    by_company = {}
    for company, digest in rows:
        by_company.setdefault(company, set()).add(digest)
    first, second = by_company.values()
    assert not first & second


def test_registration_is_validated_and_needs_a_key(two_tenants, monkeypatch):
    owner_a, _, asset_a, _ = two_tenants
    for env in ("EXILENS_FINGERPRINT_KEY", "EXILENS_PLATFORM_ENCRYPTION_KEY", "EXILENS_TELEGRAM_ENCRYPTION_KEY"):
        monkeypatch.delenv(env, raising=False)
    assert "fingerprint key" in register(owner_a).json()["error"]["message"]
    # Without a key the pipeline still works (exact Document SHA-256 matching is unaffected).
    assert ingest(asset_a, "admin@northwind.example password=NOT_A_REAL_SECRET",
                  url="https://pastebin.com/raw/nokey001") > 0
    monkeypatch.setenv("EXILENS_FINGERPRINT_KEY", "k")
    short = register(owner_a, text="a short note of only a dozen words cannot be fingerprinted at all")
    assert short.status_code == 400 and "too short" in short.json()["error"]["message"]
    bad = owner_a.post("/api/v1/assets/document-fingerprints", json={"name": "x", "fingerprints": ["not-hex"] * 9})
    assert bad.status_code == 400
    assert register(owner_a).status_code == 201
    assert register(owner_a).status_code == 409 or "already registered" in register(owner_a).text
